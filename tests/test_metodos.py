"""Cada método num caso de resposta conhecida: publicada, ou achada por força bruta."""

from __future__ import annotations

from collections import Counter
from functools import cache
from itertools import combinations, permutations, product

import numpy as np
import pytest

from malha.dominio import SEPARADOR
from malha.modelos.cargas import Item, cabem, exato, heuristica, limite_inferior
from malha.modelos.hubs import benders, direto, ler_orlib, otimos_orlib
from malha.modelos.padroes import Frotas, gerar
from malha.modelos.rotas import Entrega, distancia_total, rotear
from malha.modelos.transporte import EXEMPLO_PT, OTIMO_PT, resolver


def test_transporte_reproduz_o_exemplo_pt():
    r = resolver(*EXEMPLO_PT)
    assert r.custo == pytest.approx(OTIMO_PT)
    # O preço-sombra é o que se paga por uma carga a mais: a demanda extra de Rapid City.
    oferta, demanda, custo = EXEMPLO_PT
    com_sobra = {**oferta, "Eugene": oferta["Eugene"] + 1}
    antes = resolver(com_sobra, demanda, custo)
    depois = resolver(com_sobra, {**demanda, "Rapid City": demanda["Rapid City"] + 1}, custo)
    assert depois.custo - antes.custo == pytest.approx(antes.preco_da_demanda["Rapid City"])


# As 37 rodam na etapa `hubs`. Aqui, uma de cada tamanho.
@pytest.mark.parametrize("instancia", ["cap41", "cap64", "cap71", "cap94", "cap104", "cap131"])
def test_hubs_acham_o_otimo_publicado(cfg, instancia):
    pasta = cfg.referencia / "orlib"
    p, publicado = (
        ler_orlib(pasta / f"{instancia}.txt"),
        otimos_orlib(pasta / "capopt.txt")[instancia],
    )
    assert direto(p).custo == pytest.approx(publicado, abs=0.01)
    assert benders(p).custo == pytest.approx(publicado, abs=0.01)


def test_rotas_chegam_ao_otimo_da_cmt1(cfg):
    assert distancia_total(cfg.referencia / "orlib" / "vrpnc1.txt", 3000) == pytest.approx(
        524.61, abs=0.01
    )


def _empacotar_na_forca_bruta(itens, frete):
    """O menor frete, tentando todas as formas de encher cada veículo."""
    familias = [i.familia for i in itens]

    @cache
    def resto(faltam):
        if not any(faltam):
            return 0.0
        melhor = np.inf
        for v, custo in frete.items():
            for leva in product(*(range(n + 1) for n in faltam)):
                peso = sum(n * f.peso_t for n, f in zip(leva, familias, strict=True))
                volume = sum(n * f.volume_m3 for n, f in zip(leva, familias, strict=True))
                longo = any(n and f.longo for n, f in zip(leva, familias, strict=True))
                cabe = peso <= v.carga_t + 1e-9 and volume <= v.volume_m3 + 1e-9
                if any(leva) and cabe and (v.longo or not longo):
                    sobra = tuple(a - b for a, b in zip(faltam, leva, strict=True))
                    melhor = min(melhor, custo + resto(sobra))
        return melhor

    return resto(tuple(i.quantidade for i in itens))


@pytest.mark.parametrize("semente", range(8))
def test_empacotamento_exato_e_o_da_forca_bruta(reduzida, semente):
    sorteio = np.random.default_rng(semente)
    familias = list(reduzida.familias.values())
    quais = sorteio.choice(len(familias), size=3, replace=False)
    # Unidades grandes, para poucas encherem um veículo.
    itens = [
        Item(type(f)(f.id, f.nome, f.unidade, 5 * f.peso_t, 5 * f.volume_m3, 0, f.longo), int(n))
        for f, n in zip((familias[k] for k in quais), sorteio.integers(1, 7, 3), strict=True)
    ]
    cd, loja = reduzida.cds[semente % 4], reduzida.lojas[semente]
    frete = {v: reduzida.custo(cd, loja, v) for v in reduzida.de_loja}
    certo = _empacotar_na_forca_bruta(itens, frete)
    achado, rapida = exato(itens, frete), heuristica(itens, frete)
    assert sum(frete[c.veiculo] for c in achado) == pytest.approx(certo)
    assert sum(frete[c.veiculo] for c in rapida) >= certo - 1e-6
    assert limite_inferior(itens, frete) <= certo + 1e-6
    # A frota do ótimo leva tudo, e sem um dos veículos dela, não.
    frota = Counter(c.veiculo for c in achado)
    assert cabem(itens, frota)
    if sum(frota.values()) > 1:
        assert not cabem(itens, frota - Counter([min(frota, key=lambda v: v.carga_t)]))


