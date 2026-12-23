"""O modelo integrado (exercício 6): hubs, fluxos, consolidação, frota, frequência e prazo juntos.

Escolhe um conjunto de padrões que entrega cada família de cada loja uma vez, abre os hubs que eles
usam e define as viagens CD → hub. A formulação está em docs/SDD.md, seção 7.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

import pandas as pd
import pyomo.environ as pyo

from malha.dominio import Instancia, espera_dias
from malha.modelos.padroes import Frotas, Padrao, gerar
from malha.modelos.solver import Resultado, resolver
from malha.plano import Plano


class ModeloDaMalha:
    """O modelo montado uma vez e resolvido para vários limites de prazo e números de hubs."""

    def __init__(
        self,
        inst: Instancia,
        hubs: Iterable[str] | None = None,
        frequencias: tuple[int, ...] | None = None,
    ) -> None:
        self.inst = inst
        self.hubs = list(inst.hubs if hubs is None else hubs)
        self.frequencias = tuple(frequencias or inst.cfg["servico"]["frequencias"])
        self.padroes = self._padroes()
        self.m = self._montar()

    # --- Padrões e o que se sabe deles antes de resolver ----------------------------------------

    def _padroes(self) -> list[Padrao]:
        inst, frotas = self.inst, Frotas(self.inst)
        limite = inst.cfg["servico"]["prazo_maximo_dias"]
        raio = inst.cfg["limites"]["raio_do_hub_km"]
        padroes: list[Padrao] = []
        for loja in inst.lojas:
            for cd in inst.cds:
                diretos = gerar(inst, frotas, cd, loja, inst.estoque[cd], self.frequencias)
                padroes += [
                    p for p in diretos if inst.prazo_direto(cd, loja, p.frequencia) <= limite
                ]
            for hub in self.hubs:
                if inst.km(hub, loja) <= raio:
                    todas = tuple(inst.familias)
                    pelo_hub = gerar(inst, frotas, hub, loja, todas, self.frequencias)
                    padroes += [p for p in pelo_hub if self._chega_a_tempo(p)]
        return padroes

    def _dias_do_hub(self, p: Padrao) -> float:
        return espera_dias(p.frequencia) + self.inst.transito(p.origem, p.loja)

    def _atrasa(self, p: Padrao, familia: str) -> list[str]:
        """Os CDs de onde `familia` chegaria à loja depois do prazo máximo."""
        limite = self.inst.cfg["servico"]["prazo_maximo_dias"] - self._dias_do_hub(p)
        return [
            cd for cd in self._quem_tem(familia) if self.inst.prazo_ate_o_hub(cd, p.origem) > limite
        ]

    def _chega_a_tempo(self, p: Padrao) -> bool:
        return all(len(self._atrasa(p, f)) < len(self._quem_tem(f)) for f in p.familias)

    def _quem_tem(self, familia: str) -> list[str]:
        return [cd for cd in self.inst.cds if familia in self.inst.estoque[cd]]

    # --- Formulação ----------------------------------------

    def _montar(self) -> pyo.ConcreteModel:
        inst, limites, servico = self.inst, self.inst.cfg["limites"], self.inst.cfg["servico"]
        m = pyo.ConcreteModel("malha")
        J = range(len(self.padroes))
        troncos = [(cd, h) for cd in inst.cds for h in self.hubs]
        com_familia = [(cd, h, f) for cd, h in troncos for f in inst.estoque[cd]]
        uso = servico["ocupacao_de_projeto"]
        demanda = inst.demanda.sum()

        m.escolhe = pyo.Var(J, domain=pyo.Binary)
        m.abre = pyo.Var(self.hubs, domain=pyo.Binary)
        m.liga = pyo.Var(troncos, domain=pyo.Binary)  # o CD manda carga para o hub
        m.liga_longa = pyo.Var(  # e, dela, barras longas
            [(cd, h) for cd, h in troncos if any(inst.familias[f].longo for f in inst.estoque[cd])],
            domain=pyo.Binary,
        )
        m.fluxo = pyo.Var(com_familia, domain=pyo.NonNegativeReals)  # t por semana
        m.viagens = pyo.Var(
            [(cd, h, v) for cd, h in troncos for v in inst.veiculos], domain=pyo.NonNegativeIntegers
        )
        m.regras = pyo.ConstraintList()
        regra = m.regras.add

        cobre: dict[tuple[str, str], list[int]] = defaultdict(list)
        no_trecho: dict[tuple[str, str], list[int]] = defaultdict(list)
        da_loja: dict[str, list[int]] = defaultdict(list)
        sai_do_hub: dict[tuple[str, str], list[int]] = defaultdict(list)
        sai_do_cd: dict[str, list[int]] = defaultdict(list)
        atrasa: dict[tuple[str, str, str, str], list[int]] = defaultdict(list)
        for j, p in enumerate(self.padroes):
            for f in p.familias:
                cobre[p.loja, f].append(j)
            no_trecho[p.origem, p.loja].append(j)
            if p.origem in inst.capacidade_cd:
                sai_do_cd[p.origem].append(j)
                continue
            da_loja[p.loja].append(j)
            for f in p.familias:
                sai_do_hub[p.origem, f].append(j)
                for cd in self._atrasa(p, f):
                    atrasa[cd, p.origem, f, p.loja].append(j)

        # Cada família de cada loja sai de um lugar só. Cada origem abastece a loja com um padrão,
        # e a loja usa no máximo um hub.
        for js in cobre.values():
            regra(sum(m.escolhe[j] for j in js) == 1)
        for js in da_loja.values():
            regra(sum(m.escolhe[j] for j in js) <= 1)
        for (origem, _), js in no_trecho.items():
            regra(sum(m.escolhe[j] for j in js) <= (m.abre[origem] if origem in self.hubs else 1))

        for h in self.hubs:
            # O que entra no hub é o que sai dele, família por família.
            for f in inst.familias:
                entra = sum(m.fluxo[cd, h, f] for cd in self._quem_tem(f))
                sai = [(self.padroes[j].loja, j) for j in sai_do_hub[h, f]]
                regra(entra == sum(inst.demanda.at[loja, f] * m.escolhe[j] for loja, j in sai))
            passa = sum(m.fluxo[cd, h, f] for cd in inst.cds for f in inst.estoque[cd])
            regra(passa <= limites["capacidade_hub_t"] * m.abre[h])

        for cd, h in troncos:
            familias = inst.estoque[cd]
            viaja = {v.id: m.viagens[cd, h, v.id] for v in inst.veiculos.values()}
            maximo = min(
                limites["capacidade_hub_t"], inst.capacidade_cd[cd], demanda[list(familias)].sum()
            )
            regra(m.liga[cd, h] <= m.abre[h])
            grupos = [(m.liga[cd, h], familias, list(inst.veiculos.values()))]
            if longas := [f for f in familias if inst.familias[f].longo]:
                # A barra longa só viaja em veículo longo, então a frequência dela é a deles.
                regra(m.liga_longa[cd, h] <= m.liga[cd, h])
                grupos.append(
                    (m.liga_longa[cd, h], longas, [v for v in inst.veiculos.values() if v.longo])
                )
            for liga, quais, frota in grupos:
                regra(sum(m.fluxo[cd, h, f] for f in quais) <= maximo * liga)
                regra(sum(viaja[v.id] for v in frota) >= servico["frequencia_transferencia"] * liga)
                peso = sum(m.fluxo[cd, h, f] for f in quais)
                volume = sum(inst.familias[f].m3_por_t * m.fluxo[cd, h, f] for f in quais)
                regra(peso <= uso * sum(v.carga_t * viaja[v.id] for v in frota))
                regra(volume <= uso * sum(v.volume_m3 * viaja[v.id] for v in frota))

        for cd, teto in inst.capacidade_cd.items():
            direto = sum(self.padroes[j].peso_t * m.escolhe[j] for j in sai_do_cd[cd])
            regra(
                direto + sum(m.fluxo[cd, h, f] for h in self.hubs for f in inst.estoque[cd]) <= teto
            )

        # A carga perde a origem dentro do hub. Se um CD distante manda uma família para ele, as
        # lojas que a receberiam fora do prazo máximo não podem pegar essa família ali.
        if atrasa:
            m.manda = pyo.Var(sorted({chave[:3] for chave in atrasa}), domain=pyo.Binary)
            for cd, h, f in m.manda:
                regra(m.fluxo[cd, h, f] <= demanda[f] * m.manda[cd, h, f])
            for (cd, h, f, _), js in atrasa.items():
                regra(sum(m.escolhe[j] for j in js) <= 1 - m.manda[cd, h, f])

        for tipo, quantos in limites["frota"].items():
            posicao = next((i for i, v in enumerate(inst.de_loja) if v.id == tipo), None)
            dias = sum(inst.ciclo(cd, h) * m.viagens[cd, h, tipo] for cd, h in troncos)
            if posicao is not None:
                dias += sum(
                    inst.ciclo(p.origem, p.loja) * p.frequencia * p.por_dia[posicao] * m.escolhe[j]
                    for j, p in enumerate(self.padroes)
                    if p.por_dia[posicao]
                )
            if troncos or posicao is not None:
                regra(dias <= limites["dias_por_semana"] * quantos)

        self._objetivo(m, troncos)
        return m

    def _objetivo(self, m: pyo.ConcreteModel, troncos: list[tuple[str, str]]) -> None:
        inst, custos = self.inst, self.inst.cfg["custos"]
        manuseio = custos["hub_manuseio_t"]
        m.custo = pyo.Expression(
            expr=sum(
                (p.frete + (manuseio * p.peso_t if p.origem in self.hubs else 0.0)) * m.escolhe[j]
                for j, p in enumerate(self.padroes)
            )
            + sum(
                inst.custo(cd, h, v) * m.viagens[cd, h, v.id]
                for cd, h in troncos
                for v in inst.veiculos.values()
            )
            + custos["hub_fixo_semana"] * sum(m.abre[h] for h in self.hubs)
        )
        # Toneladas × dias: dividido pelo total de toneladas, é o prazo médio.
        m.toneladas_dia = pyo.Expression(
            expr=sum(
                p.peso_t
                * (espera_dias(p.frequencia) + inst.transito(p.origem, p.loja))
                * m.escolhe[j]
                for j, p in enumerate(self.padroes)
            )
            + sum(inst.prazo_ate_o_hub(cd, h) * m.fluxo[cd, h, f] for cd, h, f in m.fluxo)
        )
        self.toneladas = float(inst.demanda.to_numpy().sum())
        m.teto_do_prazo = pyo.Param(mutable=True, initialize=1e9)
        m.preco_do_prazo = pyo.Param(mutable=True, initialize=0.0)
        m.teto_de_hubs = pyo.Param(mutable=True, initialize=float(len(self.hubs)))
        m.prazo = pyo.Constraint(expr=m.toneladas_dia <= m.teto_do_prazo)
        if self.hubs:
            m.quantos_hubs = pyo.Constraint(
                expr=sum(m.abre[h] for h in self.hubs) <= m.teto_de_hubs
            )
        m.objetivo = pyo.Objective(expr=m.custo + m.preco_do_prazo * m.toneladas_dia)

    # --- Solução ----------------------------------------

    def resolver(
        self,
        nome: str,
        *,
        prazo_medio: float | None = None,
        preco_do_dia: float = 0.0,
        maximo_de_hubs: int | None = None,
        abertos: Iterable[str] = (),
        partida: bool = False,
        **opcoes,
    ) -> Plano:
        """`prazo_medio` limita os dias; `preco_do_dia` cobra R$ por tonelada e dia de prazo.

        `abertos` são hubs já decididos: ficam abertos, valendo a pena ou não.
        """
        m = self.m
        m.abre.unfix()
        for h in abertos:
            m.abre[h].fix(1)
        m.teto_do_prazo.set_value(1e9 if prazo_medio is None else prazo_medio * self.toneladas)
        m.preco_do_prazo.set_value(preco_do_dia)
        m.teto_de_hubs.set_value(
            float(len(self.hubs) if maximo_de_hubs is None else maximo_de_hubs)
        )
        padrao = self.inst.cfg["solver"]
        r = resolver(
            m, partida=partida, **({k: padrao[k] for k in ("gap", "segundos", "threads")} | opcoes)
        )
        return self._plano(nome, r)

    def _plano(self, nome: str, r: Resultado) -> Plano:
        m, inst = self.m, self.inst
        viagens, cargas, saidas = [], [], []
        for j, p in enumerate(self.padroes):
            if m.escolhe[j].value > 0.5:
                saidas.append((p.origem, p.loja, p.frequencia))
                viagens += [
                    (p.origem, p.loja, v.id, n * p.frequencia)
                    for v, n in zip(inst.de_loja, p.por_dia, strict=True)
                    if n
                ]
                cargas += [(p.origem, p.loja, f, inst.demanda.at[p.loja, f]) for f in p.familias]
        for cd, h, v in m.viagens:
            viagens.append((cd, h, v, round(m.viagens[cd, h, v].value)))
        for cd, h, f in m.fluxo:
            cargas.append((cd, h, f, m.fluxo[cd, h, f].value))
        minimo = inst.cfg["servico"]["frequencia_transferencia"]
        saidas += [(cd, h, minimo) for cd, h in m.liga if m.liga[cd, h].value > 0.5]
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
            viagens=pd.DataFrame(viagens, columns=["origem", "destino", "veiculo", "por_semana"]),
            cargas=pd.DataFrame(cargas, columns=["origem", "destino", "familia", "peso_t"]),
            frequencia=pd.DataFrame(saidas, columns=["origem", "destino", "saidas"]),
            hubs=[h for h in self.hubs if m.abre[h].value > 0.5],
            solucao=solucao,
        ).sem_zeros()


def otimizar(inst: Instancia, nome: str, opcoes: dict) -> Plano:
    """Monta e resolve de uma vez: é o que roda em cada processo. `hubs` são os candidatos."""
    opcoes = dict(opcoes)
    return ModeloDaMalha(inst, opcoes.pop("hubs", None)).resolver(nome, **opcoes)
