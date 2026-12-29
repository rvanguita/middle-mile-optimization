"""HiGHS pelo Pyomo, com o que cada solução precisa registrar: limite e distância do ótimo."""

from __future__ import annotations

import time
from dataclasses import dataclass

import highspy
import pyomo.environ as pyo
from pyomo.contrib.appsi.base import TerminationCondition
from pyomo.contrib.appsi.solvers.highs import Highs

_threads_em_uso: int | None = None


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


def novo_solver(threads: int = 1, **opcoes) -> Highs:
    """Um HiGHS pronto para usar. Ele tem um só grupo de threads por processo, refeito se mudar."""
    global _threads_em_uso
    if _threads_em_uso not in (None, threads):
        highspy.Highs.resetGlobalScheduler(True)
    _threads_em_uso = threads
    solver = Highs()
    solver.highs_options = {
        "threads": threads,
        "random_seed": 0,
        "output_flag": False,
        **opcoes,
    }
    return solver


def abrir(
    modelo: pyo.ConcreteModel, restricoes: pyo.Constraint, variaveis: pyo.Var
) -> tuple[highspy.Highs, dict, dict]:
    """O modelo dentro do HiGHS, para acrescentar colunas sem montá-lo de novo.

    Devolve também a posição de cada restrição e de cada variável, pelos índices do Pyomo. Os mapas
    são internos da interface do Pyomo; a versão dele é fixa, e um teste avisa se mudarem.
    """
    solver = novo_solver()
    solver.set_instance(modelo)
    highs = solver._solver_model
    highs.setOptionValue("output_flag", False)
    highs.setOptionValue("threads", 1)
    highs.setOptionValue("random_seed", 0)
    highs.setOptionValue("solver", "simplex")
    linhas = {i: solver._pyomo_con_to_solver_con_map[c] for i, c in restricoes.items()}
    colunas = {i: solver._pyomo_var_to_solver_var_map[id(v)] for i, v in variaveis.items()}
    return highs, linhas, colunas


def resolver(
    modelo: pyo.ConcreteModel,
    *,
    gap: float = 0.0,
    segundos: float = 60.0,
    threads: int = 1,
    partida: bool = False,
) -> Resultado:
    """Resolve e deixa a solução nas variáveis. `partida` usa os valores que já estão nelas."""
    solver = novo_solver(threads, mip_rel_gap=gap, mip_abs_gap=1e-6)
    solver.config.load_solution = False
    solver.config.warmstart = partida
    solver.config.time_limit = segundos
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


def resolver_ate_o_otimo(modelo: pyo.ConcreteModel, **opcoes) -> Resultado:
    """Para os modelos pequenos, publicados como ótimos: se o tempo acabar antes, é erro."""
    r = resolver(modelo, **opcoes)
    if r.parou_no_tempo:
        raise RuntimeError(f"{modelo.name}: o tempo acabou antes do ótimo")
    return r
