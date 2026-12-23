"""Confere um plano contra as regras da operação, sem usar o modelo que o gerou.

Só olha as tabelas do plano. Se o modelo tiver uma restrição errada, é aqui que aparece.
"""

from __future__ import annotations

from collections.abc import Iterator

import pandas as pd

from malha.dominio import Instancia
from malha.plano import Plano, medir, prazos

FOLGA = 1e-4


def conferir(inst: Instancia, plano: Plano) -> list[str]:
    """As regras quebradas, por extenso. Lista vazia quer dizer que o plano é viável."""
    return [
        *_entregas(inst, plano),
        *_veiculos(inst, plano),
        *_capacidade_das_viagens(inst, plano),
        *_hubs(inst, plano),
        *_cds(inst, plano),
        *_frota(inst, plano),
        *_prazo(inst, plano),
        *_custo(inst, plano),
    ]


def _na_loja(tabela: pd.DataFrame) -> pd.Series:
    return tabela["destino"].str.startswith("loja_")


def _entregas(inst: Instancia, plano: Plano) -> Iterator[str]:
    c = plano.cargas[_na_loja(plano.cargas)]
    entregue = c.pivot_table(index="destino", columns="familia", values="peso_t", aggfunc="sum")
    entregue = entregue.reindex(index=inst.lojas, columns=list(inst.familias)).fillna(0.0)
    for loja, familia in (entregue - inst.demanda).abs().stack().loc[lambda x: x > FOLGA].index:
        yield f"{loja} recebe {entregue.at[loja, familia]:.2f} t de {familia}"
    for (loja, familia), n in c.groupby(["destino", "familia"]).size().loc[lambda x: x > 1].items():
        yield f"{loja} recebe {familia} de {n} lugares"
    hubs = c[c["origem"].str.startswith("hub_")].groupby("destino")["origem"].nunique()
    for loja in hubs.index[hubs > 1]:
        yield f"{loja} usa mais de um hub"
    do_cd = plano.cargas[plano.cargas["origem"].str.startswith("cd_")]
    for r in do_cd.itertuples():
        if r.familia not in inst.estoque[r.origem]:
            yield f"{r.origem} não tem {r.familia}"
    raio = inst.cfg["limites"]["raio_do_hub_km"]
    for r in c[c["origem"].str.startswith("hub_")].itertuples():
        if inst.km(r.origem, r.destino) > raio:
            yield f"{r.origem} está longe demais de {r.destino}"


def _veiculos(inst: Instancia, plano: Plano) -> Iterator[str]:
    dias = plano.frequencia.set_index(["origem", "destino"])["saidas"]
    entregas = plano.viagens[_na_loja(plano.viagens)]
    for r in entregas.itertuples():
        if not inst.veiculos[r.veiculo].na_loja:
            yield f"{r.veiculo} não entra em loja ({r.destino})"
        if r.por_semana % dias[r.origem, r.destino]:
            yield f"{r.origem} → {r.destino}: {r.veiculo} não vai em todos os dias de entrega"
    maximo = inst.cfg["limites"]["veiculos_por_entrega"]
    for trecho, n in entregas.groupby(["origem", "destino"])["por_semana"].sum().items():
        if n > maximo * dias[trecho]:
            yield f"{' → '.join(trecho)}: mais de {maximo} veículos por dia"
    minimo = inst.cfg["servico"]["frequencia_transferencia"]
    tronco = plano.viagens[~_na_loja(plano.viagens)]
    longas = [f.id for f in inst.familias.values() if f.longo]
    cargas = plano.cargas[~_na_loja(plano.cargas)]
    for trecho, v in tronco.groupby(["origem", "destino"]):
        levadas = cargas[(cargas["origem"] == trecho[0]) & (cargas["destino"] == trecho[1])]
        longos = v[v["veiculo"].map(lambda x: inst.veiculos[x].longo)]
        if v["por_semana"].sum() < minimo:
            yield f"{' → '.join(trecho)}: menos de {minimo} saídas por semana"
        if levadas["familia"].isin(longas).any() and longos["por_semana"].sum() < minimo:
            yield f"{' → '.join(trecho)}: menos de {minimo} saídas de veículo longo"


