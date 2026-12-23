"""O modelo integrado em outras condições: outros prazos, outras hipóteses, menos hubs."""

from __future__ import annotations

from typing import Any

import pandas as pd

from malha.dominio import Instancia
from malha.modelos.malha import ModeloDaMalha
from malha.plano import Plano

FOLGA = 1e-6


def trocar(inst: Instancia, troca: dict[str, Any]) -> Instancia:
    """A operação de um item de `cenarios.sensibilidade`."""
    secoes = {k: v for k, v in troca.items() if k not in ("nome", "vezes_a_demanda")}
    nova = inst.com_config(**secoes)
    return nova.com_demanda(nova.demanda * troca.get("vezes_a_demanda", 1.0))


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


def ordem_de_abertura(inst: Instancia, final: Plano, prazo: float) -> list[Plano]:
    """A melhor malha com 1, 2, ... hubs, sem fechar nenhum dos já abertos.

    Os candidatos são os hubs da malha final, então a sequência termina nela.
    """
    modelo = ModeloDaMalha(inst, final.hubs)
    planos: list[Plano] = []
    for n in range(1, len(final.hubs)):
        planos.append(
            modelo.resolver(
                f"hubs_{n}",
                prazo_medio=prazo,
                maximo_de_hubs=n,
                abertos=planos[-1].hubs if planos else (),
                partida=bool(planos),
            )
        )
    return planos
