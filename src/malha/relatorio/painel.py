"""Painel em Streamlit. Só lê o que as etapas gravaram: não resolve nem simula nada.

streamlit run src/malha/relatorio/painel.py
"""

from __future__ import annotations

import json
from typing import NamedTuple

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from malha.config import carregar
from malha.dominio import Instancia, paradas
from malha.etapas.comum import ler_plano, operacao
from malha.etapas.malha import listar_linhas
from malha.relatorio import estilo as e
from malha.relatorio.blocos import Resultados, variacao

ALTURA = 420


class Cores(NamedTuple):
    tinta: str
    fundo: str
    terra: str
    destaque: str
    neutro: str


CLARO = Cores(e.TINTA, e.FUNDO, "#ececec", e.DESTAQUE, e.NEUTRO)
ESCURO = Cores("#efefef", "#191919", "#303030", "#338ced", "#9c9c9c")


# --- Leitura -------------------------------------------------------------------------------------


@st.cache_resource
def resultados() -> Resultados:
    return Resultados(carregar())


@st.cache_resource
def instancia() -> Instancia:
    return operacao(resultados().cfg)


@st.cache_data
def linhas_do_plano(nome: str) -> pd.DataFrame:
    """As linhas do plano, com nomes e as coordenadas do caminho."""
    inst = instancia()
    t = listar_linhas(inst, ler_plano(resultados().cfg, nome))
    ponto = inst.locais[["longitude", "latitude"]]
    lugares = [(o, *paradas(x)) for o, x in zip(t["origem"], t["linha"], strict=True)]
    t["caminho"] = [ponto.loc[list(x)].to_numpy().tolist() for x in lugares]
    t["trajeto"] = [" → ".join(inst.nome(y) for y in x) for x in lugares]
    t["veiculos"] = [" + ".join(inst.veiculos[v].nome for v in x.split("+")) for x in t["veiculo"]]
    return t


@st.cache_data
def contornos() -> tuple[list, list]:
    """Os estados como uma linha só, com um vazio entre um contorno e outro."""
    texto = (resultados().cfg.referencia / "ufs.geojson").read_text(encoding="utf-8")
    x, y = [], []
    for uf in json.loads(texto)["features"]:
        partes = uf["geometry"]["coordinates"]
        for parte in [partes] if uf["geometry"]["type"] == "Polygon" else partes:
            x += [p[0] for p in parte[0]] + [None]
            y += [p[1] for p in parte[0]] + [None]
    return x, y


# --- Peças ---------------------------------------------------------------------------------------


def cores() -> Cores:
    return ESCURO if st.context.theme.type == "dark" else CLARO


def mostrar(figura: go.Figure, descricao: str, altura: int = ALTURA) -> None:
    figura.update_layout(
        height=altura,
        margin={"l": 8, "r": 8, "t": 8, "b": 8},
        hoverlabel={"align": "left"},
        separators=",.",
    )
    st.plotly_chart(figura, config={"displayModeBar": False}, alt=descricao)


def ver_tabela(tabela: pd.DataFrame, formatos: dict[str, str]) -> None:
    with st.expander("Ver os números"):
        colunas = {c: st.column_config.NumberColumn(format=f) for c, f in formatos.items()}
        st.dataframe(tabela, hide_index=True, column_config=colunas)


# --- Abas ----------------------------------------------------------------------------------------


def indicadores() -> None:
    hoje, nova = (resultados().planos[p] for p in ("hoje", "completa"))
    pontos = 100 * (nova["ocupacao"] - hoje["ocupacao"])
    itens = [
        ("Custo por semana", e.milhoes(nova["custo"]), variacao(hoje["custo"], nova["custo"])),
        ("Prazo médio", e.dias(nova["prazo_medio"]), f"hoje, {e.dias(hoje['prazo_medio'])}"),
        ("Ocupação dos veículos", e.porcento(nova["ocupacao"]), f"+{e.numero(pontos)} p.p."),
        (
            "Viagens por semana",
            e.numero(nova["viagens"]),
            variacao(hoje["viagens"], nova["viagens"]),
        ),
    ]
    inversos = ("Custo por semana", "Viagens por semana")
    for coluna, (rotulo, valor, delta) in zip(st.columns(len(itens)), itens, strict=True):
        cor = "off" if delta.startswith("hoje") else "inverse" if rotulo in inversos else "normal"
        seta = "off" if cor == "off" else "auto"
        coluna.metric(rotulo, valor, delta, delta_color=cor, delta_arrow=seta, border=True)


