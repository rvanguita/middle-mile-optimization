"""Leitura do config.yaml e dos caminhos do projeto."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

import yaml


def raiz_do_projeto() -> Path:
    """A pasta do config.yaml: a de MALHA_RAIZ, a atual ou uma acima dela."""
    if "MALHA_RAIZ" in os.environ:
        return Path(os.environ["MALHA_RAIZ"]).resolve()
    atual = Path.cwd().resolve()
    for pasta in (atual, *atual.parents):
        if (pasta / "config.yaml").exists():
            return pasta
    raise FileNotFoundError(
        "config.yaml não encontrado; rode na pasta do projeto ou use MALHA_RAIZ"
    )


def _por_cima(base: dict[str, Any], troca: dict[str, Any]) -> dict[str, Any]:
    """`base` com os valores de `troca`, seção por seção. Um valor vazio tira a chave."""
    novo = dict(base)
    for chave, valor in troca.items():
        if valor is None:
            novo.pop(chave, None)
            continue
        antes = base.get(chave)
        novo[chave] = _por_cima(antes, valor) if isinstance(antes, dict) else valor
    return novo


@dataclass(frozen=True)
class Config:
    """As seções do config.yaml e as pastas de `data/`."""

    raiz: Path
    secoes: dict[str, Any]
    rapido: bool = False

    def __getitem__(self, secao: str) -> Any:
        return self.secoes[secao]

    def com(self, **trocas: Any) -> Config:
        """Outra configuração, com algumas seções trocadas. É como os cenários são escritos."""
        return Config(self.raiz, _por_cima(self.secoes, trocas), self.rapido)

    @cached_property
    def dados(self) -> Path:
        return self.raiz / "data"

    @cached_property
    def _saida(self) -> Path:
        """A versão reduzida grava à parte, para nunca passar por cima do resultado publicado."""
        return self.dados / "rapido" if self.rapido else self.dados

    @cached_property
    def bruto(self) -> Path:
        return self.dados / "bruto"

    @cached_property
    def referencia(self) -> Path:
        return self.dados / "referencia"

    @cached_property
    def operacao(self) -> Path:
        return self._pasta("operacao")

    @cached_property
    def resultados(self) -> Path:
        return self._pasta("resultados")

    @cached_property
    def powerbi(self) -> Path:
        return self._pasta("powerbi")

    def _pasta(self, nome: str) -> Path:
        pasta = self._saida / nome
        pasta.mkdir(parents=True, exist_ok=True)
        return pasta


def carregar(raiz: Path | None = None, rapido: bool = False) -> Config:
    raiz = raiz or raiz_do_projeto()
    secoes = yaml.safe_load((raiz / "config.yaml").read_text(encoding="utf-8"))
    reduzida = secoes.pop("rapido", {})
    return Config(raiz, _por_cima(secoes, reduzida) if rapido else secoes, rapido)
