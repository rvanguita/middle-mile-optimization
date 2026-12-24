"""O modelo integrado contra outra formulação e contra a enumeração de todas as rotas."""

from __future__ import annotations

import os
import platform
import subprocess
import sys
from ast import literal_eval
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations, permutations, product
from multiprocessing import get_context

import numpy as np
import pyomo.environ as pyo
import pytest

from conftest import RAIZ
from malha import INSTRUCOES_DESLIGADAS
from malha.conferidor import conferir
from malha.config import carregar
from malha.dominio import espera_dias, montar
from malha.modelos.colunas import otimizar_com_rotas, relaxar
from malha.modelos.diretas import malha_de_hoje
from malha.modelos.malha import ModeloDaMalha, otimizar
from malha.modelos.padroes import Frotas, rota
from malha.modelos.solver import resolver
from malha.plano import medir

EXATO = {"gap": 0.0}


def _formulacao_direta(inst, prazo_medio: float) -> float:
    """O mesmo problema com uma loja por viagem, decidindo as viagens de cada trecho.

    Não usa padrões: família, frequência e veículos de cada trecho são variáveis soltas.
    """
    servico, limites, custos = (inst.cfg[s] for s in ("servico", "limites", "custos"))
    uso, dias = servico["ocupacao_de_projeto"], servico["frequencias"]
    K, d = inst.familias, inst.demanda
    origens = [*inst.cds, *inst.hubs]
    tem = {o: inst.estoque.get(o, tuple(K)) for o in origens}
    entregas = [
        (o, i)
        for o, i in product(origens, inst.lojas)
        if o in inst.cds or inst.km(o, i) <= limites["raio_do_hub_km"]
    ]
    troncos = list(product(inst.cds, inst.hubs))
    m = pyo.ConcreteModel("direta")
    m.leva = pyo.Var(
        [(o, i, k, f) for o, i in entregas for k in tem[o] for f in dias], domain=pyo.Binary
    )
    m.grade = pyo.Var([(o, i, f) for o, i in entregas for f in dias], domain=pyo.Binary)
    m.por_dia = pyo.Var(
        [(o, i, f, v.id) for o, i in entregas for f in dias for v in inst.de_loja],
        domain=pyo.NonNegativeIntegers,
    )
    m.abre = pyo.Var(inst.hubs, domain=pyo.Binary)
    m.liga = pyo.Var(troncos, domain=pyo.Binary)
    m.fluxo = pyo.Var([(c, h, k) for c, h in troncos for k in tem[c]], domain=pyo.NonNegativeReals)
    m.viagens = pyo.Var(
        [(c, h, v) for c, h in troncos for v in inst.veiculos], domain=pyo.NonNegativeIntegers
    )
    m.r = pyo.ConstraintList()
    for i, k in product(inst.lojas, K):
        m.r.add(
            sum(m.leva[o, i, k, f] for o, j in entregas if j == i and k in tem[o] for f in dias)
            == 1
        )
    for i in inst.lojas:
        m.r.add(sum(m.grade[h, i, f] for h in inst.hubs for f in dias if (h, i) in entregas) <= 1)
    for o, i in entregas:
        m.r.add(sum(m.grade[o, i, f] for f in dias) <= (m.abre[o] if o in inst.hubs else 1))
        for f in dias:
            v_dia = {v: m.por_dia[o, i, f, v.id] for v in inst.de_loja}
            peso = sum(d.at[i, k] * m.leva[o, i, k, f] for k in tem[o])
            volume = sum(d.at[i, k] * K[k].m3_por_t * m.leva[o, i, k, f] for k in tem[o])
            m.r.add(peso <= f * uso * sum(v.carga_t * n for v, n in v_dia.items()))
            m.r.add(volume <= f * uso * sum(v.volume_m3 * n for v, n in v_dia.items()))
            m.r.add(sum(v_dia.values()) <= limites["veiculos_por_entrega"] * m.grade[o, i, f])
            for k in tem[o]:
                m.r.add(m.leva[o, i, k, f] <= m.grade[o, i, f])
    for h, k in product(inst.hubs, K):
        sai = sum(d.at[i, k] * m.leva[o, i, k, f] for o, i in entregas if o == h for f in dias)
        m.r.add(sum(m.fluxo[c, h, k] for c in inst.cds if k in tem[c]) == sai)
    for h in inst.hubs:
        entra = sum(m.fluxo[c, h, k] for c in inst.cds for k in tem[c])
        m.r.add(entra <= limites["capacidade_hub_t"] * m.abre[h])
    for c, h in troncos:
        n = {v: m.viagens[c, h, v.id] for v in inst.veiculos.values()}
        peso = sum(m.fluxo[c, h, k] for k in tem[c])
        m.r.add(peso <= limites["capacidade_hub_t"] * m.liga[c, h])
        m.r.add(sum(n.values()) >= servico["frequencia_transferencia"] * m.liga[c, h])
        m.r.add(peso <= uso * sum(v.carga_t * x for v, x in n.items()))
        volume = sum(K[k].m3_por_t * m.fluxo[c, h, k] for k in tem[c])
        m.r.add(volume <= uso * sum(v.volume_m3 * x for v, x in n.items()))
    for c in inst.cds:
        direto = sum(d.at[i, k] * m.leva[o, i, k, f] for o, i, k, f in m.leva if o == c)
        ao_hub = sum(m.fluxo[x] for x in m.fluxo if x[0] == c)
        m.r.add(direto + ao_hub <= inst.capacidade_cd[c])
    espera = sum(
        d.at[i, k] * (espera_dias(f) + inst.transito(o, i)) * x
        for (o, i, k, f), x in m.leva.items()
    ) + sum(inst.prazo_ate_o_hub(c, h) * x for (c, h, _), x in m.fluxo.items())
    m.r.add(espera <= prazo_medio * float(d.to_numpy().sum()))
    m.custo = pyo.Objective(
        expr=sum(
            f * inst.custo(o, i, inst.veiculos[v]) * n for (o, i, f, v), n in m.por_dia.items()
        )
        + sum(inst.custo(c, h, inst.veiculos[v]) * n for (c, h, v), n in m.viagens.items())
        + sum(custos["hub_fixo_semana"] * m.abre[h] for h in inst.hubs)
        + sum(
            custos["hub_manuseio_t"] * d.at[i, k] * x
            for (o, i, k, _), x in m.leva.items()
            if o in inst.hubs
        )
    )
    return resolver(m, gap=0.0, segundos=60).custo


