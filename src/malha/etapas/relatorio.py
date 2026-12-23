"""`malha relatorio`: figuras, números dos textos e tabelas do Power BI."""

from __future__ import annotations

from malha.config import Config
from malha.relatorio.blocos import Resultados, preencher
from malha.relatorio.graficos import desenhar
from malha.relatorio.powerbi import exportar

TEXTOS = ("README.md", "docs/estudo.md")


def executar(cfg: Config) -> None:
    # A versão reduzida escreve à parte: os textos publicados são da completa.
    destino = cfg.dados / "rapido" if cfg.rapido else cfg.raiz
    desenhar(cfg, destino / "docs" / "figuras")
    exportar(cfg, cfg.powerbi)
    resultados = Resultados(cfg)
    for nome in TEXTOS:
        texto = preencher((cfg.raiz / nome).read_text(encoding="utf-8"), resultados)
        (destino / nome).write_text(texto, encoding="utf-8")
    print(f"figuras e textos em {destino}; tabelas do Power BI em {cfg.powerbi}")
