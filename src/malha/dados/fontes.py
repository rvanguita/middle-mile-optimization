"""Baixa as fontes públicas e guarda em data/referencia/ só o recorte que o projeto usa.

O recorte fica no git. Por isso `malha fontes` só é preciso para trocar as lojas, os CDs ou os hubs,
ou para conferir o recorte contra a origem.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from malha.config import Config
from malha.geo import linha_reta_km

SIDRA = "https://apisidra.ibge.gov.br/values/t/{tabela}/n6/all/v/{variavel}/p/{ano}?formato=json"
FONTES = {
    "dist_brasil.parquet": (
        "https://zenodo.org/api/records/11400243/files/dist_brasil.parquet/content",
        "dfd2d64bc045d0d0bb57d698dbec7ae1",  # publicado no registro do Zenodo
    ),
    "municipios.csv": (
        "https://raw.githubusercontent.com/kelvins/municipios-brasileiros/main/csv/municipios.csv",
        None,
    ),
    "populacao.json": (SIDRA.format(tabela=6579, variavel=9324, ano=2026), None),
    "pib.json": (SIDRA.format(tabela=5938, variavel=37, ano=2023), None),
    "ufs.geojson": (
        "https://servicodados.ibge.gov.br/api/v3/malhas/paises/BR"
        "?formato=application/vnd.geo%2Bjson&qualidade=minima&intrarregiao=UF",
        None,
    ),
}
ORLIB = "https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/{nome}.txt"
SERIES_CAP = {4: 4, 5: 1, 6: 4, 7: 4, 8: 4, 9: 4, 10: 4, 11: 4, 12: 4, 13: 4}
INSTANCIAS_CAP = [f"cap{serie}{i}" for serie, n in SERIES_CAP.items() for i in range(1, n + 1)]
CODIGO_UF = {
    11: "RO", 12: "AC", 13: "AM", 14: "RR", 15: "PA", 16: "AP", 17: "TO", 21: "MA", 22: "PI",
    23: "CE", 24: "RN", 25: "PB", 26: "PE", 27: "AL", 28: "SE", 29: "BA", 31: "MG", 32: "ES",
    33: "RJ", 35: "SP", 41: "PR", 42: "SC", 43: "RS", 50: "MS", 51: "MT", 52: "GO", 53: "DF",
}  # fmt: skip


def _baixar(url: str, destino: Path, md5: str | None = None) -> None:
    """Grava num arquivo temporário e só troca o nome no fim: download pela metade não fica."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_name(destino.name + ".parte")
    pedido = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(pedido, timeout=120) as resposta, temporario.open("wb") as saida:
        shutil.copyfileobj(resposta, saida)
    if md5 and (achado := hashlib.md5(temporario.read_bytes()).hexdigest()) != md5:
        temporario.unlink()
        raise ValueError(f"{destino.name}: md5 {achado}, esperado {md5}")
    temporario.replace(destino)


def baixar(cfg: Config) -> None:
    for nome, (url, md5) in FONTES.items():
        if not (cfg.bruto / nome).exists():
            print(f"baixando {nome}")
            _baixar(url, cfg.bruto / nome, md5)
    pasta = cfg.referencia / "orlib"
    faltam = [n for n in (*INSTANCIAS_CAP, "capopt", "vrpnc1") if not (pasta / f"{n}.txt").exists()]
    with ThreadPoolExecutor(max_workers=6) as fila:
        list(fila.map(lambda n: _baixar(ORLIB.format(nome=n), pasta / f"{n}.txt"), faltam))


def _sidra(caminho: Path, nome: str) -> pd.Series:
    linhas = json.loads(caminho.read_text(encoding="utf-8"))[1:]  # a primeira é o cabeçalho
    return pd.Series({int(r["D1C"]): int(r["V"]) for r in linhas}, name=nome)


def municipios(cfg: Config) -> pd.DataFrame:
    """Todos os municípios com coordenada, população e PIB."""
    base = pd.read_csv(cfg.bruto / "municipios.csv", index_col="codigo_ibge")
    base["uf"] = base["codigo_uf"].map(CODIGO_UF)
    base = base.join(_sidra(cfg.bruto / "populacao.json", "populacao"), how="inner")
    base = base.join(_sidra(cfg.bruto / "pib.json", "pib_mil_reais"), how="inner")
    return base[["nome", "uf", "latitude", "longitude", "populacao", "pib_mil_reais"]]


