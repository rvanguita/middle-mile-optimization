"""As malhas sem hub: a de hoje e a de hoje com o veículo certo."""

from __future__ import annotations

import math

import pandas as pd

from malha.dominio import Instancia
from malha.modelos.padroes import FOLGA, Frotas, gerar
from malha.modelos.solver import SemSolucao
from malha.plano import Plano

Fluxo = dict[tuple[str, tuple[str, str]], float]  # (CD, (loja, família)) → t por semana


def cd_de_hoje(inst: Instancia) -> dict[tuple[str, str], str]:
    """O CD fixo de cada loja e família: a regra por estado e, se só um CD tem a família, ele."""
    regra = inst.cfg["malha_atual"]["cd_por_uf"]
    escolha = {}
    for f in inst.familias:
        quem_tem = [cd for cd in inst.cds if f in inst.estoque[cd]]
        for loja in inst.lojas:
            if f in regra:
                uf = inst.locais.at[loja, "uf"]
                escolha[loja, f] = f"cd_{regra[f].get(uf, regra[f]['outros'])}"
            else:
                (escolha[loja, f],) = quem_tem
    return escolha


def fluxo_de_hoje(inst: Instancia) -> Fluxo:
    return {(cd, destino): inst.demanda.at[destino] for destino, cd in cd_de_hoje(inst).items()}


def _por_trecho(fluxo: Fluxo) -> dict[tuple[str, str], dict[str, float]]:
    """As toneladas de cada família em cada trecho."""
    trechos: dict[tuple[str, str], dict[str, float]] = {}
    for (cd, (loja, f)), t in fluxo.items():
        trechos.setdefault((cd, loja), {})[f] = t
    return trechos


def _plano(
    nome: str, inst: Instancia, linhas: list[tuple[str, str, dict[str, float], dict[str, int]]]
) -> Plano:
    saidas = inst.cfg["malha_atual"]["frequencia"]
    return Plano(
        nome=nome,
        viagens=pd.DataFrame(
            [(cd, loja, v, n) for cd, loja, _, ns in linhas for v, n in ns.items()],
            columns=["origem", "linha", "veiculo", "por_semana"],
        ),
        cargas=pd.DataFrame(
            [(cd, loja, loja, f, t) for cd, loja, ts, _ in linhas for f, t in ts.items()],
            columns=["origem", "linha", "destino", "familia", "peso_t"],
        ),
        frequencia=pd.DataFrame(
            [(cd, loja, saidas) for cd, loja, _, _ in linhas],
            columns=["origem", "linha", "saidas"],
        ),
    ).sem_zeros()


def malha_de_hoje(inst: Instancia, fluxo: Fluxo | None = None) -> Plano:
    """Um veículo padrão nos dias fixos, e mais de um por dia só quando a carga não cabe.

    `fluxo` troca a escolha dos CDs e mantém o resto da regra.
    """
    v = inst.veiculos[inst.cfg["malha_atual"]["veiculo"]]
    dias = inst.cfg["malha_atual"]["frequencia"]
    uso = inst.cfg["servico"]["ocupacao_de_projeto"]
    linhas = []
    for (cd, loja), ts in _por_trecho(fluxo or fluxo_de_hoje(inst)).items():
        peso = sum(ts.values())
        volume = sum(t * inst.familias[f].m3_por_t for f, t in ts.items())
        cargas = max(peso / (uso * v.carga_t), volume / (uso * v.volume_m3))
        por_dia = max(1, math.ceil(cargas / dias - FOLGA))
        linhas.append((cd, loja, ts, {v.id: dias * por_dia}))
    return _plano("hoje", inst, linhas)


def veiculo_certo(inst: Instancia) -> Plano:
    """Os mesmos trechos e a mesma frequência de hoje, com a combinação de veículos mais barata."""
    frotas = Frotas(inst)
    dias = inst.cfg["malha_atual"]["frequencia"]
    linhas = []
    for (cd, loja), ts in _por_trecho(fluxo_de_hoje(inst)).items():
        fs = tuple(ts)
        padroes = gerar(inst, frotas, cd, loja, fs, (dias,))
        padrao = next((p for p in padroes if p.familias == (fs,)), None)
        if padrao is None:
            raise SemSolucao(
                f"{cd} → {loja}: a carga não cabe nos veículos de {dias} dias por semana"
            )
        viagens = {v.id: n * dias for v, n in zip(inst.de_loja, padrao.por_dia, strict=True) if n}
        linhas.append((cd, loja, ts, viagens))
    return _plano("veiculo_certo", inst, linhas)
