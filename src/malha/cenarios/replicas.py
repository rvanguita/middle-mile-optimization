"""A simulação repetida com vários sorteios, e o intervalo de confiança das comparações."""

from __future__ import annotations

from statistics import NormalDist

import numpy as np
import pandas as pd

from malha.cenarios.simulador import Parada, Simulacao, medir_simulacao, sortear_pedidos
from malha.dominio import DIAS_DA_SEMANA, Instancia
from malha.plano import Plano


def parada_no_meio(inst: Instancia, hub: str) -> Parada:
    """O hub fechado por uma semana, no meio do período medido."""
    regra = inst.cfg["simulacao"]
    inicio = (regra["semanas_de_aquecimento"] + regra["semanas"] // 2) * DIAS_DA_SEMANA
    return Parada(hub, float(inicio), float(inicio + DIAS_DA_SEMANA))


def replica(
    inst: Instancia, plano: Plano, numero: int, parada: Parada | None, fechado: bool
) -> list[dict]:
    """Uma réplica: os indicadores do período e, se há `parada`, os da semana dela e da seguinte.

    Os pedidos dependem só do número da réplica. Assim, as malhas são comparadas com a mesma
    demanda, e a diferença entre elas varia menos do que cada uma. Com `fechado` falso, o hub
    funciona e a janela da parada serve de comparação.
    """
    regra, semente = inst.cfg["simulacao"], inst.cfg["semente"]
    antes, medidas = regra["semanas_de_aquecimento"], regra["semanas"]
    total = antes + medidas + regra["semanas_de_saida"]
    pedidos = sortear_pedidos(inst, total, np.random.default_rng([semente, 10, numero]))
    registro = Simulacao(
        inst,
        plano,
        pedidos,
        total,
        np.random.default_rng([semente, 11, numero]),
        parada=parada if fechado else None,
    ).rodar()
    janelas = {"periodo": (antes * DIAS_DA_SEMANA, (antes + medidas) * DIAS_DA_SEMANA)}
    if parada:
        janelas["parada"] = (parada.inicio, parada.fim + DIAS_DA_SEMANA)
    return [
        {
            "plano": plano.nome,
            "replica": numero,
            "janela": janela,
            "hub_fechado": fechado,
            **medir_simulacao(inst, plano, pedidos, registro, *limites),
        }
        for janela, limites in janelas.items()
    ]


def t_de_student(graus: int, confianca: float = 0.95) -> float:
    """Quantil bilateral, pela expansão de Cornish-Fisher. Erra menos de 0,01 a partir de 5 graus."""
    z = NormalDist().inv_cdf(0.5 + confianca / 2)
    n = graus
    return (
        z
        + (z**3 + z) / (4 * n)
        + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * n**2)
        + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * n**3)
    )


def intervalo(valores: pd.Series) -> dict[str, float]:
    """A média e o intervalo de 95% dela."""
    n = len(valores)
    metade = t_de_student(n - 1) * valores.std() / np.sqrt(n)
    media = valores.mean()
    return {"media": media, "de": media - metade, "ate": media + metade}
