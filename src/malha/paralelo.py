"""Roda a mesma função para várias entradas, em processos separados."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from typing import Any


def em_paralelo(funcao: Callable[..., Any], entradas: Iterable[tuple], maximo: int) -> list[Any]:
    """Os resultados na ordem das entradas. Cada entrada é a tupla de argumentos.

    Não usa `fork`: as threads do HiGHS não sobrevivem a ele.
    """
    entradas = list(entradas)
    processos = min(maximo, len(entradas), os.process_cpu_count() or 1)
    if processos <= 1:
        return [funcao(*e) for e in entradas]
    with ProcessPoolExecutor(processos, mp_context=get_context("forkserver")) as fila:
        return [f.result() for f in [fila.submit(funcao, *e) for e in entradas]]


def rodar(funcao: Callable[..., Any], *argumentos: Any) -> Any:
    """Para juntar funções diferentes numa só chamada de `em_paralelo`."""
    return funcao(*argumentos)
