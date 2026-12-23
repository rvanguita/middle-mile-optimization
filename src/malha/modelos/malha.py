"""O modelo integrado (exercício 6): hubs, fluxos, consolidação, frota, frequência e prazo juntos.

Escolhe um conjunto de padrões que entrega cada família de cada loja uma vez, abre os hubs que eles
usam e define as viagens CD → hub. A formulação está em docs/SDD.md, seção 7. Com mais de uma loja
por viagem, os padrões vêm de `malha.modelos.colunas`.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence

import pandas as pd
import pyomo.environ as pyo

from malha.dominio import Instancia, espera_dias
from malha.modelos.padroes import Frotas, Padrao, gerar
from malha.modelos.solver import Resultado, resolver
from malha.plano import Plano

Chave = tuple[str, ...]  # nome da restrição e os índices dela


class ModeloDaMalha:
    """O modelo montado uma vez e resolvido para vários limites de prazo e números de hubs."""

    def __init__(
        self,
        inst: Instancia,
        hubs: Iterable[str] | None = None,
        padroes: Sequence[Padrao] | None = None,
    ) -> None:
        self.inst = inst
        self.hubs = list(inst.hubs if hubs is None else hubs)
        self.quem_tem = {f: [c for c in inst.cds if f in inst.estoque[c]] for f in inst.familias}
        self.padroes = list(self._de_uma_loja() if padroes is None else padroes)
        self.m = self._montar()

    # --- Padrões e o que se sabe deles antes de resolver ----------------------------------------

    def _de_uma_loja(self) -> Iterator[Padrao]:
        inst, frotas = self.inst, Frotas(self.inst)
        frequencias = tuple(inst.cfg["servico"]["frequencias"])
        for loja in inst.lojas:
            for origem in [*inst.cds, *self.hubs]:
                if not self.alcanca(origem, loja):
                    continue
                familias = inst.estoque.get(origem, tuple(inst.familias))
                for p in gerar(inst, frotas, origem, loja, familias, frequencias):
                    if self.folga_do_prazo(origem, loja, p.familias[0], p.frequencia) >= 0:
                        yield p

    def alcanca(self, origem: str, loja: str) -> bool:
        raio = self.inst.cfg["limites"]["raio_do_hub_km"]
        return origem not in self.hubs or self.inst.km(origem, loja) <= raio

    def atrasados(self, hub: str, loja: str, familia: str, frequencia: int) -> list[str]:
        """Os CDs de onde a família chegaria à loja, pelo hub, depois do prazo máximo."""
        limite = self.inst.cfg["servico"]["prazo_maximo_dias"]
        limite -= espera_dias(frequencia) + self.inst.transito(hub, loja)
        return [c for c in self.quem_tem[familia] if self.inst.prazo_ate_o_hub(c, hub) > limite]

    def folga_do_prazo(
        self, origem: str, loja: str, familias: Sequence[str], frequencia: int
    ) -> float:
        """Os dias que ainda cabem no prazo máximo. Negativo: a entrega não é possível.

        No hub, é a folga do CD mais distante entre os que chegam a tempo. Uma rota com outras
        paradas antes não pode gastar mais do que isso: assim, juntar lojas não tira um CD do prazo.
        """
        inst, limite = self.inst, self.inst.cfg["servico"]["prazo_maximo_dias"]
        entrega = espera_dias(frequencia) + inst.transito(origem, loja)
        if origem not in self.hubs:
            return limite - entrega
        folgas = []
        for f in familias:
            sobra = [limite - entrega - inst.prazo_ate_o_hub(c, origem) for c in self.quem_tem[f]]
            folgas.append(min((x for x in sobra if x >= 0), default=-1.0))
        return min(folgas)

    # --- Formulação ----------------------------------------

    def efeitos_da_parada(
        self, origem: str, loja: str, familias: Sequence[str], frequencia: int
    ) -> Iterator[tuple[Chave, float]]:
        """As restrições em que entra uma entrega, e com que coeficiente."""
        inst = self.inst
        peso = float(sum(inst.demanda.at[loja, f] for f in familias))
        for f in familias:
            yield ("cobre", loja, f), 1.0
        yield ("um_padrao", origem, loja), 1.0
        yield ("prazo",), peso * (espera_dias(frequencia) + inst.transito(origem, loja))
        if origem not in self.hubs:
            yield ("expede", origem), peso
            return
        yield ("um_hub", loja), 1.0
        for f in familias:
            yield ("passa", origem, f), -float(inst.demanda.at[loja, f])
            yield ("ligado", origem, f, loja), 1.0
            for cd in self.atrasados(origem, loja, f, frequencia):
                yield ("atrasa", cd, origem, f, loja), 1.0

    def efeitos(self, p: Padrao) -> Iterator[tuple[Chave, float]]:
        """O mesmo, para todas as paradas de um padrão e para os veículos dele."""
        inst = self.inst
        for loja, familias in zip(p.lojas, p.familias, strict=True):
            yield from self.efeitos_da_parada(p.origem, loja, familias, p.frequencia)
        if len(p.lojas) > 1:
            atrasos = inst.atrasos(p.origem, p.linha)
            yield ("prazo",), sum(a * t for a, t in zip(atrasos, p.peso_t, strict=True))
        for v, n in zip(inst.de_loja, p.por_dia, strict=True):
            if n and v.id in inst.cfg["limites"]["frota"]:
                yield ("frota", v.id), inst.ciclo(p.origem, p.linha) * p.frequencia * n

    def custo(self, p: Padrao) -> float:
        """Frete e, se sai de um hub, o manuseio."""
        manuseio = self.inst.cfg["custos"]["hub_manuseio_t"] if p.origem in self.hubs else 0.0
        return p.frete + manuseio * sum(p.peso_t)

    def _montar(self) -> pyo.ConcreteModel:
        inst, limites = self.inst, self.inst.cfg["limites"]
        self.toneladas = float(inst.demanda.to_numpy().sum())
        m = pyo.ConcreteModel("malha")
        m.escolhe = pyo.Var(range(len(self.padroes)), domain=pyo.Binary)
        m.regras = pyo.Constraint(pyo.Any)
        m.teto_do_prazo = pyo.Param(mutable=True, initialize=1e9)
        m.preco_do_prazo = pyo.Param(mutable=True, initialize=0.0)
        self.troncos = [(cd, h) for cd in inst.cds for h in self.hubs]

        termos: dict[Chave, list] = defaultdict(list)
        for j, p in enumerate(self.padroes):
            for chave, coeficiente in self.efeitos(p):
                termos[chave].append(coeficiente * m.escolhe[j])
        custo = [self.custo(p) * m.escolhe[j] for j, p in enumerate(self.padroes)]
        if self.hubs:
            self._ate_os_hubs(m, termos, custo)

        limite = {"cobre": 1, "um_padrao": 1, "um_hub": 1}
        for chave, lista in termos.items():
            soma = pyo.quicksum(lista)
            match chave[0]:
                case "cobre":  # cada família de cada loja sai de um lugar só
                    m.regras[chave] = soma == 1
                case "um_padrao" if chave[1] in self.hubs:  # e só de hub aberto
                    m.regras[chave] = soma <= m.abre[chave[1]]
                case "um_padrao" | "um_hub":  # um padrão por origem, e no máximo um hub por loja
                    m.regras[chave] = soma <= limite[chave[0]]
                case "passa":  # o que entra no hub é o que sai dele, família por família
                    m.regras[chave] = soma == 0
                case "ligado":  # se a loja pega a família no hub, algum CD que a tem está ligado
                    m.regras[chave] = soma <= self._ligacoes(m, *chave[1:3])
                case "expede":
                    m.regras[chave] = soma <= inst.capacidade_cd[chave[1]]
                case "atrasa":  # se o CD distante manda a família, estas lojas não a pegam ali
                    m.regras[chave] = soma <= 1 - m.manda[chave[1:4]]
                case "frota":
                    m.regras[chave] = (
                        soma <= limites["dias_por_semana"] * limites["frota"][chave[1]]
                    )
                case "prazo":
                    m.toneladas_dia = pyo.Expression(expr=soma)
                    m.regras[chave] = m.toneladas_dia <= m.teto_do_prazo
        m.custo = pyo.Expression(expr=pyo.quicksum(custo))
        m.objetivo = pyo.Objective(expr=m.custo + m.preco_do_prazo * m.toneladas_dia)
        return m

    def _ligacoes(self, m: pyo.ConcreteModel, hub: str, familia: str):
        liga = m.liga_longa if self.inst.familias[familia].longo else m.liga
        return pyo.quicksum(liga[cd, hub] for cd in self.quem_tem[familia])

    def _ate_os_hubs(self, m: pyo.ConcreteModel, termos: dict[Chave, list], custo: list) -> None:
        """As viagens CD → hub: fluxo de cada família, veículos inteiros e frequência mínima."""
        inst, limites, servico = self.inst, self.inst.cfg["limites"], self.inst.cfg["servico"]
        veiculos = list(inst.veiculos.values())
        demanda = inst.demanda.sum()
        uso, minimo = servico["ocupacao_de_projeto"], servico["frequencia_transferencia"]
        tem_longo = {c: any(inst.familias[f].longo for f in fs) for c, fs in inst.estoque.items()}

        m.abre = pyo.Var(self.hubs, domain=pyo.Binary)
        m.liga = pyo.Var(self.troncos, domain=pyo.Binary)  # o CD manda carga para o hub
        m.liga_longa = pyo.Var(  # e, dela, barras longas
            [(cd, h) for cd, h in self.troncos if tem_longo[cd]], domain=pyo.Binary
        )
        m.fluxo = pyo.Var(  # t por semana
            [(cd, h, f) for cd, h in self.troncos for f in inst.estoque[cd]],
            domain=pyo.NonNegativeReals,
        )
        m.viagens = pyo.Var(
            [(cd, h, v.id) for cd, h in self.troncos for v in veiculos],
            domain=pyo.NonNegativeIntegers,
        )
        m.tronco = pyo.ConstraintList()
        regra = m.tronco.add
        m.teto_de_hubs = pyo.Param(mutable=True, initialize=float(len(self.hubs)))
        m.quantos_hubs = pyo.Constraint(expr=pyo.quicksum(m.abre.values()) <= m.teto_de_hubs)
        custos = inst.cfg["custos"]
        custo += [custos["hub_fixo_semana"] * m.abre[h] for h in self.hubs]
        custo += [
            inst.custo(cd, h, inst.veiculos[v]) * m.viagens[cd, h, v] for cd, h, v in m.viagens
        ]

        for h in self.hubs:
            passa = pyo.quicksum(m.fluxo[cd, h, f] for cd in inst.cds for f in inst.estoque[cd])
            regra(passa <= limites["capacidade_hub_t"] * m.abre[h])
        for cd, h in self.troncos:
            familias = inst.estoque[cd]
            maximo = min(
                limites["capacidade_hub_t"], inst.capacidade_cd[cd], demanda[list(familias)].sum()
            )
            regra(m.liga[cd, h] <= m.abre[h])
            grupos = [(m.liga[cd, h], familias, veiculos)]
            if tem_longo[cd]:
                # A barra longa só viaja em veículo longo, então a frequência dela é a deles.
                regra(m.liga_longa[cd, h] <= m.liga[cd, h])
                longas = [f for f in familias if inst.familias[f].longo]
                grupos.append((m.liga_longa[cd, h], longas, [v for v in veiculos if v.longo]))
            for liga, quais, frota in grupos:
                peso = pyo.quicksum(m.fluxo[cd, h, f] for f in quais)
                volume = pyo.quicksum(inst.familias[f].m3_por_t * m.fluxo[cd, h, f] for f in quais)
                viaja = [(v, m.viagens[cd, h, v.id]) for v in frota]
                regra(peso <= maximo * liga)
                regra(pyo.quicksum(n for _, n in viaja) >= minimo * liga)
                regra(peso <= uso * pyo.quicksum(v.carga_t * n for v, n in viaja))
                regra(volume <= uso * pyo.quicksum(v.volume_m3 * n for v, n in viaja))

        for cd, h, f in m.fluxo:
            termos["passa", h, f].append(1.0 * m.fluxo[cd, h, f])
            termos["expede", cd].append(1.0 * m.fluxo[cd, h, f])
            termos["prazo",].append(inst.prazo_ate_o_hub(cd, h) * m.fluxo[cd, h, f])
        for cd, h, v in m.viagens:
            if v in limites["frota"]:
                termos["frota", v].append(inst.ciclo(cd, h) * m.viagens[cd, h, v])

        # A carga perde a origem dentro do hub. Se um CD distante manda uma família para ele, as
        # lojas que a receberiam fora do prazo máximo não podem pegar essa família ali.
        fora = {
            (cd, h, f, loja)
            for h in self.hubs
            for loja in inst.lojas
            if self.alcanca(h, loja)
            for f in inst.familias
            for dias in servico["frequencias"]
            for cd in self.atrasados(h, loja, f, dias)
        }
        m.manda = pyo.Var(sorted({x[:3] for x in fora}), domain=pyo.Binary)
        for cd, h, f in m.manda:
            regra(m.fluxo[cd, h, f] <= demanda[f] * m.manda[cd, h, f])
        for x in sorted(fora):
            termos["atrasa", *x]  # cria a restrição mesmo sem padrão de uma loja nela

    # --- Solução ----------------------------------------

    def preparar(
        self,
        *,
        prazo_medio: float | None = None,
        preco_do_dia: float = 0.0,
        maximo_de_hubs: int | None = None,
        abertos: Iterable[str] = (),
    ) -> None:
        """`prazo_medio` limita os dias; `preco_do_dia` cobra R$ por tonelada e dia de prazo.

        `abertos` são hubs já decididos: ficam abertos, valendo a pena ou não.
        """
        m = self.m
        m.teto_do_prazo.set_value(1e9 if prazo_medio is None else prazo_medio * self.toneladas)
        m.preco_do_prazo.set_value(preco_do_dia)
        if self.hubs:
            quantos = len(self.hubs) if maximo_de_hubs is None else maximo_de_hubs
            m.teto_de_hubs.set_value(float(quantos))
            m.abre.unfix()
            for h in abertos:
                m.abre[h].fix(1)

    def resolver(self, nome: str, *, partida: bool = False, opcoes=None, **condicoes) -> Plano:
        """`condicoes` são as de `preparar`; `opcoes`, as do solver, por cima das do config."""
        self.preparar(**condicoes)
        padrao = self.inst.cfg["solver"]
        usar = {k: padrao[k] for k in ("gap", "segundos", "threads")} | (opcoes or {})
        return self.plano(nome, resolver(self.m, partida=partida, **usar))

    def usados(self) -> list[Padrao]:
        """Os padrões da solução que está nas variáveis."""
        return [p for j, p in enumerate(self.padroes) if self.m.escolhe[j].value > 0.5]

    def partir_de(self, padroes: Iterable[Padrao]) -> None:
        """Põe nas variáveis uma solução sem hub, para servir de partida."""
        escolhidos = set(padroes)
        for v in self.m.component_data_objects(pyo.Var):
            v.set_value(0, skip_validation=True)
        for j, p in enumerate(self.padroes):
            self.m.escolhe[j].set_value(int(p in escolhidos))

    def plano(self, nome: str, r: Resultado) -> Plano:
        m, inst = self.m, self.inst
        viagens, cargas, saidas = [], [], []
        for p in self.usados():
            saidas.append((p.origem, p.linha, p.frequencia))
            viagens += [
                (p.origem, p.linha, v.id, n * p.frequencia)
                for v, n in zip(inst.de_loja, p.por_dia, strict=True)
                if n
            ]
            cargas += [
                (p.origem, p.linha, loja, f, inst.demanda.at[loja, f])
                for loja, familias in zip(p.lojas, p.familias, strict=True)
                for f in familias
            ]
        abertos = []
        if self.hubs:
            minimo = inst.cfg["servico"]["frequencia_transferencia"]
            viagens += [(cd, h, v, round(n.value)) for (cd, h, v), n in m.viagens.items()]
            cargas += [(cd, h, h, f, x.value) for (cd, h, f), x in m.fluxo.items()]
            saidas += [(cd, h, minimo) for (cd, h), x in m.liga.items() if x.value > 0.5]
            abertos = [h for h in self.hubs if m.abre[h].value > 0.5]
        solucao = {
            "objetivo": r.custo,
            "limite": r.limite,
            "gap": r.gap,
            "segundos": r.segundos,
            "parou_no_tempo": r.parou_no_tempo,
            "custo": pyo.value(m.custo),
            "prazo_medio": pyo.value(m.toneladas_dia) / self.toneladas,
        }
        return Plano(
            nome=nome,
            viagens=pd.DataFrame(viagens, columns=["origem", "linha", "veiculo", "por_semana"]),
            cargas=pd.DataFrame(
                cargas, columns=["origem", "linha", "destino", "familia", "peso_t"]
            ),
            frequencia=pd.DataFrame(saidas, columns=["origem", "linha", "saidas"]),
            hubs=abertos,
            solucao=solucao,
        ).sem_zeros()


def otimizar(inst: Instancia, nome: str, opcoes: dict) -> Plano:
    """Monta e resolve de uma vez, com uma loja por viagem. `hubs` são os candidatos."""
    opcoes = dict(opcoes)
    return ModeloDaMalha(inst, opcoes.pop("hubs", None)).resolver(nome, **opcoes)
