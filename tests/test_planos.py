"""O conferidor, o roteirizador aplicado a um plano e a simulação."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from malha.cenarios.replicas import parada_no_meio
from malha.cenarios.simulador import Simulacao, medir_simulacao, sortear_pedidos, tabelas
from malha.conferidor import conferir
from malha.modelos.colunas import otimizar_com_rotas
from malha.modelos.diretas import malha_de_hoje, veiculo_certo
from malha.modelos.malha import otimizar
from malha.modelos.rotas import roteirizar
from malha.plano import Plano, linhas, medir

NOMES = ("hoje", "veiculo_certo", "hubs", "rotas", "hubs_e_rotas")


@pytest.fixture(scope="module")
def planos(reduzida) -> dict[str, Plano]:
    """Uma malha de cada tipo. A última abre hubs à força, para ter rota saindo deles."""
    hoje = malha_de_hoje(reduzida)
    prazo = {"prazo_medio": medir(reduzida, hoje)["prazo_medio"]}
    abertos = ["hub_ribeirao_preto", "hub_londrina"]
    return {
        "hoje": hoje,
        "veiculo_certo": veiculo_certo(reduzida),
        "hubs": otimizar(reduzida, "hubs", prazo),
        "rotas": otimizar_com_rotas(reduzida, "rotas", prazo | {"hubs": []}),
        "hubs_e_rotas": otimizar_com_rotas(
            reduzida, "hubs_e_rotas", {"hubs": abertos, "abertos": abertos}
        ),
    }


@pytest.mark.parametrize("nome", NOMES)
def test_planos_passam_no_conferidor(reduzida, planos, nome):
    assert conferir(reduzida, planos[nome]) == []


def test_os_planos_de_teste_cobrem_os_casos_dificeis(planos):
    juntas = planos["hubs_e_rotas"].viagens
    juntas = juntas[juntas["linha"].str.contains("+", regex=False)]
    assert planos["hubs"].hubs
    assert juntas["origem"].str.startswith("hub_").any()
    assert planos["rotas"].viagens["linha"].str.contains("+", regex=False).any()


def _com(plano: Plano, **tabelas) -> Plano:
    return replace(
        plano, **{nome: muda(getattr(plano, nome).copy()) for nome, muda in tabelas.items()}
    )


def _trocar(tabela, linha, **valores):
    for coluna, valor in valores.items():
        tabela.loc[linha, coluna] = valor
    return tabela


def _a_primeira(tabela, coluna: str, comeco: str) -> int:
    return tabela.index[tabela[coluna].str.startswith(comeco)][0]


ESTRAGOS = {
    "carga que some": ("rotas", "recebe", lambda p: _com(p, cargas=lambda c: c.iloc[1:])),
    "carga em dobro": (
        "hoje",
        "não cabe",
        lambda p: _com(p, cargas=lambda c: c.assign(peso_t=2 * c["peso_t"])),
    ),
    "viagens pela metade": (
        "rotas",
        "não cabe",
        lambda p: _com(p, viagens=lambda v: v.assign(por_semana=v["por_semana"] // 2)),
    ),
    "CD sem o produto": (
        "hoje",
        "não tem",
        lambda p: _com(p, cargas=lambda c: _trocar(c, 0, origem="cd_simoes_filho", familia="aco")),
    ),
    "veículo a mais em um dia só": (
        "hoje",
        "não vai em todos os dias",
        lambda p: _com(p, viagens=lambda v: _trocar(v, 0, por_semana=3)),
    ),
    "rodotrem na porta da loja": (
        "hoje",
        "não entra em loja",
        lambda p: _com(p, viagens=lambda v: _trocar(v, 0, veiculo="rodotrem")),
    ),
    "dois veículos na mesma rota": (
        "rotas",
        "veículos por dia",
        lambda p: _com(
            p,
            viagens=lambda v: v.assign(
                por_semana=v["por_semana"].where(
                    ~v["linha"].str.contains("+", regex=False), 2 * v["por_semana"]
                )
            ),
        ),
    ),
    "loja fora da rota que leva a carga dela": (
        "rotas",
        "não passa lá",
        lambda p: _com(p, cargas=lambda c: c.assign(linha=c["linha"].str.split("+").str[0])),
    ),
    "hub que não abriu": ("hubs", "sem estar aberto", lambda p: replace(p, hubs=[])),
    "hub que entrega mais do que recebe": (
        "hubs",
        "a mais do que saem",
        lambda p: _com(
            p,
            cargas=lambda c: _trocar(
                c, i := _a_primeira(c, "destino", "hub_"), peso_t=c.at[i, "peso_t"] / 2
            ),
        ),
    ),
    "tronco com poucas saídas": (
        "hubs",
        "saídas por semana",
        lambda p: _com(
            p,
            viagens=lambda v: v[~v.duplicated(["origem", "linha"])].assign(
                por_semana=lambda x: x["por_semana"].where(x["linha"].str.startswith("loja_"), 1)
            ),
        ),
    ),
    "carga sem viagem": (
        "hoje",
        "não está em viagens",
        lambda p: _com(p, viagens=lambda v: v.iloc[1:]),
    ),
    "custo que não é o das viagens": (
        "rotas",
        "o modelo diz",
        lambda p: replace(p, solucao=p.solucao | {"custo": p.solucao["custo"] * 0.99}),
    ),
}


@pytest.mark.parametrize("estrago", ESTRAGOS)
def test_conferidor_reprova_plano_estragado(reduzida, planos, estrago):
    nome, frase, estragar = ESTRAGOS[estrago]
    problemas = conferir(reduzida, estragar(planos[nome]))
    assert any(frase in p for p in problemas), problemas


def test_conferidor_reprova_quem_passa_dos_limites(reduzida, planos):
    """Os mesmos planos, com a operação mais apertada."""
    apertos = {
        "passa da capacidade": ("hoje", {"cds": {"cajamar": {"capacidade_t": 10}}}),
        "paradas": ("rotas", {"limites": {"paradas_por_rota": 1}}),
        "em ": ("hoje", {"servico": {"prazo_maximo_dias": 2}}),
        "e há 0": ("hoje", {"limites": {"frota": {"carreta_5": 0}}}),
        "longe demais": ("hubs", {"limites": {"raio_do_hub_km": 50}}),
        "hub_": ("hubs", {"limites": {"capacidade_hub_t": 10}}),
    }
    for frase, (nome, troca) in apertos.items():
        problemas = conferir(reduzida.com_config(**troca), replace(planos[nome], solucao={}))
        assert any(frase in p for p in problemas), (frase, problemas)


@pytest.mark.parametrize("nome", ["veiculo_certo", "hubs", "rotas", "hubs_e_rotas"])
def test_roteirizar_mantem_as_entregas_e_nao_encarece(reduzida, planos, nome):
    antes, depois = planos[nome], roteirizar(reduzida, planos[nome], iteracoes=300)
    assert conferir(reduzida, depois) == []
    assert medir(reduzida, depois)["custo"] <= medir(reduzida, antes)["custo"] * (1 + 1e-6)
    chave = ["origem", "destino", "familia"]
    a, d = (p.cargas.groupby(chave)["peso_t"].sum() for p in (antes, depois))
    assert np.allclose(a, d.reindex(a.index))
    assert linhas(reduzida, depois)["paradas"].max() <= reduzida.cfg["limites"]["paradas_por_rota"]


@pytest.mark.parametrize("nome", NOMES)
def test_sem_acaso_a_simulacao_repete_o_plano(reduzida, planos, nome):
    plano, semanas = planos[nome], 20
    pedidos = sortear_pedidos(reduzida, semanas, None)
    registro = Simulacao(reduzida, plano, pedidos, semanas).rodar()
    simulado = medir_simulacao(reduzida, plano, pedidos, registro, 28, 28 + 84)
    previsto = medir(reduzida, plano)
    # Com hub, a carga que entra num dia sai no seguinte, e a janela corta algumas viagens.
    assert simulado["custo"] == pytest.approx(previsto["custo"], rel=0.005 if plano.hubs else 1e-9)
    assert simulado["toneladas"] == pytest.approx(previsto["toneladas"], rel=1e-9)
    assert simulado["prazo_medio"] == pytest.approx(previsto["prazo_medio"], abs=0.1)
    assert simulado["avulsas"] == 0


def test_a_simulacao_conta_as_semanas_acima_da_capacidade(reduzida, planos):
    """Sem acaso, toda semana é igual: com 1% de sobra o CD nunca passa; com 1% a menos, sempre."""
    plano, semanas = planos["hoje"], 12
    pedidos = sortear_pedidos(reduzida, semanas, None)
    registro = Simulacao(reduzida, plano, pedidos, semanas).rodar()
    carga = plano.cargas.groupby("origem")["peso_t"].sum()
    for vezes, esperado in ((1.01, 0.0), (0.99, 1.0)):
        cds = {cd.removeprefix("cd_"): {"capacidade_t": vezes * t} for cd, t in carga.items()}
        inst = reduzida.com_config(cds=cds)
        medidas = medir_simulacao(inst, plano, pedidos, registro, 28, 70)
        assert {cd: medidas[f"acima_{cd}"] for cd in carga.index} == dict.fromkeys(
            carga.index, esperado
        )


@pytest.mark.parametrize("nome", ["rotas", "hubs", "hubs_e_rotas"])
def test_a_simulacao_entrega_tudo_uma_vez(reduzida, planos, nome):
    """Com acaso, nenhum pedido some nem chega em dobro, nem com um hub parado por uma semana."""
    plano, semanas = planos[nome], 14
    parada = parada_no_meio(reduzida, plano.hubs[0]) if plano.hubs else None
    pedidos = sortear_pedidos(reduzida, semanas, np.random.default_rng(1))
    simulacao = Simulacao(
        reduzida, plano, pedidos, semanas, np.random.default_rng(2), parada=parada
    )
    viagens, remessas = tabelas(reduzida, pedidos, simulacao.rodar())
    na_loja = viagens["destino"].str.startswith("loja_").to_numpy()[remessas["viagem"]]
    entregue = remessas[na_loja].groupby("pedido")["unidades"].sum().reindex(pedidos.index)
    # As últimas semanas só esvaziam as filas: os pedidos delas podem não sair.
    antigos = pedidos["criado"] < 7 * (semanas - 4)
    assert np.allclose(entregue[antigos], pedidos["unidades"][antigos])
    assert (entregue.fillna(0) <= pedidos["unidades"] + 1e-6).all()
    for capacidade, medida in (("carga_t", "peso_t"), ("volume_m3", "volume_m3")):
        cabe = viagens["veiculo"].map(lambda v, c=capacidade: getattr(reduzida.veiculos[v], c))
        assert (viagens[medida] <= cabe + 1e-6).all()
    assert (remessas["chegada"] > viagens["saida"].to_numpy()[remessas["viagem"]]).all()
