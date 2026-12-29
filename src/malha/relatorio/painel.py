"""Painel em Streamlit. Só lê o que as etapas gravaram: não resolve nem simula nada.

streamlit run src/malha/relatorio/painel.py
"""

from __future__ import annotations

import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from malha.config import carregar
from malha.dominio import Instancia, paradas
from malha.etapas.comum import ler_plano, operacao
from malha.etapas.malha import listar_linhas
from malha.relatorio import estilo as e
from malha.relatorio.blocos import Resultados, prazo, resumo, sem_carreta, variacao

ALTURA = 420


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


def mostrar(figura: go.Figure, descricao: str, altura: int = ALTURA) -> None:
    figura.update_layout(
        height=altura,
        margin={"l": 8, "r": 8, "t": 8, "b": 8},
        hoverlabel={"align": "left"},
        separators=",.",
    )
    st.plotly_chart(figura, config={"displayModeBar": False}, alt=descricao)


def numeros(tabela: pd.DataFrame, formatos: dict[str, str], altura: int | str = "auto") -> None:
    colunas = {c: st.column_config.NumberColumn(format=f) for c, f in formatos.items()}
    st.dataframe(tabela, hide_index=True, column_config=colunas, height=altura)


def ver_tabela(tabela: pd.DataFrame, formatos: dict[str, str]) -> None:
    with st.expander("Ver os números"):
        numeros(tabela, formatos)


# --- Abas ----------------------------------------------------------------------------------------


def indicadores() -> None:
    hoje, nova = (resultados().planos[p] for p in ("hoje", "completa"))
    pontos = 100 * (nova["ocupacao"] - hoje["ocupacao"])
    itens = [
        ("Custo por semana", e.milhoes(nova["custo"]), variacao(hoje["custo"], nova["custo"])),
        (
            "Prazo médio no plano",
            e.dias(nova["prazo_medio"]),
            f"hoje, {e.dias(hoje['prazo_medio'])}",
        ),
        ("Ocupação dos veículos", e.porcento(nova["ocupacao"]), f"+{e.numero(pontos)} p.p."),
        (
            "Viagens por semana",
            e.numero(nova["viagens"]),
            variacao(hoje["viagens"], nova["viagens"]),
        ),
    ]
    menos_e_melhor = ("Custo por semana", "Viagens por semana")
    for coluna, (rotulo, valor, delta) in zip(st.columns(len(itens)), itens, strict=True):
        neutro = delta.startswith("hoje")
        cor = "off" if neutro else "inverse" if rotulo in menos_e_melhor else "normal"
        coluna.metric(
            rotulo,
            valor,
            delta.replace("−", "-"),  # é pelo hífen que o Streamlit sabe que caiu
            delta_color=cor,
            delta_arrow="off" if neutro else "auto",
            border=True,
        )


def aba_mapa() -> None:
    inst = instancia()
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
        x=x, y=y, mode="lines", fill="toself", fillcolor=e.TERRA, hoverinfo="skip",
        showlegend=False, line={"color": e.FUNDO, "width": 1},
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
        line={"color": e.DESTAQUE, "width": 1.4},
    )  # fmt: skip
    # Alvos invisíveis no meio de cada trecho: a linha sozinha é fina demais para acertar.
    mx, my, notas = zip(*meio, strict=True)
    figura.add_scatter(
        x=mx, y=my, mode="markers", hovertext=notas, hoverinfo="text", showlegend=False,
        marker={"size": 16, "opacity": 0},
    )  # fmt: skip
    ponto = inst.locais[["longitude", "latitude"]]
    lojas = resultados().tabela("lojas").set_index("loja").join(ponto)
    figura.add_scatter(
        x=lojas["longitude"], y=lojas["latitude"], mode="markers", name="Loja", hoverinfo="text",
        hovertext=[
            f"<b>{r.nome} ({r.uf})</b><br>{e.numero(r.t_por_semana)} t por semana<br>"
            f"Prazo: {e.dias(r.prazo_hoje)} hoje, {e.dias(r.prazo_novo)} na proposta"
            for r in lojas.itertuples()
        ],
        marker={"size": 9, "color": e.TINTA, "line": {"color": e.FUNDO, "width": 2}},
    )  # fmt: skip
    pontos = inst.locais.loc[origens]
    figura.add_scatter(
        x=pontos["longitude"], y=pontos["latitude"], mode="markers", name="CD ou hub",
        hovertext=pontos["nome"], hoverinfo="text",
        marker={"size": 14, "symbol": "square", "color": e.ALERTA,
                "line": {"color": e.FUNDO, "width": 2}},
    )  # fmt: skip
    figura.update_layout(legend={"orientation": "h", "y": 0, "yanchor": "top"}, hovermode="closest")
    lados = ponto.agg(["min", "max"])
    figura.update_xaxes(visible=False, range=lados["longitude"] + [-1, 1], constrain="domain")
    figura.update_yaxes(visible=False, range=lados["latitude"] + [-1, 1], scaleanchor="x")

    esquerda, direita = st.columns([1, 1])
    with esquerda:
        mostrar(figura, f"Mapa das linhas de entrega da malha: {e.PLANOS[nome]}", altura=620)
    colunas = {
        "trajeto": "Linha",
        "saidas": "Dias por semana",
        "ocupacao": "Ocupação (%)",
        "frete": "Frete por semana (R$)",
        "veiculos": "Veículo",
    }
    grade = t.assign(ocupacao=100 * t["ocupacao"])[list(colunas)].rename(columns=colunas)
    with direita:
        st.markdown(f"**{len(t)} linhas**, da que leva mais carga à que leva menos")
        numeros(grade, {"Ocupação (%)": "%.0f", "Frete por semana (R$)": "localized"}, altura=560)