def aba_mapa() -> None:
    inst, c = instancia(), cores()
    esquerda, direita = st.columns([3, 1])
    nome = esquerda.segmented_control(
        "Malha", e.PASSOS, default="completa", format_func=e.PLANOS.get, required=True
    )
    t = linhas_do_plano(nome)
    origens = [o for o in (*inst.cds, *inst.hubs) if o in set(t["origem"])]
    origem = direita.selectbox("Saindo de", [None, *origens], format_func=_nome_da_origem)
    t = t if origem is None else t[t["origem"] == origem]

    figura = go.Figure()
    x, y = contornos()
    figura.add_scatter(
        x=x, y=y, mode="lines", fill="toself", fillcolor=c.terra, hoverinfo="skip",
        showlegend=False, line={"color": c.fundo, "width": 1},
    )  # fmt: skip
    x, y, meio = [], [], []
    for r in t.itertuples():
        x += [p[0] for p in r.caminho] + [None]
        y += [p[1] for p in r.caminho] + [None]
        nota = (
            f"<b>{r.trajeto}</b><br>{r.saidas} dias por semana · {r.veiculos}<br>"
            f"{e.numero(r.peso_t)} t · {e.porcento(r.ocupacao)} de ocupação<br>"
            f"{e.reais(r.frete)} por semana"
        )
        meio += [
            ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, nota)
            for a, b in zip(r.caminho, r.caminho[1:], strict=False)
        ]
    figura.add_scatter(
        x=x, y=y, mode="lines", name="Linha de entrega", hoverinfo="skip",
        line={"color": c.destaque, "width": 1.4},
    )  # fmt: skip
    if meio:  # alvos invisíveis no meio de cada trecho: a linha sozinha é fina demais para acertar
        mx, my, notas = zip(*meio, strict=True)
        figura.add_scatter(
            x=mx, y=my, mode="markers", hovertext=notas, hoverinfo="text", showlegend=False,
            marker={"size": 16, "opacity": 0},
        )  # fmt: skip
    lojas = (
        resultados().tabela("lojas").set_index("loja").join(inst.locais[["longitude", "latitude"]])
    )
    figura.add_scatter(
        x=lojas["longitude"], y=lojas["latitude"], mode="markers", name="Loja", hoverinfo="text",
        hovertext=[
            f"<b>{r.nome} ({r.uf})</b><br>{e.numero(r.t_por_semana)} t por semana<br>"
            f"Prazo: {e.dias(r.prazo_hoje)} hoje, {e.dias(r.prazo_novo)} na proposta"
            for r in lojas.itertuples()
        ],
        marker={"size": 9, "color": c.tinta, "line": {"color": c.fundo, "width": 2}},
    )  # fmt: skip
    pontos = inst.locais.loc[origens]
    figura.add_scatter(
        x=pontos["longitude"], y=pontos["latitude"], mode="markers", name="CD ou hub",
        hovertext=pontos["nome"], hoverinfo="text",
        marker={"size": 14, "symbol": "square", "color": e.ALERTA,
                "line": {"color": c.fundo, "width": 2}},
    )  # fmt: skip
    figura.update_layout(legend={"orientation": "h", "y": 0, "yanchor": "top"}, hovermode="closest")
    lados = inst.locais[["longitude", "latitude"]].agg(["min", "max"])
    figura.update_xaxes(visible=False, range=lados["longitude"] + [-2, 2])
    figura.update_yaxes(visible=False, range=lados["latitude"] + [-1.5, 1.5], scaleanchor="x")
    mostrar(figura, f"Mapa das linhas de entrega da malha: {e.PLANOS[nome]}", altura=640)

    colunas = {
        "trajeto": "Linha",
        "saidas": "Dias por semana",
        "viagens": "Viagens por semana",
        "veiculos": "Veículo",
        "peso_t": "Toneladas",
        "ocupacao": "Ocupação (%)",
        "frete": "Frete por semana (R$)",
    }
    grade = t.assign(ocupacao=100 * t["ocupacao"])[list(colunas)].rename(columns=colunas)
    formatos = {"Toneladas": "%.0f", "Ocupação (%)": "%.0f", "Frete por semana (R$)": "%.0f"}
    ver_tabela(grade, formatos)


