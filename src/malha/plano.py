"""Um plano de malha: quem abastece cada loja, por onde, com que veículos e em quantos dias.

A malha de hoje, a otimizada e todas as intermediárias são planos. `medir` recalcula custo, prazo e
ocupação a partir das viagens e das cargas, sem olhar para o modelo que gerou o plano.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from malha.dominio import Instancia, espera_dias

TOLERANCIA = 1e-6


@dataclass
class Plano:
    """`viagens`: uma linha por trecho e veículo. `cargas`: uma linha por trecho e família.

    trecho é (origem, destino). Uma loja pode ter vários: um por CD que a atende direto e um do hub.
    """

    nome: str
    viagens: pd.DataFrame  # origem, destino, veiculo, por_semana
    cargas: pd.DataFrame  # origem, destino, familia, peso_t (por semana)
    frequencia: pd.DataFrame  # origem, destino, saidas (por semana, garantidas)
    hubs: list[str] = field(default_factory=list)
    solucao: dict[str, Any] = field(default_factory=dict)  # o que o solver disse, só para registro

    def sem_zeros(self) -> Plano:
        self.viagens = self.viagens[self.viagens["por_semana"] > 0].reset_index(drop=True)
        self.cargas = self.cargas[self.cargas["peso_t"] > TOLERANCIA].reset_index(drop=True)
        return self


def trechos(inst: Instancia, plano: Plano) -> pd.DataFrame:
    """Uma linha por trecho: km, carga, capacidade contratada, ocupação e custo por semana."""
    v = plano.viagens.copy()
    veiculo = v["veiculo"].map(inst.veiculos)
    km = [inst.km(a, b) for a, b in zip(v["origem"], v["destino"], strict=True)]
    v["km"] = km
    v["frete"] = [
        n * inst.custo_km(d, x) for n, d, x in zip(v["por_semana"], km, veiculo, strict=True)
    ]
    v["capacidade_t"] = v["por_semana"] * veiculo.map(lambda x: x.carga_t)
    v["capacidade_m3"] = v["por_semana"] * veiculo.map(lambda x: x.volume_m3)
    por = ["origem", "destino"]
    soma = v.groupby(por, sort=True).agg(
        km=("km", "first"),
        viagens=("por_semana", "sum"),
        capacidade_t=("capacidade_t", "sum"),
        capacidade_m3=("capacidade_m3", "sum"),
        frete=("frete", "sum"),
    )
    c = plano.cargas.copy()
    c["volume_m3"] = c["peso_t"] * c["familia"].map(lambda f: inst.familias[f].m3_por_t)
    soma = soma.join(c.groupby(por)[["peso_t", "volume_m3"]].sum())
    soma = soma.join(plano.frequencia.set_index(por)["saidas"])
    soma["uso_peso"] = soma["peso_t"] / soma["capacidade_t"]
    soma["uso_volume"] = soma["volume_m3"] / soma["capacidade_m3"]
    soma["ocupacao"] = soma[["uso_peso", "uso_volume"]].max(axis=1)
    return soma.reset_index()


def prazos(inst: Instancia, plano: Plano) -> pd.DataFrame:
    """Dias do pedido à entrega, por loja e família, em média. No hub, pondera a origem da carga."""
    saidas = plano.frequencia.set_index(["origem", "destino"])["saidas"]
    no_hub = plano.cargas[plano.cargas["destino"].str.startswith("hub_")].copy()
    if len(no_hub):
        no_hub["dias"] = [
            inst.prazo_ate_o_hub(o, h)
            for o, h in zip(no_hub["origem"], no_hub["destino"], strict=True)
        ]
        no_hub["td"] = no_hub["dias"] * no_hub["peso_t"]
        g = no_hub.groupby(["destino", "familia"])
        ate_o_hub = g["td"].sum() / g["peso_t"].sum()
        pior = g["dias"].max()
    linhas = []
    for c in plano.cargas[plano.cargas["destino"].str.startswith("loja_")].itertuples():
        dias = espera_dias(saidas[c.origem, c.destino]) + inst.transito(c.origem, c.destino)
        maior = dias
        if c.origem.startswith("hub_"):
            maior += pior[c.origem, c.familia]
            dias += ate_o_hub[c.origem, c.familia]
        linhas.append((c.destino, c.familia, c.origem, c.peso_t, dias, maior))
    colunas = ["loja", "familia", "origem", "peso_t", "dias", "dias_pior_origem"]
    return pd.DataFrame(linhas, columns=colunas)


def medir(inst: Instancia, plano: Plano) -> dict[str, float]:
    """Os indicadores da malha, por semana."""
    t = trechos(inst, plano)
    p = prazos(inst, plano)
    custos = inst.cfg["custos"]
    entrega = t["destino"].str.startswith("loja_")
    do_hub = t["origem"].str.startswith("hub_")
    toneladas = t.loc[entrega, "peso_t"].sum()
    pelo_hub = t.loc[do_hub, "peso_t"].sum()
    frete = {
        "frete_direto": t.loc[entrega & ~do_hub, "frete"].sum(),
        "frete_ate_o_hub": t.loc[~entrega, "frete"].sum(),
        "frete_do_hub": t.loc[do_hub, "frete"].sum(),
    }
    hubs = {
        "hub_fixo": float(custos["hub_fixo_semana"] * len(plano.hubs)),
        "hub_manuseio": custos["hub_manuseio_t"] * pelo_hub,
    }
    total = sum(frete.values()) + sum(hubs.values())
    km_ida = (t["km"] * t["viagens"]).sum()
    vazios = km_ida * custos["retorno_vazio"]
    return {
        "custo": total,
        **frete,
        **hubs,
        "toneladas": toneladas,
        "custo_por_t": total / toneladas,
        "viagens": float(t["viagens"].sum()),
        "custo_por_viagem": sum(frete.values()) / t["viagens"].sum(),
        "km_ida": km_ida,
        "km_vazio_parte": vazios / (km_ida + vazios),
        "ocupacao": float(np.average(t["ocupacao"], weights=t["viagens"])),
        "uso_peso": t["peso_t"].sum() / t["capacidade_t"].sum(),
        "uso_volume": t["volume_m3"].sum() / t["capacidade_m3"].sum(),
        "prazo_medio": float(np.average(p["dias"], weights=p["peso_t"])),
        "prazo_maximo": p["dias_pior_origem"].max(),
        "recebimentos_por_loja": t.loc[entrega, "viagens"].sum() / len(inst.lojas),
        "hubs": float(len(plano.hubs)),
        "parte_pelo_hub": pelo_hub / toneladas,
        **{f"frota_{v}": n for v, n in frota(inst, plano).items()},
    }


def frota(inst: Instancia, plano: Plano) -> pd.Series:
    """Veículos que as viagens da semana ocupam, pelo tempo de ciclo."""
    v = plano.viagens
    dias = [
        n * inst.ciclo(a, b)
        for n, a, b in zip(v["por_semana"], v["origem"], v["destino"], strict=True)
    ]
    uso = pd.Series(dias, index=v["veiculo"], dtype=float).groupby(level=0).sum()
    return uso.reindex(list(inst.veiculos), fill_value=0.0) / inst.cfg["limites"]["dias_por_semana"]
