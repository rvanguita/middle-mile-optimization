"""`malha tudo`: todas as etapas, na ordem, cada uma num processo próprio, com tempo e memória."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

from malha.cli import ETAPAS
from malha.config import Config
from malha.etapas.comum import gravar

INTERVALO = 0.5  # segundos entre duas leituras de memória
PROC = Path("/proc")


def executar(cfg: Config) -> None:
    *calculo, relatorio = ETAPAS  # o relatório vem depois: ele publica os tempos das outras
    medidas = {}
    for etapa in calculo:
        print(f"\n── {etapa}", flush=True)
        medidas[etapa] = _rodar(etapa, cfg)
    gravar(
        cfg,
        "execucao",
        {
            "segundos": sum(m["segundos"] for m in medidas.values()),
            "pico_mb": max(m["pico_mb"] for m in medidas.values()),
            "etapas": medidas,
        },
    )
    print(f"\n── {relatorio}", flush=True)
    _rodar(relatorio, cfg)
    for etapa, m in medidas.items():
        print(f"{etapa:<12} {m['segundos']:>6.0f} s  {m['pico_mb']:>6.0f} MB")


def _rodar(etapa: str, cfg: Config) -> dict[str, float]:
    """Roda uma etapa até o fim. Se ela falhar, para tudo."""
    comando = [sys.executable, "-m", "malha", etapa, *(["--rapido"] if cfg.rapido else [])]
    inicio, pico = time.perf_counter(), 0.0
    processo = subprocess.Popen(comando, env=os.environ | {"MALHA_RAIZ": str(cfg.raiz)})
    while processo.poll() is None:
        pico = max(pico, _memoria_mb(processo.pid))
        try:
            processo.wait(INTERVALO)
        except subprocess.TimeoutExpired:
            continue
    if processo.returncode:
        raise SystemExit(f"a etapa {etapa} falhou")
    return {"segundos": time.perf_counter() - inicio, "pico_mb": pico}


def _memoria_mb(raiz: int) -> float:
    """A memória do processo e dos filhos dele. O que eles dividem entra uma vez só (PSS)."""
    filhos: dict[int, list[int]] = defaultdict(list)
    for pasta in PROC.glob("[0-9]*"):
        try:
            # O nome do programa fica entre parênteses e pode ter espaços; o pai vem dois depois.
            pai = int((pasta / "stat").read_text().rpartition(")")[2].split()[1])
        except (OSError, ValueError, IndexError):
            continue  # terminou no meio da leitura
        filhos[pai].append(int(pasta.name))
    total, fila = 0, [raiz]
    while fila:
        pid = fila.pop()
        fila += filhos[pid]
        try:
            for linha in (PROC / str(pid) / "smaps_rollup").read_text().splitlines():
                if linha.startswith("Pss:"):
                    total += int(linha.split()[1])
        except OSError:
            continue
    return total / 1024