def _nome_da_origem(origem: str | None) -> str:
    return "Todas as origens" if origem is None else instancia().nome(origem)


def aba_passos() -> None:
    planos, c = resultados().planos, cores()
    nomes = [e.PLANOS[p] for p in e.PASSOS]
    custos = [planos[p]["custo"] for p in e.PASSOS]
    figura = go.Figure(
        go.Bar(
            x=custos,
            y=nomes,
            orientation="h",
            width=0.42,
            marker={"color": [c.neutro] * (len(nomes) - 1) + [c.destaque], "cornerradius": 4},
            text=[e.milhoes(x) for x in custos],
            textposition="outside",
            hovertext=[
                f"<b>{e.milhoes(planos[p]['custo'])}</b><br>{e.dias(planos[p]['prazo_medio'], 2)} "
                f"· {e.porcento(planos[p]['ocupacao'])} de ocupação"
                for p in e.PASSOS
            ],
            hoverinfo="text",
        )
    )
    figura.update_xaxes(visible=False, range=[0, 1.15 * max(custos)])
    figura.update_yaxes(autorange="reversed", ticks="")
    st.markdown("Cada malha muda uma decisão a mais que a de cima, com o prazo médio de hoje.")
    mostrar(figura, "Custo por semana em cada passo", altura=340)
    linhas = [
        {
            "Malha": e.PLANOS[p],
            "Custo (R$)": planos[p]["custo"],
            "Prazo médio (dias)": planos[p]["prazo_medio"],
            "Ocupação (%)": 100 * planos[p]["ocupacao"],
            "Hubs": len(planos[p]["hubs_abertos"]),
            "Distância máxima do ótimo (%)": 100 * planos[p].get("gap", float("nan")),
        }
        for p in e.PASSOS
    ]
    formatos = {"Custo (R$)": "%.0f", "Prazo médio (dias)": "%.2f", "Ocupação (%)": "%.0f"}
    ver_tabela(pd.DataFrame(linhas), formatos | {"Distância máxima do ótimo (%)": "%.1f"})


def aba_prazo() -> None:
    c, hoje = cores(), resultados().planos["hoje"]
    t = resultados().tabela("curva")
    pontos = t.drop_duplicates("prazo_medio").sort_values("prazo_medio")
    figura = go.Figure()
    for nome, x, y, cor in (
        ("Menor custo para o prazo", pontos["prazo_medio"], pontos["custo"], c.destaque),
        ("Hoje", [hoje["prazo_medio"]], [hoje["custo"]], c.neutro),
    ):
        figura.add_scatter(
            x=x, y=[v / 1e6 for v in y], name=nome, mode="lines+markers",
            line={"color": cor, "width": 2},
            marker={"size": 11, "color": cor, "line": {"color": c.fundo, "width": 2}},
            hovertemplate="<b>R$ %{y:.2f} mi</b> por semana<br>%{x:.2f} dias<extra></extra>",
        )  # fmt: skip
    figura.update_layout(legend={"orientation": "h", "y": 1.02, "yanchor": "bottom"})
    figura.update_xaxes(title="Prazo médio, do pedido à entrega (dias)", tickformat=".1f")
    figura.update_yaxes(title="R$ milhões por semana", tickformat=".1f")
    st.markdown("Quanto custa, no mínimo, cada prazo médio.")
    mostrar(figura, "Curva de custo mínimo por prazo médio")
    colunas = {
        "prazo_maximo": "Prazo médio de até (dias)",
        "custo": "Custo (R$)",
        "prazo_medio": "Prazo obtido (dias)",
        "hubs": "Hubs",
        "gap": "Distância máxima do ótimo (%)",
    }
    grade = t.assign(gap=100 * t["gap"])[list(colunas)].rename(columns=colunas)
    formatos = dict(zip(colunas.values(), ("%.2f", "%.0f", "%.2f", "%d", "%.1f"), strict=True))
    ver_tabela(grade, formatos)


