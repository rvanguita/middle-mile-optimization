"""As figuras do README e do estudo, em PNG. Cada uma lê só arquivos de `data/resultados/`."""

from __future__ import annotations

import json
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from malha.config import Config
from malha.dominio import montar, paradas
from malha.etapas.comum import ler, ler_plano, ler_tabela
from malha.relatorio import estilo as e
from malha.relatorio.blocos import Resultados

LARGURA = 9.0  # polegadas; a 180 dpi, 1620 px, o dobro do que o GitHub mostra
ESTILO = {
    "font.family": "DejaVu Sans",  # vem com o matplotlib: a figura sai igual em qualquer máquina
    "font.size": 10,
    "text.color": e.TINTA,
    "axes.edgecolor": e.EIXO,
    "axes.labelcolor": e.TINTA_2,
    "axes.titlesize": 12,
    "axes.titleweight": "bold",
    "axes.titlelocation": "left",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.axisbelow": True,
    "grid.color": e.GRADE,
    "grid.linewidth": 0.8,
    "xtick.color": e.TINTA_2,
    "ytick.color": e.TINTA_2,
    "xtick.major.size": 0,
    "ytick.major.size": 0,
    "legend.frameon": False,
    "savefig.dpi": 180,
    "savefig.facecolor": e.FUNDO,
}


def _figura(altura: float, **opcoes) -> tuple[Figure, Axes]:
    return plt.subplots(figsize=(LARGURA, altura), layout="constrained", **opcoes)


def _barras_deitadas(eixo: Axes, nomes: list[str], notas: list[str]) -> None:
    """Nome em cima e nota embaixo, à esquerda de cada barra; sem eixo de valores."""
    eixo.set_yticks(range(len(nomes)), [""] * len(nomes))
    eixo.invert_yaxis()
    eixo.spines["bottom"].set_visible(False)
    eixo.set_xticks([])
    for y, (nome, nota) in enumerate(zip(nomes, notas, strict=True)):
        texto = {
            "xycoords": ("axes fraction", "data"),
            "ha": "right",
            "textcoords": "offset points",
        }
        eixo.annotate(nome, (0, y), xytext=(-8, 1), va="bottom", **texto)
        eixo.annotate(
            nota, (0, y), xytext=(-8, -2), va="top", color=e.TINTA_2, fontsize=8.5, **texto
        )


def passos(cfg: Config) -> Figure:
    """O custo de cada passo, da malha de hoje à proposta."""
    planos = ler(cfg, "malha")["planos"]
    figura, eixo = _figura(3.6)
    custos = [planos[p]["custo"] for p in e.PASSOS]
    cores = [e.DESTAQUE if p == "completa" else e.NEUTRO for p in e.PASSOS]
    eixo.barh(range(len(custos)), custos, height=0.42, color=cores)
    for y, c in enumerate(custos):
        eixo.annotate(e.milhoes(c), (c, y), xytext=(6, 0), textcoords="offset points", va="center")
    notas = [
        f"{e.dias(planos[p]['prazo_medio'])} · {e.porcento(planos[p]['ocupacao'])} de ocupação"
        for p in e.PASSOS
    ]
    _barras_deitadas(eixo, [e.PLANOS[p] for p in e.PASSOS], notas)
    eixo.set_xlim(0, max(custos) * 1.16)
    figura.suptitle("Custo da malha por semana, em cada passo", x=0.005, ha="left", weight="bold")
    return figura