@pytest.mark.parametrize("semente", range(6))
def test_padrao_usa_a_frota_mais_barata(reduzida, semente):
    """`Frotas` descarta combinações por dominância; aqui todas são testadas."""
    sorteio = np.random.default_rng(semente)
    inst = reduzida.com_demanda(reduzida.demanda * sorteio.uniform(0.2, 2.0))
    loja, origem = inst.lojas[semente], inst.hubs[semente % len(inst.hubs)]
    familias, frequencias = tuple(inst.familias), (2, 3, 5)
    tipos, uso = inst.de_loja, inst.cfg["servico"]["ocupacao_de_projeto"]
    contagens = [c for c in product(range(5), repeat=len(tipos)) if 1 <= sum(c) <= 4]

    def mais_barata(grupo, f):
        cargas = [(grupo, tipos), ([k for k in grupo if inst.familias[k].longo], None)]
        custos = []
        for c in contagens:
            serve = True
            for quais, _ in cargas:
                longa = quais is not grupo
                frota = [(v, n) for v, n in zip(tipos, c, strict=True) if v.longo or not longa]
                peso = sum(inst.demanda.at[loja, k] for k in quais) / f
                volume = sum(inst.demanda.at[loja, k] * inst.familias[k].m3_por_t for k in quais)
                serve &= peso <= uso * sum(v.carga_t * n for v, n in frota) + 1e-9
                serve &= volume / f <= uso * sum(v.volume_m3 * n for v, n in frota) + 1e-9
            if serve:
                custos.append(
                    f * sum(n * inst.custo(origem, loja, v) for v, n in zip(tipos, c, strict=True))
                )
        return min(custos, default=np.inf)

    padroes = {
        (p.familias[0], p.frequencia): p.frete
        for p in gerar(inst, Frotas(inst), origem, loja, familias, frequencias)
    }
    assert padroes
    for n in range(1, len(familias) + 1):
        for grupo in combinations(familias, n):
            for f in frequencias:
                certo = mais_barata(grupo, f)
                if (grupo, f) in padroes:
                    assert padroes[grupo, f] == pytest.approx(certo)
                else:  # não existe, ou uma frequência maior custa o mesmo ou menos
                    maiores = [padroes.get((grupo, g), np.inf) for g in frequencias if g > f]
                    assert certo >= min(maiores, default=np.inf) - 1e-6


@pytest.mark.parametrize("parada_extra", [0.5, 1.0])
def test_roteirizador_acha_as_rotas_mais_baratas(reduzida, parada_extra):
    """Contra todas as divisões de sete lojas em viagens de até três paradas."""
    inst = reduzida.com_config(custos={"parada_extra": parada_extra})
    origem = "hub_ribeirao_preto"
    uso = inst.cfg["servico"]["ocupacao_de_projeto"]
    lojas = inst.lojas[:7]
    sorteio = np.random.default_rng(3)
    entregas = {
        i: Entrega(i, *(float(x) for x in (p, p * 1.6, p * 0.2 * (n % 3 == 0))))
        for n, (i, p) in enumerate(zip(lojas, sorteio.uniform(4, 16, len(lojas)), strict=True))
    }

    @cache
    def viagem(grupo):
        peso, volume, longo = (
            sum(getattr(entregas[i], m) for i in grupo) for m in ("peso_t", "volume_m3", "longo_t")
        )
        return min(
            (
                inst.custo(origem, SEPARADOR.join(ordem), v)
                for v in inst.de_loja
                if peso <= uso * v.carga_t and volume <= uso * v.volume_m3
                if v.longo or not longo
                for ordem in permutations(grupo)
            ),
            default=np.inf,
        )

    @cache
    def melhor(faltam):
        if not faltam:
            return 0.0
        primeira, *outras = faltam
        return min(
            viagem((primeira, *juntas)) + melhor(tuple(i for i in outras if i not in juntas))
            for n in range(3)
            for juntas in combinations(outras, n)
        )

    rotas = rotear(inst, origem, list(entregas.values()), iteracoes=1000)
    custo = sum(inst.custo(origem, linha, inst.veiculos[v]) for linha, v in rotas)
    assert custo == pytest.approx(melhor(tuple(lojas)), rel=1e-5)
    assert any(SEPARADOR in linha for linha, _ in rotas)