def _capacidade_das_viagens(inst: Instancia, plano: Plano) -> Iterator[str]:
    uso = inst.cfg["servico"]["ocupacao_de_projeto"]
    v, c = plano.viagens.copy(), plano.cargas.copy()
    tipo = v["veiculo"].map(inst.veiculos)
    familia = c["familia"].map(inst.familias)
    v["t"] = v["por_semana"] * tipo.map(lambda x: x.carga_t) * uso
    v["m3"] = v["por_semana"] * tipo.map(lambda x: x.volume_m3) * uso
    v["longo"] = tipo.map(lambda x: x.longo)
    c["t"], c["m3"] = c["peso_t"], c["peso_t"] * familia.map(lambda x: x.m3_por_t)
    c["longo"] = familia.map(lambda x: x.longo)
    por = ["origem", "destino"]
    for nome, vv, cc in (("", v, c), (" de barras longas", v[v["longo"]], c[c["longo"]])):
        sobra = (
            vv.groupby(por)[["t", "m3"]]
            .sum()
            .sub(cc.groupby(por)[["t", "m3"]].sum(), fill_value=0.0)
        )
        for trecho in sobra.index[(sobra < -FOLGA).any(axis=1)]:
            yield f"{' → '.join(trecho)}: a carga{nome} não cabe nas viagens"


def _hubs(inst: Instancia, plano: Plano) -> Iterator[str]:
    c = plano.cargas
    entra = c[c["destino"].str.startswith("hub_")].groupby(["destino", "familia"])["peso_t"].sum()
    sai = c[c["origem"].str.startswith("hub_")].groupby(["origem", "familia"])["peso_t"].sum()
    for (hub, familia), t in entra.sub(sai, fill_value=0.0).items():
        if abs(t) > FOLGA:
            yield f"{hub}: entram {t:+.2f} t de {familia} a mais do que saem"
    for hub, t in entra.groupby(level=0).sum().items():
        if hub not in plano.hubs:
            yield f"{hub} recebe carga sem estar aberto"
        if t > inst.cfg["limites"]["capacidade_hub_t"] + FOLGA:
            yield f"{hub} passa da capacidade: {t:.0f} t"


def _cds(inst: Instancia, plano: Plano) -> Iterator[str]:
    sai = plano.cargas[plano.cargas["origem"].str.startswith("cd_")].groupby("origem")["peso_t"]
    for cd, t in sai.sum().items():
        if t > inst.capacidade_cd[cd] + FOLGA:
            yield f"{cd} passa da capacidade: {t:.0f} t"


def _frota(inst: Instancia, plano: Plano) -> Iterator[str]:
    v = plano.viagens
    dias = v["por_semana"] * [
        inst.ciclo(a, b) for a, b in zip(v["origem"], v["destino"], strict=True)
    ]
    usados = dias.groupby(v["veiculo"]).sum() / inst.cfg["limites"]["dias_por_semana"]
    for tipo, quantos in inst.cfg["limites"]["frota"].items():
        if usados.get(tipo, 0.0) > quantos + FOLGA:
            yield f"precisa de {usados[tipo]:.1f} {tipo}, e há {quantos}"


def _prazo(inst: Instancia, plano: Plano) -> Iterator[str]:
    limite = inst.cfg["servico"]["prazo_maximo_dias"]
    p = prazos(inst, plano)
    for r in p[p["dias_pior_origem"] > limite + FOLGA].itertuples():
        yield f"{r.loja} recebe {r.familia} em {r.dias_pior_origem:.1f} dias"


def _custo(inst: Instancia, plano: Plano) -> Iterator[str]:
    """O custo e o prazo que o modelo disse ter, contra os refeitos a partir das viagens."""
    refeito = medir(inst, plano)
    for medida, folga in (("custo", 1.0), ("prazo_medio", 1e-4)):
        dito = plano.solucao.get(medida)
        if dito is not None and abs(dito - refeito[medida]) > folga:
            yield f"{medida}: o modelo diz {dito:.4f} e as viagens dão {refeito[medida]:.4f}"
