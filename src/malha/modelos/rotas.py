"""Roteirização com frota heterogênea (exercício 5): quando compensa mais de uma parada por viagem.

A volta ao ponto de partida custa menos que a ida, como na régua de `malha.dominio`. Por isso a
matriz de distâncias é assimétrica, e uma rota de uma parada custa o mesmo que no modelo integrado.
O PyVRP só trabalha com números inteiros: distância em hectômetros, custo em milésimos de real e
carga em quilos e litros.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import numpy as np
from pyvrp import Model, PenaltyParams, Route, Solution, SolveParams
from pyvrp.stop import MaxIterations

from malha.dominio import Instancia, Veiculo

FOLGA = 1e-9
MIL = 1000  # toneladas → quilos, m³ → litros, e quanto uma parada pesa no limite de paradas
PENALIDADE_MAXIMA = (
    10_000_000.0  # por quilo ou litro a mais; precisa pesar mais que o frete da rota
)


@dataclass(frozen=True)
class Entrega:
    """O que uma loja recebe em um dia."""

    loja: str
    peso_t: float
    volume_m3: float
    longo_t: float


@dataclass(frozen=True)
class Rota:
    veiculo: str
    lojas: tuple[str, ...]
    peso_t: float
    volume_m3: float
    km_carregado: float
    km_de_volta: float
    frete: float


@dataclass(frozen=True)
class _Tipo:
    capacidade: list[int]
    custo_fixo: int
    custo_da_distancia: int


def _rotear(
    entregas: list[list[int]],
    distancia: np.ndarray,
    tipos: list[_Tipo],
    iteracoes: int,
    semente: int,
) -> list[tuple[int, list[int]]]:
    """Rotas como (tipo, clientes na ordem). O ponto 0 da matriz é a origem; o cliente i é o i+1."""
    m = Model()
    pontos = [m.add_location(0, 0) for _ in range(len(distancia))]
    origem = m.add_depot(pontos[0])
    for ponto, entrega in zip(pontos[1:], entregas, strict=True):
        m.add_client(ponto, delivery=entrega)
    for t in tipos:
        m.add_vehicle_type(
            num_available=len(entregas),
            capacity=t.capacidade,
            start_depot=origem,
            end_depot=origem,
            fixed_cost=t.custo_fixo,
            unit_distance_cost=t.custo_da_distancia,
        )
    for i, de in enumerate(pontos):
        for j, para in enumerate(pontos):
            if i != j:
                m.add_edge(de, para, distance=int(distancia[i, j]))
    dados = m.data()
    partida = Solution(
        dados, [Route(dados, [c], _mais_barato(c, dados)) for c in range(len(entregas))]
    )
    r = m.solve(
        MaxIterations(iteracoes),
        seed=semente,
        collect_stats=False,
        display=False,
        params=SolveParams(penalty=PenaltyParams(max_penalty=PENALIDADE_MAXIMA)),
        initial_solution=partida,
    )
    if not r.is_feasible():
        raise RuntimeError("o roteirizador não achou rotas viáveis")
    return [
        (rota.vehicle_type(), [a.idx for a in rota if a.is_client()]) for rota in r.best.routes()
    ]


def _mais_barato(cliente: int, dados) -> int:
    """O tipo de veículo da rota mais barata que atende só este cliente."""
    rotas = {t: Route(dados, [cliente], t) for t in range(dados.num_vehicle_types)}
    viaveis = {
        t: r.distance_cost() + r.fixed_vehicle_cost() for t, r in rotas.items() if r.is_feasible()
    }
    if not viaveis:
        raise RuntimeError("há uma entrega que não cabe em nenhum veículo")
    return min(viaveis, key=viaveis.get)


def rotear(
    inst: Instancia, origem: str, entregas: list[Entrega], iteracoes: int, semente: int = 0
) -> list[Rota]:
    """As rotas de um dia que entregam tudo com o menor frete."""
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
            custo_fixo=round(v.cc * MIL),
            custo_da_distancia=round(v.ccd * MIL / 10),
        )
        for v in inst.de_loja
    ]
    cargas = [
        [int(e.peso_t * MIL), int(e.volume_m3 * MIL), int(e.longo_t * MIL), MIL] for e in entregas
    ]
    rotas = []
    for tipo, clientes in _rotear(cargas, distancia, tipos, iteracoes, semente):
        paradas = [entregas[c] for c in clientes]
        rotas.append(_medir(inst, origem, inst.de_loja[tipo], paradas))
    return sorted(rotas, key=lambda r: r.lojas)


def _medir(inst: Instancia, origem: str, v: Veiculo, paradas: list[Entrega]) -> Rota:
    """Custo e distância refeitos com a régua, sem os arredondamentos do roteirizador."""
    custos = inst.cfg["custos"]
    caminho = [origem, *(p.loja for p in paradas)]
    carregado = sum(inst.km(a, b) for a, b in pairwise(caminho))
    de_volta = inst.km(caminho[-1], origem)
    pago = carregado + custos["fator_retorno"] * custos["retorno_vazio"] * de_volta
    return Rota(
        veiculo=v.id,
        lojas=tuple(p.loja for p in paradas),
        peso_t=sum(p.peso_t for p in paradas),
        volume_m3=sum(p.volume_m3 for p in paradas),
        km_carregado=carregado,
        km_de_volta=de_volta,
        frete=v.ccd * pago + v.cc,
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
