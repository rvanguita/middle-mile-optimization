"""Confere um plano contra as regras da operação, sem usar o modelo que o gerou.

Só olha as tabelas do plano. Se o modelo tiver uma restrição errada, é aqui que aparece.
"""

from __future__ import annotations

from collections.abc import Iterator

from malha.dominio import Instancia, paradas
from malha.plano import Plano, e_hub, e_loja, medir, prazos

FOLGA = 1e-4
POR = ["origem", "linha"]


def conferir(inst: Instancia, plano: Plano) -> list[str]:
    """As regras quebradas, por extenso. Lista vazia quer dizer que o plano é viável."""
    if contradicoes := [*_tabelas(inst, plano)]:
        return contradicoes  # sem tabelas coerentes, o resto da conta não quer dizer nada
    return [
        *_entregas(inst, plano),
        *_grade(inst, plano),
        *_troncos(inst, plano),
        *_capacidade_das_viagens(inst, plano),
        *_hubs(inst, plano),
        *_cds(inst, plano),
        *_frota(inst, plano),
        *_prazo(inst, plano),
        *_custo(inst, plano),
    ]


def _tabelas(inst: Instancia, plano: Plano) -> Iterator[str]:
    """As três tabelas falam das mesmas linhas, e cada carga vai numa linha que passa no destino."""
    chaves = {
        nome: set(getattr(plano, nome).set_index(POR).index)
        for nome in ("viagens", "cargas", "frequencia")
    }
    todas = set.union(*chaves.values())
    for nome, tem in chaves.items():
        for origem, linha in sorted(todas - tem):
            yield f"{origem} → {linha}: não está em {nome}"
    for r in plano.cargas.itertuples():
        if r.destino not in paradas(r.linha):
            yield f"{r.destino} tem carga numa linha que não passa lá: {r.linha}"
        if r.origem in inst.estoque and r.familia not in inst.estoque[r.origem]:
            yield f"{r.origem} não tem {r.familia}"


def _entregas(inst: Instancia, plano: Plano) -> Iterator[str]:
    """Cada loja recebe o que pede, de um lugar só por família, e de um hub só."""
    c = plano.cargas[e_loja(plano.cargas["destino"])]
    entregue = c.pivot_table(index="destino", columns="familia", values="peso_t", aggfunc="sum")
    entregue = entregue.reindex(index=inst.lojas, columns=list(inst.familias)).fillna(0.0)
    for loja, familia in (entregue - inst.demanda).abs().stack().loc[lambda x: x > FOLGA].index:
        yield f"{loja} recebe {entregue.at[loja, familia]:.2f} t de {familia}"
    for (loja, familia), n in c.groupby(["destino", "familia"]).size().loc[lambda x: x > 1].items():
        yield f"{loja} recebe {familia} de {n} lugares"
    for (origem, loja), n in c.groupby(["origem", "destino"])["linha"].nunique().items():
        if n > 1:
            yield f"{loja} está em {n} linhas de {origem}"
    do_hub = c[e_hub(c["origem"])]
    for loja, n in do_hub.groupby("destino")["origem"].nunique().items():
        if n > 1:
            yield f"{loja} usa mais de um hub"
    raio = inst.cfg["limites"]["raio_do_hub_km"]
    for r in do_hub.itertuples():
        if inst.km(r.origem, r.destino) > raio:
            yield f"{r.origem} está longe demais de {r.destino}"


def _grade(inst: Instancia, plano: Plano) -> Iterator[str]:
    """Os veículos de cada linha são os mesmos em todos os dias de entrega."""
    limites = inst.cfg["limites"]
    dias = plano.frequencia.set_index(POR)["saidas"]
    entregas = plano.viagens[e_loja(plano.viagens["linha"])]
    for r in entregas.itertuples():
        if not inst.veiculos[r.veiculo].na_loja:
            yield f"{r.veiculo} não entra em loja ({r.linha})"
        if r.por_semana % dias[r.origem, r.linha]:
            yield f"{r.origem} → {r.linha}: {r.veiculo} não vai em todos os dias de entrega"
    for (origem, linha), n in entregas.groupby(POR)["por_semana"].sum().items():
        lojas, por_dia = len(paradas(linha)), n / dias[origem, linha]
        if lojas > limites["paradas_por_rota"]:
            yield f"{origem} → {linha}: {lojas} paradas"
        if por_dia > (1 if lojas > 1 else limites["veiculos_por_entrega"]):
            yield f"{origem} → {linha}: {por_dia:.0f} veículos por dia"


def _troncos(inst: Instancia, plano: Plano) -> Iterator[str]:
    """Do CD ao hub, as saídas mínimas por semana, também para as barras longas."""
    minimo = inst.cfg["servico"]["frequencia_transferencia"]
    longas = [f.id for f in inst.familias.values() if f.longo]
    cargas = plano.cargas[e_hub(plano.cargas["destino"])]
    leva_longa = set(cargas[cargas["familia"].isin(longas)].groupby(POR).groups)
    for trecho, v in plano.viagens[e_hub(plano.viagens["linha"])].groupby(POR):
        longos = v[v["veiculo"].map(lambda x: inst.veiculos[x].longo)]
        if v["por_semana"].sum() < minimo:
            yield f"{' → '.join(trecho)}: menos de {minimo} saídas por semana"
        if trecho in leva_longa and longos["por_semana"].sum() < minimo:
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
    for nome, vv, cc in (("", v, c), (" de barras longas", v[v["longo"]], c[c["longo"]])):
        sobra = (
            vv.groupby(POR)[["t", "m3"]]
            .sum()
            .sub(cc.groupby(POR)[["t", "m3"]].sum(), fill_value=0.0)
        )
        for trecho in sobra.index[(sobra < -FOLGA).any(axis=1)]:
            yield f"{' → '.join(trecho)}: a carga{nome} não cabe nas viagens"


def _hubs(inst: Instancia, plano: Plano) -> Iterator[str]:
    c = plano.cargas
    entra = c[e_hub(c["destino"])].groupby(["destino", "familia"])["peso_t"].sum()
    sai = c[e_hub(c["origem"])].groupby(["origem", "familia"])["peso_t"].sum()
    for (hub, familia), t in entra.sub(sai, fill_value=0.0).items():
        if abs(t) > FOLGA:
            yield f"{hub}: entram {t:+.2f} t de {familia} a mais do que saem"
    for hub, t in entra.groupby(level=0).sum().items():
        if hub not in plano.hubs:
            yield f"{hub} recebe carga sem estar aberto"
        if t > inst.cfg["limites"]["capacidade_hub_t"] + FOLGA:
            yield f"{hub} passa da capacidade: {t:.0f} t"


def _cds(inst: Instancia, plano: Plano) -> Iterator[str]:
    sai = plano.cargas[~e_hub(plano.cargas["origem"])].groupby("origem")["peso_t"].sum()
    for cd, t in sai.items():
        if t > inst.capacidade_cd[cd] + FOLGA:
            yield f"{cd} passa da capacidade: {t:.0f} t"


def _frota(inst: Instancia, plano: Plano) -> Iterator[str]:
    v = plano.viagens
    ciclo = [inst.ciclo(a, linha) for a, linha in zip(v["origem"], v["linha"], strict=True)]
    usados = (v["por_semana"] * ciclo).groupby(v["veiculo"]).sum()
    usados /= inst.cfg["limites"]["dias_por_semana"]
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
