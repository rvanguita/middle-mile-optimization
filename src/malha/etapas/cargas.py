"""`malha cargas` (exercício 4): quantos veículos, o que vai em cada um, e se o plano cabe."""

from __future__ import annotations

import math
from collections import Counter

import duckdb
import pandas as pd

from malha.config import Config
from malha.dominio import Instancia
from malha.etapas.comum import gravar, gravar_tabela, ler_plano, operacao
from malha.modelos.cargas import Item, cabem, exato, heuristica, limite_inferior
from malha.paralelo import em_paralelo
from malha.plano import Plano

PLANOS = ("direta", "hubs")


def executar(cfg: Config) -> None:
    inst = operacao(cfg)
    processos = 2 * cfg["solver"]["processos"]
    semana, pedidos = _semana_de_pico(cfg)
    linhas = em_paralelo(_empacotar, [(inst, *grupo) for grupo in pedidos], processos)
    cargas = pd.DataFrame(linhas)
    gravar_tabela(cfg, "cargas", cargas)

    planos = [ler_plano(cfg, nome) for nome in PLANOS]
    inteiros = dict(
        zip(PLANOS, em_paralelo(_em_paletes, [(inst, p) for p in planos], 2), strict=True)
    )
    acima = cargas["frete_heuristica"] / cargas["frete_exato"] - 1
    gravar(
        cfg,
        "cargas",
        {
            "semana": semana,
            "casos": len(cargas),
            "frete_exato": cargas["frete_exato"].sum(),
            "frete_heuristica": cargas["frete_heuristica"].sum(),
            "limite_inferior": cargas["limite_inferior"].sum(),
            "heuristica_acima": cargas["frete_heuristica"].sum() / cargas["frete_exato"].sum() - 1,
            "heuristica_pior_caso": acima.max(),
            "heuristica_igual": (acima < 1e-9).sum(),
            "veiculos_exato": cargas["veiculos_exato"].sum(),
            "veiculos_heuristica": cargas["veiculos_heuristica"].sum(),
            "em_paletes": inteiros,
        },
    )
    print(f"{len(cargas)} cargas; heurística {acima.mean():.1%} acima do exato, em média")
    for nome, r in inteiros.items():
        print(
            f"{nome}: {r['cabem']} de {r['trechos']} trechos cabem com tudo arredondado para cima"
        )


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


def _em_paletes(inst: Instancia, plano: Plano) -> dict:
    """Cada dia de entrega do plano leva paletes inteiros?

    O plano divide a demanda da semana em partes iguais. Aqui cada família do dia sobe para o
    palete inteiro seguinte, todas ao mesmo tempo: é o pior dia possível da grade.
    """
    dias = plano.frequencia.set_index(["origem", "destino"])["saidas"]
    entregas = plano.viagens[plano.viagens["destino"].str.startswith("loja_")]
    cargas = plano.cargas.groupby(["origem", "destino"])
    fora = []
    trechos = entregas.groupby(["origem", "destino"])
    for trecho, v in trechos:
        n = int(dias[trecho])
        frota = Counter(
            {inst.veiculos[x]: k // n for x, k in zip(v["veiculo"], v["por_semana"], strict=True)}
        )
        itens = [
            Item(
                inst.familias[c.familia], math.ceil(c.peso_t / n / inst.familias[c.familia].peso_t)
            )
            for c in cargas.get_group(trecho).itertuples()
        ]
        if not cabem(itens, frota):
            fora.append(trecho)
    return {"trechos": len(trechos), "cabem": len(trechos) - len(fora)}
