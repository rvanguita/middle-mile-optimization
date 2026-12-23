"""Um plano de malha: quem abastece cada loja, por onde, com que veículos e em quantos dias.

A malha de hoje, a otimizada e todas as intermediárias são planos. `medir` recalcula custo, prazo e
ocupação a partir das viagens e das cargas, sem olhar para o modelo que gerou o plano.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from malha.dominio import Instancia, espera_dias, paradas

TOLERANCIA = 1e-6


@dataclass
class Plano:
    """Tabelas de um plano. A chave das três é (origem, linha).

    Uma linha é a sequência de lugares em que o veículo para: um hub, uma loja ou várias lojas
    separadas por "+". Uma loja pode estar em várias linhas, uma por origem que a abastece.
    """

    nome: str
    viagens: pd.DataFrame  # origem, linha, veiculo, por_semana
    cargas: pd.DataFrame  # origem, linha, destino, familia, peso_t (por semana)
    frequencia: pd.DataFrame  # origem, linha, saidas (por semana, garantidas)
    hubs: list[str] = field(default_factory=list)
    solucao: dict[str, Any] = field(default_factory=dict)  # o que o solver disse, só para registro

    def sem_zeros(self) -> Plano:
        self.viagens = self.viagens[self.viagens["por_semana"] > 0].reset_index(drop=True)
        self.cargas = self.cargas[self.cargas["peso_t"] > TOLERANCIA].reset_index(drop=True)
        return self


def e_loja(coluna: pd.Series) -> pd.Series:
    return coluna.str.startswith("loja_")


def e_hub(coluna: pd.Series) -> pd.Series:
    return coluna.str.startswith("hub_")


def linhas(inst: Instancia, plano: Plano) -> pd.DataFrame:
    """Uma por linha do plano: km, carga, capacidade contratada, ocupação e frete por semana."""
    v = plano.viagens.copy()
    veiculo = v["veiculo"].map(inst.veiculos)
    pares = list(zip(v["origem"], v["linha"], strict=True))
    v[["km_ida", "km_volta"]] = [inst.km_da_linha(*par) for par in pares]
    v["frete"] = [
        n * inst.custo(*par, x) for n, par, x in zip(v["por_semana"], pares, veiculo, strict=True)
    ]
    v["capacidade_t"] = v["por_semana"] * veiculo.map(lambda x: x.carga_t)
    v["capacidade_m3"] = v["por_semana"] * veiculo.map(lambda x: x.volume_m3)
    por = ["origem", "linha"]
    soma = v.groupby(por, sort=True).agg(
        km_ida=("km_ida", "first"),
        km_volta=("km_volta", "first"),
        viagens=("por_semana", "sum"),
        capacidade_t=("capacidade_t", "sum"),
        capacidade_m3=("capacidade_m3", "sum"),
        frete=("frete", "sum"),
    )
    c = plano.cargas.copy()
    c["volume_m3"] = c["peso_t"] * c["familia"].map(lambda f: inst.familias[f].m3_por_t)
    soma = soma.join(c.groupby(por)[["peso_t", "volume_m3"]].sum())
    soma = soma.join(plano.frequencia.set_index(por)["saidas"]).reset_index()
    soma["paradas"] = soma["linha"].map(lambda x: len(paradas(x)))
    soma["uso_peso"] = soma["peso_t"] / soma["capacidade_t"]
    soma["uso_volume"] = soma["volume_m3"] / soma["capacidade_m3"]
    soma["ocupacao"] = soma[["uso_peso", "uso_volume"]].max(axis=1)
    return soma


def prazos(inst: Instancia, plano: Plano) -> pd.DataFrame:
    """Dias do pedido à entrega, por loja e família, em média. No hub, pondera a origem da carga."""
    saidas = plano.frequencia.set_index(["origem", "linha"])["saidas"]
    no_hub = plano.cargas[e_hub(plano.cargas["destino"])].copy()
    if len(no_hub):
        no_hub["dias"] = [
            inst.prazo_ate_o_hub(o, h)
            for o, h in zip(no_hub["origem"], no_hub["destino"], strict=True)
        ]
        no_hub["td"] = no_hub["dias"] * no_hub["peso_t"]
        g = no_hub.groupby(["destino", "familia"])
        ate_o_hub = g["td"].sum() / g["peso_t"].sum()
        pior = g["dias"].max()
    tabela = []
    for c in plano.cargas[e_loja(plano.cargas["destino"])].itertuples():
        dias = espera_dias(saidas[c.origem, c.linha]) + inst.transito(c.origem, c.destino)
        dias += inst.atrasos(c.origem, c.linha)[paradas(c.linha).index(c.destino)]
        maior = dias
        if c.origem.startswith("hub_"):
            maior += pior[c.origem, c.familia]
            dias += ate_o_hub[c.origem, c.familia]
        tabela.append((c.destino, c.familia, c.origem, c.linha, c.peso_t, dias, maior))
    colunas = ["loja", "familia", "origem", "linha", "peso_t", "dias", "dias_pior_origem"]
    return pd.DataFrame(tabela, columns=colunas)


def medir(inst: Instancia, plano: Plano) -> dict[str, float]:
    """Os indicadores da malha, por semana."""
    t = linhas(inst, plano)
    p = prazos(inst, plano)
    custos = inst.cfg["custos"]
    entrega, do_hub = e_loja(t["linha"]), e_hub(t["origem"])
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
    km_ida = (t["km_ida"] * t["viagens"]).sum()
    vazios = (t["km_volta"] * t["viagens"]).sum() * custos["retorno_vazio"]
    recebimentos = (t["viagens"] * t["paradas"])[entrega].sum()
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
        "recebimentos_por_loja": recebimentos / len(inst.lojas),
        "paradas_por_viagem": recebimentos / t.loc[entrega, "viagens"].sum(),
        "hubs": float(len(plano.hubs)),
        "parte_pelo_hub": pelo_hub / toneladas,
        **{f"frota_{v}": n for v, n in frota(inst, plano).items()},
    }


def frota(inst: Instancia, plano: Plano) -> pd.Series:
    """Veículos que as viagens da semana ocupam, pelo tempo de ciclo."""
    v = plano.viagens
    dias = [
        n * inst.ciclo(a, linha)
        for n, a, linha in zip(v["por_semana"], v["origem"], v["linha"], strict=True)
    ]
    uso = pd.Series(dias, index=v["veiculo"], dtype=float).groupby(level=0).sum()
    return uso.reindex(list(inst.veiculos), fill_value=0.0) / inst.cfg["limites"]["dias_por_semana"]