def _nome_da_origem(origem: str | None) -> str:
    return "Todas as origens" if origem is None else instancia().nome(origem)


def aba_resumo() -> None:
    st.markdown(resumo(resultados()))
    planos = resultados().planos
    nomes = [e.PLANOS[p] for p in e.PASSOS]
    custos = [planos[p]["custo"] for p in e.PASSOS]
    figura = go.Figure(
        go.Bar(
            x=custos,
            y=nomes,
            orientation="h",
            width=0.42,
            marker={"color": [e.NEUTRO] * (len(nomes) - 1) + [e.DESTAQUE], "cornerradius": 4},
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
    figura.update_xaxes(visible=False, range=[0, 1.3 * max(custos)])
    figura.update_yaxes(autorange="reversed", ticks="")
    st.markdown("**Custo por semana.** Cada malha muda uma decisão a mais que a de cima.")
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
    formatos = {"Custo (R$)": "localized", "Prazo médio (dias)": "%.2f", "Ocupação (%)": "%.0f"}
    ver_tabela(pd.DataFrame(linhas), formatos | {"Distância máxima do ótimo (%)": "%.1f"})


def aba_prazo() -> None:
    hoje = resultados().planos["hoje"]
    pontos = resultados().curva
    figura = go.Figure()
    for nome, x, y, cor in (
        ("Menor custo para o prazo", pontos["prazo_medio"], pontos["custo"], e.DESTAQUE),
        ("Hoje", [hoje["prazo_medio"]], [hoje["custo"]], e.NEUTRO),
    ):
        figura.add_scatter(
            x=x, y=[v / 1e6 for v in y], name=nome, mode="lines+markers",
            line={"color": cor, "width": 2},
            marker={"size": 11, "color": cor, "line": {"color": e.FUNDO, "width": 2}},
            hovertemplate="<b>R$ %{y:.2f} mi</b> por semana<br>%{x:.2f} dias<extra></extra>",
        )  # fmt: skip
    figura.update_layout(legend={"orientation": "h", "y": 1.02, "yanchor": "bottom"})
    figura.update_xaxes(title="Prazo médio, do pedido à entrega (dias)", tickformat=".1f")
    figura.update_yaxes(title="R$ milhões por semana", tickformat=".1f")
    st.markdown(prazo(resultados()))
    mostrar(figura, "Curva de custo mínimo por prazo médio")
    colunas = {
        "prazo_maximo": "Prazo médio de até (dias)",
        "custo": "Custo (R$)",
        "prazo_medio": "Prazo obtido (dias)",
        "hubs": "Hubs",
        "gap": "Distância máxima do ótimo (%)",
    }
    t = resultados().tabela("curva")
    grade = t.assign(gap=100 * t["gap"])[list(colunas)].rename(columns=colunas)
    formatos = zip(colunas.values(), ("%.2f", "localized", "%.2f", "%d", "%.1f"), strict=True)
    ver_tabela(grade, dict(formatos))


def aba_hubs() -> None:
    t = resultados().tabela("quando_vale_o_hub")
    figura = go.Figure()
    custos = t.groupby("hub_fixo_semana")
    for cor, (custo, g) in zip(e.rampa(len(custos)), custos, strict=True):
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
        bargap=0.75,
        bargroupgap=0.15,
        legend={"title": "Custo fixo de um hub, por semana", "x": 1, "xanchor": "right", "y": 1},
    )
    figura.update_yaxes(title="Economia sobre a melhor malha sem hub (%)", rangemode="tozero")
    st.markdown(
        "A coluna é o que a melhor malha encontrada economiza. "
        "O traço vai até onde nenhuma malha com hubs passa."
    )
    raio = resultados().cfg["limites"]["raio_do_hub_km"]
    st.markdown(
        "Todas as malhas da grade cumprem o prazo médio de hoje. Ela supõe que o hub só atenda "
        f"loja a até {e.numero(raio)} km e que a loja receba carreta. {sem_carreta(resultados())}"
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
    formatos = {n: "localized" for n in list(colunas.values())[1:4]}
    formatos |= {"Economia (%)": "%.1f", "Economia máxima (%)": "%.1f"}
    ver_tabela(grade[list(colunas)].rename(columns=colunas), formatos)


def _quantos_hubs(abertos: str | float) -> str:
    n = len(abertos.split()) if isinstance(abertos, str) else 0
    return "nenhum hub" if not n else f"{n} hub" + "s" * (n > 1)


def aba_sensibilidade() -> None:
    t = resultados().tabela("sensibilidade").sort_values("reducao", ascending=False)
    figura = go.Figure(
        go.Bar(
            x=100 * t["reducao"],
            y=t["nome"],
            orientation="h",
            width=0.5,
            marker={
                "color": [e.DESTAQUE if x == "base" else e.NEUTRO for x in t["cenario"]],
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
    figura.update_xaxes(visible=False, range=[0, 130 * t["reducao"].max()])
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
        "hub_parte": "Economia dos hubs (%)",
        "hub_parte_maxima": "Economia máxima dos hubs (%)",
        "gap": "Distância máxima do ótimo (%)",
    }
    por_cento = {x: 100 * t[x] for x in ("reducao", "hub_parte", "hub_parte_maxima", "gap")}
    formatos = {"Hoje (R$)": "localized", "Melhor malha (R$)": "localized"}
    formatos |= {n: "%.1f" for n in list(colunas.values())[3:]}
    ver_tabela(t.assign(**por_cento)[list(colunas)].rename(columns=colunas), formatos)


def aba_dia_a_dia() -> None:
    nomes = resultados().json("cenarios")["simulacao"]["nomes"]
    t = resultados().tabela("simulacao")
    casos = {"normal": "Dia a dia normal"} | nomes
    todos = t[(t["janela"] == "periodo") & t["caso"].isin(list(casos))]
    caso = st.segmented_control(
        "Caso", list(casos), default="normal", format_func=casos.get, required=True
    )
    t = todos[todos["caso"] == caso]
    medidas = {"custo": ("Custo por semana (R$ milhões)", 1e-6), "otif": ("OTIF (%)", 100)}
    for coluna, (medida, (titulo, vezes)) in zip(st.columns(2), medidas.items(), strict=True):
        figura = go.Figure()
        for plano, g in t.groupby("plano", sort=False):
            figura.add_box(
                x=vezes * g[medida], name=e.PLANOS[plano], boxpoints="all", pointpos=0, jitter=0.6,
                fillcolor="rgba(0,0,0,0)", line={"width": 0}, showlegend=False,
                marker={"size": 8, "opacity": 0.6,
                        "color": e.DESTAQUE if plano == "completa" else e.NEUTRO},
                hovertemplate="<b>%{x:.2f}</b><extra></extra>",
            )  # fmt: skip
        # O eixo é o mesmo em todos os casos: ao trocar de caso, o que anda são os pontos.
        menor, maior = vezes * todos[medida].min(), vezes * todos[medida].max()
        folga = 0.05 * (maior - menor)
        figura.update_xaxes(range=[menor - folga, maior + folga], tickformat=".1f")
        figura.update_yaxes(autorange="reversed", ticks="")
        with coluna:
            st.markdown(f"**{titulo}**, uma marca por réplica")
            mostrar(figura, f"{titulo} em cada réplica da simulação", altura=300)
    st.caption(
        "O OTIF usa a data que cada malha promete, e a malha com hubs promete prazos mais longos. "
        "A tabela traz também o OTIF com a promessa de hoje, a mesma para todas."
    )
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
    formatos = ("localized", "%.2f", "%.1f", "%.1f", "%.1f", "%.0f")
    ver_tabela(grade, dict(zip(colunas.values(), formatos, strict=True)))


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
        "Resumo": aba_resumo,
        "Mapa": aba_mapa,
        "Prazo": aba_prazo,
        "Hubs": aba_hubs,
        "Sensibilidade": aba_sensibilidade,
        "Dia a dia": aba_dia_a_dia,
    }
    for aba, funcao in zip(st.tabs(list(abas)), abas.values(), strict=True):
        with aba:
            funcao()


main()
