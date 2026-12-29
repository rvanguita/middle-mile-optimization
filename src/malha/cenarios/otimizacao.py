"""O modelo integrado em outras condições: outros prazos e outras hipóteses."""

from __future__ import annotations

from itertools import product
from typing import Any

import pandas as pd

from malha.config import Config
from malha.dominio import Instancia


def trocar(inst: Instancia, troca: dict[str, Any]) -> Instancia:
    """A operação de um item de `cenarios.sensibilidade` ou de `cenarios.estresse`."""
    secoes = {k: v for k, v in troca.items() if k not in ("nome", "vezes_a_demanda")}
    nova = inst.com_config(**secoes)
    return nova.com_demanda(nova.demanda * troca.get("vezes_a_demanda", 1.0))


def grade_dos_hubs(cfg: Config) -> list[tuple[int, float]]:
    """Lojas por viagem e custo fixo do hub, em todas as combinações de `quando_vale_o_hub`.

    O que vale na operação e a viagem de uma loja só entram mesmo que a lista do config não os
    traga: os textos comparam essas células.
    """
    pedida = cfg["cenarios"]["quando_vale_o_hub"]
    lojas = {1, cfg["limites"]["paradas_por_rota"], *pedida["paradas_por_rota"]}
    custos = {cfg["custos"]["hub_fixo_semana"], *pedida["hub_fixo_semana"]}
    return list(product(sorted(lojas), sorted(custos)))


def envoltoria(pontos: pd.DataFrame) -> pd.DataFrame:
    """A curva publicada, a partir de soluções independentes. Uma linha por prazo máximo.

    Cada solução vale também para qualquer prazo mais folgado que o dela, e cada limite inferior
    vale para qualquer prazo mais apertado. Com isso, os pontos ficam coerentes entre si mesmo que
    cada um tenha parado a até 1% do ótimo.
    """
    p = pontos.sort_values("prazo_maximo", ignore_index=True)
    melhor = [p.loc[:i, "custo"].idxmin() for i in range(len(p))]
    limite = p["limite"][::-1].cummax()[::-1]
    curva = pd.DataFrame(
        {
            "prazo_maximo": p["prazo_maximo"],
            "plano": p["plano"].loc[melhor].to_numpy(),
            "custo": p["custo"].loc[melhor].to_numpy(),
            "prazo_medio": p["prazo_medio"].loc[melhor].to_numpy(),
            "hubs": p["hubs"].loc[melhor].to_numpy(),
            "limite": limite.to_numpy(),
        }
    )
    curva["gap"] = (curva["custo"] - curva["limite"]).clip(lower=0) / curva["custo"]
    return curva
