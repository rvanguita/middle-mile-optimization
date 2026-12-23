"""`malha diagnostico` (exercício 1): limpa o histórico, mede a malha e acha onde ela perde."""

from __future__ import annotations

import pandas as pd

from malha.config import Config
from malha.dados.consultas import BRUTAS, rodar
from malha.dominio import montar
from malha.etapas.comum import gravar, gravar_tabela, ler
from malha.relatorio import estilo as e


def executar(cfg: Config) -> None:
    inst = montar(cfg)
    brutas = {nome: pd.read_parquet(cfg.operacao / f"{nome}.parquet") for nome in BRUTAS}
    tabelas = rodar(inst, brutas, cfg.operacao / "malha.duckdb")
    ocorrencias = tabelas.pop("ocorrencias")
    ocorrencias.to_parquet(cfg.operacao / "ocorrencias.parquet", index=False)
    ano = tabelas.pop("indicadores_ano").iloc[0].to_dict()
    for nome, tabela in tabelas.items():
        gravar_tabela(cfg, nome, tabela)

    fluxos, juntas = tabelas["fluxos_ruins"], tabelas["consolidacao"]
    resumo = {
        "limpeza": _conferir_limpeza(cfg, ocorrencias),
        "totais": _comparar_totais(cfg, ano, brutas["remessas"]),
        "ano": ano,
        "fluxos": {
            "trechos": len(fluxos),
            "parte_do_frete_no_vazio": ano["frete_do_vazio_por_semana"] / ano["custo_por_semana"],
            "trechos_com_metade_do_vazio": int((fluxos["acumulado"] < 0.5).sum()) + 1,
        },
        "consolidacao": {
            "viagens_hoje": juntas["viagens_hoje"].sum(),
            "viagens_cheias": juntas["viagens_cheias"].sum(),
            "reducao": 1 - juntas["viagens_cheias"].sum() / juntas["viagens_hoje"].sum(),
        },
        "gargalo": tabelas["gargalos"].iloc[0].to_dict(),
    }
    gravar(cfg, "diagnostico", resumo)
    custo, ocupacao = e.reais(ano["custo_por_semana"]), e.porcento(ano["ocupacao"])
    print(f"{custo} por semana, ocupação {ocupacao}")


def _conferir_limpeza(cfg: Config, ocorrencias: pd.DataFrame) -> dict:
    """O que a limpeza achou contra o gabarito, que ela não lê."""
    gabarito = pd.read_parquet(cfg.operacao / "gabarito.parquet")
    chave = ["tabela", "registro", "erro"]
    achados = set(ocorrencias[chave].itertuples(index=False, name=None))
    inseridos = set(gabarito[chave].itertuples(index=False, name=None))
    if achados != inseridos:
        faltam, sobram = len(inseridos - achados), len(achados - inseridos)
        raise ValueError(f"a limpeza deixou passar {faltam} erros e inventou {sobram}")
    return {
        "inseridos": len(inseridos),
        "achados": len(achados & inseridos),
        "a_mais": len(achados - inseridos),
        "por_erro": ocorrencias["erro"].value_counts().sort_index().to_dict(),
    }


def _comparar_totais(cfg: Config, ano: dict, remessas: pd.DataFrame) -> dict:
    """Frete e peso depois da limpeza contra os do gerador, e o peso que se leria sem limpar."""
    certo, semanas = ler(cfg, "dados")["certo"], cfg["historico"]["semanas"]
    return {
        "frete_limpo_sobre_certo": ano["custo_por_semana"] * semanas / certo["frete_rs"],
        "peso_limpo_sobre_certo": ano["t_por_semana"] * semanas / certo["toneladas"],
        "peso_sem_limpar_sobre_certo": remessas["peso_t"].sum() / certo["toneladas"],
    }
