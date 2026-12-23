"""As malhas sem hub: a de hoje e a de hoje com o veículo certo."""

from __future__ import annotations

import math

import pandas as pd

from malha.dominio import Instancia
from malha.modelos.padroes import FOLGA, Frotas, gerar
from malha.plano import Plano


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


def _por_trecho(inst: Instancia) -> dict[tuple[str, str], tuple[str, ...]]:
    grupos: dict[tuple[str, str], list[str]] = {}
    for (loja, f), cd in cd_de_hoje(inst).items():
        grupos.setdefault((cd, loja), []).append(f)
    return {trecho: tuple(fs) for trecho, fs in grupos.items()}


def _plano(
    nome: str, inst: Instancia, linhas: list[tuple[str, str, tuple, dict[str, int]]]
) -> Plano:
    saidas = inst.cfg["malha_atual"]["frequencia"]
    return Plano(
        nome=nome,
        viagens=pd.DataFrame(
            [(cd, loja, v, n) for cd, loja, _, ns in linhas for v, n in ns.items()],
            columns=["origem", "linha", "veiculo", "por_semana"],
        ),
        cargas=pd.DataFrame(
            [
                (cd, loja, loja, f, inst.demanda.at[loja, f])
                for cd, loja, fs, _ in linhas
                for f in fs
            ],
            columns=["origem", "linha", "destino", "familia", "peso_t"],
        ),
        frequencia=pd.DataFrame(
            [(cd, loja, saidas) for cd, loja, _, _ in linhas],
            columns=["origem", "linha", "saidas"],
        ),
    ).sem_zeros()


def malha_de_hoje(inst: Instancia) -> Plano:
    """Um veículo padrão nos dias fixos, e mais de um por dia só quando a carga não cabe."""
    v = inst.veiculos[inst.cfg["malha_atual"]["veiculo"]]
    dias = inst.cfg["malha_atual"]["frequencia"]
    uso = inst.cfg["servico"]["ocupacao_de_projeto"]
    linhas = []
    for (cd, loja), fs in _por_trecho(inst).items():
        peso = sum(inst.demanda.at[loja, f] for f in fs)
        volume = sum(inst.demanda.at[loja, f] * inst.familias[f].m3_por_t for f in fs)
        cargas = max(peso / (uso * v.carga_t), volume / (uso * v.volume_m3))
        por_dia = max(1, math.ceil(cargas / dias - FOLGA))
        linhas.append((cd, loja, fs, {v.id: dias * por_dia}))
    return _plano("hoje", inst, linhas)


def veiculo_certo(inst: Instancia) -> Plano:
    """Os mesmos trechos e a mesma frequência de hoje, com a combinação de veículos mais barata."""
    frotas = Frotas(inst)
    dias = inst.cfg["malha_atual"]["frequencia"]
    linhas = []
    for (cd, loja), fs in _por_trecho(inst).items():
        padrao = next(p for p in gerar(inst, frotas, cd, loja, fs, (dias,)) if p.familias == (fs,))
        viagens = {v.id: n * dias for v, n in zip(inst.de_loja, padrao.por_dia, strict=True) if n}
        linhas.append((cd, loja, fs, viagens))
    return _plano("veiculo_certo", inst, linhas)