def quando_vale_o_hub(cfg: Config) -> Figure:
    """A economia dos hubs para cada número de lojas por viagem e cada custo fixo.

    A coluna é o que a melhor malha achada economiza. O traço vai até onde nenhuma passa.
    """
    t = ler_tabela(cfg, "quando_vale_o_hub")
    grupos, custos = sorted(t["paradas_por_rota"].unique()), sorted(t["hub_fixo_semana"].unique())
    figura, eixo = _figura(3.8)
    passo, largura = 0.17, 0.09
    for k, (custo, cor) in enumerate(zip(custos, e.rampa(len(custos)), strict=True)):
        ganho = t[t["hub_fixo_semana"] == custo].set_index("paradas_por_rota").loc[grupos]
        x = [i + (k - (len(custos) - 1) / 2) * passo for i in range(len(grupos))]
        achado, maximo = 100 * ganho["parte"], 100 * ganho["parte_maxima"]
        eixo.vlines(x, achado, maximo, color=e.TINTA_2, linewidth=1.2)
        eixo.scatter(x, maximo, marker="_", s=60, color=e.TINTA_2, linewidth=1.2)
        eixo.bar(x, achado, largura, color=cor, label=e.mil(custo))
        for a, valor, topo in zip(x, ganho["parte"], maximo, strict=True):
            casas = 0 if valor >= 0.095 else 1
            nota = {"xytext": (0, 5), "textcoords": "offset points", "ha": "center"}
            eixo.annotate(e.porcento(valor, casas), (a, topo), fontsize=9.5, **nota)
    nomes = {1: "1 loja por viagem", 2: "até 2 lojas", 3: "até 3 lojas"}
    eixo.set_xticks(range(len(grupos)), [nomes[g] for g in grupos], fontsize=10.5, color=e.TINTA)
    eixo.set_yticks([])
    eixo.spines["left"].set_visible(False)
    eixo.margins(y=0.12)
    marcas, rotulos = eixo.get_legend_handles_labels()
    teto = mpl.lines.Line2D([], [], color=e.TINTA_2, lw=1.2, marker="_", markersize=8)
    eixo.legend(
        [*marcas, teto],
        [*rotulos, "máximo possível"],
        title="Custo fixo de um hub, por semana",
        loc="upper right",
        alignment="left",
    )
    figura.suptitle(
        "Quanto os hubs economizam sobre a melhor malha sem hub", x=0.005, ha="left", weight="bold"
    )
    leitura = "Coluna e número: a economia encontrada. Traço: nenhuma malha com hubs passa daí."
    eixo.set_title(leitura, loc="left", fontsize=10, color=e.TINTA_2, weight="normal", pad=10)
    return figura


def curva(cfg: Config) -> Figure:
    """O custo mínimo para cada prazo médio, com a malha de hoje para comparar."""
    t = Resultados(cfg).curva
    hoje = ler(cfg, "malha")["planos"]["hoje"]
    figura, eixo = _figura(4.2)
    x, y = t["prazo_medio"].to_numpy(), t["custo"].to_numpy() / 1e6
    eixo.grid(axis="y")
    eixo.plot(x, y, color=e.DESTAQUE, linewidth=2, zorder=2)
    eixo.scatter(x, y, s=70, color=e.DESTAQUE, edgecolor=e.FUNDO, linewidth=2, zorder=3)
    ponto = (hoje["prazo_medio"], hoje["custo"] / 1e6)
    eixo.scatter(*ponto, s=90, color=e.NEUTRO, edgecolor=e.FUNDO, linewidth=2, zorder=3)
    fundo = {"facecolor": e.FUNDO, "edgecolor": "none", "pad": 1.5}  # tapa a linha da grade
    nota = {"textcoords": "offset points", "fontsize": 9.5, "bbox": fundo}
    eixo.annotate("Hoje", ponto, xytext=(0, 9), ha="center", **nota)
    eixo.annotate(e.milhoes(1e6 * y[0]), (x[0], y[0]), xytext=(11, 0), va="center", **nota)
    eixo.annotate(
        f"Proposta\n{e.milhoes(1e6 * y[-1])}",
        (x[-1], y[-1]),
        xytext=(0, -12),
        ha="center",
        va="top",
        **nota,
    )
    eixo.set_xlabel("Prazo médio, do pedido à entrega (dias)")
    eixo.set_ylim(min(y.min(), ponto[1]) * 0.8, max(y.max(), ponto[1]) * 1.07)
    eixo.set_xticks([*cfg["cenarios"]["prazos"], round(ponto[0], 1)])
    eixo.xaxis.set_major_formatter(lambda v, _: e.numero(v, 1))
    eixo.yaxis.set_major_formatter(lambda v, _: e.numero(v, 1))
    eixo.margins(x=0.08)
    eixo.set_title("Custo mínimo por semana para cada prazo (R$ milhões)", pad=12)
    return figura