def escolher_lojas(cfg: Config, todos: pd.DataFrame) -> pd.DataFrame:
    """Uma loja nos municípios mais populosos, na ordem, sem duas a menos da distância mínima."""
    regra = cfg["selecao"]
    fora = {cd["municipio"] for cd in cfg["cds"].values()}
    candidatos = todos[todos["uf"].isin(regra["ufs"]) & ~todos.index.isin(fora)]
    candidatos = candidatos.sort_values("populacao", ascending=False)
    escolhidos: list[int] = []
    for codigo, m in candidatos.iterrows():
        ja = todos.loc[escolhidos]
        distancia = linha_reta_km(m["latitude"], m["longitude"], ja["latitude"], ja["longitude"])
        if not len(ja) or distancia.min() >= regra["distancia_minima_km"]:
            escolhidos.append(codigo)
        if len(escolhidos) == regra["lojas"]:
            break
    lojas = todos.loc[escolhidos].copy()

    # O tamanho da loja vem da área em volta: cada município conta para a loja mais próxima.
    area = todos[todos["uf"].isin(regra["ufs"])]
    distancia = linha_reta_km(
        area["latitude"].to_numpy()[:, None],
        area["longitude"].to_numpy()[:, None],
        lojas["latitude"].to_numpy(),
        lojas["longitude"].to_numpy(),
    )
    perto = distancia.min(axis=1) <= regra["raio_da_area_km"]
    dona = pd.Series(lojas.index[distancia.argmin(axis=1)], index=area.index)[perto]
    somas = area[perto].groupby(dona)[["populacao", "pib_mil_reais"]].sum()
    return lojas.join(somas.add_suffix("_area"))


def recortar(cfg: Config) -> None:
    """Escreve municipios.csv, distancias.csv e ufs.geojson em data/referencia/."""
    todos = municipios(cfg)
    lojas = escolher_lojas(cfg, todos)
    partes = [lojas.assign(papel="loja", ordem=np.arange(1, len(lojas) + 1))]
    for papel in ("cd", "hub"):
        codigos = [x["municipio"] for x in cfg[f"{papel}s"].values()]
        partes.append(todos.loc[codigos].assign(papel=papel, ordem=np.arange(1, len(codigos) + 1)))
    tabela = pd.concat(partes).rename_axis("codigo_ibge").reset_index()
    colunas = ["papel", "ordem", "codigo_ibge", "nome", "uf", "latitude", "longitude"]
    numeros = ["populacao", "pib_mil_reais", "populacao_area", "pib_mil_reais_area"]
    tabela[numeros] = tabela[numeros].astype("Int64")
    tabela[colunas + numeros].to_csv(cfg.referencia / "municipios.csv", index=False)

    codigos = sorted(set(tabela["codigo_ibge"]))
    with duckdb.connect() as con:
        con.execute("set memory_limit = '1GB'")
        con.register("usados", pd.DataFrame({"codigo": codigos}))
        pares = con.execute(
            """
            select orig::int as origem, dest::int as destino,
                   round(dist / 1000, 1) as km, round(dur, 1) as minutos
            from read_parquet(?)
            where orig in (select codigo from usados) and dest in (select codigo from usados)
            order by origem, destino
            """,
            [str(cfg.bruto / "dist_brasil.parquet")],
        ).df()
    esperados = len(codigos) * (len(codigos) - 1) // 2
    if len(pares) != esperados or pares.isna().any().any():
        raise ValueError(f"distâncias: {len(pares)} pares, {esperados} esperados, sem vazios")
    pares.to_csv(cfg.referencia / "distancias.csv", index=False)
    shutil.copy(cfg.bruto / "ufs.geojson", cfg.referencia / "ufs.geojson")
    print(f"{len(lojas)} lojas, {len(codigos)} municípios e {len(pares)} distâncias")


def executar(cfg: Config) -> None:
    baixar(cfg)
    recortar(cfg)
