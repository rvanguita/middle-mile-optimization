"""Empacotamento (exercício 4): quantos veículos usar e o que vai em cada um.

Os itens são paletes e feixes inteiros. Cada veículo tem limite de peso e de volume, e barra longa
só entra em veículo longo. Minimiza-se o frete dos veículos usados.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass

import pyomo.environ as pyo

from malha.dominio import Familia, Veiculo
from malha.modelos.solver import SemSolucao, resolver_ate_o_otimo

FOLGA = 1e-9


@dataclass(frozen=True)
class Item:
    familia: Familia
    quantidade: int


@dataclass(frozen=True)
class Carga:
    veiculo: Veiculo
    itens: dict[str, int]  # família → unidades


def _medidas(itens: list[Item]) -> tuple[float, float]:
    peso = sum(i.quantidade * i.familia.peso_t for i in itens)
    volume = sum(i.quantidade * i.familia.volume_m3 for i in itens)
    return peso, volume


def _quantos_cabem(f: Familia, v: Veiculo, peso: float, volume: float) -> int:
    if f.longo and not v.longo:
        return 0
    return int(min(peso / f.peso_t, volume / f.volume_m3) + FOLGA)


def first_fit(itens: list[Item], v: Veiculo) -> list[Carga]:
    """*First-fit decreasing* num tipo só: do item que mais ocupa ao que menos ocupa.

    Como os itens de uma família são iguais, coloca de uma vez todos os que cabem.
    """
    if any(i.familia.longo for i in itens) and not v.longo:
        raise SemSolucao(f"barra longa não entra em {v.nome}")
    tamanho = {
        i: max(i.familia.peso_t / v.carga_t, i.familia.volume_m3 / v.volume_m3) for i in itens
    }
    abertos: list[tuple[list[float], dict[str, int]]] = []
    for item in sorted(itens, key=lambda i: -tamanho[i]):
        f, faltam = item.familia, item.quantidade
        n = 0
        while faltam:
            if n == len(abertos):
                abertos.append(([v.carga_t, v.volume_m3], {}))
            resto, dentro = abertos[n]
            cabem = min(faltam, _quantos_cabem(f, v, *resto))
            if cabem:
                resto[0] -= cabem * f.peso_t
                resto[1] -= cabem * f.volume_m3
                dentro[f.id] = dentro.get(f.id, 0) + cabem
                faltam -= cabem
            n += 1
    return [Carga(v, dentro) for _, dentro in abertos]


def heuristica(itens: list[Item], frete: dict[Veiculo, float]) -> list[Carga]:
    """O *first-fit decreasing* em cada tipo, trocando cada veículo pelo mais barato que serve."""
    familias = {i.familia.id: i.familia for i in itens}
    melhor: list[Carga] | None = None
    for v in frete:
        try:
            cargas = first_fit(itens, v)
        except SemSolucao:
            continue
        trocadas = []
        for c in cargas:
            dentro = [Item(familias[f], n) for f, n in c.itens.items()]
            trocadas.append(Carga(min(_servem(dentro, frete), key=frete.get), c.itens))
        if melhor is None or _total(trocadas, frete) < _total(melhor, frete) - FOLGA:
            melhor = trocadas
    if melhor is None:
        raise SemSolucao("nenhum veículo leva estes itens")
    return melhor


def _servem(itens: list[Item], frete: dict[Veiculo, float]) -> list[Veiculo]:
    peso, volume = _medidas(itens)
    longo = any(i.familia.longo for i in itens)
    return [
        v
        for v in frete
        if v.carga_t >= peso - FOLGA and v.volume_m3 >= volume - FOLGA and (v.longo or not longo)
    ]


def _total(cargas: list[Carga], frete: dict[Veiculo, float]) -> float:
    return sum(frete[c.veiculo] for c in cargas)


def limite_inferior(itens: list[Item], frete: dict[Veiculo, float]) -> float:
    """Nenhuma carga custa menos: o peso, ou o volume, ao menor frete por unidade de capacidade."""
    peso, volume = _medidas(itens)
    return max(
        peso * min(c / v.carga_t for v, c in frete.items()),
        volume * min(c / v.volume_m3 for v, c in frete.items()),
        min(frete.values()) if peso > 0 else 0.0,
    )


def exato(itens: list[Item], frete: dict[Veiculo, float], **opcoes) -> list[Carga]:
    """O empacotamento de menor frete, por programação inteira.

    A heurística dá o teto de custo, e com ele o número de veículos de cada tipo que vale testar.
    """
    teto = heuristica(itens, frete)
    custo_maximo = _total(teto, frete)
    baus = [(v, n) for v, c in frete.items() for n in range(math.floor(custo_maximo / c + FOLGA))]
    familias = {i.familia.id: i for i in itens}
    m = pyo.ConcreteModel("cargas")
    B = range(len(baus))
    m.usa = pyo.Var(B, domain=pyo.Binary)
    m.leva = pyo.Var(B, list(familias), domain=pyo.NonNegativeIntegers)
    m.frete = pyo.Objective(expr=sum(frete[baus[b][0]] * m.usa[b] for b in B))
    m.tudo = pyo.Constraint(
        list(familias), rule=lambda m, f: sum(m.leva[b, f] for b in B) == familias[f].quantidade
    )
    m.regras = pyo.ConstraintList()
    for b, (v, n) in enumerate(baus):
        m.regras.add(
            sum(i.familia.peso_t * m.leva[b, f] for f, i in familias.items())
            <= v.carga_t * m.usa[b]
        )
        m.regras.add(
            sum(i.familia.volume_m3 * m.leva[b, f] for f, i in familias.items())
            <= v.volume_m3 * m.usa[b]
        )
        for f, i in familias.items():
            if i.familia.longo and not v.longo:
                m.leva[b, f].fix(0)
        if n:  # veículos iguais são usados na ordem, para não repetir a mesma solução
            m.regras.add(m.usa[b] <= m.usa[b - 1])
    peso, volume = _medidas(itens)
    m.regras.add(sum(baus[b][0].carga_t * m.usa[b] for b in B) >= peso)
    m.regras.add(sum(baus[b][0].volume_m3 * m.usa[b] for b in B) >= volume)
    resolver_ate_o_otimo(m, **opcoes)
    return [
        Carga(
            baus[b][0], {f: round(m.leva[b, f].value) for f in familias if m.leva[b, f].value > 0.5}
        )
        for b in B
        if m.usa[b].value > 0.5
    ]


def cabem(itens: list[Item], frota: Counter[Veiculo], **opcoes) -> bool:
    """Se os itens entram nesta frota, já contratada."""
    baus = list(frota.elements())
    familias = {i.familia.id: i for i in itens}
    m = pyo.ConcreteModel("cabem")
    B = range(len(baus))
    m.leva = pyo.Var(B, list(familias), domain=pyo.NonNegativeIntegers)
    m.levados = pyo.Objective(expr=-sum(m.leva[b, f] for b in B for f in familias))
    m.pedido = pyo.Constraint(
        list(familias), rule=lambda m, f: sum(m.leva[b, f] for b in B) <= familias[f].quantidade
    )
    m.regras = pyo.ConstraintList()
    for b, v in enumerate(baus):
        m.regras.add(sum(i.familia.peso_t * m.leva[b, f] for f, i in familias.items()) <= v.carga_t)
        m.regras.add(
            sum(i.familia.volume_m3 * m.leva[b, f] for f, i in familias.items()) <= v.volume_m3
        )
        for f, i in familias.items():
            if i.familia.longo and not v.longo:
                m.leva[b, f].fix(0)
    r = resolver_ate_o_otimo(m, **opcoes)
    return -r.custo >= sum(i.quantidade for i in itens) - 0.5
