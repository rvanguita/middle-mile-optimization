"""A demanda hipotética: quanto cada loja pede de cada família."""

from __future__ import annotations

import numpy as np
import pandas as pd

from malha.dominio import Instancia


def media_semanal(inst: Instancia) -> pd.DataFrame:
    """Toneladas por semana, lojas × famílias. É a regra; os modelos leem a média do histórico."""
    d = inst.cfg["demanda"]
    sorteio = np.random.default_rng([inst.cfg["semente"], 1])
    lojas = inst.locais[inst.locais["papel"] == "loja"]
    tamanho = lojas["populacao_area"].to_numpy(float) ** d["expoente"]
    tamanho *= sorteio.uniform(1 - d["ruido_da_loja"], 1 + d["ruido_da_loja"], len(lojas))
    total = d["media_t"] * tamanho / tamanho.mean()

    parte = np.array([f.participacao for f in inst.familias.values()])
    ruido = d["ruido_da_familia"]
    parte = parte * sorteio.uniform(1 - ruido, 1 + ruido, (len(lojas), len(parte)))
    parte /= parte.sum(axis=1, keepdims=True)
    return pd.DataFrame(total[:, None] * parte, index=lojas.index, columns=list(inst.familias))