def mapa(cfg: Config) -> Figure:
    """As linhas da malha de hoje e as da proposta, cada uma como o caminho entre as paradas."""
    inst = montar(cfg)
    contornos = json.loads((cfg.referencia / "ufs.geojson").read_text(encoding="utf-8"))
    figura, eixos = _figura(5.6, ncols=2)
    ponto = inst.locais[["longitude", "latitude"]]
    folga = pd.Series({"longitude": 2.2, "latitude": 1.6})
    menor, maior = ponto.min() - folga, ponto.max() + folga
    for eixo, nome, titulo in zip(eixos, ("hoje", "completa"), ("Hoje", "Proposta"), strict=True):
        for uf in contornos["features"]:
            for anel in _aneis(uf["geometry"]):
                eixo.fill(*zip(*anel, strict=True), facecolor=e.TERRA, edgecolor=e.FUNDO, lw=1)
        linhas = ler_plano(cfg, nome).frequencia
        for r in linhas.itertuples():
            for a, b in pairwise((r.origem, *paradas(r.linha))):
                eixo.plot(*zip(ponto.loc[a], ponto.loc[b], strict=True), color=e.DESTAQUE, lw=0.8)
        lojas = ponto.loc[inst.lojas]
        eixo.scatter(*lojas.T.to_numpy(), s=16, color=e.TINTA, edgecolor=e.FUNDO, lw=0.8, zorder=3)
        cds = ponto.loc[inst.cds]
        eixo.scatter(
            *cds.T.to_numpy(), s=80, marker="s", color=e.ALERTA, edgecolor=e.FUNDO, lw=1.5, zorder=4
        )
        eixo.set_title(f"{titulo}: {len(linhas)} linhas")
        eixo.set(
            xlim=(menor["longitude"], maior["longitude"]),
            ylim=(menor["latitude"], maior["latitude"]),
            aspect=1.08,  # um grau de latitude é mais comprido que um de longitude, a 22° sul
        )
        eixo.axis("off")
    marcas = {"linestyle": "", "markeredgecolor": e.FUNDO}
    figura.legend(
        handles=[
            mpl.lines.Line2D(
                [], [], marker="s", markersize=9, color=e.ALERTA, label="CD", **marcas
            ),
            mpl.lines.Line2D(
                [], [], marker="o", markersize=6, color=e.TINTA, label="Loja", **marcas
            ),
            mpl.lines.Line2D([], [], color=e.DESTAQUE, lw=1.4, label="Linha de entrega"),
        ],
        loc="outside lower center",
        ncols=3,
    )
    return figura


def _aneis(geometria: dict) -> list[list[tuple[float, float]]]:
    """Os contornos externos de um polígono ou de vários."""
    partes = geometria["coordinates"]
    if geometria["type"] == "Polygon":
        partes = [partes]
    return [[tuple(p[:2]) for p in parte[0]] for parte in partes]


FIGURAS: dict[str, Callable[[Config], Figure]] = {
    "passos": passos,
    "quando_vale_o_hub": quando_vale_o_hub,
    "curva": curva,
    "mapa": mapa,
}


def desenhar(cfg: Config, pasta: Path) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    with mpl.rc_context(ESTILO):
        for nome, funcao in FIGURAS.items():
            figura = funcao(cfg)
            # Sem data nem versão no arquivo: duas rodadas gravam os mesmos bytes.
            figura.savefig(pasta / f"{nome}.png", metadata={"Software": None})
            plt.close(figura)
