"""`malha hubs` (exercício 3): quais hubs abrir, olhando só localização e capacidade."""

from __future__ import annotations

import numpy as np
import pandas as pd

from malha.config import Config
from malha.dados.fontes import INSTANCIAS_CAP
from malha.etapas.comum import gravar, gravar_tabela, operacao
from malha.modelos.hubs import benders, da_malha, direto, ler_orlib, otimos_orlib
from malha.paralelo import em_paralelo


def provar(cfg: Config, instancia: str) -> dict:
    """Uma instância da OR-Library pelos dois métodos, contra o ótimo publicado."""
    pasta = cfg.referencia / "orlib"
    p = ler_orlib(pasta / f"{instancia}.txt")
    clientes, instalacoes = p.custo.shape
    por_benders = benders(p)
    return {
        "instancia": instancia,
        "instalacoes": instalacoes,
        "clientes": clientes,
        "otimo_publicado": otimos_orlib(pasta / "capopt.txt")[instancia],
        "direto": direto(p).custo,
        "benders": por_benders.custo,
        "iteracoes": por_benders.iteracoes,
    }


def executar(cfg: Config) -> None:
    nomes = INSTANCIAS_CAP[:5] if cfg.rapido else INSTANCIAS_CAP
    provas = pd.DataFrame(
        em_paralelo(provar, [(cfg, n) for n in nomes], 2 * cfg["solver"]["processos"])
    )
    gravar_tabela(cfg, "orlib", provas)
    # O ótimo é publicado com três casas.
    igual = {m: (provas[m] - provas["otimo_publicado"]).abs() < 0.01 for m in ("direto", "benders")}

    inst = operacao(cfg)
    p = da_malha(inst)
    solucao, decomposta = direto(p), benders(p)
    abertos = [inst.hubs[j] for j in solucao.abertas if j < len(inst.hubs)]
    parte = pd.DataFrame(solucao.parte, index=inst.lojas, columns=[*inst.hubs, "direto"])
    atendimento = parte.rename_axis("loja").reset_index().melt("loja", var_name="hub")
    atendimento = atendimento[atendimento["value"] > 1e-6].rename(columns={"value": "parte"})
    gravar_tabela(cfg, "hubs_atendimento", atendimento.sort_values(["loja", "hub"]))
    gravar(
        cfg,
        "hubs",
        {
            "orlib": {
                "instancias": len(provas),
                "direto_igual": igual["direto"].sum(),
                "benders_igual": igual["benders"].sum(),
                "iteracoes_mediana": provas["iteracoes"].median(),
            },
            "malha": {
                "custo_sem_hub": p.custo[:, -1].sum(),
                "custo": solucao.custo,
                "custo_por_benders": decomposta.custo,
                "iteracoes": decomposta.iteracoes,
                "abertos": abertos,
                "t_por_hub": {h: float(np.dot(parte[h], p.demanda)) for h in [*abertos, "direto"]},
            },
        },
    )
    print(f"{igual['benders'].sum()} de {len(provas)} ótimos; hubs {', '.join(abertos)}")
