"""Modelo estrela em CSV para o Power BI. Os três fatos são por plano e por semana."""

from __future__ import annotations

from itertools import accumulate, pairwise
from pathlib import Path

import pandas as pd

from malha.config import Config
from malha.dominio import Instancia, paradas
from malha.etapas.comum import ler, ler_plano, operacao
from malha.plano import Plano, e_loja, linhas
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
        "fato_fluxo": _por_plano({p.nome: _fluxo(inst, p) for p in planos}),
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


def _fluxo(inst: Instancia, plano: Plano) -> pd.DataFrame:
    """Uma linha por origem, destino e família. A carga que passa por hub aparece duas vezes.

    O frete de cada linha do plano é dividido pelas cargas dela, em toneladas × km rodados. Assim, a
    primeira loja de uma rota não paga pelo caminho até a última.
    """
    por, linha = ["origem", "destino", "familia"], ["origem", "linha"]
    c = plano.cargas.merge(linhas(inst, plano)[[*linha, "frete"]], on=linha)
    tkm = c["peso_t"] * [
        _km_ate(inst, r.origem, r.linha)[r.destino] for r in plano.cargas.itertuples()
    ]
    parte = tkm / tkm.groupby([c["origem"], c["linha"]]).transform("sum")
    c = c.assign(t_por_semana=c["peso_t"], frete_por_semana=c["frete"] * parte)
    soma = c.groupby(por, as_index=False)[["t_por_semana", "frete_por_semana"]].sum()
    etapa = e_loja(soma["destino"]).map({True: "Entrega", False: "Até o hub"})
    return soma[[*por, "t_por_semana"]].assign(
        etapa=etapa, frete_por_semana=soma["frete_por_semana"]
    )


def _km_ate(inst: Instancia, origem: str, linha: str) -> dict[str, float]:
    """Quanto a carga de cada parada roda dentro do veículo."""
    lugares = paradas(linha)
    trechos = [inst.km(a, b) for a, b in pairwise((origem, *lugares))]
    return dict(zip(lugares, accumulate(trechos), strict=True))


def _viagem(inst: Instancia, plano: Plano) -> pd.DataFrame:
    """Uma linha por linha do plano e tipo de veículo. O destino é a última parada."""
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
