"""Problema de transporte (exercício 2): de qual origem sai a carga de cada destino.

É programação linear. Além do plano, ela dá o preço-sombra: quanto o custo total muda com uma
unidade a mais de oferta numa origem ou de demanda num destino.
"""

from __future__ import annotations

from collections.abc import Hashable
from dataclasses import dataclass

import pyomo.environ as pyo

from malha.dominio import Instancia
from malha.modelos.solver import novo_solver

Destino = Hashable


@dataclass(frozen=True)
class Transporte:
    custo: float
    fluxo: dict[tuple[str, Destino], float]
    preco_da_oferta: dict[str, float]  # ≤ 0: o que se economiza com mais uma unidade na origem
    preco_da_demanda: dict[Destino, float]


def resolver(
    oferta: dict[str, float],
    demanda: dict[Destino, float],
    custo: dict[tuple[str, Destino], float],
) -> Transporte:
    """`custo` só traz os pares permitidos."""
    m = pyo.ConcreteModel("transporte")
    m.fluxo = pyo.Var(list(custo), domain=pyo.NonNegativeReals)
    m.custo = pyo.Objective(expr=sum(c * m.fluxo[par] for par, c in custo.items()))
    m.oferta = pyo.Constraint(
        list(oferta),
        rule=lambda m, o: (
            None,
            pyo.quicksum(m.fluxo[par] for par in custo if par[0] == o),
            oferta[o],
        ),
    )
    m.demanda = pyo.Constraint(
        list(demanda),
        rule=lambda m, *d: (
            pyo.quicksum(m.fluxo[par] for par in custo if par[1] == _chave(d)) == demanda[_chave(d)]
        ),
    )
    r = novo_solver().solve(m)
    duais = r.solution_loader.get_duals()
    return Transporte(
        custo=pyo.value(m.custo),
        fluxo={par: m.fluxo[par].value for par in custo if m.fluxo[par].value > 1e-9},
        preco_da_oferta={o: duais[m.oferta[o]] for o in oferta},
        preco_da_demanda={d: duais[m.demanda[d]] for d in demanda},
    )


def _chave(indice: tuple) -> Destino:
    return indice if len(indice) > 1 else indice[0]


def frete_por_t(inst: Instancia, a: str, b: str, familia: str, veiculo: str) -> float:
    """R$ por tonelada com o veículo cheio até a ocupação de projeto, no que encher primeiro."""
    v = inst.veiculos[veiculo]
    uso = inst.cfg["servico"]["ocupacao_de_projeto"]
    cabe = uso * min(v.carga_t, v.volume_m3 / inst.familias[familia].m3_por_t)
    return inst.custo(a, b, v) / cabe


def da_malha(
    inst: Instancia,
) -> tuple[dict[str, float], dict[Destino, float], dict[tuple[str, Destino], float]]:
    """Oferta, demanda e custo da operação. Cada destino é uma loja e uma família."""
    veiculo = inst.cfg["malha_atual"]["veiculo"]
    demanda = {(i, f): inst.demanda.at[i, f] for i in inst.lojas for f in inst.familias}
    custo = {
        (cd, (i, f)): frete_por_t(inst, cd, i, f, veiculo)
        for (i, f) in demanda
        for cd in inst.cds
        if f in inst.estoque[cd]
    }
    return inst.capacidade_cd, demanda, custo