def aba_hubs() -> None:
    t = resultados().tabela("quando_vale_o_hub")
    figura = go.Figure()
    for cor, (custo, g) in zip(e.RAMPA, t.groupby("hub_fixo_semana"), strict=False):
        figura.add_bar(
            x=[
                f"{n} loja por viagem" if n == 1 else f"até {n} lojas"
                for n in g["paradas_por_rota"]
            ],
            y=100 * g["parte"],
            name=e.mil(custo),
            marker={"color": cor, "cornerradius": 4},
            error_y={
                "array": 100 * (g["parte_maxima"] - g["parte"]),
                "arrayminus": [0] * len(g),
                "color": e.NEUTRO,
                "thickness": 1.2,
            },
            hovertext=[
                f"<b>{e.porcento(r.parte, 1)}</b> de economia, no máximo "
                f"{e.porcento(r.parte_maxima, 1)}<br>{_quantos_hubs(r.abertos)}"
                for r in g.itertuples()
            ],
            hoverinfo="text",
        )
    figura.update_layout(
        barmode="group",
        bargap=0.55,
        bargroupgap=0.15,
        legend={"title": "Custo fixo de um hub, por semana", "x": 1, "xanchor": "right", "y": 1},
    )
    figura.update_yaxes(title="Economia sobre a melhor malha sem hub (%)", rangemode="tozero")
    st.markdown(
        "A coluna é o que a melhor malha encontrada economiza. "
        "O traço vai até onde nenhuma malha com hubs passa."
    )
    mostrar(figura, "Economia dos hubs por lojas por viagem e custo fixo")
    colunas = {
        "paradas_por_rota": "Lojas por viagem, até",
        "hub_fixo_semana": "Custo fixo do hub (R$)",
        "custo_sem_hub": "Melhor malha sem hub (R$)",
        "custo": "Melhor malha (R$)",
        "parte": "Economia (%)",
        "parte_maxima": "Economia máxima (%)",
    }
    grade = t.assign(parte=100 * t["parte"], parte_maxima=100 * t["parte_maxima"])
    formatos = {n: "%.0f" for n in list(colunas.values())[1:4]}
    formatos |= {"Economia (%)": "%.1f", "Economia máxima (%)": "%.1f"}
    ver_tabela(grade[list(colunas)].rename(columns=colunas), formatos)


def _quantos_hubs(abertos: str | float) -> str:
    n = len(abertos.split()) if isinstance(abertos, str) else 0
    return "nenhum hub" if not n else f"{n} hub" + "s" * (n > 1)


def aba_sensibilidade() -> None:
    c = cores()
    t = resultados().tabela("sensibilidade").sort_values("reducao", ascending=False)
    figura = go.Figure(
        go.Bar(
            x=100 * t["reducao"],
            y=t["nome"],
            orientation="h",
            width=0.5,
            marker={
                "color": [c.destaque if x == "base" else c.neutro for x in t["cenario"]],
                "cornerradius": 4,
            },
            text=[e.porcento(x) for x in t["reducao"]],
            textposition="outside",
            hovertext=[
                f"<b>{e.porcento(r.reducao, 1)}</b> abaixo da malha de hoje<br>"
                f"{e.milhoes(r.hub_custo)}, contra {e.milhoes(r.hoje)}<br>"
                + _quantos_hubs(r.hub_abertos)
                for r in t.itertuples()
            ],
            hoverinfo="text",
        )
    )
    figura.update_xaxes(visible=False, range=[0, 115 * t["reducao"].max()])
    figura.update_yaxes(autorange="reversed", ticks="")
    st.markdown(
        "Quanto a melhor malha custa a menos que a de hoje, com as duas sob a mesma hipótese."
    )
    mostrar(figura, "Redução de custo em cada hipótese", altura=60 + 40 * len(t))
    colunas = {
        "nome": "Hipótese",
        "hoje": "Hoje (R$)",
        "hub_custo": "Melhor malha (R$)",
        "reducao": "Redução (%)",
        "hub_parte_maxima": "Economia máxima dos hubs (%)",
        "gap": "Distância máxima do ótimo (%)",
    }
    por_cento = {x: 100 * t[x] for x in ("reducao", "hub_parte_maxima", "gap")}
    formatos = {"Hoje (R$)": "%.0f", "Melhor malha (R$)": "%.0f"}
    formatos |= {n: "%.1f" for n in list(colunas.values())[3:]}
    ver_tabela(t.assign(**por_cento)[list(colunas)].rename(columns=colunas), formatos)


