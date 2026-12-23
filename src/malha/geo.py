"""Distância em linha reta. A rodoviária vem de data/referencia/distancias.csv."""

from __future__ import annotations

import numpy as np

RAIO_DA_TERRA_KM = 6371.0


def linha_reta_km(lat1, lon1, lat2, lon2) -> np.ndarray:
    """Fórmula de haversine, em graus. Aceita vetores."""
    lat1, lon1, lat2, lon2 = (
        np.radians(np.asarray(v, dtype=float)) for v in (lat1, lon1, lat2, lon2)
    )
    meio = (
        np.sin((lat2 - lat1) / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * RAIO_DA_TERRA_KM * np.arcsin(np.sqrt(meio))
