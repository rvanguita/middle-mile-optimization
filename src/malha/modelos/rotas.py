"""Roteirização com frota heterogênea (exercício 5): quando compensa mais de uma parada por viagem.

É a versão "rotas depois": as cargas já estão decididas, e só falta juntar as viagens. A volta ao
ponto de partida custa menos que a ida, como na régua de `malha.dominio`; por isso a matriz de
distâncias é assimétrica. Cada parada paga uma parte do CC, e a saída paga o resto: no PyVRP, a
parada vira uma unidade de duração. Assim, uma rota custa o mesmo que no modelo integrado.

O PyVRP só trabalha com números inteiros: distância em hectômetros, custo em milésimos de real e
carga em quilos e litros.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd
from pyvrp import Model, PenaltyParams, Route, Solution, SolveParams
from pyvrp.stop import MaxIterations

from malha.dominio import SEPARADOR, Instancia, paradas
from malha.plano import Plano, e_loja, linhas

FOLGA = 1e-9
MIL = 1000  # toneladas → quilos, m³ → litros, e quanto uma parada pesa no limite de paradas
PENALIDADE_MAXIMA = 1e7  # por quilo ou litro a mais; precisa pesar mais que o frete da rota


@dataclass(frozen=True)
class Entrega:
    """O que uma loja recebe em um dia."""

    loja: str
    peso_t: float
    volume_m3: float
    longo_t: float


@dataclass(frozen=True)
class _Tipo:
    capacidade: list[int]
    custo_fixo: int
    custo_da_distancia: int
    custo_da_parada: int = 0


def _rotear(
    entregas: list[list[int]],
    distancia: np.ndarray,
    tipos: list[_Tipo],
    iteracoes: int,
    semente: int,
    partida: list[list[int]] | None = None,
) -> list[tuple[int, list[int]]]:
    """Rotas como (tipo, clientes na ordem). O ponto 0 da matriz é a origem; o cliente i é o i+1.

    `partida` são rotas viáveis de onde começar. Sem ela, começa de uma rota por cliente.
    """
    m = Model()
    pontos = [m.add_location(0, 0) for _ in range(len(distancia))]
    origem = m.add_depot(pontos[0])
    for ponto, entrega in zip(pontos[1:], entregas, strict=True):
        m.add_client(ponto, delivery=entrega, service_duration=1)
    for t in tipos:
        m.add_vehicle_type(
            num_available=len(entregas),
            capacity=t.capacidade,
            start_depot=origem,
            end_depot=origem,
            fixed_cost=t.custo_fixo,
            unit_distance_cost=t.custo_da_distancia,
            unit_duration_cost=t.custo_da_parada,
        )
    for i, de in enumerate(pontos):
        for j, para in enumerate(pontos):
            if i != j:
                m.add_edge(de, para, distance=int(distancia[i, j]))
    dados = m.data()
    comeco = partida or [[c] for c in range(len(entregas))]
    inicial = Solution(dados, [Route(dados, r, _mais_barato(r, dados)) for r in comeco])
    r = m.solve(
        MaxIterations(iteracoes),
        seed=semente,
        collect_stats=False,
        display=False,
        params=SolveParams(penalty=PenaltyParams(max_penalty=PENALIDADE_MAXIMA)),
        initial_solution=inicial,
    )
    if not r.is_feasible():
        raise RuntimeError("o roteirizador não achou rotas viáveis")
    return [
        (rota.vehicle_type(), [a.idx for a in rota if a.is_client()]) for rota in r.best.routes()
    ]


def _mais_barato(clientes: list[int], dados) -> int:
    """O tipo de veículo mais barato que faz esta rota."""
    rotas = {t: Route(dados, clientes, t) for t in range(dados.num_vehicle_types)}
    viaveis = {
        t: r.distance_cost() + r.duration_cost() + r.fixed_vehicle_cost()
        for t, r in rotas.items()
        if r.is_feasible()
    }
    if not viaveis:
        raise RuntimeError("há uma rota que não cabe em nenhum veículo")
    return min(viaveis, key=viaveis.get)


def rotear(
    inst: Instancia,
    origem: str,
    entregas: list[Entrega],
    iteracoes: int,
    semente: int = 0,
    partida: list[list[int]] | None = None,
) -> list[tuple[str, str]]:
    """As rotas de um dia que entregam tudo com o menor frete: a linha e o veículo de cada uma."""
    custos, limites = inst.cfg["custos"], inst.cfg["limites"]
    uso = inst.cfg["servico"]["ocupacao_de_projeto"]
    volta = custos["fator_retorno"] * custos["retorno_vazio"]
    locais = [origem, *(e.loja for e in entregas)]
    km = np.array([[inst.km(a, b) if a != b else 0.0 for b in locais] for a in locais])
    distancia = np.rint(km * 10)
    distancia[:, 0] = np.rint(km[:, 0] * volta * 10)
    tipos = [
        _Tipo(
            capacidade=[
                int(uso * v.carga_t * MIL + FOLGA),
                int(uso * v.volume_m3 * MIL + FOLGA),
                int(uso * v.carga_t * MIL + FOLGA) if v.longo else 0,
                limites["paradas_por_rota"] * MIL,
            ],
            custo_fixo=round(v.cc * MIL * (1 - custos["parada_extra"])),
            custo_da_distancia=round(v.ccd * MIL / 10),
            custo_da_parada=round(v.cc * MIL * custos["parada_extra"]),
        )
        for v in inst.de_loja
    ]
    cargas = [
        [int(e.peso_t * MIL), int(e.volume_m3 * MIL), int(e.longo_t * MIL), MIL] for e in entregas
    ]
    return sorted(
        (SEPARADOR.join(entregas[c].loja for c in clientes), inst.de_loja[tipo].id)
        for tipo, clientes in _rotear(cargas, distancia, tipos, iteracoes, semente, partida)
    )


def roteirizar(inst: Instancia, plano: Plano, iteracoes: int, semente: int = 0) -> Plano:
    """O mesmo plano, com as lojas que saem da mesma origem nos mesmos dias juntas em rotas.

    Parte das rotas que o plano já tem. Só mexe nas linhas de um veículo por dia: as outras já
    enchem mais de um. Não olha o prazo.
    """
    t = linhas(inst, plano)
    t = t[e_loja(t["linha"]) & (t["viagens"] == t["saidas"])]
    c = plano.cargas.assign(
        volume_m3=lambda x: x["peso_t"] * x["familia"].map(lambda f: inst.familias[f].m3_por_t),
        longo_t=lambda x: x["peso_t"].where(x["familia"].map(lambda f: inst.familias[f].longo), 0),
    )
    medidas = ["peso_t", "volume_m3", "longo_t"]
    por_loja = c.groupby(["origem", "linha", "destino"])[medidas].sum()
    nova: dict[tuple[str, str], str] = {}  # origem e loja → linha
    viagens, saidas = [], []
    for (origem, dias), grupo in t.groupby(["origem", "saidas"]):
        entregas, partida = [], []
        for linha in grupo["linha"]:
            lojas = paradas(linha)
            partida.append([len(entregas) + n for n in range(len(lojas))])
            entregas += [Entrega(i, *(por_loja.loc[(origem, linha, i)] / dias)) for i in lojas]
        for linha, veiculo in rotear(inst, origem, entregas, iteracoes, semente, partida):
            nova |= {(origem, loja): linha for loja in paradas(linha)}
            viagens.append((origem, linha, veiculo, dias))
            saidas.append((origem, linha, dias))
    antigas = set(zip(t["origem"], t["linha"], strict=True))

    def trocar(tabela: pd.DataFrame, linhas_novas: list[tuple]) -> pd.DataFrame:
        fica = [x not in antigas for x in zip(tabela["origem"], tabela["linha"], strict=True)]
        return pd.concat(
            [tabela[fica], pd.DataFrame(linhas_novas, columns=tabela.columns)], ignore_index=True
        )

    onde = zip(plano.cargas["origem"], plano.cargas["destino"], plano.cargas["linha"], strict=True)
    return Plano(
        nome=f"{plano.nome}_rotas",
        viagens=trocar(plano.viagens, viagens),
        cargas=plano.cargas.assign(linha=[nova.get((o, d), antiga) for o, d, antiga in onde]),
        frequencia=trocar(plano.frequencia, saidas),
        hubs=plano.hubs,
    )


def ler_cmt(caminho: Path) -> tuple[np.ndarray, np.ndarray, int]:
    """Uma instância de Christofides, Mingozzi e Toth: coordenadas, demandas e capacidade."""
    n = [float(x) for x in caminho.read_text().split()]
    clientes, capacidade = int(n[0]), int(n[1])
    pontos = np.array([n[4:6]] + [n[6 + 3 * i : 8 + 3 * i] for i in range(clientes)])
    demandas = np.array([n[8 + 3 * i] for i in range(clientes)])
    return pontos, demandas, capacidade


def distancia_total(caminho: Path, iteracoes: int, semente: int = 0) -> float:
    """A menor distância achada para uma instância CMT, com um tipo de veículo."""
    pontos, demandas, capacidade = ler_cmt(caminho)
    d = np.hypot(*(pontos[:, None] - pontos[None]).transpose(2, 0, 1))
    tipo = _Tipo(capacidade=[capacidade], custo_fixo=0, custo_da_distancia=1)
    cargas = [[int(q)] for q in demandas]
    rotas = _rotear(cargas, np.rint(d * 10_000), [tipo], iteracoes, semente)
    total = 0.0
    for _, clientes in rotas:
        caminho_da_rota = [0, *(c + 1 for c in clientes), 0]
        total += sum(d[a, b] for a, b in pairwise(caminho_da_rota))
    return float(total)
