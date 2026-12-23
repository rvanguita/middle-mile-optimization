"""Padrões de entrega: as formas de abastecer uma loja, com o custo já calculado.

Um padrão junta uma loja, uma origem (CD ou hub), um conjunto de famílias e uma grade: quantos dias
de entrega por semana e que veículos vão em cada dia. Os veículos são os mesmos em todos os dias,
para que nenhum deles saia sem espaço. A melhor frota de cada grade sai por enumeração. O modelo
integrado só escolhe entre padrões, e por isso tem um limite inferior muito mais forte do que se
decidisse as viagens de cada trecho.
"""

from __future__ import annotations

from itertools import combinations, product
from typing import NamedTuple

import numpy as np

from malha.dominio import Instancia

FOLGA = 1e-9


class Padrao(NamedTuple):
    loja: str
    origem: str
    familias: tuple[str, ...]
    frequencia: int  # dias de entrega por semana
    por_dia: tuple[int, ...]  # veículos em cada dia, na ordem de `Instancia.de_loja`
    peso_t: float  # por semana
    volume_m3: float  # por semana
    frete: float  # R$ por semana


class Frotas:
    """As frotas de um dia de entrega que podem valer a pena, em qualquer distância."""

    def __init__(self, inst: Instancia) -> None:
        tipos = inst.de_loja
        maximo = inst.cfg["limites"]["veiculos_por_entrega"]
        contagens = product(range(maximo + 1), repeat=len(tipos))
        todas = np.array([c for c in contagens if 1 <= sum(c) <= maximo])
        longo = np.array([v.longo for v in tipos])
        uso = inst.cfg["servico"]["ocupacao_de_projeto"]
        peso = uso * np.array([v.carga_t for v in tipos])
        volume = uso * np.array([v.volume_m3 for v in tipos])
        partida = np.array([inst.custo_km(0, v) for v in tipos])
        por_km = np.array([inst.custo_km(1, v) for v in tipos]) - partida
        medidas = np.column_stack(
            [
                todas @ peso,
                todas @ volume,
                todas @ (peso * longo),
                todas @ (volume * longo),
                -(todas @ partida),
                -(todas @ por_km),
            ]
        )
        fica = _nao_dominadas(medidas)
        self.por_dia = todas[fica]
        self.peso, self.volume, self.peso_longo, self.volume_longo = medidas[fica, :4].T
        self._partida, self._por_km = -medidas[fica, 4:].T

    def fretes(self, km: float) -> np.ndarray:
        """R$ de um dia de entrega, por frota."""
        return self._partida + self._por_km * km


def _nao_dominadas(medidas: np.ndarray) -> np.ndarray:
    """Tira a linha que perde ou empata com outra em todas as colunas."""
    fica = np.ones(len(medidas), dtype=bool)
    for i, m in enumerate(medidas):
        melhor = (medidas >= m - FOLGA).all(axis=1) & (medidas > m + FOLGA).any(axis=1)
        fica[i] = not (melhor & fica).any()
    return fica


def gerar(
    inst: Instancia,
    frotas: Frotas,
    origem: str,
    loja: str,
    familias: tuple[str, ...],
    frequencias: tuple[int, ...],
) -> list[Padrao]:
    """Os padrões de uma origem para uma loja, para todo subconjunto não vazio de `familias`."""
    demanda = inst.demanda.loc[loja]
    familias = tuple(f for f in familias if demanda[f] > FOLGA)
    grupos = [g for n in range(1, len(familias) + 1) for g in combinations(familias, n)]
    if not grupos:
        return []
    densidade = {f: inst.familias[f].m3_por_t for f in familias}
    longas = [tuple(f for f in g if inst.familias[f].longo) for g in grupos]
    peso, peso_longo = (
        np.array([sum(demanda[f] for f in g) for g in gs]) for gs in (grupos, longas)
    )
    volume, volume_longo = (
        np.array([sum(demanda[f] * densidade[f] for f in g) for g in gs]) for gs in (grupos, longas)
    )
    frete_do_dia = frotas.fretes(inst.km(origem, loja))[:, None]
    padroes = []
    mais_barato = np.full(len(grupos), np.inf)
    for f in sorted(frequencias, reverse=True):
        cabe = (
            (f * frotas.peso[:, None] >= peso - FOLGA)
            & (f * frotas.volume[:, None] >= volume - FOLGA)
            & (f * frotas.peso_longo[:, None] >= peso_longo - FOLGA)
            & (f * frotas.volume_longo[:, None] >= volume_longo - FOLGA)
        )
        valor = np.where(cabe, f * frete_do_dia, np.inf)
        escolha = valor.argmin(axis=0)
        for g, c in enumerate(escolha):
            frete = float(valor[c, g])
            # Se entregar mais vezes custa o mesmo, a frequência menor não interessa a ninguém.
            if frete < mais_barato[g] - 1e-6:
                mais_barato[g] = frete
                por_dia = tuple(int(n) for n in frotas.por_dia[c])
                padroes.append(
                    Padrao(
                        loja, origem, grupos[g], f, por_dia, float(peso[g]), float(volume[g]), frete
                    )
                )
    return padroes
