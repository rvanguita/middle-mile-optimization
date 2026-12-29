"""O download e o recorte das fontes públicas, sem sair desta máquina."""

from __future__ import annotations

import hashlib
import json
import shutil
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pandas as pd
import pytest

from malha.config import Config
from malha.dados.fontes import CODIGO_UF, _baixar, recortar

CONTEUDO = b"o arquivo da fonte"


class _Fonte(BaseHTTPRequestHandler):
    """Como o Zenodo, recusa o programa que se apresenta como navegador."""

    def do_GET(self):
        navegador = "Mozilla" in self.headers["User-Agent"]
        self.send_response(403 if navegador else 200)
        self.end_headers()
        self.wfile.write(b"" if navegador else CONTEUDO)

    def log_message(self, *_):
        pass


@pytest.fixture
def endereco():
    with HTTPServer(("127.0.0.1", 0), _Fonte) as servidor:
        Thread(target=servidor.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{servidor.server_port}/"
        servidor.shutdown()


def test_o_download_passa_numa_fonte_que_recusa_navegador(endereco, tmp_path):
    destino = tmp_path / "bruto" / "fonte.parquet"
    _baixar(endereco, destino, hashlib.md5(CONTEUDO).hexdigest())
    assert destino.read_bytes() == CONTEUDO
    assert list(destino.parent.iterdir()) == [destino]


def test_download_diferente_do_publicado_nao_fica(endereco, tmp_path):
    with pytest.raises(ValueError, match="md5"):
        _baixar(endereco, tmp_path / "fonte.parquet", "0" * 32)
    assert list(tmp_path.iterdir()) == []


def _bruto(cfg: Config, pasta) -> None:
    """Os arquivos das fontes, no formato delas, só com os municípios que o projeto usa."""
    pasta.mkdir(parents=True)
    todos = pd.read_csv(cfg.referencia / "municipios.csv").drop_duplicates("codigo_ibge")
    codigo_da_uf = {uf: codigo for codigo, uf in CODIGO_UF.items()}
    todos.assign(codigo_uf=todos["uf"].map(codigo_da_uf))[
        ["codigo_ibge", "nome", "latitude", "longitude", "codigo_uf"]
    ].to_csv(pasta / "municipios.csv", index=False)
    for arquivo, coluna in (("populacao", "populacao"), ("pib", "pib_mil_reais")):
        linhas = [{"D1C": "Município (Código)", "V": "Valor"}]
        linhas += [
            {"D1C": str(codigo), "V": str(valor)}
            for codigo, valor in zip(todos["codigo_ibge"], todos[coluna], strict=True)
        ]
        (pasta / f"{arquivo}.json").write_text(json.dumps(linhas), encoding="utf-8")
    pares = pd.read_csv(cfg.referencia / "distancias.csv")
    pd.DataFrame(
        {
            "orig": pares["origem"],
            "dest": pares["destino"],
            "dist": 1000 * pares["km"],
            "dur": pares["minutos"],
        }
    ).to_parquet(pasta / "dist_brasil.parquet")
    shutil.copy(cfg.referencia / "ufs.geojson", pasta)


def test_o_recorte_refeito_e_o_publicado(cfg, tmp_path):
    copia = Config(tmp_path, cfg.secoes)
    _bruto(cfg, copia.bruto)
    copia.referencia.mkdir()
    recortar(copia)
    for nome in ("distancias.csv", "ufs.geojson"):
        assert (copia.referencia / nome).read_bytes() == (cfg.referencia / nome).read_bytes(), nome
    novo, publicado = (
        # A área soma também os vizinhos, que não estão neste recorte.
        pd.read_csv(c.referencia / "municipios.csv").drop(
            columns=["populacao_area", "pib_mil_reais_area"]
        )
        for c in (copia, cfg)
    )
    pd.testing.assert_frame_equal(novo, publicado)
