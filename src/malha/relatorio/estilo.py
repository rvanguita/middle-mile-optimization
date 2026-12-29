"""Nomes, cores e números como o leitor os vê, nas figuras, nos textos e no painel.

A cor diz o que a coisa é, e não a posição dela no gráfico: a malha proposta é azul em todo lugar.
"""

from __future__ import annotations

import numpy as np

PLANOS = {
    "hoje": "Hoje",
    "veiculo_certo": "Veículo certo",
    "direta": "CD e frequência revistos",
    "hubs": "Hubs, uma loja por viagem",
    "localizacao": "Hubs decididos antes, com rotas",
    "direta_rotas": "Sem hub, rotas decididas depois",
    "hubs_rotas": "Hubs, rotas decididas depois",
    "completa": "Proposta: tudo decidido junto",
}
PASSOS = ("hoje", "veiculo_certo", "direta", "hubs", "completa")

# O que comparar entre duas malhas: nome e unidade de cada medida de `plano.medir`.
INDICADORES = {
    "custo": ("Custo por semana", "R$"),
    "custo_por_t": ("Custo por tonelada", "R$"),
    "custo_por_viagem": ("Frete por viagem", "R$"),
    "viagens": ("Viagens por semana", "viagens"),
    "km_ida": ("Quilômetros carregados por semana", "km"),
    "km_vazio_parte": ("Quilômetros vazios", "%"),
    "ocupacao": ("Ocupação média dos veículos", "%"),
    "paradas_por_viagem": ("Lojas por viagem de entrega", "lojas"),
    "recebimentos_por_loja": ("Entregas por loja e semana", "entregas"),
    "prazo_medio": ("Prazo médio", "dias"),
    "prazo_maximo": ("Prazo da pior entrega", "dias"),
}

TINTA = "#191919"  # títulos e valores
TINTA_2 = "#666666"  # eixos, legendas e notas
GRADE = "#e7e7e7"
EIXO = "#c2c2c2"
FUNDO = "#ffffff"
TERRA = "#ececec"  # os estados, no mapa
DESTAQUE = "#257de0"  # a malha proposta
NEUTRO = "#8c8c8c"  # a de hoje e as intermediárias
ALERTA = "#f47230"
RAMPA = ("#84b9f3", "#338ced", "#1757ac")  # níveis em ordem, como o custo do hub: do menor ao maior


def rampa(niveis: int) -> list[str]:
    """Uma cor por nível, da mais clara à mais escura. Com três níveis, são as da RAMPA."""
    canais = np.array([[int(cor[i : i + 2], 16) for i in (1, 3, 5)] for cor in RAMPA]).T
    onde, pontos = np.linspace(0, len(RAMPA) - 1, niveis), range(len(RAMPA))
    tons = zip(*(np.interp(onde, pontos, canal) for canal in canais), strict=True)
    return ["#" + "".join(f"{round(x):02x}" for x in tom) for tom in tons]


def numero(valor: float, casas: int = 0) -> str:
    """1234.5 → "1.234,5", com o sinal de menos tipográfico."""
    texto = f"{abs(valor):,.{casas}f}".translate(str.maketrans(",.", ".,"))
    negativo = valor < 0 and any(algarismo in texto for algarismo in "123456789")
    return f"−{texto}" if negativo else texto


def reais(valor: float, casas: int = 0) -> str:
    texto = numero(valor, casas)
    return f"−R$ {texto[1:]}" if texto.startswith("−") else f"R$ {texto}"


def milhoes(valor: float, casas: int = 2) -> str:
    return f"{reais(valor / 1e6, casas)} mi"


def mil(valor: float) -> str:
    return f"{reais(valor / 1e3)} mil"


def porcento(fracao: float, casas: int = 0) -> str:
    return f"{numero(100 * fracao, casas)}%"


def dias(valor: float, casas: int = 1) -> str:
    return f"{numero(valor, casas)} {'dias' if abs(valor) >= 2 else 'dia'}"


def lista(itens: list[str]) -> str:
    """["a", "b", "c"] → "a, b e c"."""
    return " e ".join([", ".join(itens[:-1]), itens[-1]]) if len(itens) > 1 else "".join(itens)
