"""O histórico gerado, a limpeza em SQL e a régua."""

from __future__ import annotations

from itertools import permutations

import numpy as np
import pandas as pd
import pytest

from malha.dados.consultas import BRUTAS, rodar
from malha.dados.historico import estragar, operar


@pytest.fixture(scope="module")
def historico(reduzida):
    certo = operar(reduzida)
    return certo, estragar(reduzida, certo)


@pytest.fixture(scope="module")
def limpo(reduzida, historico):
    return rodar(reduzida, {nome: historico[1][nome] for nome in BRUTAS})


def test_limpeza_acha_exatamente_os_erros_inseridos(reduzida, historico, limpo):
    chave = ["tabela", "registro", "erro"]
    achados = set(limpo["ocorrencias"][chave].itertuples(index=False, name=None))
    inseridos = set(historico[1]["gabarito"][chave].itertuples(index=False, name=None))
    assert achados == inseridos
    assert {erro for *_, erro in inseridos} == set(reduzida.cfg["historico"]["erros"])


def test_limpeza_devolve_os_totais_do_gerador(reduzida, historico, limpo):
    """Fora o peso das remessas sem viagem, que não há como atribuir a uma semana."""
    (certo, estragado), semanas = historico, reduzida.cfg["historico"]["semanas"]
    ano = limpo["indicadores_ano"].iloc[0]
    gabarito = estragado["gabarito"]
    perdidas = gabarito.loc[gabarito["erro"] == "remessa_sem_viagem", "registro"]
    certas = certo["remessas"][~certo["remessas"]["remessa_id"].isin(perdidas)]
    assert ano["t_por_semana"] * semanas == pytest.approx(certas["peso_t"].sum())
    assert ano["custo_por_semana"] * semanas == pytest.approx(
        certo["viagens"]["frete_rs"].sum(), rel=1e-3
    )


def test_sem_erro_a_limpeza_nao_acha_nada(reduzida, historico):
    tabelas = rodar(reduzida, historico[0])
    assert tabelas["ocorrencias"].empty


def test_demanda_do_historico_e_a_da_regra(reduzida, limpo):
    media = limpo["demanda_media"].groupby("familia")["t_por_semana"].sum()
    assert np.allclose(media, reduzida.demanda.sum().reindex(media.index), rtol=0.05)


def test_acompanhamento_por_cd_fecha_com_a_rede(limpo):
    por_cd, rede = limpo["acompanhamento"], limpo["indicadores_semana"].set_index("semana")
    por_cd = por_cd.assign(
        frete=por_cd["custo_por_t"] * por_cd["toneladas"],
        no_prazo=por_cd["otif"] * por_cd["pedidos"],
    )
    soma = por_cd.groupby("semana")[
        ["viagens", "avulsas", "toneladas", "frete", "pedidos", "no_prazo"]
    ].sum()
    for medida in ("viagens", "avulsas", "toneladas", "frete"):
        assert np.allclose(soma[medida], rede[medida]), medida
    otif = (soma["no_prazo"] / soma["pedidos"])[rede["otif"].notna()]
    assert np.allclose(otif, rede["otif"].dropna())
    acima = (por_cd["uso_da_capacidade"] > 1).groupby(por_cd["origem"]).sum()
    assert acima.to_dict() == limpo["gargalos"].set_index("origem")["semanas_acima"].to_dict()
    for _, cd in por_cd.groupby("origem"):
        media = cd["toneladas"].rolling(4, min_periods=1).mean()
        assert np.allclose(cd["toneladas_4s"], media)


def test_historico_se_repete(reduzida, historico):
    for nome, tabela in operar(reduzida).items():
        pd.testing.assert_frame_equal(tabela, historico[0][nome])


def test_parar_no_caminho_nunca_encurta_a_viagem(cfg, reduzida):
    """A fonte traz o caminho mais rápido; a régua usa o mais curto, por qualquer cidade."""
    locais = [*reduzida.cds, *reduzida.hubs, *reduzida.lojas]
    for a, b, c in permutations(locais, 3):
        if len({reduzida.locais.at[x, "codigo_ibge"] for x in (a, b, c)}) == 3:
            assert reduzida.km(a, c) <= reduzida.km(a, b) + reduzida.km(b, c) + 0.2


def test_carga_util_e_o_limite_legal_menos_a_tara(cfg, reduzida):
    limites = pd.read_csv(cfg.referencia / "limites_peso.csv", index_col="grupo")["limite_t"]
    for nome, v in reduzida.veiculos.items():
        d = cfg["veiculos"][nome]
        assert v.carga_t == pytest.approx(sum(limites[g] for g in d["grupos"]) - d["tara_t"])


@pytest.mark.parametrize("parada_extra", [0.5, 1.0])
def test_custo_de_uma_viagem_conferido_a_mao(reduzida, parada_extra):
    """São Paulo a Ribeirão Preto e volta, e a mesma viagem com uma parada no meio."""
    reduzida = reduzida.com_config(custos={"parada_extra": parada_extra})
    v = reduzida.veiculos["carreta_5"]
    a, b, meio = "cd_cajamar", "loja_ribeirao_preto", "loja_campinas"
    km = reduzida.km(a, b)
    assert reduzida.custo(a, b, v) == pytest.approx(6.8284 * km * (1 + 0.92 * 0.7) + 657.56)
    pelo_meio = reduzida.km(a, meio) + reduzida.km(meio, b)
    esperado = 6.8284 * (pelo_meio + 0.92 * 0.7 * km) + (1 + parada_extra) * 657.56
    assert reduzida.custo(a, f"{meio}+{b}", v) == pytest.approx(esperado)
