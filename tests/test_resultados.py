"""O que está publicado em `data/resultados/`: as contas, a coerência e as frases dos textos."""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd
import pytest

from conftest import RAIZ, com_a_demanda_da_regra, prosa
from malha.cenarios.otimizacao import grade_dos_hubs
from malha.cenarios.simulador import promessa
from malha.conferidor import conferir
from malha.config import Config
from malha.dominio import Instancia
from malha.etapas.comum import ler_plano, operacao
from malha.modelos.diretas import malha_de_hoje
from malha.plano import medir
from malha.relatorio.blocos import Resultados
from malha.relatorio.estilo import PASSOS
from malha.relatorio.powerbi import exportar, montar_estrela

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


def test_nenhuma_malha_publicada_leva_a_nota_de_que_nao_caberia(r):
    rotas = r.json("rotas")
    comparacoes = [r.planos["hoje"], r.planos["veiculo_certo"]]
    comparacoes += [rotas[nome] for nome in ("direta", "hubs", "completa")]
    assert all(m["cabe"] for m in comparacoes)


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


def test_nenhuma_solucao_parou_pelo_relogio(cfg, r):
    """Quem para pelo relógio pode dar outra malha em outra rodada ou em outra máquina."""
    na_malha = {nome: m for nome, m in r.planos.items() if "gap" in m}
    nos_cenarios = r.json("cenarios")["solucoes"]
    assert set(na_malha) == {"direta", "hubs", "localizacao", "completa"}
    casos = cfg["cenarios"]
    # A grade tem duas malhas que já estão em `na_malha`, e a curva, uma sem limite de prazo.
    grade = len(grade_dos_hubs(cfg)) - 2
    assert len(nos_cenarios) == len(casos["prazos"]) + 1 + len(casos["sensibilidade"]) + grade
    for nome, m in (na_malha | nos_cenarios).items():
        assert m["parou_no_tempo"] is False, nome
        assert m.get("parou_no_tempo_sem_hub", False) is False, nome


# --- Power BI ------------------------------------------------------------------------------------


def test_os_csvs_publicados_sao_os_que_os_resultados_geram(cfg, tmp_path):
    exportar(cfg, tmp_path)
    novos, publicados = (
        {a.name: a.read_text(encoding="utf-8") for a in pasta.glob("*.csv")}
        for pasta in (tmp_path, cfg.powerbi)
    )
    assert set(novos) == set(publicados)
    assert [nome for nome in novos if novos[nome] != publicados[nome]] == []


def test_modelo_estrela_fecha_com_os_planos(cfg, r):
    t = montar_estrela(cfg)
    entregas = t["fato_fluxo"].query("etapa == 'Entrega'")
    carga = entregas.groupby("plano")["t_por_semana"].sum()
    for nome in t["dim_plano"]["plano"]:
        m = r.planos[nome]
        esperado = m["frete_direto"] + m["frete_ate_o_hub"] + m["frete_do_hub"]
        for fato in ("fato_viagem", "fato_fluxo"):
            frete = t[fato].groupby("plano")["frete_por_semana"].sum()
            assert frete[nome] == pytest.approx(esperado, rel=1e-6), (nome, fato)
        assert carga[nome] == pytest.approx(m["toneladas"], rel=1e-6)


def test_o_frete_de_uma_rota_se_divide_entre_as_lojas_dela(cfg, publicada, r):
    """Toda loja tem frete em todo plano, e as cargas de uma linha somam o frete dela."""
    fluxo = montar_estrela(cfg)["fato_fluxo"]
    por_loja = fluxo[fluxo["etapa"] == "Entrega"].groupby(["plano", "destino"])["frete_por_semana"]
    assert por_loja.sum().unstack().reindex(columns=publicada.lojas).gt(0).all(axis=None)

    da_linha = r.tabela("planos/completa/cargas").drop_duplicates(["origem", "destino", "familia"])
    chave = ["origem", "destino", "familia"]
    juntas = da_linha.merge(fluxo[fluxo["plano"] == "completa"], on=chave)
    soma = juntas.groupby(["origem", "linha"])["frete_por_semana"].sum()
    frete = r.tabela("linhas").set_index(["origem", "linha"])["frete"]
    assert soma.sort_index().to_numpy() == pytest.approx(frete.sort_index().to_numpy(), rel=1e-6)

    # Numa rota, a mesma tonelada paga mais quanto mais longe vai.
    x = juntas.assign(por_t=juntas["frete_por_semana"] / juntas["t_por_semana"])
    for (_, linha), g in x[x["linha"].str.contains("+", regex=False)].groupby(["origem", "linha"]):
        por_t = g.groupby("destino")["por_t"].mean().reindex(linha.split("+"))
        assert por_t.is_monotonic_increasing and por_t.is_unique, linha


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


