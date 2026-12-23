"""Os casos de teste: a versão reduzida da operação e uma miniatura que dá para enumerar."""

from __future__ import annotations

from functools import cache
from pathlib import Path

import pytest

from malha.config import Config, carregar
from malha.dados.demanda import media_semanal
from malha.dominio import Instancia, montar
from malha.relatorio.blocos import MARCADOR

RAIZ = Path(__file__).parents[1]
LOJAS_DA_MINIATURA = [
    "loja_ribeirao_preto",
    "loja_sao_jose_do_rio_preto",
    "loja_bauru",
    "loja_presidente_prudente",
]


@cache
def prosa(nome: str) -> str:
    """O que está escrito à mão num texto: sem os blocos gerados e sem as quebras de linha."""
    texto = MARCADOR.sub("", (RAIZ / nome).read_text(encoding="utf-8"))
    return " ".join(texto.split())


def com_a_demanda_da_regra(cfg: Config) -> Instancia:
    inst = montar(cfg)
    return inst.com_demanda(media_semanal(inst))


@pytest.fixture(scope="session")
def cfg() -> Config:
    return carregar(RAIZ)


@pytest.fixture(scope="session")
def reduzida() -> Instancia:
    """15 lojas, 4 CDs e 6 hubs candidatos: a mesma de `--rapido`."""
    return com_a_demanda_da_regra(carregar(RAIZ, rapido=True))


@pytest.fixture(scope="session")
def miniatura(cfg: Config) -> Instancia:
    """4 lojas próximas, 2 famílias, 2 CDs e 2 hubs: todas as rotas possíveis cabem num modelo."""
    fica = {
        "familias": {"tintas", "pisos"},
        "hubs": {"ribeirao_preto", "bauru"},
        "cds": {"cajamar", "joinville"},
    }
    trocas = {s: {k: None for k in cfg[s] if k not in nomes} for s, nomes in fica.items()}
    trocas["cds"] |= {"cajamar": {"familias": ["tintas"]}, "joinville": {"familias": ["pisos"]}}
    inst = com_a_demanda_da_regra(
        cfg.com(
            **trocas,
            demanda={"media_t": 45},
            custos={"hub_fixo_semana": 4000},
            servico={"frequencias": [2, 3]},
        )
    )
    return inst.com_demanda(inst.demanda.loc[LOJAS_DA_MINIATURA])
