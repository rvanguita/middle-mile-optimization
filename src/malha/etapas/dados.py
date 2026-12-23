"""`malha dados`: 52 semanas da malha atual, com erros inseridos de propósito."""

from __future__ import annotations

from malha.config import Config
from malha.dados.demanda import media_semanal
from malha.dados.historico import estragar, operar
from malha.dominio import montar
from malha.etapas.comum import gravar
from malha.relatorio import estilo as e


def executar(cfg: Config) -> None:
    inst = montar(cfg)
    inst = inst.com_demanda(media_semanal(inst))
    certo = operar(inst)
    estragado = estragar(inst, certo)
    for nome, tabela in estragado.items():
        tabela.to_parquet(cfg.operacao / f"{nome}.parquet", index=False)

    erros = estragado["gabarito"]["erro"].value_counts().sort_index()
    gravar(
        cfg,
        "dados",
        {
            "lojas": len(inst.lojas),
            "cds": len(inst.cds),
            "hubs_candidatos": len(inst.hubs),
            "municipios": inst.locais["codigo_ibge"].nunique(),
            "estados": inst.locais["uf"].nunique(),
            "semanas": cfg["historico"]["semanas"],
            "pedidos": len(certo["pedidos"]),
            "viagens": len(certo["viagens"]),
            "remessas": len(certo["remessas"]),
            "demanda_da_regra_t": inst.demanda.sum().to_dict(),
            "erros_inseridos": erros.to_dict(),
            # Os totais antes de estragar: a limpeza precisa voltar a eles.
            "certo": {
                "toneladas": certo["remessas"]["peso_t"].sum(),
                "frete_rs": certo["viagens"]["frete_rs"].sum(),
            },
        },
    )
    contas = {n: e.numero(len(certo[n])) for n in ("pedidos", "viagens")}
    contas["erros"] = e.numero(erros.sum())
    print(", ".join(f"{n} {nome}" for nome, n in contas.items()))