@pytest.mark.parametrize("folga", [0.0, 0.3, 2.0])
def test_padroes_dao_o_otimo_da_formulacao_direta(miniatura, folga):
    prazo = medir(miniatura, malha_de_hoje(miniatura))["prazo_medio"] + folga
    plano = otimizar(miniatura, "padroes", {"prazo_medio": prazo, "opcoes": EXATO})
    assert conferir(miniatura, plano) == []
    assert plano.solucao["custo"] == pytest.approx(_formulacao_direta(miniatura, prazo), rel=1e-6)


def _todas_as_rotas(modelo: ModeloDaMalha) -> list:
    """Os padrões de duas e três lojas que cabem, no veículo mais barato que os leva."""
    inst = modelo.inst
    uso, familias = inst.cfg["servico"]["ocupacao_de_projeto"], inst.familias
    achadas = []
    for origem in [*inst.cds, *modelo.hubs]:
        do_lugar = inst.estoque.get(origem, tuple(familias))
        conjuntos = [c for n in range(1, len(do_lugar) + 1) for c in combinations(do_lugar, n)]
        lojas = [i for i in inst.lojas if modelo.alcanca(origem, i)]
        for n, f in product((2, 3), inst.cfg["servico"]["frequencias"]):
            for ordem in permutations(lojas, n):
                atrasos = inst.atrasos(origem, "+".join(ordem))
                for levas in product(conjuntos, repeat=n):
                    folgas = [
                        modelo.folga_do_prazo(origem, i, ks, f)
                        for i, ks in zip(ordem, levas, strict=True)
                    ]
                    if any(a > x or x < 0 for a, x in zip(atrasos, folgas, strict=True)):
                        continue
                    itens = [
                        (inst.demanda.at[i, k], familias[k])
                        for i, ks in zip(ordem, levas, strict=True)
                        for k in ks
                    ]
                    peso = sum(t for t, _ in itens) / f
                    volume = sum(t * k.m3_por_t for t, k in itens) / f
                    servem = [
                        v
                        for v, x in enumerate(inst.de_loja)
                        if peso <= uso * x.carga_t and volume <= uso * x.volume_m3
                        if x.longo or not any(k.longo for _, k in itens)
                    ]
                    if servem:
                        opcoes = [
                            rota(inst, origem, list(zip(ordem, levas, strict=True)), f, v)
                            for v in servem
                        ]
                        achadas.append(min(opcoes, key=lambda p: p.frete))
    return achadas


