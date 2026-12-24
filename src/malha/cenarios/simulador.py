"""A malha no dia a dia, em eventos discretos: pedidos, saídas, estrada e docas.

O mesmo simulador gera o histórico da malha atual e testa os planos. O tempo é contado em dias, a
partir de uma segunda-feira. As regras:

- cada loja pede cada família uma vez por dia, em hora sorteada e em paletes inteiros;
- as saídas seguem a grade do plano, e a carga entra por ordem de chegada;
- numa linha com várias lojas, o veículo só para onde tem carga a deixar;
- o que não cabe espera as próximas saídas; se passar do limite de espera, vai em viagem avulsa,
  mais cara;
- o hub tem docas contadas, e quem chega com todas ocupadas espera;
- com o hub parado, a carga dele vai direto do CD para a loja.

Sem acaso, a demanda entra por igual ao longo do dia e pode ser fracionada. Aí a simulação tem de
repetir o custo e o prazo do plano, e é assim que ela é conferida.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import simpy

from malha.dominio import DIAS_DA_SEMANA, SEPARADOR, Instancia, Veiculo, espera_dias, paradas
from malha.modelos.diretas import malha_de_hoje
from malha.plano import Plano, e_hub, e_loja, prazos

MIUDEZA = 1e-6
RAZAO_AUREA = 0.6180339887498949  # espalha as saídas por igual quando não há sorteio
PARTES_DO_DIA = 6  # sem sorteio, cada pedido diário vira estes, para a demanda entrar aos poucos


def _lognormal(sorteio: np.random.Generator, cv: float, forma=None):
    """Multiplicador de média 1 com o coeficiente de variação dado."""
    sigma = np.sqrt(np.log1p(cv**2))
    return sorteio.lognormal(-(sigma**2) / 2, sigma, forma)


def sortear_pedidos(
    inst: Instancia,
    semanas: int,
    sorteio: np.random.Generator | None,
    sazonal: np.ndarray | None = None,
) -> pd.DataFrame:
    """Um pedido por dia, loja e família: criado (em dias), loja, familia e unidades."""
    regra = inst.cfg["simulacao"]
    partes = PARTES_DO_DIA if sorteio is None else 1
    vezes = semanas * DIAS_DA_SEMANA * partes
    peso = np.array([f.peso_t for f in inst.familias.values()])
    por_vez = inst.demanda.to_numpy() / peso / DIAS_DA_SEMANA / partes
    unidades = np.repeat(por_vez[:, :, None], vezes, axis=2)
    if sazonal is not None:
        unidades *= np.repeat(sazonal, DIAS_DA_SEMANA * partes)
    if sorteio is None:
        hora = np.full_like(unidades, 0.5)
    else:
        semana = _lognormal(sorteio, regra["variacao_da_semana"], (len(por_vez), semanas))
        unidades *= np.repeat(semana, DIAS_DA_SEMANA, axis=1)[:, None, :]
        unidades *= _lognormal(sorteio, regra["variacao_do_pedido"], unidades.shape)
        # Arredonda para palete inteiro sem mudar a média.
        unidades = np.floor(unidades + sorteio.random(unidades.shape))
        hora = sorteio.random(unidades.shape)
    loja, familia, vez = np.nonzero(unidades > MIUDEZA)
    pedidos = pd.DataFrame(
        {
            "criado": (vez + hora[loja, familia, vez]) / partes,
            "loja": np.array(inst.lojas)[loja],
            "familia": np.array(list(inst.familias))[familia],
            "unidades": unidades[loja, familia, vez],
        }
    )
    return pedidos.sort_values(["criado", "loja", "familia"], ignore_index=True)


def promessa(inst: Instancia, plano: Plano) -> pd.Series:
    """Dias prometidos por loja e família: o pior prazo planejado mais a folga."""
    p = prazos(inst, plano)
    dias = plano.frequencia.set_index(["origem", "linha"])["saidas"]
    pior = [
        r.dias_pior_origem
        + espera_dias(dias[r.origem, r.linha])
        + (
            espera_dias(inst.cfg["servico"]["frequencia_transferencia"])
            if r.origem.startswith("hub_")
            else 0.0
        )
        for r in p.itertuples()
    ]
    folga = inst.cfg["simulacao"]["folga_da_promessa_dias"]
    return pd.Series(pior, index=pd.MultiIndex.from_frame(p[["loja", "familia"]])) + folga


@dataclass
class Lote:
    """Parte de um pedido esperando num lugar."""

    pedido: int
    unidades: float
    disponivel: float


@dataclass
class Parada:
    """Um hub fechado entre dois dias."""

    hub: str
    inicio: float
    fim: float


@dataclass
class Registro:
    """Tudo o que aconteceu: uma linha por viagem e uma por parte de pedido em cada viagem."""

    viagens: list[tuple] = field(default_factory=list)
    remessas: list[tuple] = field(default_factory=list)
    filas_nas_docas: list[tuple[float, float]] = field(default_factory=list)


Saida = tuple[list[Veiculo], float]  # a frota e quantos dias depois da saída anterior
Trecho = tuple[str, str]  # origem e linha


class Simulacao:
    def __init__(
        self,
        inst: Instancia,
        plano: Plano,
        pedidos: pd.DataFrame,
        semanas: int,
        sorteio: np.random.Generator | None = None,
        *,
        parada: Parada | None = None,
        volta_sorteada: bool = False,
    ) -> None:
        self.inst, self.plano, self.sorteio, self.parada = inst, plano, sorteio, parada
        self.pedidos = pedidos
        self.regra = inst.cfg["simulacao"]
        self.fim = float(semanas * DIAS_DA_SEMANA)
        self.volta_sorteada = volta_sorteada
        self.inteiro = sorteio is not None
        self.registro = Registro()
        self.env = simpy.Environment()
        self.docas = {h: simpy.Resource(self.env, self.regra["docas_por_hub"]) for h in plano.hubs}
        self.tempo_de_doca = inst.cfg["servico"]["horas_por_parada"] / 24  # o hub não fecha à noite
        familia = [inst.familias[f] for f in pedidos["familia"]]
        self.peso = [f.peso_t for f in familia]
        self.volume = [f.volume_m3 for f in familia]
        self.longo = [f.longo for f in familia]
        self.loja = pedidos["loja"].tolist()
        self.familia = pedidos["familia"].tolist()
        self.filas: dict[Trecho, list[Lote]] = defaultdict(list)
        self.a_chegar = self._encaminhar()

    # --- Quem leva o quê ----------------------------------------

    def _encaminhar(self) -> dict[Trecho, list[Lote]]:
        """Põe cada pedido no primeiro trecho dele, do último criado para o primeiro."""
        cargas = self.plano.cargas
        self.entrega: dict[tuple[str, str], Trecho] = {
            (c.destino, c.familia): (c.origem, c.linha)
            for c in cargas[e_loja(cargas["destino"])].itertuples()
        }
        no_hub = cargas[e_hub(cargas["destino"])]
        cotas: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
        for c in no_hub.itertuples():
            cotas[c.destino, c.familia][c.origem] = c.peso_t
        enviado: dict[tuple[str, str], dict[str, float]] = defaultdict(lambda: defaultdict(float))
        trechos: dict[Trecho, list[Lote]] = defaultdict(list)
        p = self.pedidos
        colunas = (p["criado"], p["loja"], p["familia"], p["unidades"])
        for i, (criado, loja, familia, unidades) in enumerate(zip(*colunas, strict=True)):
            de, linha = self.entrega[loja, familia]
            if de.startswith("hub_"):
                # Vai para o CD mais atrasado em relação à parte dele no plano.
                cota, feito = cotas[de, familia], enviado[de, familia]
                cd = min(cota, key=lambda o: (feito[o] + unidades) / cota[o])
                feito[cd] += unidades
                trechos[cd, de].append(Lote(i, unidades, criado))
            else:
                trechos[de, linha].append(Lote(i, unidades, criado))
        for lotes in trechos.values():
            lotes.reverse()
        return trechos

    def _fila(self, trecho: Trecho) -> list[Lote]:
        """A fila do trecho, já com os pedidos criados até agora."""
        fila, futuros = self.filas[trecho], self.a_chegar.get(trecho)
        while futuros and futuros[-1].disponivel <= self.env.now:
            fila.append(futuros.pop())
        return fila

    # --- Saídas ----------------------------------------

    def rodar(self) -> Registro:
        cargas = self.plano.cargas.assign(
            volume_m3=lambda c: c["peso_t"] * c["familia"].map(self._densidade)
        )
        cargas = cargas.groupby(["origem", "linha"])[["peso_t", "volume_m3"]].sum()
        dias = self.plano.frequencia.set_index(["origem", "linha"])["saidas"].to_dict()
        por_trecho = self.plano.viagens.groupby(["origem", "linha"], sort=True)
        for n, (trecho, viagens) in enumerate(por_trecho):
            contagem = dict(zip(viagens["veiculo"], viagens["por_semana"], strict=True))
            if trecho[1].startswith("loja_"):
                saidas = self._saidas_da_loja(contagem, dias[trecho])
            else:
                saidas = self._saidas_do_tronco(contagem, *cargas.loc[trecho])
            fase = (n * RAZAO_AUREA) % 1 if self.sorteio is None else self.sorteio.random()
            self.env.process(self._grade(trecho, saidas, float(fase) * saidas[0][1]))
        self.env.run()
        return self.registro

    @property
    def _densidade(self) -> dict[str, float]:
        return {f.id: f.m3_por_t for f in self.inst.familias.values()}

    def _saidas_da_loja(self, contagem: dict[str, int], dias: int) -> list[Saida]:
        """A mesma frota em todos os dias de entrega; os veículos longos carregam primeiro."""
        frota = [self.inst.veiculos[v] for v, n in contagem.items() for _ in range(n // dias)]
        frota.sort(key=lambda v: (v.longo, v.carga_t), reverse=True)
        return [(frota, DIAS_DA_SEMANA / dias)]

    def _saidas_do_tronco(
        self, contagem: dict[str, int], peso: float, volume: float
    ) -> list[Saida]:
        """Um veículo por vez, tipos intercalados, cada um no intervalo que leva para encher."""
        total = {v: self.inst.veiculos[v] for v in contagem}
        cheio_t = peso / sum(n * total[v].carga_t for v, n in contagem.items())
        cheio_m3 = volume / sum(n * total[v].volume_m3 for v, n in contagem.items())
        cabe = {v: x.carga_t if cheio_t >= cheio_m3 else x.volume_m3 for v, x in total.items()}
        semana = sum(n * cabe[v] for v, n in contagem.items())
        ordem = sorted(((k + 0.5) / n, v) for v, n in contagem.items() for k in range(n))
        return [([total[v]], DIAS_DA_SEMANA * cabe[v] / semana) for _, v in ordem]

    def _grade(self, trecho, saidas: list[Saida], fase: float):
        """Repete as saídas da semana até o fim. O intervalo de cada uma vem antes dela."""
        yield self.env.timeout(fase)
        n = 0
        while self.env.now < self.fim:
            frota, _ = saidas[n % len(saidas)]
            if self._fechado(trecho[1]):
                self._desvia_do_hub(trecho)
            elif not self._fechado(trecho[0]):
                carregaram = [self.env.event() for _ in frota]
                for veiculo, carregou in zip(frota, carregaram, strict=True):
                    falta = self.sorteio is not None and (
                        self.sorteio.random() < self.regra["falta_de_veiculo"]
                    )
                    atraso = 1.0 if falta else 0.0
                    self.env.process(self._viagem(trecho, veiculo, atraso, carregou=carregou))
                self.env.process(self._manda_avulsa(trecho, carregaram))
            n += 1
            yield self.env.timeout(saidas[n % len(saidas)][1])

    def _fechado(self, local: str) -> bool:
        p = self.parada
        return p is not None and p.hub == local and p.inicio <= self.env.now < p.fim

    def _manda_avulsa(self, trecho: Trecho, carregaram: list[simpy.Event]):
        """Depois que os veículos do dia carregaram, vê se sobrou carga parada há tempo demais.

        Se sobrou, manda uma viagem a mais e a completa com o resto da fila.
        """
        yield self.env.all_of(carregaram)
        fila = self._fila(trecho)
        while parados := [x for x in fila if self._esperou_demais(x)]:
            veiculo = self._menor_que_serve(trecho, parados)
            carga, fila = self._carregar(fila, veiculo)
            self.env.process(self._viagem(trecho, veiculo, carga=carga, avulsa=True))
        self.filas[trecho] = fila

    def _esperou_demais(self, x: Lote) -> bool:
        return self.env.now - x.disponivel > self.regra["espera_maxima_dias"] + MIUDEZA

    def _desvia_do_hub(self, trecho) -> None:
        """Com o hub parado, a loja com carga esperando demais recebe tudo direto do CD."""
        por_loja: dict[str, list[Lote]] = defaultdict(list)
        for x in self._fila(trecho):
            por_loja[self.loja[x.pedido]].append(x)
        fica = []
        for loja, lotes in por_loja.items():
            if not any(self._esperou_demais(x) for x in lotes):
                fica += lotes
                continue
            while lotes:
                veiculo = self._menor_que_serve((trecho[0], loja), lotes)
                carga, lotes = self._carregar(lotes, veiculo)
                self.env.process(self._viagem((trecho[0], loja), veiculo, carga=carga, avulsa=True))
        self.filas[trecho] = sorted(fica, key=lambda x: x.disponivel)

    def _menor_que_serve(self, trecho, lotes: list[Lote]) -> Veiculo:
        """O veículo mais barato que leva tudo; se nenhum leva, o maior."""
        peso = sum(x.unidades * self.peso[x.pedido] for x in lotes)
        volume = sum(x.unidades * self.volume[x.pedido] for x in lotes)
        longo = any(self.longo[x.pedido] for x in lotes)
        na_loja = trecho[1].startswith("loja_")
        frota = [
            v
            for v in self.inst.veiculos.values()
            if (v.na_loja or not na_loja) and (v.longo or not longo)
        ]
        serve = [
            v for v in frota if v.carga_t >= peso - MIUDEZA and v.volume_m3 >= volume - MIUDEZA
        ]
        if serve:
            return min(serve, key=lambda v: self.inst.custo(*trecho, v))
        return max(frota, key=lambda v: v.carga_t)

    def _carregar(self, lotes: list[Lote], v: Veiculo) -> tuple[list[Lote], list[Lote]]:
        """O que entra no veículo e o que fica. Num veículo longo, as barras entram primeiro."""
        peso, volume = v.carga_t + MIUDEZA, v.volume_m3 + MIUDEZA
        carga: list[Lote] = []
        fica: dict[int, Lote] = {}
        longos = [i for i, x in enumerate(lotes) if self.longo[x.pedido]]
        if v.longo and longos:
            primeiro = set(longos)
            ordem = longos + [i for i in range(len(lotes)) if i not in primeiro]
        else:
            ordem = list(range(len(lotes)))
        for i in ordem:
            x = lotes[i]
            p, m = self.peso[x.pedido], self.volume[x.pedido]
            if self.longo[x.pedido] and not v.longo:
                cabe = 0.0
            else:
                cabe = min(x.unidades, peso / p, volume / m)
                if self.inteiro:
                    cabe = float(int(cabe + MIUDEZA))
            if cabe > MIUDEZA:
                carga.append(Lote(x.pedido, cabe, x.disponivel))
                peso -= cabe * p
                volume -= cabe * m
            if x.unidades - cabe > MIUDEZA:
                fica[i] = Lote(x.pedido, x.unidades - cabe, x.disponivel)
        return carga, [fica[i] for i in sorted(fica)]

    # --- Na estrada e nas docas ----------------------------------------

    def _viagem(
        self,
        trecho: Trecho,
        veiculo: Veiculo,
        atraso: float = 0.0,
        carga: list[Lote] | None = None,
        *,
        avulsa: bool = False,
        carregou: simpy.Event | None = None,
    ):
        """Uma viagem inteira. Sem `carga`, leva o que couber da fila na hora em que encosta."""
        origem, linha = trecho
        if atraso:
            yield self.env.timeout(atraso)
        if origem in self.docas:
            yield from self._doca(origem)
        if carga is None:
            carga, self.filas[trecho] = self._carregar(self._fila(trecho), veiculo)
        if carregou is not None:
            carregou.succeed()
        if linha.startswith("loja_"):
            com_carga = {self.loja[x.pedido] for x in carga}
            linha = SEPARADOR.join(i for i in paradas(linha) if i in com_carga) or linha
        saida = self.env.now
        fator = 1.0
        if self.sorteio is not None:
            fator = float(_lognormal(self.sorteio, self.regra["variacao_da_viagem"]))
        chegadas = self._chegadas(origem, linha, saida, fator)
        numero = len(self.registro.viagens)
        ultima = max(chegadas.values())
        frete = self._frete(origem, linha, veiculo, avulsa)
        self.registro.viagens.append(
            (origem, linha, veiculo.id, saida, ultima, avulsa, *frete),
        )
        self.registro.remessas += [
            (numero, x.pedido, x.unidades, chegadas.get(self.loja[x.pedido], ultima)) for x in carga
        ]
        if linha.startswith("loja_"):
            return
        yield self.env.timeout(ultima - saida)
        if self._fechado(linha):
            yield self.env.timeout(self.parada.fim - self.env.now)
        yield from self._doca(linha)
        yield self.env.timeout(self.inst.cfg["servico"]["permanencia_hub_dias"])
        for x in carga:
            entrega = self.entrega[self.loja[x.pedido], self.familia[x.pedido]]
            self.filas[entrega].append(Lote(x.pedido, x.unidades, self.env.now))

    def _chegadas(self, origem: str, linha: str, saida: float, fator: float) -> dict[str, float]:
        """O dia em que o veículo chega a cada parada: estrada mais as descargas anteriores."""
        dias, agora, de = {}, saida, origem
        for lugar in paradas(linha):
            agora += self.inst.transito(de, lugar) * fator
            dias[lugar] = agora
            agora += self.inst.descarga_dias
            de = lugar
        return dias

    def _doca(self, hub: str):
        """Espera uma doca livre. Ela fica ocupada enquanto o veículo carrega ou descarrega."""
        chegada = self.env.now
        vaga = self.docas[hub].request()
        yield vaga
        self.registro.filas_nas_docas.append((chegada, self.env.now - chegada))
        self.env.process(self._libera(hub, vaga))

    def _libera(self, hub: str, vaga):
        yield self.env.timeout(self.tempo_de_doca)
        self.docas[hub].release(vaga)

    def _frete(
        self, origem: str, linha: str, veiculo: Veiculo, avulsa: bool
    ) -> tuple[float, bool | None]:
        """R$ da viagem e se a volta foi vazia. Sem sortear a volta, usa o valor médio da régua."""
        agio = 1 + (self.regra["agio_avulsa"] if avulsa else 0.0)
        if not self.volta_sorteada:
            return self.inst.custo(origem, linha, veiculo) * agio, None
        vazia = bool(self.sorteio.random() < self.inst.cfg["custos"]["retorno_vazio"])
        return self.inst.custo(origem, linha, veiculo, float(vazia)) * agio, vazia


COLUNAS_DE_VIAGEM = [
    "origem",
    "destino",
    "veiculo",
    "saida",
    "chegada",
    "avulsa",
    "frete",
    "volta_vazia",
]


def tabelas(
    inst: Instancia, pedidos: pd.DataFrame, r: Registro
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """As viagens e as remessas da simulação, com peso e volume."""
    viagens = pd.DataFrame(r.viagens, columns=COLUNAS_DE_VIAGEM)
    remessas = pd.DataFrame(r.remessas, columns=["viagem", "pedido", "unidades", "chegada"])
    familia = pd.Series(pedidos["familia"].to_numpy()[remessas["pedido"]])
    for medida in ("peso_t", "volume_m3"):
        por_unidade = {f.id: getattr(f, medida) for f in inst.familias.values()}
        remessas[medida] = remessas["unidades"] * familia.map(por_unidade)
    carga = remessas.groupby("viagem")[["peso_t", "volume_m3"]].sum()
    return viagens.join(carga).fillna({"peso_t": 0.0, "volume_m3": 0.0}), remessas


def medir_simulacao(
    inst: Instancia,
    plano: Plano,
    pedidos: pd.DataFrame,
    registro: Registro,
    inicio: float,
    fim: float,
) -> dict[str, float]:
    """Os indicadores, por semana, dos pedidos criados e das viagens que saíram entre dois dias.

    A simulação não barra a carga acima da capacidade de um CD. `acima_<cd>` diz em que parte das
    semanas isso aconteceria.
    """
    viagens, remessas = tabelas(inst, pedidos, registro)
    semanas = (fim - inicio) / DIAS_DA_SEMANA
    custos = inst.cfg["custos"]
    v = viagens[viagens["saida"].between(inicio, fim, inclusive="left")]
    do_hub = e_hub(v["origem"])
    hubs = custos["hub_fixo_semana"] * len(plano.hubs)
    hubs += custos["hub_manuseio_t"] * v.loc[do_hub, "peso_t"].sum() / semanas
    capacidade_t = v["veiculo"].map(lambda x: inst.veiculos[x].carga_t)
    capacidade_m3 = v["veiculo"].map(lambda x: inst.veiculos[x].volume_m3)
    ocupacao = np.maximum(v["peso_t"] / capacidade_t, v["volume_m3"] / capacidade_m3)
    semana = (v["saida"] - inicio) // DIAS_DA_SEMANA
    expedido = v.groupby([semana, "origem"])["peso_t"].sum().unstack(fill_value=0.0)
    acima = {
        f"acima_{cd}": float((expedido[cd] > limite + MIUDEZA).mean()) if cd in expedido else 0.0
        for cd, limite in inst.capacidade_cd.items()
    }

    # As partes que chegaram à loja, dos pedidos criados no período.
    na_loja = e_loja(viagens["destino"]).to_numpy()
    r = remessas[na_loja[remessas["viagem"]]]
    r = r.assign(criado=pedidos["criado"].to_numpy()[r["pedido"]])
    r = r[r["criado"].between(inicio, fim, inclusive="left")]
    entrega = r.groupby("pedido").agg(chegada=("chegada", "max"), entregues=("unidades", "sum"))
    p = pedidos[pedidos["criado"].between(inicio, fim, inclusive="left")].join(entrega)
    inteiro = p["entregues"] >= p["unidades"] - MIUDEZA

    def otif(prometido: Plano) -> float:
        """A parte dos pedidos que chega inteira até o dia prometido por este plano."""
        dias = promessa(inst, prometido).reindex(pd.MultiIndex.from_frame(p[["loja", "familia"]]))
        return float((inteiro & (p["chegada"] <= p["criado"] + dias.to_numpy() + MIUDEZA)).mean())

    esperas = [e for t, e in registro.filas_nas_docas if inicio <= t < fim]
    return {
        "custo": v["frete"].sum() / semanas + hubs,
        "frete_avulso": v.loc[v["avulsa"], "frete"].sum() / semanas,
        "viagens": len(v) / semanas,
        "avulsas": v["avulsa"].sum() / semanas,
        "toneladas": r["peso_t"].sum() / semanas,
        "ocupacao": float(ocupacao.mean()),
        "prazo_medio": float(np.average(r["chegada"] - r["criado"], weights=r["peso_t"])),
        "otif": otif(plano),
        "otif_na_promessa_de_hoje": otif(malha_de_hoje(inst)),
        "espera_na_doca_h": float(np.mean(esperas)) * 24 if esperas else 0.0,
        **acima,
    }
