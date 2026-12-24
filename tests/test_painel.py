"""O painel: as abas abrem sem erro, e cada controle mostra o que está em `data/resultados/`."""

from __future__ import annotations

import shutil

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from conftest import RAIZ
from malha.etapas.comum import ler, ler_plano
from malha.relatorio import estilo as e

CODIGO = RAIZ / "src" / "malha" / "relatorio" / "painel.py"
ABAS = ["Resumo", "Mapa", "Prazo", "Hubs", "Sensibilidade", "Dia a dia"]
CASOS = ["normal", "demanda_acima", "veiculo_falta", "estrada_incerta"]


@pytest.fixture
def painel(monkeypatch) -> AppTest:
    monkeypatch.setenv("MALHA_RAIZ", str(RAIZ))
    return _rodar(AppTest.from_file(CODIGO, default_timeout=60))


def _rodar(painel: AppTest) -> AppTest:
    painel.run()
    assert [x.value for x in (*painel.exception, *painel.error)] == []
    return painel


def _escolher(painel: AppTest, controle: str, valor: str) -> None:
    [botoes] = [x for x in painel.segmented_control if x.label == controle]
    botoes.set_value(valor)
    _rodar(painel)


def _tabela(painel: AppTest, aba: str) -> pd.DataFrame:
    return painel.tabs[ABAS.index(aba)].dataframe[0].value


def test_toda_aba_tem_grafico_e_tabela(painel):
    assert [aba.label for aba in painel.tabs] == ABAS
    for aba in painel.tabs:
        assert aba.get("plotly_chart"), aba.label
        assert not aba.dataframe[0].value.empty, aba.label


def test_os_numeros_do_topo_sao_os_da_proposta(cfg, painel):
    nova = ler(cfg, "malha")["planos"]["completa"]
    esperado = {
        "Custo por semana": e.milhoes(nova["custo"]),
        "Prazo médio no plano": e.dias(nova["prazo_medio"]),
        "Ocupação dos veículos": e.porcento(nova["ocupacao"]),
        "Viagens por semana": e.numero(nova["viagens"]),
    }
    assert {m.label: m.value for m in painel.metric} == esperado


@pytest.mark.parametrize("malha", e.PASSOS)
def test_o_mapa_lista_as_linhas_da_malha_escolhida(cfg, painel, malha):
    _escolher(painel, "Malha", malha)
    plano = ler_plano(cfg, malha)
    assert len(_tabela(painel, "Mapa")) == len(plano.frequencia)
    # Uma origem por vez, as linhas são as mesmas.
    por_origem = plano.frequencia.groupby("origem").size()
    assert len(painel.selectbox[0].options) == 1 + len(por_origem)
    for origem, linhas in por_origem.items():
        painel.selectbox[0].set_value(origem)
        _rodar(painel)
        assert len(_tabela(painel, "Mapa")) == linhas, origem


@pytest.mark.parametrize("caso", CASOS)
def test_o_dia_a_dia_mostra_as_medias_do_caso_escolhido(cfg, painel, caso):
    _escolher(painel, "Caso", caso)
    simulado = ler(cfg, "cenarios")["simulacao"]["casos"][caso]
    tabela = _tabela(painel, "Dia a dia").set_index("Malha")
    assert set(tabela.index) == {e.PLANOS[p] for p in simulado}
    for plano, m in simulado.items():
        linha = tabela.loc[e.PLANOS[plano]]
        assert linha["Custo (R$)"] == pytest.approx(m["custo"]["media"])
        assert linha["OTIF (%)"] == pytest.approx(100 * m["otif"]["media"])


def test_os_casos_do_painel_sao_os_simulados(cfg):
    assert ["normal", *ler(cfg, "cenarios")["simulacao"]["nomes"]] == CASOS


def test_sem_resultados_o_painel_diz_o_que_rodar(monkeypatch, tmp_path):
    shutil.copy(RAIZ / "config.yaml", tmp_path)
    monkeypatch.setenv("MALHA_RAIZ", str(tmp_path))
    st.cache_resource.clear()  # senão valem os resultados que outro teste já abriu
    painel = AppTest.from_file(CODIGO, default_timeout=60).run()
    st.cache_resource.clear()
    assert not painel.exception
    assert "malha tudo" in painel.error[0].value