def _acima(r: Resultados, caso: str, plano: str, cd: str = "cd_contagem") -> float:
    """Em que parte das semanas o CD expede mais do que o limite dele."""
    medidas = r.json("cenarios")["simulacao"]["casos"][caso][plano]
    return medidas["acima_da_capacidade"][cd]["media"]


def _uso(r: Resultados, plano: str) -> pd.Series:
    """A carga de cada CD no plano, em parte da capacidade dele."""
    carga = r.tabela(f"planos/{plano}/cargas").groupby("origem")["peso_t"].sum()
    limite = {f"cd_{c}": d["capacidade_t"] for c, d in r.cfg["cds"].items()}
    return carga[list(limite)] / pd.Series(limite)


def _promessa_media(r: Resultados, plano: str) -> float:
    return promessa(operacao(r.cfg), ler_plano(r.cfg, plano)).mean()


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


def _carretas_que_mudaram(r: Resultados) -> list[tuple[int, int]]:
    """Por semana, nos trechos em que o histórico e o plano de hoje não usam o mesmo número."""
    historico = malha_de_hoje(com_a_demanda_da_regra(r.cfg)).viagens
    t = historico.merge(ler_plano(r.cfg, "hoje").viagens, on=["origem", "linha"])
    t = t[t["por_semana_x"] != t["por_semana_y"]]
    return list(zip(t["por_semana_x"], t["por_semana_y"], strict=True))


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
    "Com até duas por viagem, ele ainda se paga, mas rende bem menos": lambda r: (
        _economia_do_hub(r).loc[2].min() > 0.01
        and (_economia_do_hub(r).loc[2] < 0.5 * _economia_do_hub(r).loc[1]).all()
    ),
    "Com até três, só um hub barato se paga, e por pouco": lambda r: (
        0.005 < _economia_do_hub(r).loc[3].iloc[0] < 0.03
        and _economia_do_hub(r).loc[3].iloc[-1] < 0.005
    ),
    "Com um alcance bem maior, um hub passa a compensar, também por pouco": lambda r: (
        len(_casos(r)["hub_abertos"]["hub_longe"].split()) == 1
        and 0.005 < _casos(r)["hub_parte"]["hub_longe"] < 0.03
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
    "Nas tabelas seguintes, a malha de hoje custa um pouco menos": lambda r: (
        r.planos["hoje"]["custo"]
        < r.json("diagnostico")["ano"]["custo_por_semana"]
        < 1.02 * r.planos["hoje"]["custo"]
    ),
    "um dos trechos cabe em uma carreta por dia, em vez de duas": lambda r: (
        _carretas_que_mudaram(r) == [(4, 2)]  # em dois dias por semana
    ),
    "três dos quatro CDs passam do limite em algumas semanas do ano": lambda r: (
        (r.tabela("gargalos")["semanas_acima"] > 0).sum() == 3
    ),
    "já é quase o melhor possível": lambda r: r.json("transporte")["reducao"] < 0.03,
    "uma loja recebe no máximo quatro veículos por dia de cada origem": lambda r: (
        r.cfg["limites"]["veiculos_por_entrega"] == 4
    ),
    "do jeito que a malha roda hoje, encarece": lambda r: (
        r.json("transporte")["frete_pago_na_troca"] > r.json("transporte")["frete_pago_hoje"]
    ),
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
    "A segunda hipótese pesa mais": lambda r: (
        _casos(r)["hub_parte"]["sem_carreta"] > _casos(r)["hub_parte_maxima"]["hub_longe"]
    ),
    "depende mais da operação que do aluguel": lambda r: (
        _economia_do_hub(r).iloc[0].min() > _economia_do_hub(r).iloc[-1].max()
    ),
    "Falta de veículo e estrada incerta quase não a afetam": lambda r: all(
        _otif(r, "normal") - _otif(r, c) < 0.015 for c in ("veiculo_falta", "estrada_incerta")
    ),
    "demanda acima do plano afeta": lambda r: _otif(r, "normal") - _otif(r, "demanda_acima") > 0.05,
    "só parece aguentar melhor a demanda extra porque promete prazos mais longos": lambda r: (
        _otif(r, "demanda_acima", "hubs") > _otif(r, "demanda_acima")
        and _promessa_media(r, "hubs") > _promessa_media(r, "completa")
    ),
    "Com a mesma promessa para todas, ela fica atrás da proposta": lambda r: all(
        casos["hubs"]["otif_na_promessa_de_hoje"]["ate"]
        < casos["completa"]["otif_na_promessa_de_hoje"]["de"]
        for casos in (
            r.json("cenarios")["simulacao"]["casos"][c] for c in ("normal", "demanda_acima")
        )
    ),
    "Contagem é o ponto fraco das duas malhas, e a proposta pede um pouco mais dele": lambda r: (
        all(_uso(r, p).idxmax() == "cd_contagem" for p in ("hoje", "completa"))
        and 0 < (_uso(r, "completa") - _uso(r, "hoje"))["cd_contagem"] < 0.05
        and _acima(r, "normal", "completa") > _acima(r, "normal", "hoje")
    ),
    "os excessos aparecem menos que no exercício 1": lambda r: all(
        _acima(r, "normal", "hoje", g.origem) <= g.semanas_acima / r.cfg["historico"]["semanas"]
        for g in r.tabela("gargalos").itertuples()
    ),
    "Com demanda acima do plano ele não daria conta": lambda r: all(
        _acima(r, "demanda_acima", p) > 0.9 for p in ("hoje", "completa")
    ),
    # Estudo, parte 2
    "mais da metade do frete paga espaço vazio": lambda r: (
        r.json("diagnostico")["fluxos"]["parte_do_frete_no_vazio"] > 0.5
    ),
    "As duas malhas com hubs gastam menos no trecho direto": lambda r: all(
        r.planos[p]["frete_direto"] < r.planos["completa"]["frete_direto"]
        and r.planos[p]["custo"] > r.planos["completa"]["custo"]
        for p in ("hubs", "localizacao")
    ),
    "No plano, o prazo médio fica igual, mas não para cada loja": lambda r: (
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
    "Se as lojas recebem carreta e até três podem dividir a viagem, o hub não se paga": lambda r: (
        r.ganho_do_hub(3)["parte"] < 0.005
    ),
    "Se só duas podem, ou se boa parte delas não recebe carreta, é a primeira conta": lambda r: (
        r.ganho_do_hub(2)["parte"] > 0.01 and _casos(r)["hub_parte"]["sem_carreta"] > 0.01
    ),
    "A primeira é a da loja que não recebe carreta: ali o hub é o único jeito": lambda r: (
        _casos(r)["hub_parte"].idxmax() == "sem_carreta"
        and _casos(r)["hub_parte"]["sem_carreta"] > 0.03
    ),
    "um deles passa a se pagar, mas por pouco": lambda r: (
        len(_casos(r)["hub_abertos"]["hub_longe"].split()) == 1
        and 0.005 < _casos(r)["hub_parte"]["hub_longe"] < 0.03
    ),
    "Nas outras, o ganho dele é quase nada, mesmo onde o modelo abre um": lambda r: (
        (outras := _casos(r).drop(index=["sem_carreta", "hub_longe"]))["hub_parte"].max() < 0.005
        and outras["hub_abertos"].notna().any()
    ),
    "Cerca de metade das lojas espera mais": lambda r: (
        0.4 <= r.json("malha")["lojas"]["mais_lentas"] / r.json("dados")["lojas"] <= 0.6
    ),
    "sobe um pouco na simulação: com o veículo mais cheio": lambda r: (
        (d := r.json("cenarios")["simulacao"]["final_menos_hoje"]["prazo_medio"])["de"] > 0
        and d["ate"] < 0.2
        and r.planos["completa"]["ocupacao"] > r.planos["hoje"]["ocupacao"]
    ),
    "O CD Contagem é o primeiro a olhar: ele já trabalha perto do limite": lambda r: (
        r.tabela("gargalos").iloc[0]["origem"] == "cd_contagem"
        and r.tabela("gargalos").iloc[0]["uso_medio"] > 0.9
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
