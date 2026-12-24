"""Carrega as tabelas da operação no DuckDB e roda os arquivos de sql/, na ordem dos nomes."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from malha.dominio import Instancia

BRUTAS = ("pedidos", "viagens", "remessas")
RESULTADOS = (
    "ocorrencias",
    "demanda_media",
    "matriz_od",
    "matriz_od_uf",
    "indicadores_semana",
    "indicadores_ano",
    "fluxos_ruins",
    "consolidacao",
    "gargalos",
    "acompanhamento",
)


def _dimensoes(inst: Instancia) -> dict[str, pd.DataFrame]:
    custos, historico = inst.cfg["custos"], inst.cfg["historico"]
    locais = inst.locais.reset_index()[["local", "papel", "nome", "uf", "latitude", "longitude"]]
    return {
        "dim_local": locais.assign(capacidade_t=locais["local"].map(inst.capacidade_cd)),
        "dim_familia": pd.DataFrame(
            [(f.id, f.nome, f.peso_t, f.volume_m3, f.longo) for f in inst.familias.values()],
            columns=["familia", "nome", "peso_t", "volume_m3", "longo"],
        ),
        "dim_veiculo": pd.DataFrame(
            [
                (v.id, v.nome, v.eixos, v.carga_t, v.volume_m3, v.ccd, v.cc)
                for v in inst.veiculos.values()
            ],
            columns=["veiculo", "nome", "eixos", "carga_t", "volume_m3", "ccd", "cc"],
        ),
        "parametros": pd.DataFrame(
            {
                "inicio": [pd.Timestamp(historico["inicio"])],
                "semanas": [float(historico["semanas"])],
                "veiculo_atual": [inst.cfg["malha_atual"]["veiculo"]],
                "fator_retorno": [custos["fator_retorno"]],
                "agio_avulsa": [inst.cfg["simulacao"]["agio_avulsa"]],
            }
        ),
    }


def rodar(
    inst: Instancia, brutas: dict[str, pd.DataFrame], banco: Path | None = None
) -> dict[str, pd.DataFrame]:
    """As tabelas de `RESULTADOS`. Com `banco`, o DuckDB fica em arquivo, para consulta livre."""
    if banco:
        banco.unlink(missing_ok=True)
    with duckdb.connect(str(banco or ":memory:")) as con:
        con.execute("set threads = 4; set memory_limit = '1GB'")
        entradas = {f"bruto_{nome}": brutas[nome] for nome in BRUTAS} | _dimensoes(inst)
        for nome, tabela in entradas.items():
            con.register("entrada", tabela)
            con.execute(f"create or replace table {nome} as select * from entrada")
            con.unregister("entrada")
        for arquivo in sorted((inst.cfg.raiz / "sql").glob("*.sql")):
            con.execute(arquivo.read_text(encoding="utf-8"))
        return {nome: con.execute(f"from {nome}").df() for nome in RESULTADOS}


def demanda(inst: Instancia, media: pd.DataFrame) -> pd.DataFrame:
    """`demanda_media` no formato dos modelos: lojas × famílias, em toneladas por semana."""
    tabela = media.pivot(index="loja", columns="familia", values="t_por_semana")
    lojas = inst.locais.index[inst.locais["papel"] == "loja"]
    return tabela.reindex(index=lojas, columns=list(inst.familias)).fillna(0.0)
