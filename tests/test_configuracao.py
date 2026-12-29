"""Outro cenário: mudar o config.yaml e rodar de novo, como o README ensina."""

from __future__ import annotations

from importlib import import_module

import pytest
import yaml

from conftest import RAIZ
from malha.cenarios.otimizacao import grade_dos_hubs
from malha.cli import ETAPAS
from malha.config import carregar
from malha.etapas.comum import buscar, ler, ler_tabela
from malha.modelos import solver
from malha.modelos.colunas import otimizar_com_rotas
from malha.modelos.malha import otimizar
from malha.relatorio import estilo as e

LONGO, SO_NO_CD = {"longo": True}, {"na_loja": False}
CENARIOS = {
    # A malha de hoje passa da capacidade de um CD, e a proposta abre hub.
    "loja sem carreta": {
        "cds": {"contagem": {"capacidade_t": 200}},
        "custos": {"reajuste_frete": 1.1, "hub_fixo_semana": 7000},
        "malha_atual": {"veiculo": "bitruck"},
        "veiculos": {
            "truck": LONGO,
            "bitruck": LONGO,
            "carreta_5": SO_NO_CD,
            "carreta_6": SO_NO_CD,
        },
        "cenarios": {"quando_vale_o_hub": {"hub_fixo_semana": []}},
    },
    # Nenhum hub abre, o custo dele não está na lista, e o prazo máximo barra as rotas de `rotas`.
    "hub caro demais": {
        "demanda": {"media_t": 60},
        "custos": {"hub_fixo_semana": 900_000},
        "servico": {"prazo_maximo_dias": 7},
        "cenarios": {"quando_vale_o_hub": {"hub_fixo_semana": [300_000, 500_000, 700_000]}},
    },
}
# Aqui importa chegar ao fim, e não a que distância do ótimo.
DEPRESSA = {"solver": {"gap": 0.03, "gap_com_rotas": 0.03}, "simulacao": {"replicas": 2}}


def _por_cima(base: dict, troca: dict) -> dict:
    return base | {
        k: _por_cima(base[k], v) if isinstance(v, dict) and k in base else v
        for k, v in troca.items()
    }


@pytest.fixture(scope="module", params=CENARIOS)
def rodada(request, tmp_path_factory):
    """O projeto com outro config.yaml, depois de todas as etapas na versão reduzida."""
    raiz = tmp_path_factory.mktemp("projeto")
    secoes = yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf-8"))
    troca = CENARIOS[request.param] | DEPRESSA
    # A versão reduzida tem valores próprios, que passariam por cima.
    secoes = _por_cima(secoes, troca | {"rapido": _por_cima(secoes["rapido"], troca)})
    (raiz / "config.yaml").write_text(yaml.safe_dump(secoes), encoding="utf-8")
    (raiz / "data").mkdir()
    (raiz / "data" / "referencia").symlink_to(RAIZ / "data" / "referencia")
    for nome in ("sql", "docs", "README.md"):
        (raiz / nome).symlink_to(RAIZ / nome)
    cfg = carregar(raiz, rapido=True)
    for etapa in ETAPAS:
        import_module(f"malha.etapas.{etapa}").executar(cfg)
    return request.param, cfg


def test_outro_cenario_roda_ate_o_relatorio(rodada):
    cenario, cfg = rodada
    planos, cenarios = ler(cfg, "malha")["planos"], ler(cfg, "cenarios")
    estudo = (cfg.dados / "rapido" / "docs" / "estudo.md").read_text(encoding="utf-8")
    grade = ler_tabela(cfg, "quando_vale_o_hub")
    assert cfg["custos"]["hub_fixo_semana"] in set(grade["hub_fixo_semana"])
    assert cenarios["sensibilidade"]["base"]["hoje_cabe"] is planos["hoje"]["cabe"]
    if cenario == "loja sem carreta":
        assert not planos["hoje"]["cabe"]
        assert "¹ Não caberia na operação" in estudo
        assert planos["completa"]["hubs_abertos"]
        assert cenarios["simulacao"]["hub_parado"]["hub"] in planos["hubs"]["hubs_abertos"]
    else:
        assert not planos["hubs"]["hubs_abertos"]
        assert grade["hub_fixo_semana"].nunique() == 4
        assert not ler(cfg, "rotas")["direta"]["cabe"]
        assert "¹ Não caberia na operação" in estudo
        assert cenarios["simulacao"]["hub_parado"] is None
        assert "não há o que parar" in estudo


@pytest.mark.parametrize("otimizador", [otimizar, otimizar_com_rotas])
def test_prazo_impossivel_diz_em_que_caso(reduzida, otimizador):
    with pytest.raises(solver.SemSolucao, match=r"`prazo_0\.5` não tem solução"):
        buscar(otimizador, reduzida, "prazo_0.5", {"prazo_medio": 0.5})


def test_a_grade_dos_hubs_sempre_traz_a_operacao(cfg):
    publicada = grade_dos_hubs(cfg)
    assert publicada == sorted(publicada)
    assert len(publicada) == 9
    outra = grade_dos_hubs(cfg.com(custos={"hub_fixo_semana": 45_000}))
    assert set(outra) - set(publicada) == {(n, 45_000) for n in (1, 2, 3)}


def test_a_figura_dos_hubs_tem_uma_cor_por_custo():
    assert tuple(e.rampa(3)) == e.RAMPA
    for niveis in range(1, 8):
        assert len(set(e.rampa(niveis))) == niveis


def test_otimo_publicado_nao_aceita_parada_pelo_relogio(monkeypatch):
    parada = solver.Resultado(custo=10.0, limite=9.0, segundos=60.0, parou_no_tempo=True)
    monkeypatch.setattr(solver, "resolver", lambda *_, **__: parada)
    with pytest.raises(RuntimeError, match="o tempo acabou"):
        solver.resolver_ate_o_otimo(solver.pyo.ConcreteModel("x"))