def aba_dia_a_dia() -> None:
    c, nomes = cores(), resultados().json("cenarios")["simulacao"]["nomes"]
    t = resultados().tabela("simulacao")
    t = t[t["janela"] == "periodo"]
    casos = {"normal": "Dia a dia normal"} | nomes
    caso = st.segmented_control(
        "Caso", list(casos), default="normal", format_func=casos.get, required=True
    )
    t = t[t["caso"] == caso]
    medidas = {"custo": ("Custo por semana (R$ milhões)", 1e-6), "otif": ("OTIF (%)", 100)}
    for coluna, (medida, (titulo, vezes)) in zip(st.columns(2), medidas.items(), strict=True):
        figura = go.Figure()
        for plano, g in t.groupby("plano", sort=False):
            figura.add_box(
                x=vezes * g[medida], name=e.PLANOS[plano], boxpoints="all", pointpos=0, jitter=0.6,
                fillcolor="rgba(0,0,0,0)", line={"width": 0}, showlegend=False,
                marker={"size": 8, "opacity": 0.6,
                        "color": c.destaque if plano == "completa" else c.neutro},
                hovertemplate="<b>%{x:.2f}</b><extra></extra>",
            )  # fmt: skip
        figura.update_yaxes(autorange="reversed", ticks="")
        with coluna:
            st.markdown(f"**{titulo}**, uma marca por réplica")
            mostrar(figura, f"{titulo} em cada réplica da simulação", altura=300)
    colunas = {
        "custo": "Custo (R$)",
        "prazo_medio": "Prazo médio (dias)",
        "otif": "OTIF (%)",
        "otif_na_promessa_de_hoje": "OTIF na promessa de hoje (%)",
        "avulsas": "Viagens avulsas por semana",
        "ocupacao": "Ocupação (%)",
    }
    media = t.groupby("plano", sort=False)[list(colunas)].mean()
    por_cento = ["otif", "otif_na_promessa_de_hoje", "ocupacao"]
    media[por_cento] *= 100
    media.index = media.index.map(e.PLANOS)
    grade = media.rename_axis("Malha").reset_index().rename(columns=colunas)
    formatos = dict(
        zip(colunas.values(), ("%.0f", "%.2f", "%.1f", "%.1f", "%.1f", "%.0f"), strict=True)
    )
    ver_tabela(grade, formatos)


def main() -> None:
    st.set_page_config(page_title="Malha de produtos pesados", page_icon="🚚", layout="wide")
    st.title("Malha de transporte de produtos pesados")
    st.caption(
        "Operação hipotética sobre distâncias, piso de frete e limites de peso públicos. "
        "Os valores comparam a malha proposta com a de hoje."
    )
    if not (resultados().cfg.resultados / "cenarios.json").exists():
        st.error("Ainda não há resultados. Rode `docker compose run --rm malha tudo`.")
        return
    indicadores()
    abas = {
        "Mapa": aba_mapa,
        "Passos": aba_passos,
        "Prazo": aba_prazo,
        "Hubs": aba_hubs,
        "Sensibilidade": aba_sensibilidade,
        "Dia a dia": aba_dia_a_dia,
    }
    for aba, funcao in zip(st.tabs(list(abas)), abas.values(), strict=True):
        with aba:
            funcao()


main()
