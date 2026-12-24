"""Padrões de entrega: as formas de abastecer uma ou mais lojas, com o custo já calculado.

Um padrão junta uma origem (CD ou hub), as lojas em que o veículo para, as famílias que cada uma
recebe e uma grade: quantos dias de entrega por semana e que veículos vão em cada dia. Os veículos
são os mesmos em todos os dias, para que nenhum deles saia sem espaço. O modelo integrado só escolhe
entre padrões, e por isso tem um limite inferior muito mais forte do que se decidisse as viagens de
cada trecho.

Os padrões de uma loja são todos gerados aqui, com a melhor frota de cada um por enumeração. Os de
mais de uma loja são muitos: `malha.modelos.colunas` cria só os que podem melhorar a solução.
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import combinations, product
from typing import NamedTuple

import numpy as np

from malha.dominio import SEPARADOR, Instancia

FOLGA = 1e-9


class Padrao(NamedTuple):
    origem: str
    lojas: tuple[str, ...]  # na ordem das paradas
    familias: tuple[tuple[str, ...], ...]  # o que cada loja recebe
    frequencia: int  # dias de entrega por semana
    por_dia: tuple[int, ...]  # veículos em cada dia, na ordem de `Instancia.de_loja`
    peso_t: tuple[float, ...]  # por semana, em cada loja
    frete: float  # R$ por semana

    @property
    def linha(self) -> str:
        return SEPARADOR.join(self.lojas)


def rota(
    inst: Instancia,
    origem: str,
    entregas: Sequence[tuple[str, tuple[str, ...]]],
    frequencia: int,
    veiculo: int,
) -> Padrao:
    """Um padrão com um veículo por dia, que para em cada loja de `entregas`, na ordem."""
    lojas = tuple(loja for loja, _ in entregas)
    frete = inst.custo(origem, SEPARADOR.join(lojas), inst.de_loja[veiculo])
    return Padrao(
        origem=origem,
        lojas=lojas,
        familias=tuple(familias for _, familias in entregas),
        frequencia=frequencia,
        por_dia=tuple(int(n == veiculo) for n in range(len(inst.de_loja))),
        peso_t=tuple(float(sum(inst.demanda_de[i, f] for f in fs)) for i, fs in entregas),
        frete=frequencia * frete,
    )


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
        # Sem `@`: ele passa pela BLAS, que arredonda o último dígito conforme o processador.
        medidas = np.column_stack(
            [
                (todas * x).sum(axis=1)
                for x in (peso, volume, peso * longo, volume * longo, -partida, -por_km)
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
    """Os padrões de uma origem para uma loja só, para todo subconjunto não vazio de `familias`."""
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
                    Padrao(origem, (loja,), (grupos[g],), f, por_dia, (float(peso[g]),), frete)
                )
    return padroes