@pytest.mark.parametrize(
    ("demanda", "custo_do_hub", "folga", "parada_extra", "rotas_de"),
    [(1.0, 4000, 0.5, 0.5, "cd_"), (0.4, 500, 4.0, 0.5, "hub_"), (0.4, 4000, 1.0, 1.0, "cd_")],
    ids=["rotas do CD", "rotas do hub", "parada cara"],
)
def test_geracao_de_colunas_acha_o_que_a_enumeracao_acha(
    miniatura, demanda, custo_do_hub, folga, parada_extra, rotas_de
):
    inst = miniatura.com_config(
        custos={"hub_fixo_semana": custo_do_hub, "parada_extra": parada_extra}
    )
    inst = inst.com_demanda(inst.demanda * demanda)
    prazo = medir(inst, malha_de_hoje(inst))["prazo_medio"] + folga
    parcial = ModeloDaMalha(inst)
    todas = _todas_as_rotas(parcial)
    completo = ModeloDaMalha(inst, padroes=[*parcial.padroes, *todas])
    otimo = completo.resolver("enumeracao", prazo_medio=prazo, opcoes=EXATO)
    assert conferir(inst, otimo) == []

    # O modelo linear com as rotas geradas vale o mesmo que com todas elas.
    parcial.preparar(prazo_medio=prazo)
    gerado = relaxar(parcial)
    completo.preparar(prazo_medio=prazo)
    enumerado = relaxar(completo)
    assert enumerado.rotas == 0
    assert gerado.rotas < len(todas)
    assert gerado.limite == pytest.approx(enumerado.limite, abs=20)

    achado = otimizar_com_rotas(inst, "gerado", {"prazo_medio": prazo})
    assert conferir(inst, achado) == []
    assert achado.solucao["limite"] <= otimo.solucao["custo"] + 1e-6
    assert otimo.solucao["custo"] <= achado.solucao["custo"] + 1e-6
    assert achado.solucao["custo"] <= otimo.solucao["custo"] * 1.01
    # O caso só prova alguma coisa se a melhor malha tiver mesmo rotas saindo dali.
    de_varias = otimo.viagens[otimo.viagens["linha"].str.contains("+", regex=False)]
    assert de_varias["origem"].str.startswith(rotas_de).any()


@pytest.mark.skipif(platform.machine() != "x86_64", reason="os nomes são do x86")
def test_o_numpy_so_usa_as_instrucoes_dos_resultados_publicados():
    """Num processo novo e sem a variável, para ver o que o pacote sozinho deixa ligado.

    Uma versão do NumPy com outras instruções também falha aqui: é preciso desligá-las.
    """
    codigo = "import malha, numpy; print(numpy.show_config(mode='dicts')['SIMD Extensions'])"
    ambiente = {k: v for k, v in os.environ.items() if k != "NPY_DISABLE_CPU_FEATURES"}
    saida = subprocess.run(
        [sys.executable, "-c", codigo], env=ambiente, check=True, capture_output=True, text=True
    ).stdout
    simd = literal_eval(saida)
    assert simd["found"] == ["X86_V3"]  # AVX2
    assert set(simd["not found"]) == set(INSTRUCOES_DESLIGADAS.split())


def _capacidade_das_frotas() -> bytes:
    return Frotas(montar(carregar(RAIZ))).peso.tobytes()


def test_a_blas_nao_muda_as_frotas(monkeypatch):
    """Ela também escolhe as instruções ao abrir, então outro processador é outro processo."""
    monkeypatch.setenv("OPENBLAS_CORETYPE", "Nehalem")
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as antigo:
        assert antigo.submit(_capacidade_das_frotas).result() == _capacidade_das_frotas()


def test_afrouxar_nunca_encarece(reduzida):
    """Prazo mais folgado, mais lojas por viagem ou mais hubs candidatos: o custo só cai."""
    prazo = medir(reduzida, malha_de_hoje(reduzida))["prazo_medio"]
    exato = {"opcoes": {"gap": 1e-4}}
    apertado, folgado = (
        otimizar(reduzida, "x", {"prazo_medio": t, "hubs": [], **exato})
        for t in (prazo, prazo + 0.5)
    )
    assert folgado.solucao["custo"] <= apertado.solucao["custo"] * (1 + 1e-4)
    com_rotas = otimizar_com_rotas(reduzida, "x", {"prazo_medio": prazo, "hubs": []})
    com_hubs = otimizar_com_rotas(reduzida, "x", {"prazo_medio": prazo})
    assert com_rotas.solucao["custo"] <= apertado.solucao["custo"]
    assert com_hubs.solucao["custo"] <= com_rotas.solucao["custo"] + 1e-6
    assert np.isclose(com_hubs.solucao["custo_sem_hub"], com_rotas.solucao["custo"])
