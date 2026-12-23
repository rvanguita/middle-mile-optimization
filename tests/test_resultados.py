"""O que está publicado em `data/resultados/`: as contas, a coerência e as frases dos textos."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from conftest import RAIZ, prosa
from malha.conferidor import conferir
from malha.config import Config
from malha.dominio import Instancia
from malha.etapas.comum import ler_plano, operacao
from malha.plano import medir
from malha.relatorio.blocos import Resultados
from malha.relatorio.estilo import PASSOS
from malha.relatorio.powerbi import montar_estrela

PLANOS = sorted(p.name for p in (RAIZ / "data" / "resultados" / "planos").iterdir())


@pytest.fixture(scope="module")
def r(cfg: Config) -> Resultados:
    return Resultados(cfg)


@pytest.fixture(scope="module")
def publicada(cfg: Config) -> Instancia:
    return operacao(cfg)


@pytest.mark.parametrize("nome", PLANOS)
def test_plano_publicado_passa_no_conferidor_e_repete_o_custo(cfg, publicada, r, nome):
    plano = ler_plano(cfg, nome)
    assert conferir(publicada, plano) == []
    esperado = r.planos.get(nome) or r.json("rotas")[nome.removesuffix("_rotas")]
    assert medir(publicada, plano)["custo"] == pytest.approx(esperado["custo"], rel=1e-6)


# --- Coerência -----------------------------------------------------------------------------------


def test_cada_passo_custa_no_maximo_o_anterior(r):
    custos = [r.planos[p]["custo"] for p in PASSOS]
    assert custos == sorted(custos, reverse=True)


def test_afrouxar_o_prazo_nunca_encarece(r):
    curva = r.tabela("curva")
    assert curva["custo"].is_monotonic_decreasing
    assert (curva["prazo_medio"] <= curva["prazo_maximo"].fillna(99) + 1e-6).all()


def test_nenhum_limite_inferior_passa_do_custo(r):
    for nome in ("curva", "quando_vale_o_hub"):
        t = r.tabela(nome)
        assert (t["limite"] <= t["custo"] * (1 + 1e-9)).all(), nome
    grade = r.tabela("quando_vale_o_hub")
    assert (grade["parte"] <= grade["parte_maxima"] + 1e-9).all()
    casos = r.tabela("sensibilidade")
    assert (casos["hub_parte"] <= casos["hub_parte_maxima"] + 1e-9).all()


def test_hub_mais_caro_ou_mais_lojas_por_viagem_nunca_aumentam_a_economia(r):
    grade = r.tabela("quando_vale_o_hub").pivot(
        index="paradas_por_rota", columns="hub_fixo_semana", values="parte"
    )
    assert (grade.diff(axis=1).iloc[:, 1:] <= 0).all(axis=None)
    assert (grade.diff().iloc[1:] <= 0).all(axis=None)


def test_a_economia_do_hub_so_conta_malha_que_abre_hub(r):
    grade = r.tabela("quando_vale_o_hub")
    sem_abrir = grade[grade["abertos"].isna()]
    assert (sem_abrir["parte"] <= 1e-9).all()


def test_a_simulacao_do_dia_normal_fica_perto_do_plano(r):
    casos = r.json("cenarios")["simulacao"]["casos"]["normal"]
    for nome, medidas in casos.items():
        assert medidas["custo"]["media"] == pytest.approx(r.planos[nome]["custo"], rel=0.02)


def test_as_partes_do_custo_somam_o_total(r):
    for nome, m in r.planos.items():
        partes = ("frete_direto", "frete_ate_o_hub", "frete_do_hub", "hub_fixo", "hub_manuseio")
        assert sum(m[p] for p in partes) == pytest.approx(m["custo"]), nome


# --- Power BI ------------------------------------------------------------------------------------


def test_modelo_estrela_fecha_com_os_planos(cfg, r):
    t = montar_estrela(cfg)
    frete = t["fato_viagem"].groupby("plano")["frete_por_semana"].sum()
    entregas = t["fato_fluxo"].query("etapa == 'Entrega'")
    carga = entregas.groupby("plano")["t_por_semana"].sum()
    for nome in t["dim_plano"]["plano"]:
        m = r.planos[nome]
        esperado = m["frete_direto"] + m["frete_ate_o_hub"] + m["frete_do_hub"]
        assert frete[nome] == pytest.approx(esperado, rel=1e-6)
        assert carga[nome] == pytest.approx(m["toneladas"], rel=1e-6)


@pytest.mark.parametrize(
    ("fato", "coluna", "dimensao", "chave"),
    [
        ("fato_fluxo", "plano", "dim_plano", "plano"),
        ("fato_fluxo", "origem", "dim_local", "local"),
        ("fato_fluxo", "destino", "dim_local", "local"),
        ("fato_fluxo", "familia", "dim_familia", "familia"),
        ("fato_viagem", "plano", "dim_plano", "plano"),
        ("fato_viagem", "origem", "dim_local", "local"),
        ("fato_viagem", "destino", "dim_local", "local"),
        ("fato_viagem", "veiculo", "dim_veiculo", "veiculo"),
        ("fato_indicador", "plano", "dim_plano", "plano"),
    ],
)
def test_toda_chave_do_fato_existe_na_dimensao(cfg, fato, coluna, dimensao, chave):
    t = montar_estrela(cfg)
    assert t[dimensao][chave].is_unique
    assert set(t[fato][coluna]) <= set(t[dimensao][chave])


# --- As afirmações dos textos --------------------------------------------------------------------


def _otif(r: Resultados, caso: str, plano: str = "completa") -> float:
    return r.json("cenarios")["simulacao"]["casos"][caso][plano]["otif"]["media"]


def _casos(r: Resultados):
    return r.tabela("sensibilidade").set_index("cenario")


def _mudanca(r: Resultados, *casos: str) -> float:
    """Quanto a economia muda, no máximo, nesses casos."""
    economia = _casos(r)["reducao"]
    return (economia.loc[list(casos)] - economia["base"]).abs().max()


def _economia_do_hub(r: Resultados):
    return r.tabela("quando_vale_o_hub").pivot(
        index="paradas_por_rota", columns="hub_fixo_semana", values="parte"
    )


def _custo_de_tirar(r: Resultados, dias: float) -> float:
    """Quanto a malha encarece, em parte do custo, para entregar ao menos `dias` antes."""
    final, t = r.planos["completa"], r.tabela("curva")
    perto = t[t["prazo_medio"] <= final["prazo_medio"] - dias].iloc[-1]
    return perto["custo"] / final["custo"] - 1


# Cada frase está escrita à mão em README.md ou docs/estudo.md. Se o resultado mudar e a frase
# deixar de valer, o teste cai aqui; se a frase sair do texto, ela sai daqui também.
AFIRMACOES: dict[str, Callable[[Resultados], bool]] = {
    # README
    "conclui que deve abrir hubs. Com as duas saídas no mesmo modelo, a conclusão muda": lambda r: (
        r.ganho_do_hub(1)["parte"] > 0.05 and not r.planos["completa"]["hubs_abertos"]
    ),
    "hub vale a pena quando as lojas não podem dividir viagem": lambda r: (
        _economia_do_hub(r).iloc[0].min() > 0.1
    ),
    "Quando podem, só um hub barato se paga, e por pouco": lambda r: (
        0.005 < _economia_do_hub(r).iloc[-1, 0] < 0.03 and _economia_do_hub(r).iloc[-1, -1] < 0.005
    ),
    "quase não falha porque roda com metade do veículo vazia": lambda r: (
        _otif(r, "normal", "hoje") > 0.99 and 0.45 < r.planos["hoje"]["ocupacao"] < 0.55
    ),
    "por isso sente mais quando algo sai do previsto": lambda r: all(
        _otif(r, "normal") - _otif(r, c) > _otif(r, "normal", "hoje") - _otif(r, c, "hoje")
        for c in r.json("cenarios")["simulacao"]["nomes"]
    ),
    # Estudo, parte 1
    "manda carreta de cada CD para cada loja duas vezes por semana": lambda r: (
        ler_plano(r.cfg, "hoje").frequencia["saidas"].eq(2).all()
        and set(ler_plano(r.cfg, "hoje").viagens["veiculo"]) == {"carreta_5"}
    ),
    "três dos quatro CDs passam do limite em algumas semanas do ano": lambda r: (
        (r.tabela("gargalos")["semanas_acima"] > 0).sum() == 3
    ),
    "já é quase o melhor possível": lambda r: r.json("transporte")["reducao"] < 0.03,
    "o preço-sombra é baixo perto do custo por tonelada": lambda r: (
        max(c["valor_de_1_t"] for c in r.json("transporte")["cds"].values())
        < 0.05 * r.planos["hoje"]["custo_por_t"]
    ),
    "quem para aqui abre os hubs": lambda r: len(r.json("hubs")["malha"]["abertos"]) > 0,
    "Quando a carga cabe num veículo só, a regra simples basta": lambda r: (
        r.tabela("cargas")
        .query("veiculos_exato == 1")
        .eval("frete_heuristica <= frete_exato + 0.01")
        .all()
    ),
    "o que não cabe no pior dia cabe no resto da semana": lambda r: (
        r.json("cargas")["em_paletes"]["completa"]["cabem_na_semana"]
        == r.json("cargas")["em_paletes"]["completa"]["linhas"]
    ),
    "a malha **sem** hub fica mais barata que a malha com hubs": lambda r: (
        r.json("rotas")["direta"]["custo"] < r.json("rotas")["hubs"]["custo"]
    ),
    "o roteirizador quase não acha o que melhorar": lambda r: (
        r.json("rotas")["completa"]["reducao"] < 0.005
    ),
    "A melhor malha encontrada não abre hub": lambda r: not r.planos["completa"]["hubs_abertos"],
    "não ficaria muito mais barata que esta": lambda r: r.planos["completa"]["gap"] < 0.02,
    "tirar um terço de dia do prazo custa pouco": lambda r: _custo_de_tirar(r, 1 / 3) < 0.05,
    "tirar um dia inteiro devolve toda a economia": lambda r: (
        r.tabela("curva")["custo"].max() > 0.95 * r.planos["hoje"]["custo"]
        and r.planos["completa"]["prazo_medio"] - r.tabela("curva")["prazo_medio"].min() < 1
    ),
    "só o hub permite usar veículo grande em parte do caminho": lambda r: (
        r.json("cenarios")["sensibilidade"]["sem_carreta"]["hub"]["abertos"] != []
    ),
    "depende mais da operação que do aluguel": lambda r: (
        _economia_do_hub(r).iloc[0].min() > _economia_do_hub(r).iloc[-1].max()
    ),
    "Falta de veículo e estrada incerta quase não a afetam": lambda r: all(
        _otif(r, "normal") - _otif(r, c) < 0.015 for c in ("veiculo_falta", "estrada_incerta")
    ),
    "demanda acima do plano afeta": lambda r: _otif(r, "normal") - _otif(r, "demanda_acima") > 0.05,
    # Estudo, parte 2
    "mais da metade do frete paga espaço vazio": lambda r: (
        r.json("diagnostico")["fluxos"]["parte_do_frete_no_vazio"] > 0.5
    ),
    "As duas malhas com hubs gastam menos no trecho direto": lambda r: all(
        r.planos[p]["frete_direto"] < r.planos["completa"]["frete_direto"]
        and r.planos[p]["custo"] > r.planos["completa"]["custo"]
        for p in ("hubs", "localizacao")
    ),
    "O prazo médio fica igual, mas não para cada loja": lambda r: (
        abs(r.planos["completa"]["prazo_medio"] - r.planos["hoje"]["prazo_medio"]) < 0.1
    ),
    "sobre a malha de hoje quase não se mexe com o frete, com a volta vazia ou com": lambda r: (
        _mudanca(
            r, "frete_menor", "frete_maior", "volta_carregada", "volta_vazia", "contagem_maior"
        )
        < 0.015
    ),
    "Quanto menor a carga de cada loja, mais vazia anda a malha de hoje": lambda r: (
        _casos(r)["reducao"]["demanda_metade"] > _casos(r)["reducao"]["base"] + 0.05
        and _casos(r)["reducao"]["demanda_maior"] < _casos(r)["reducao"]["base"]
    ),
    "quanto menor o veículo que entra na loja, menos se ganha": lambda r: (
        _casos(r)["reducao"]["sem_carreta"] + 0.03
        < _casos(r)["reducao"]["carreta_menor"]
        < _casos(r)["reducao"]["base"] - 0.03
    ),
    "Se as lojas recebem carreta e podem dividir viagem, o hub não se paga": lambda r: (
        r.ganho_do_hub(3)["parte"] < 0.005
    ),
    "Só uma linha muda a decisão: a da loja que não recebe carreta": lambda r: (
        _casos(r)["hub_parte"]["sem_carreta"] > 0.03
    ),
    "Nas outras, o ganho dele é quase nada, mesmo onde o modelo abre um": lambda r: (
        _casos(r).drop(index="sem_carreta")["hub_parte"].max() < 0.005
        and _casos(r).drop(index="sem_carreta")["hub_abertos"].notna().any()
    ),
    "Cerca de metade das lojas espera mais": lambda r: (
        0.4 <= r.json("malha")["lojas"]["mais_lentas"] / r.json("dados")["lojas"] <= 0.6
    ),
    "a pior entrega demora mais do que hoje": lambda r: (
        r.planos["completa"]["prazo_maximo"] > r.planos["hoje"]["prazo_maximo"]
    ),
    "Não muda dia, origem nem prazo": lambda r: (
        r.planos["veiculo_certo"]["prazo_medio"] == r.planos["hoje"]["prazo_medio"]
        and r.planos["veiculo_certo"]["custo"] < r.planos["hoje"]["custo"]
    ),
    "A folga de projeto é o que segura o serviço": lambda r: (
        _otif(r, "normal") - _otif(r, "sem_folga", "sem_folga") > 0.05
    ),
}


@pytest.mark.parametrize("frase", AFIRMACOES)
def test_a_frase_do_texto_continua_verdadeira(r, frase):
    assert any(frase in prosa(nome) for nome in ("README.md", "docs/estudo.md")), "saiu do texto"
    assert AFIRMACOES[frase](r)
