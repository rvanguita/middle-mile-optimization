"""Localização de instalações com capacidade (exercício 3), pelo modelo direto e por Benders.

A demanda de um cliente pode ser dividida entre instalações, como nas instâncias da OR-Library.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyomo.environ as pyo

from malha.dominio import Instancia
from malha.modelos.diretas import veiculo_certo
from malha.modelos.padroes import Frotas, gerar
from malha.modelos.solver import novo_solver, resolver_ate_o_otimo
from malha.modelos.transporte import frete_por_t
from malha.plano import linhas

FOLGA = 1e-6


@dataclass(frozen=True)
class Localizacao:
    """`custo[i, j]` é o custo de atender toda a demanda do cliente i pela instalação j."""

    nome: str
    fixo: np.ndarray
    capacidade: np.ndarray
    demanda: np.ndarray
    custo: np.ndarray


@dataclass(frozen=True)
class Solucao:
    custo: float
    limite: float
    abertas: list[int]
    parte: np.ndarray  # parte da demanda do cliente i atendida por j
    iteracoes: int = 0


def ler_orlib(caminho: Path) -> Localizacao:
    """m e n; capacidade e custo fixo de cada instalação; demanda e m custos de cada cliente."""
    numeros = np.array(caminho.read_text().split(), dtype=float)
    m, n = int(numeros[0]), int(numeros[1])
    instalacoes = numeros[2 : 2 + 2 * m].reshape(m, 2)
    clientes = numeros[2 + 2 * m :].reshape(n, m + 1)
    return Localizacao(
        nome=caminho.stem,
        capacidade=instalacoes[:, 0],
        fixo=instalacoes[:, 1],
        demanda=clientes[:, 0],
        custo=clientes[:, 1:],
    )


def otimos_orlib(caminho: Path) -> dict[str, float]:
    """Os ótimos publicados em capopt.txt."""
    otimos = {}
    for linha in caminho.read_text().splitlines():
        campos = linha.split()
        if len(campos) == 2 and campos[0].startswith("cap"):
            otimos[campos[0]] = float(campos[1])
    return otimos


def da_malha(inst: Instancia) -> Localizacao:
    """A nossa rede: as instalações são os hubs candidatos e, por último, a entrega direta.

    Pelo hub, a loja paga a carga até ele em veículo cheio, o manuseio e a frota mais barata do hub
    até ela. Direto, paga o que custa hoje com o veículo certo, sem custo fixo nem limite. O modelo
    não vê prazo, nem que cada viagem até o hub é inteira: isso fica para o modelo integrado.
    """
    familias = tuple(inst.familias)
    frotas = Frotas(inst)
    frequencias = tuple(inst.cfg["servico"]["frequencias"])
    peso = inst.demanda.sum(axis=1).to_numpy()
    hoje = linhas(inst, veiculo_certo(inst))
    sem_hub = hoje.groupby("linha")["frete"].sum().reindex(inst.lojas).to_numpy()
    custo = np.empty((len(inst.lojas), len(inst.hubs) + 1))
    custo[:, -1] = sem_hub
    for j, hub in enumerate(inst.hubs):
        ate_o_hub = {
            f: min(
                frete_por_t(inst, cd, hub, f, v.id)
                for cd in inst.cds
                if f in inst.estoque[cd]
                for v in inst.veiculos.values()
                if v.longo or not inst.familias[f].longo
            )
            for f in familias
        }
        for i, loja in enumerate(inst.lojas):
            if inst.km(hub, loja) > inst.cfg["limites"]["raio_do_hub_km"]:
                custo[i, j] = 10 * sem_hub[i]  # nunca compensa
                continue
            completos = gerar(inst, frotas, hub, loja, familias, frequencias)
            entrega = min(p.frete for p in completos if len(p.familias[0]) == len(familias))
            entrada = sum(ate_o_hub[f] * inst.demanda.at[loja, f] for f in familias)
            custo[i, j] = entrada + entrega + inst.cfg["custos"]["hub_manuseio_t"] * peso[i]
    n = len(inst.hubs)
    return Localizacao(
        nome="malha",
        fixo=np.array([inst.cfg["custos"]["hub_fixo_semana"]] * n + [0.0], dtype=float),
        capacidade=np.array([inst.cfg["limites"]["capacidade_hub_t"]] * n + [peso.sum()]),
        demanda=peso,
        custo=custo,
    )


def direto(p: Localizacao, **opcoes) -> Solucao:
    """O modelo inteiro de uma vez."""
    n, m = p.custo.shape
    modelo = pyo.ConcreteModel(p.nome)
    clientes, J = range(n), range(m)
    modelo.abre = pyo.Var(J, domain=pyo.Binary)
    modelo.parte = pyo.Var(clientes, J, bounds=(0, 1))
    modelo.custo = pyo.Objective(
        expr=sum(p.fixo[j] * modelo.abre[j] for j in J)
        + sum(p.custo[i, j] * modelo.parte[i, j] for i in clientes for j in J)
    )
    modelo.atende = pyo.Constraint(clientes, rule=lambda b, i: sum(b.parte[i, j] for j in J) == 1)
    modelo.cabe = pyo.Constraint(
        J,
        rule=lambda b, j: (
            sum(p.demanda[i] * b.parte[i, j] for i in clientes) <= p.capacidade[j] * b.abre[j]
        ),
    )
    modelo.aberta = pyo.Constraint(clientes, J, rule=lambda b, i, j: b.parte[i, j] <= b.abre[j])
    r = resolver_ate_o_otimo(modelo, **opcoes)
    return Solucao(
        custo=r.custo,
        limite=r.limite,
        abertas=[j for j in J if modelo.abre[j].value > 0.5],
        parte=np.array([[modelo.parte[i, j].value for j in J] for i in clientes]),
    )


class _Atendimento:
    """O subproblema: com as instalações fixadas, quem atende quem. É linear."""

    def __init__(self, p: Localizacao) -> None:
        self.p = p
        n, m = p.custo.shape
        self.clientes, self.J = range(n), range(m)
        b = self.b = pyo.ConcreteModel("atendimento")
        b.aberta = pyo.Param(self.J, mutable=True, initialize=1.0)
        b.parte = pyo.Var(self.clientes, self.J, domain=pyo.NonNegativeReals)
        b.custo = pyo.Objective(
            expr=sum(p.custo[i, j] * b.parte[i, j] for i in self.clientes for j in self.J)
        )
        b.atende = pyo.Constraint(
            self.clientes, rule=lambda b, i: sum(b.parte[i, j] for j in self.J) == 1
        )
        b.cabe = pyo.Constraint(
            self.J,
            rule=lambda b, j: (
                sum(p.demanda[i] * b.parte[i, j] for i in self.clientes)
                <= p.capacidade[j] * b.aberta[j]
            ),
        )
        b.limite = pyo.Constraint(
            self.clientes, self.J, rule=lambda b, i, j: b.parte[i, j] <= b.aberta[j]
        )
        self.solver = novo_solver()

    def resolver(self, aberta: np.ndarray) -> tuple[float, np.ndarray, np.ndarray]:
        """O custo, a constante e a inclinação do corte: custo(y) ≥ constante + inclinação · y."""
        b = self.b
        for j in self.J:
            b.aberta[j].set_value(float(aberta[j]))
        r = self.solver.solve(b)
        duais = r.solution_loader.get_duals()
        constante = np.array(sum(duais[b.atende[i]] for i in self.clientes))
        inclinacao = np.array(
            [
                self.p.capacidade[j] * duais[b.cabe[j]]
                + sum(duais[b.limite[i, j]] for i in self.clientes)
                for j in self.J
            ]
        )
        return r.best_feasible_objective, constante, inclinacao

    @property
    def parte(self) -> np.ndarray:
        return np.array([[self.b.parte[i, j].value for j in self.J] for i in self.clientes])


def benders(p: Localizacao, gap: float = 1e-6, maximo: int = 500, **opcoes) -> Solucao:
    """Decomposição de Benders em duas fases.

    O mestre escolhe as instalações com uma estimativa do custo de atendimento; o subproblema
    calcula o custo real e devolve um corte que corrige a estimativa. Na primeira fase o mestre é
    linear, o que junta cortes bons gastando pouco. Na segunda ele é inteiro.
    """
    m = len(p.fixo)
    J = range(m)
    sub = _Atendimento(p)
    mestre = pyo.ConcreteModel("mestre")
    mestre.abre = pyo.Var(J, bounds=(0, 1), domain=pyo.Reals)
    mestre.atendimento = pyo.Var(bounds=(0, None))
    mestre.custo = pyo.Objective(
        expr=sum(p.fixo[j] * mestre.abre[j] for j in J) + mestre.atendimento
    )
    # Garante que o subproblema sempre tem solução, então só há cortes de otimalidade.
    mestre.basta = pyo.Constraint(
        expr=sum(p.capacidade[j] * mestre.abre[j] for j in J) >= p.demanda.sum()
    )
    mestre.cortes = pyo.ConstraintList()

    melhor, melhores, limite = np.inf, np.ones(m), -np.inf
    inteiro = False
    iteracoes = 0
    while iteracoes < maximo:
        iteracoes += 1
        r = resolver_ate_o_otimo(mestre, **opcoes)
        aberta = np.array([mestre.abre[j].value for j in J])
        if inteiro:
            aberta = aberta.round()
            limite = max(limite, r.limite)
        atendimento, constante, inclinacao = sub.resolver(aberta)
        custo = float((p.fixo * aberta).sum()) + atendimento
        fecha = custo - r.custo <= max(1.0, abs(custo)) * gap
        if inteiro and custo < melhor:
            melhor, melhores = custo, aberta
        if inteiro and (melhor - limite <= max(1.0, abs(melhor)) * gap):
            break
        if not inteiro and fecha:
            inteiro = True
            for j in J:
                mestre.abre[j].domain = pyo.Binary
            continue
        mestre.cortes.add(
            mestre.atendimento
            >= float(constante) + sum(float(inclinacao[j]) * mestre.abre[j] for j in J)
        )
    sub.resolver(melhores)
    return Solucao(
        custo=float(melhor),
        limite=float(limite),
        abertas=[int(j) for j in np.flatnonzero(melhores > 0.5)],
        parte=sub.parte,
        iteracoes=iteracoes,
    )
