"""Modelo estrela em CSV para o Power BI. Os três fatos são por plano e por semana."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from malha.config import Config
from malha.dominio import Instancia, paradas
from malha.etapas.comum import ler, ler_plano, operacao
from malha.plano import e_loja, linhas
from malha.relatorio import estilo as e

PAPEIS = {"cd": "CD", "hub": "Hub candidato", "loja": "Loja"}


def exportar(cfg: Config, pasta: Path) -> None:
    for nome, tabela in montar_estrela(cfg).items():
        tabela.to_csv(pasta / f"{nome}.csv", index=False, float_format="%.4f")


def montar_estrela(cfg: Config) -> dict[str, pd.DataFrame]:
    inst = operacao(cfg)
    planos = [ler_plano(cfg, nome) for nome in e.PASSOS]
    medidas = ler(cfg, "malha")["planos"]
    return _dimensoes(inst) | {
        "fato_fluxo": _por_plano({p.nome: _fluxo(p.cargas) for p in planos}),
        "fato_viagem": _por_plano({p.nome: _viagem(inst, p) for p in planos}),
        "fato_indicador": pd.DataFrame(
            [
                {
                    "plano": p.nome,
                    "indicador": nome,
                    "unidade": unidade,
                    "valor": medidas[p.nome][m],
                }
                for p in planos
                for m, (nome, unidade) in e.INDICADORES.items()
            ]
        ),
    }


def _por_plano(tabelas: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return pd.concat(tabelas, names=["plano"]).reset_index("plano")


def _dimensoes(inst: Instancia) -> dict[str, pd.DataFrame]:
    locais = inst.locais.reset_index()
    locais["papel"] = locais["papel"].map(PAPEIS)
    return {
        "dim_local": locais[["local", "nome", "papel", "uf", "latitude", "longitude"]],
        "dim_familia": pd.DataFrame(
            [(f.id, f.nome, f.unidade, f.peso_t, f.volume_m3) for f in inst.familias.values()],
            columns=["familia", "nome", "unidade", "peso_t", "volume_m3"],
        ),
        "dim_veiculo": pd.DataFrame(
            [(v.id, v.nome, v.eixos, v.carga_t, v.volume_m3) for v in inst.veiculos.values()],
            columns=["veiculo", "nome", "eixos", "carga_t", "volume_m3"],
        ),
        "dim_plano": pd.DataFrame(
            [(p, n, e.PLANOS[p]) for n, p in enumerate(e.PASSOS, 1)],
            columns=["plano", "ordem", "nome"],
        ),
    }


def _fluxo(cargas: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por origem, destino e família. A carga que passa por hub aparece duas vezes."""
    por = ["origem", "destino", "familia"]
    soma = cargas.groupby(por, as_index=False)["peso_t"].sum()
    etapa = e_loja(soma["destino"]).map({True: "Entrega", False: "Até o hub"})
    return soma.rename(columns={"peso_t": "t_por_semana"}).assign(etapa=etapa)


def _viagem(inst: Instancia, plano) -> pd.DataFrame:
    """Uma linha por linha do plano e tipo de veículo."""
    v = plano.viagens.merge(linhas(inst, plano)[["origem", "linha", "km_ida", "ocupacao"]])
    frete = [
        n * inst.custo(o, linha, inst.veiculos[x])
        for o, linha, x, n in zip(
            v["origem"], v["linha"], v["veiculo"], v["por_semana"], strict=True
        )
    ]
    ultima = v["linha"].map(lambda x: paradas(x)[-1])
    return v.assign(frete=frete, destino=ultima, paradas=v["linha"].map(lambda x: len(paradas(x))))[
        [
            "origem",
            "destino",
            "linha",
            "paradas",
            "veiculo",
            "por_semana",
            "km_ida",
            "ocupacao",
            "frete",
        ]
    ].rename(columns={"por_semana": "viagens_por_semana", "frete": "frete_por_semana"})
