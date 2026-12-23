"""HiGHS pelo Pyomo, com o que cada solução precisa registrar: limite e distância do ótimo."""

from __future__ import annotations

import time
from dataclasses import dataclass

import pyomo.environ as pyo
from pyomo.contrib.appsi.base import TerminationCondition
from pyomo.contrib.appsi.solvers.highs import Highs


class SemSolucao(RuntimeError):
    """O solver terminou sem nenhuma solução viável."""


@dataclass(frozen=True)
class Resultado:
    custo: float  # valor da função objetivo da melhor solução
    limite: float  # nenhuma solução custa menos que isto
    segundos: float
    parou_no_tempo: bool

    @property
    def gap(self) -> float:
        """A que distância do ótimo a solução pode estar, no pior caso."""
        return max(0.0, self.custo - self.limite) / max(abs(self.custo), 1e-9)


def resolver(
    modelo: pyo.ConcreteModel,
    *,
    gap: float = 0.0,
    segundos: float = 60.0,
    threads: int = 1,
    partida: bool = False,
) -> Resultado:
    """Resolve e deixa a solução nas variáveis. `partida` usa os valores que já estão nelas."""
    solver = Highs()
    solver.config.load_solution = False
    solver.config.warmstart = partida
    solver.config.time_limit = segundos
    solver.highs_options = {
        "threads": threads,
        "mip_rel_gap": gap,
        "mip_abs_gap": 1e-6,
        "random_seed": 0,
        "output_flag": False,
    }
    inicio = time.perf_counter()
    r = solver.solve(modelo)
    if r.best_feasible_objective is None:
        raise SemSolucao(f"{modelo.name}: {r.termination_condition.name}")
    r.solution_loader.load_vars()
    limite = r.best_objective_bound
    return Resultado(
        custo=r.best_feasible_objective,
        limite=r.best_feasible_objective if limite is None else limite,
        segundos=time.perf_counter() - inicio,
        parou_no_tempo=r.termination_condition == TerminationCondition.maxTimeLimit,
    )
