"""`malha cargas` (exercício 4): quantos veículos, o que vai em cada um, e se o plano cabe."""

from __future__ import annotations

import math
from collections import Counter

import duckdb
import pandas as pd

from malha.config import Config
from malha.dominio import Familia, Instancia
from malha.etapas.comum import gravar, gravar_tabela, ler_plano, operacao
from malha.etapas.malha import FINAL
from malha.modelos.cargas import FOLGA, Item, cabem, exato, heuristica, limite_inferior
from malha.paralelo import em_paralelo
from malha.plano import Plano, e_loja
from malha.relatorio import estilo as e

POR = ["origem", "linha"]

PLANOS = ("direta", "hubs", FINAL)


def executar(cfg: Config) -> None:
    inst = operacao(cfg)
    processos = 2 * cfg["solver"]["processos"]
    semana, pedidos = _semana_de_pico(cfg)
    cargas = pd.DataFrame(em_paralelo(_empacotar, [(inst, *g) for g in pedidos], processos))
    gravar_tabela(cfg, "cargas", cargas)

    planos = [(inst, ler_plano(cfg, nome)) for nome in PLANOS]
    inteiros = dict(zip(PLANOS, em_paralelo(_em_paletes, planos, processos), strict=True))
    acima = cargas["frete_heuristica"] / cargas["frete_exato"] - 1
    no_total = cargas["frete_heuristica"].sum() / cargas["frete_exato"].sum() - 1
    gravar(
        cfg,
        "cargas",
        {
            "semana": semana,
            "casos": len(cargas),
            "frete_exato": cargas["frete_exato"].sum(),
            "frete_heuristica": cargas["frete_heuristica"].sum(),
            "limite_inferior": cargas["limite_inferior"].sum(),
            "heuristica_acima": no_total,
            "heuristica_pior_caso": acima.max(),
            "heuristica_igual": (acima < 1e-9).sum(),
            "veiculos_exato": cargas["veiculos_exato"].sum(),
            "veiculos_heuristica": cargas["veiculos_heuristica"].sum(),
            "em_paletes": inteiros,
        },
    )
    print(f"{len(cargas)} cargas; a heurística gasta {e.porcento(no_total, 1)} a mais que o exato")
    for nome, r in inteiros.items():
        print(f"{nome}: de {r['linhas']} linhas, {r['cabem_no_dia']} no pior dia", end="")
        print(f" e {r['cabem_na_semana']} na semana cabem em paletes inteiros")


def _semana_de_pico(cfg: Config) -> tuple[int, list[tuple[str, str, dict[str, int]]]]:
    """Os paletes que cada loja recebeu de cada CD na semana de maior volume do histórico."""
    with duckdb.connect(str(cfg.operacao / "malha.duckdb"), read_only=True) as con:
        linhas = con.execute("""
            with pico as (
                select semana from viagens_medidas group by semana order by sum(peso_t) desc limit 1
            )
            select v.semana, v.origem, v.destino, p.familia, sum(r.unidades)::int as unidades
            from viagens_medidas v
            join pico using (semana)
            join remessas r using (viagem_id)
            join pedidos p using (pedido_id)
            group by all
            order by all
        """).df()
    grupos = [
        (origem, loja, dict(zip(g["familia"], g["unidades"], strict=True)))
        for (origem, loja), g in linhas.groupby(["origem", "destino"])
    ]
    return int(linhas["semana"].iloc[0]), grupos


def _empacotar(inst: Instancia, origem: str, loja: str, unidades: dict[str, int]) -> dict:
    itens = [Item(inst.familias[f], int(n)) for f, n in unidades.items()]
    frete = {v: inst.custo(origem, loja, v) for v in inst.de_loja}
    melhor, rapida = exato(itens, frete), heuristica(itens, frete)
    return {
        "origem": origem,
        "loja": loja,
        "unidades": sum(unidades.values()),
        "limite_inferior": limite_inferior(itens, frete),
        "frete_exato": sum(frete[c.veiculo] for c in melhor),
        "frete_heuristica": sum(frete[c.veiculo] for c in rapida),
        "veiculos_exato": len(melhor),
        "veiculos_heuristica": len(rapida),
    }


def _em_paletes(inst: Instancia, plano: Plano) -> dict[str, int]:
    """Quantas linhas de loja levam paletes inteiros.

    O plano divide a demanda da semana em partes iguais. No pior dia, cada família de cada loja sobe
    para o palete seguinte, todas ao mesmo tempo. Na semana, só o total de cada uma sobe.
    """
    dias = plano.frequencia.set_index(POR)["saidas"]
    cargas = plano.cargas.groupby(POR)
    linhas = plano.viagens[e_loja(plano.viagens["linha"])].groupby(POR)
    contagem = {"linhas": len(linhas), "cabem_no_dia": 0, "cabem_na_semana": 0}
    for linha, v in linhas:
        n = int(dias[linha])
        c = cargas.get_group(linha)
        familias = [inst.familias[f] for f in c["familia"]]
        for nome, partes in (("cabem_no_dia", n), ("cabem_na_semana", 1)):
            unidades: Counter[Familia] = Counter()
            for f, t in zip(familias, c["peso_t"], strict=True):
                unidades[f] += math.ceil(t / partes / f.peso_t - FOLGA)
            frota = Counter(
                {
                    inst.veiculos[x]: k // partes
                    for x, k in zip(v["veiculo"], v["por_semana"], strict=True)
                }
            )
            contagem[nome] += cabem([Item(f, k) for f, k in unidades.items()], frota)
    return contagem
