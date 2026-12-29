"""Leitura e gravação do que passa de uma etapa para outra."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd

from malha.conferidor import conferir
from malha.config import Config
from malha.dados.consultas import demanda
from malha.dominio import Instancia, montar
from malha.modelos.solver import SemSolucao
from malha.plano import Plano, medir

TABELAS_DO_PLANO = ("viagens", "cargas", "frequencia")
# Uma solução que para pelo relógio pode mudar de uma rodada para outra; por isso fica registrado.
COMO_PAROU = ("limite", "gap", "parou_no_tempo", "parou_no_tempo_sem_hub")


def _simples(x: Any) -> Any:
    """Tipos do numpy viram os do Python, e os decimais param onde a precisão acaba."""
    if isinstance(x, dict):
        return {str(k): _simples(v) for k, v in x.items()}
    if isinstance(x, list | tuple | np.ndarray):
        return [_simples(v) for v in x]
    if isinstance(x, bool | np.bool_):
        return bool(x)
    if isinstance(x, int | np.integer):
        return int(x)
    if isinstance(x, float | np.floating):
        return round(float(x), 6)
    return x


def gravar(cfg: Config, nome: str, dados: dict[str, Any]) -> None:
    caminho = cfg.resultados / f"{nome}.json"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(_simples(dados), ensure_ascii=False, indent=2)
    caminho.write_text(texto + "\n", encoding="utf-8")


def ler(cfg: Config, nome: str) -> dict[str, Any]:
    return json.loads((cfg.resultados / f"{nome}.json").read_text(encoding="utf-8"))


def gravar_tabela(cfg: Config, nome: str, tabela: pd.DataFrame) -> None:
    caminho = cfg.resultados / f"{nome}.csv"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tabela.to_csv(caminho, index=False, float_format="%.6f")


def ler_tabela(cfg: Config, nome: str) -> pd.DataFrame:
    return pd.read_csv(cfg.resultados / f"{nome}.csv")


def operacao(cfg: Config) -> Instancia:
    """A operação com a demanda média que o diagnóstico tirou do histórico limpo."""
    inst = montar(cfg)
    return inst.com_demanda(demanda(inst, ler_tabela(cfg, "demanda_media")))


def buscar(otimizar: Callable[..., Plano], inst: Instancia, nome: str, opcoes: dict) -> Plano:
    """A melhor malha. Se nenhuma atende às restrições, o erro diz em que caso do config.yaml."""
    try:
        return otimizar(inst, nome, opcoes)
    except SemSolucao as erro:
        raise SemSolucao(
            f"`{nome}` não tem solução com os limites do config.yaml ({erro})"
        ) from erro


def aprovar(inst: Instancia, plano: Plano) -> dict[str, float]:
    """Os indicadores de um plano que passou no conferidor."""
    if problemas := conferir(inst, plano):
        raise ValueError(f"plano {plano.nome} reprovado: " + "; ".join(problemas[:5]))
    return medir(inst, plano)


def medir_mesmo_que_nao_caiba(inst: Instancia, plano: Plano) -> dict[str, float | bool]:
    """Os indicadores de uma malha que serve de comparação, e se ela caberia na operação.

    A de hoje segue uma regra fixa, e as rotas decididas por último não olham o prazo. Com outra
    hipótese no config.yaml, elas podem passar de um limite e ainda assim servem para comparar.
    """
    problemas = conferir(inst, plano)
    if problemas:
        print(f"aviso: a malha {plano.nome} não caberia na operação: " + "; ".join(problemas[:3]))
    return medir(inst, plano) | {"cabe": not problemas}


def gravar_plano(cfg: Config, inst: Instancia, plano: Plano, medidas: dict | None = None) -> dict:
    """Grava as tabelas do plano e devolve os indicadores. Sem `medidas`, confere o plano antes."""
    medidas = medidas or aprovar(inst, plano)
    for tabela in TABELAS_DO_PLANO:
        gravar_tabela(cfg, f"planos/{plano.nome}/{tabela}", getattr(plano, tabela))
    solucao = {k: v for k, v in plano.solucao.items() if k != "segundos"}
    resumo = {"nome": plano.nome, "hubs": plano.hubs, "solucao": solucao}
    gravar(cfg, f"planos/{plano.nome}/plano", resumo)
    return medidas


def do_solver(plano: Plano, *medidas: str) -> dict[str, float | bool]:
    """O que o solver disse deste plano, entre as `medidas` pedidas. As contas prontas não têm."""
    return {k: plano.solucao[k] for k in medidas if k in plano.solucao}


def ler_plano(cfg: Config, nome: str) -> Plano:
    resumo = ler(cfg, f"planos/{nome}/plano")
    tabelas = {t: ler_tabela(cfg, f"planos/{nome}/{t}") for t in TABELAS_DO_PLANO}
    return Plano(nome=nome, hubs=resumo["hubs"], solucao=resumo["solucao"], **tabelas)
