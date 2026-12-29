"""`malha transporte` (exercício 2): de qual CD sai cada produto, e quanto vale mais capacidade."""

from __future__ import annotations

import pandas as pd

from malha.config import Config
from malha.etapas.comum import gravar, gravar_tabela, operacao
from malha.modelos.diretas import cd_de_hoje, fluxo_de_hoje, malha_de_hoje
from malha.modelos.transporte import EXEMPLO_PT, OTIMO_PT, da_malha, resolver
from malha.plano import medir
from malha.relatorio import estilo as e


def executar(cfg: Config) -> None:
    inst = operacao(cfg)
    oferta, demanda, custo = da_malha(inst)
    melhor = resolver(oferta, demanda, custo)
    hoje = fluxo_de_hoje(inst)

    trocas = pd.DataFrame(
        [
            (destino[0], destino[1], hoje_sai, cd, t)
            for (cd, destino), t in melhor.fluxo.items()
            if (hoje_sai := cd_de_hoje(inst)[destino]) != cd
        ],
        columns=["loja", "familia", "cd_hoje", "cd_novo", "t_por_semana"],
    ).sort_values("t_por_semana", ascending=False)
    gravar_tabela(cfg, "transporte_trocas", trocas)

    exemplo = resolver(*EXEMPLO_PT)
    custo_hoje = sum(custo[par] * t for par, t in hoje.items())
    # O frete que se paga de verdade: a carreta sai nos dias fixos de hoje, cheia ou não.
    pago, pago_na_troca = (medir(inst, malha_de_hoje(inst, f)) for f in (hoje, melhor.fluxo))
    gravar(
        cfg,
        "transporte",
        {
            "exemplo_pt": {
                "otimo_publicado": OTIMO_PT,
                "otimo": exemplo.custo,
                "preco_da_oferta": exemplo.preco_da_oferta,
            },
            # Frete com a carreta cheia: serve para comparar CDs, não é o frete que se paga.
            "frete_cheio_hoje": custo_hoje,
            "frete_cheio_otimo": melhor.custo,
            "reducao": 1 - melhor.custo / custo_hoje,
            "frete_pago_hoje": pago["custo"],
            "frete_pago_na_troca": pago_na_troca["custo"],
            "viagens_hoje": pago["viagens"],
            "viagens_na_troca": pago_na_troca["viagens"],
            "t_que_trocam_de_cd": trocas["t_por_semana"].sum(),
            "lojas_que_trocam_de_cd": trocas["loja"].nunique(),
            "cds": {
                cd: {
                    "nome": inst.nome(cd),
                    "capacidade_t": oferta[cd],
                    "t_hoje": sum(t for (o, _), t in hoje.items() if o == cd),
                    "t_otimo": sum(t for (o, _), t in melhor.fluxo.items() if o == cd),
                    "valor_de_1_t": -melhor.preco_da_oferta[cd],
                }
                for cd in inst.cds
            },
        },
    )
    menos = e.porcento(1 - melhor.custo / custo_hoje, 1)
    mais = e.porcento(pago_na_troca["custo"] / pago["custo"] - 1, 1)
    print(
        f"trocar o CD baixa o frete da carreta cheia em {menos}; no frete pago, a mudança é {mais}"
    )
