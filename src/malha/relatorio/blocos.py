"""Os números dos textos: cada bloco é uma tabela ou frase refeita dos arquivos de resultado.

No Markdown, um bloco fica entre `<!-- tabela:nome -->` e `<!-- fim:nome -->`. O texto fora deles é
escrito à mão e não traz número medido; `tests/test_textos.py` cobra isso.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import cache, partial

import pandas as pd

from malha.config import Config
from malha.dominio import montar
from malha.etapas.comum import ler, ler_tabela
from malha.relatorio import estilo as e

NUMERO = re.compile(r"[+−]?(R\$ )?\d|–?$")  # começa como número, ou é vazio ou traço
MARCADOR = re.compile(r"(<!-- tabela:(\w+) -->\n)(.*?)(<!-- fim:\2 -->)", re.DOTALL)
ERROS = {
    "remessa_duplicada": ("Remessa registrada duas vezes", "fica o primeiro registro"),
    "peso_em_quilos": ("Peso em quilos, e não em toneladas", "divide por mil"),
    "volume_ausente": ("Volume em branco", "refaz pela quantidade de paletes"),
    "remessa_sem_viagem": ("Remessa de uma viagem que não existe", "sai da análise de viagens"),
    "loja_pelo_nome": ("Loja escrita pelo nome, com variações", "troca pelo código"),
    "datas_trocadas": ("Chegada antes da saída", "inverte as duas"),
    "frete_zerado": ("Frete zerado", "refaz pela tabela de frete"),
}
OTIMO = "Distância máxima do ótimo"
NAO_CABE = (
    "¹ Não caberia na operação: passa de um limite, como a capacidade de um CD, o número de "
    "veículos por dia numa loja ou o prazo máximo."
)


class Resultados:
    """Os arquivos de `data/resultados/`, lidos quando um bloco pede."""

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.json = cache(partial(ler, cfg))
        self.tabela = cache(partial(ler_tabela, cfg))

    @property
    def planos(self) -> dict[str, dict]:
        return self.json("malha")["planos"]

    @property
    def curva(self) -> pd.DataFrame:
        """Os pontos da curva, sem os que repetem o prazo do anterior."""
        t = self.tabela("curva").sort_values("prazo_medio")
        return t[t["prazo_medio"].diff().fillna(1) > 0.02]

    def nome(self, local: str) -> str:
        """O nome de um CD, hub ou loja a partir do código."""
        papel, _, chave = local.partition("_")
        if papel in ("cd", "hub"):
            return self.cfg[f"{papel}s"][chave]["nome"]
        return self.tabela("lojas").set_index("loja").at[local, "nome"]

    def ganho_do_hub(self, lojas_por_viagem: int) -> dict:
        """Uma célula da grade, com o custo fixo do config."""
        t = self.tabela("quando_vale_o_hub")
        base = t["hub_fixo_semana"] == self.cfg["custos"]["hub_fixo_semana"]
        return t[base & (t["paradas_por_rota"] == lojas_por_viagem)].iloc[0].to_dict()


Bloco = Callable[[Resultados], str]
BLOCOS: dict[str, Bloco] = {}


def bloco(funcao: Bloco) -> Bloco:
    BLOCOS[funcao.__name__] = funcao
    return funcao


def preencher(texto: str, r: Resultados) -> str:
    """O texto com todos os blocos refeitos."""
    return MARCADOR.sub(lambda m: f"{m[1]}{BLOCOS[m[2]](r).strip()}\n{m[4]}", texto)


def tabela(cabecalho: list[str], linhas: list[list]) -> str:
    """Tabela em Markdown. Coluna só com números fica à direita; a primeira nunca fica."""
    linhas = [[str(celula) for celula in linha] for linha in linhas]
    marcas = ["---"] + [
        "---:" if all(NUMERO.match(linha[n]) for linha in linhas) else "---"
        for n in range(1, len(cabecalho))
    ]
    return "\n".join(f"| {' | '.join(x)} |" for x in (cabecalho, marcas, *linhas))


def marcar(valor: str, malha: dict) -> str:
    """O valor de uma malha que não caberia na operação leva a nota de NAO_CABE."""
    return valor if malha.get("cabe", True) else f"{valor} ¹"


def com_nota(texto: str) -> str:
    """O texto com a explicação da marca, se alguém a usou."""
    return f"{texto}\n\n{NAO_CABE}" if " ¹" in texto else texto


def com_sinal(texto: str) -> str:
    """Põe o + na frente do que é positivo. Zero e negativo ficam como estão."""
    positivo = not texto.startswith("−") and any(c in texto for c in "123456789")
    return f"+{texto}" if positivo else texto


def variacao(antes: float, depois: float, casas: int = 0) -> str:
    return com_sinal(e.porcento(depois / antes - 1, casas))


def faixa_do_ganho(antes: dict, depois: dict) -> tuple[float, float]:
    """O menor e o maior ganho possíveis entre duas malhas que o solver não fechou.

    O ótimo de cada uma está entre o limite inferior e o custo encontrado.
    """
    return 1 - depois["custo"] / antes["limite"], 1 - depois["limite"] / antes["custo"]


def longe_do_otimo(*malhas: dict) -> str:
    """Por que uma comparação traz uma faixa, e não um número só."""
    pior = max(1 - m["limite"] / m["custo"] for m in malhas)
    return f"as duas malhas podem estar a até {e.porcento(pior, 1)} do ótimo"


def mudanca(d: dict[str, float], unidade: Callable[[float], str]) -> str:
    """Uma diferença e o intervalo dela, sem sinal: "sobe 0,11 dia (0,10 a 0,11)"."""
    if d["de"] <= 0 <= d["ate"]:
        return f"não muda de forma clara ({e.numero(d['de'], 2)} a {e.numero(d['ate'], 2)})"
    menor, maior = sorted((abs(d["de"]), abs(d["ate"])))
    verbo = "sobe" if d["media"] > 0 else "cai"
    faixa = f"{e.numero(menor, 2)} a {e.numero(maior, 2)}"
    return f"{verbo} {unidade(abs(d['media']))} ({faixa})"


def pontos(valor: float) -> str:
    return f"{e.numero(valor, 2)} ponto{'s percentuais' if valor >= 2 else ' percentual'}"


# --- O resultado ---------------------------------------------------------------------------------


@bloco
def resumo(r: Resultados) -> str:
    hoje, nova, antes, direta = (r.planos[p] for p in ("hoje", "completa", "localizacao", "direta"))
    lojas_por_viagem = r.cfg["limites"]["paradas_por_rota"]
    uma, varias = r.ganho_do_hub(1), r.ganho_do_hub(lojas_por_viagem)
    abertos = len(nova["hubs_abertos"])
    menos, sobre_a_direta, junto = (1 - nova["custo"] / x["custo"] for x in (hoje, direta, antes))
    junto_de, junto_ate = faixa_do_ganho(antes, nova)
    casos = r.json("cenarios")["simulacao"]["casos"]
    simulado = {p: e.dias(casos["normal"][p]["prazo_medio"]["media"]) for p in ("hoje", "completa")}
    raio = e.numero(r.cfg["cenarios"]["sensibilidade"]["hub_longe"]["limites"]["raio_do_hub_km"])
    sem, longe = (
        r.json("cenarios")["sensibilidade"][caso]["hub"] for caso in ("sem_carreta", "hub_longe")
    )
    otif = {
        (caso, p): e.porcento(casos[caso][p]["otif"]["media"], 1)
        for caso in ("normal", "demanda_acima")
        for p in ("hoje", "completa")
    }
    itens = [
        f"**{e.porcento(menos)} mais barata que a de hoje, com quase o mesmo prazo.** A malha "
        f"proposta custa {e.milhoes(nova['custo'])} por semana, contra {e.milhoes(hoje['custo'])}. "
        f"O prazo médio é de {e.dias(nova['prazo_medio'])} no plano, contra "
        f"{e.dias(hoje['prazo_medio'])} hoje; na simulação, de {simulado['completa']}, contra "
        f"{simulado['hoje']}. A melhor malha sem hub e com uma loja por viagem custa "
        f"{e.milhoes(direta['custo'])} em {e.dias(direta['prazo_medio'])}; contra ela, a economia "
        f"é de {e.porcento(sobre_a_direta)}.",
        f"**{f'{abertos} hubs' if abertos else 'Nenhum hub'}, se a loja recebe carreta.** Quando "
        f"cada viagem atende uma loja só, abrir hubs economiza {e.porcento(uma['parte'])}. Quando "
        f"pode atender até {lojas_por_viagem}, nenhuma malha com hubs economiza mais que "
        f"{e.porcento(varias['parte_maxima'], 1)}, ou {e.porcento(longe['parte_maxima'], 1)} se o "
        f"hub puder atender loja a até {raio} km. Sem carreta na loja, a conta muda: a melhor "
        f"malha abre {len(sem['abertos'])} e economiza {e.porcento(sem['parte'], 1)}.",
        f"**Decidir tudo junto vale {e.porcento(junto)}.** Escolher os hubs primeiro e o resto "
        f"depois leva a {e.milhoes(antes['custo'])} por semana, com prazo médio de "
        f"{e.dias(antes['prazo_medio'])}. O ganho exato fica entre {e.porcento(junto_de, 1)} e "
        f"{e.porcento(junto_ate, 1)}, porque {longe_do_otimo(antes, nova)}.",
        f"**O preço é ter menos folga.** Na simulação do dia a dia, {otif['normal', 'completa']} "
        f"dos pedidos chegam inteiros e no prazo, contra {otif['normal', 'hoje']} na malha de "
        f"hoje. Se a demanda vier 10% acima do plano, são {otif['demanda_acima', 'completa']}, "
        f"contra {otif['demanda_acima', 'hoje']}.",
    ]
    return "\n".join(f"- {item}" for item in itens)


@bloco
def passos(r: Resultados) -> str:
    linhas, antes = [], None
    for nome in e.PASSOS:
        m = r.planos[nome]
        linhas.append(
            [
                e.PLANOS[nome],
                marcar(e.milhoes(m["custo"]), m),
                variacao(antes, m["custo"], 1) if antes else "",
                e.dias(m["prazo_medio"]),
                e.porcento(m["ocupacao"]),
                len(m["hubs_abertos"]),
                e.porcento(m["gap"], 1) if "gap" in m else "",
            ]
        )
        antes = m["custo"]
    cabecalho = ["Malha", "Custo por semana", "Sobre a anterior", "Prazo médio", "Ocupação"]
    return com_nota(tabela([*cabecalho, "Hubs", OTIMO], linhas))


@bloco
def indicadores(r: Resultados) -> str:
    uma_casa = partial(e.numero, casas=1)
    formatos = {"R$": e.reais, "%": e.porcento, "dias": uma_casa}
    formatos |= {"lojas": uma_casa, "entregas": uma_casa}
    hoje, nova = r.planos["hoje"], r.planos["completa"]
    linhas = []
    for m, (nome, unidade) in e.INDICADORES.items():
        valor = formatos.get(unidade, e.numero)
        rotulo = f"{nome} (dias)" if unidade == "dias" else nome
        muda = variacao(hoje[m], nova[m])
        if unidade == "%":
            muda = com_sinal(f"{e.numero(100 * (nova[m] - hoje[m]))} p.p.")
        linhas.append([rotulo, valor(hoje[m]), valor(nova[m]), muda])
    return tabela(["Indicador", "Hoje", "Proposta", "Variação"], linhas)


@bloco
def custos(r: Resultados) -> str:
    partes = {
        "frete_direto": "Frete do CD às lojas",
        "frete_ate_o_hub": "Frete do CD ao hub",
        "frete_do_hub": "Frete do hub às lojas",
        "hub_fixo": "Custo fixo dos hubs",
        "hub_manuseio": "Manuseio nos hubs",
        "custo": "**Total**",
    }
    nomes = ("hoje", "direta", "hubs", "localizacao", "completa")
    linhas = [
        [rotulo, *(e.numero(r.planos[p][m] / 1e3) if r.planos[p][m] else "–" for p in nomes)]
        for m, rotulo in partes.items()
    ]
    linhas.append(["Prazo médio", *(e.dias(r.planos[p]["prazo_medio"]) for p in nomes)])
    gaps = [r.planos[p].get("gap") for p in nomes]
    linhas.append([OTIMO, *("–" if gap is None else e.porcento(gap, 1) for gap in gaps)])
    return tabela(["R$ mil por semana", *(e.PLANOS[p] for p in nomes)], linhas)


@bloco
def frota(r: Resultados) -> str:
    linhas = [
        [v["nome"], *(e.numero(r.planos[p][f"frota_{nome}"]) for p in ("hoje", "completa"))]
        for nome, v in r.cfg["veiculos"].items()
    ]
    return tabela(["Veículos ocupados na semana", "Hoje", "Proposta"], linhas)


@bloco
def linhas_da_proposta(r: Resultados) -> str:
    t, hoje = r.tabela("linhas"), r.json("diagnostico")["fluxos"]["trechos"]
    quantas = t["paradas"].value_counts().sort_index()
    partes = [f"{n} param em {x} loja{'s' * (x > 1)}" for x, n in quantas.items()]
    return (
        f"A proposta tem {len(t)} linhas, contra {hoje} hoje: {e.lista(partes)}. A mais longa "
        f"roda {e.numero(t['km_ida'].max())} km até a última parada."
    )


@bloco
def por_cd(r: Resultados) -> str:
    cds = sorted(r.json("malha")["por_cd"].values(), key=lambda x: x["novo"] - x["hoje"])
    linhas = [
        [x["nome"], e.mil(x["hoje"]), e.mil(x["novo"]), e.mil(x["novo"] - x["hoje"])] for x in cds
    ]
    return tabela(["Frete por semana que sai de", "Hoje", "Proposta", "Diferença"], linhas)


@bloco
def lojas(r: Resultados) -> str:
    x, total = r.json("malha")["lojas"], len(r.tabela("lojas"))
    iguais = total - x["mais_rapidas"] - x["mais_lentas"]
    return (
        f"Das {total} lojas, {x['mais_rapidas']} passam a receber mais rápido (até "
        f"{e.dias(x['maior_ganho_dias'])} a menos), {iguais} ficam como estão e "
        f"{x['mais_lentas']} esperam mais (até {e.dias(x['maior_atraso_dias'])} a mais)."
    )


# --- Exercícios 1 a 5 ----------------------------------------------------------------------------


@bloco
def operacao(r: Resultados) -> str:
    d, t = r.json("dados"), r.planos["hoje"]["toneladas"]
    return tabela(
        ["O que existe", "Quanto"],
        [
            ["Lojas, em municípios reais", f"{d['lojas']}, em {d['estados']} estados"],
            ["Centros de distribuição", d["cds"]],
            ["Hubs candidatos", d["hubs_candidatos"]],
            ["Famílias de produto", len(r.cfg["familias"])],
            ["Tipos de veículo", len(r.cfg["veiculos"])],
            ["Carga por semana", f"{e.numero(t)} t"],
            ["Histórico", f"{d['semanas']} semanas"],
            ["Pedidos no histórico", e.numero(d["pedidos"])],
            ["Viagens no histórico", e.numero(d["viagens"])],
        ],
    )


@bloco
def veiculos(r: Resultados) -> str:
    linhas = [
        [
            v.nome,
            e.numero(v.carga_t, 1),
            e.numero(v.volume_m3),
            e.reais(v.ccd, 2),
            e.reais(v.cc),
            "sim" if v.na_loja else "não",
        ]
        for v in montar(r.cfg).veiculos.values()
    ]
    cabecalho = ["Veículo", "Carga (t)", "Volume (m³)", "Por km", "Por viagem", "Entra em loja"]
    return tabela(cabecalho, linhas)


@bloco
def familias(r: Resultados) -> str:
    cds = r.cfg["cds"].values()
    linhas = [
        [
            f["nome"],
            f["unidade"],
            e.numero(f["peso_t"], 2),
            e.numero(f["volume_m3"], 2),
            e.lista([c["nome"].removeprefix("CD ") for c in cds if familia in c["familias"]]),
        ]
        for familia, f in r.cfg["familias"].items()
    ]
    return tabela(["Família", "Unidade", "Peso (t)", "Volume (m³)", "CDs que têm"], linhas)


@bloco
def limpeza(r: Resultados) -> str:
    postos, x = r.json("dados")["erros_inseridos"], r.json("diagnostico")["limpeza"]
    linhas = [
        [nome, acao, e.numero(postos[erro]), e.numero(x["por_erro"][erro])]
        for erro, (nome, acao) in ERROS.items()
    ]
    linhas.append(["**Total**", "", e.numero(x["inseridos"]), e.numero(x["achados"])])
    vezes = r.json("diagnostico")["totais"]["peso_sem_limpar_sobre_certo"]
    return (
        tabela(["Erro", "O que a limpeza faz", "Inseridos", "Achados"], linhas)
        + f"\n\nSem a limpeza, a soma do peso daria {e.numero(vezes, 1)} vezes o valor certo, "
        "quase tudo por causa das remessas registradas em quilos."
    )


@bloco
def diagnostico(r: Resultados) -> str:
    x = r.json("diagnostico")["ano"]
    return tabela(
        ["Média das semanas do histórico", "Valor"],
        [
            ["Frete por semana", e.milhoes(x["custo_por_semana"])],
            ["Viagens por semana", e.numero(x["viagens_por_semana"])],
            ["Custo por tonelada", e.reais(x["custo_por_t"])],
            ["Custo por viagem", e.reais(x["custo_por_viagem"])],
            ["Ocupação média", e.porcento(x["ocupacao"])],
            ["Quilômetros vazios", e.porcento(x["km_vazio"])],
            ["Prazo médio", e.dias(x["prazo_medio"])],
            ["OTIF", e.porcento(x["otif"], 1)],
        ],
    )


@bloco
def matriz_od(r: Resultados) -> str:
    """Toneladas de cada CD para cada estado, e o que cada estado custa por tonelada."""
    t = r.tabela("matriz_od_uf")
    carga = t.pivot(index="uf", columns="origem", values="t_por_semana")
    total = t.groupby("uf")[["t_por_semana", "frete_por_semana"]].sum()
    cds = [f"cd_{c}" for c in r.cfg["cds"]]
    linhas = [
        [
            uf,
            *(e.numero(x) if pd.notna(x := carga.at[uf, cd]) else "–" for cd in cds),
            e.numero(total.at[uf, "t_por_semana"]),
            e.reais(total.at[uf, "frete_por_semana"] / total.at[uf, "t_por_semana"]),
        ]
        for uf in total.sort_values("t_por_semana", ascending=False).index
    ]
    cabecalho = ["Destino", *(r.nome(cd) for cd in cds), "Total", "Frete por tonelada"]
    return tabela(cabecalho, linhas)


@bloco
def fluxos(r: Resultados) -> str:
    x = r.json("diagnostico")["fluxos"]
    linhas = [
        [
            f"{r.nome(f.origem)} → {r.nome(f.destino)}",
            e.numero(f.km),
            e.porcento(f.ocupacao),
            e.reais(f.frete_por_t),
            e.mil(f.frete_do_vazio_por_semana),
        ]
        for f in r.tabela("fluxos_ruins").head(5).itertuples()
    ]
    cabecalho = ["Trecho", "km", "Ocupação", "Frete por tonelada", "Pago por espaço vazio"]
    return (
        f"De cada R$ 100 de frete, {e.reais(100 * x['parte_do_frete_no_vazio'])} pagam espaço que "
        f"vai vazio. Metade disso está em {x['trechos_com_metade_do_vazio']} dos {x['trechos']} "
        f"trechos. Os cinco piores, por semana:\n\n{tabela(cabecalho, linhas)}"
    )


@bloco
def consolidacao(r: Resultados) -> str:
    x = r.json("diagnostico")["consolidacao"]
    linhas = [
        [
            f"{r.nome(c.origem)} → {c.uf}",
            c.lojas,
            e.numero(c.viagens_hoje),
            e.numero(c.viagens_cheias),
        ]
        for c in r.tabela("consolidacao").head(5).itertuples()
    ]
    return (
        f"Se cada CD juntasse as cargas de um mesmo estado, {e.numero(x['viagens_hoje'])} viagens "
        f"por semana virariam {e.numero(x['viagens_cheias'])}. É um teto: ignora a distância entre "
        "as lojas e o prazo. Onde há mais a juntar:\n\n"
        + tabela(["CD e estado", "Lojas", "Viagens hoje", "Viagens cheias"], linhas)
    )


@bloco
def gargalos(r: Resultados) -> str:
    linhas = [
        [
            r.nome(g.origem),
            e.numero(g.capacidade_t),
            e.porcento(g.uso_medio),
            e.porcento(g.uso_maximo),
            g.semanas_acima,
        ]
        for g in r.tabela("gargalos").itertuples()
    ]
    cabecalho = ["CD", "Capacidade (t por semana)", "Uso médio", "Pior semana", "Semanas acima"]
    return tabela(cabecalho, linhas)


@bloco
def transporte(r: Resultados) -> str:
    x = r.json("transporte")
    linhas = [
        [
            c["nome"],
            *(e.numero(c[k]) for k in ("capacidade_t", "t_hoje", "t_otimo")),
            e.reais(c["valor_de_1_t"]) if c["valor_de_1_t"] > 0.005 else "–",
        ]
        for c in x["cds"].values()
    ]
    cabecalho = ["CD", "Capacidade (t)", "Hoje (t)", "Ótimo (t)", "Vale 1 t a mais"]
    pago = x["frete_pago_na_troca"] / x["frete_pago_hoje"] - 1
    return (
        f"Com a carreta sempre cheia, trocar o CD de {x['lojas_que_trocam_de_cd']} lojas baixaria "
        f"o frete em {e.porcento(x['reducao'], 1)}. São {e.numero(x['t_que_trocam_de_cd'])} t por "
        f"semana que mudam de origem.\n\n{tabela(cabecalho, linhas)}\n\n"
        "Mas a carreta de hoje não anda cheia. Com os mesmos dias e o mesmo veículo, essa troca "
        f"{'aumenta' if pago > 0 else 'baixa'} o frete pago em {e.porcento(abs(pago), 1)}: as "
        f"viagens vão de {e.numero(x['viagens_hoje'])} para {e.numero(x['viagens_na_troca'])} por "
        "semana."
    )


@bloco
def localizacao(r: Resultados) -> str:
    x, orlib = r.json("hubs")["malha"], r.json("hubs")["orlib"]
    linhas = [[r.nome(h), e.numero(x["t_por_hub"][h])] for h in x["abertos"]]
    linhas.append(["Direto do CD", e.numero(x["t_por_hub"]["direto"])])
    return (
        f"O modelo de localização abre {len(x['abertos'])} hubs e baixa o custo de "
        f"{e.milhoes(x['custo_sem_hub'])} para {e.milhoes(x['custo'])} por semana. Benders chega "
        f"ao mesmo valor em {x['iteracoes']} iterações; nas {orlib['instancias']} instâncias da "
        f"OR-Library, a mediana foi de {orlib['iteracoes_mediana']:.0f}.\n\n"
        + tabela(["Por onde passa", "t por semana"], linhas)
    )


@bloco
def cargas(r: Resultados) -> str:
    x, t = r.json("cargas"), r.tabela("cargas")
    errou, um = t["frete_heuristica"] > t["frete_exato"] + 0.01, t["veiculos_exato"] == 1
    linhas = [
        [e.PLANOS[p], c["linhas"], c["cabem_no_dia"], c["cabem_na_semana"]]
        for p, c in x["em_paletes"].items()
    ]
    return (
        f"Foram {x['casos']} cargas, as da semana {x['semana']} do histórico. A heurística acertou "
        f"o ótimo em {x['heuristica_igual']} delas. No total, gastou "
        f"{e.porcento(x['heuristica_acima'], 1)} a mais de frete; no pior caso, "
        f"{e.porcento(x['heuristica_pior_caso'])}.\n\n"
        f"Os erros por tamanho: {(errou & um).sum()} nas {um.sum()} cargas que cabem em um "
        f"veículo e {(errou & ~um).sum()} nas {(~um).sum()} que pedem dois ou mais.\n\n"
        "Os planos cabem em paletes inteiros:\n\n"
        + tabela(["Malha", "Linhas", "Cabem no pior dia", "Cabem na semana"], linhas)
    )


@bloco
def rotas(r: Resultados) -> str:
    x = r.json("rotas")
    linhas = [
        [
            e.PLANOS[p],
            e.milhoes(x[p]["custo_antes"]),
            marcar(e.milhoes(x[p]["custo"]), x[p]),
            variacao(x[p]["custo_antes"], x[p]["custo"], 1),
            e.dias(x[p]["prazo_medio"], 2),
        ]
        for p in ("direta", "hubs", "completa")
    ]
    cabecalho = ["Malha", "Antes do roteirizador", "Depois", "Variação", "Prazo médio depois"]
    return com_nota(tabela(cabecalho, linhas))


# --- Exercício 7: cenários -----------------------------------------------------------------------


@bloco
def curva(r: Resultados) -> str:
    linhas = [
        [
            "sem limite" if p.prazo_maximo > 30 else e.dias(p.prazo_maximo),
            e.milhoes(p.custo),
            e.dias(p.prazo_medio, 2),
            p.hubs,
            e.porcento(p.gap, 1),
        ]
        for p in r.tabela("curva").itertuples()
    ]
    cabecalho = ["Prazo médio de até", "Custo por semana", "Prazo obtido", "Hubs", OTIMO]
    return tabela(cabecalho, linhas)


@bloco
def prazo(r: Resultados) -> str:
    t, hoje, final = r.tabela("curva"), r.planos["hoje"], r.planos["completa"]
    rapido = t.iloc[0]
    # O ponto mais perto da proposta que tira ao menos 0,3 dia; se não houver, o mais rápido.
    antes = t[t["prazo_medio"] <= final["prazo_medio"] - 0.3]
    perto = antes.iloc[-1] if len(antes) else rapido
    ganho = final["prazo_medio"] - perto["prazo_medio"]
    de, ate = max(0.0, perto["limite"] - final["custo"]), perto["custo"] - final["limite"]
    frases = [
        f"Tirar {e.dias(ganho, 2)} do prazo médio custa {e.mil(perto['custo'] - final['custo'])} "
        f"por semana ({variacao(final['custo'], perto['custo'], 1)}). O valor exato fica entre "
        f"{e.mil(de)} e {e.mil(ate)}, porque {longe_do_otimo(perto, final)}."
    ]
    if len(antes) > 1:
        frases.append(
            f"Tirar mais que isso encarece rápido: entregar em {e.dias(rapido['prazo_medio'])} "
            f"custa {e.milhoes(rapido['custo'])}."
        )
    frases.append(
        f"Hoje se gastam {e.milhoes(hoje['custo'])} para entregar em {e.dias(hoje['prazo_medio'])}."
    )
    return " ".join(frases)


@bloco
def hub(r: Resultados) -> str:
    t = r.tabela("quando_vale_o_hub").set_index(["paradas_por_rota", "hub_fixo_semana"])
    lojas_por_viagem, custos_do_hub = (sorted(nivel) for nivel in t.index.levels)
    linhas = []
    for n in lojas_por_viagem:
        celulas = [t.loc[(n, c)] for c in custos_do_hub]
        faixas = [f"{e.porcento(c.parte, 1)} a {e.porcento(c.parte_maxima, 1)}" for c in celulas]
        linhas.append(["uma" if n == 1 else f"até {n}", *faixas])
    colunas = [f"Hub a {e.mil(c)} por semana" for c in custos_do_hub]
    return tabela(["Lojas por viagem", *colunas], linhas)


@bloco
def sem_carreta(r: Resultados) -> str:
    """A hipótese que muda a decisão sobre os hubs."""
    x = r.json("cenarios")["sensibilidade"]["sem_carreta"]["hub"]
    if not x["abertos"]:
        return (
            "Mesmo que só truck e bitruck entrem na loja, com o aço dobrado para caber neles, a "
            "melhor malha continua sem hub."
        )
    cidades = e.lista([r.nome(h).removeprefix("Hub ") for h in x["abertos"]])
    return (
        "Se só truck e bitruck entram na loja, com o aço dobrado para caber neles, a melhor malha "
        f"abre hub em {cidades}, e custa {e.porcento(x['parte'], 1)} menos que a melhor sem hub. "
        f"Nenhuma com hubs passaria de {e.porcento(x['parte_maxima'], 1)}."
    )


@bloco
def sensibilidade(r: Resultados) -> str:
    casos = r.json("cenarios")["sensibilidade"].values()
    linhas = [
        [
            x["nome"],
            marcar(e.milhoes(x["hoje"]), {"cabe": x["hoje_cabe"]}),
            e.milhoes(x["hub"]["custo"]),
            e.porcento(-x["reducao"]),
            len(x["hub"]["abertos"]),
            f"{e.porcento(x['hub']['parte'], 1)} a {e.porcento(x['hub']['parte_maxima'], 1)}",
            e.porcento(x["gap"], 1),
        ]
        for x in casos
    ]
    cabecalho = ["Hipótese", "Hoje", "Melhor malha", "Diferença", "Hubs", "Economia dos hubs"]
    return com_nota(tabela([*cabecalho, OTIMO], linhas))


@bloco
def simulacao(r: Resultados) -> str:
    x = r.json("cenarios")["simulacao"]
    linhas = [
        [
            e.PLANOS[p],
            e.milhoes(r.planos[p]["custo"]),
            e.milhoes(m["custo"]["media"]),
            e.dias(m["prazo_medio"]["media"], 2),
            e.porcento(m["otif"]["media"], 1),
            e.porcento(m["otif_na_promessa_de_hoje"]["media"], 1),
        ]
        for p, m in x["casos"]["normal"].items()
    ]
    diferenca = x["final_menos_hoje"]
    d, no_prazo = diferenca["custo"], {k: 100 * v for k, v in diferenca["otif"].items()}
    cabecalho = ["Malha", "Custo no plano", "Custo simulado", "Prazo médio", "OTIF"]
    return (
        tabela([*cabecalho, "OTIF na promessa de hoje"], linhas)
        + f"\n\nMédia de {x['replicas']} réplicas. Com os mesmos pedidos, a proposta custa "
        f"{e.mil(-d['media'])} a menos que a de hoje por semana (intervalo de 95%: "
        f"{e.mil(-d['ate'])} a {e.mil(-d['de'])}). O prazo médio "
        f"{mudanca(diferenca['prazo_medio'], partial(e.dias, casas=2))}, e o OTIF "
        f"{mudanca(no_prazo, pontos)}."
    )


@bloco
def estresse(r: Resultados) -> str:
    x = r.json("cenarios")["simulacao"]
    linhas = []
    for caso, nome in ({"normal": "Dia a dia normal"} | x["nomes"]).items():
        hoje, nova = x["casos"][caso]["hoje"], x["casos"][caso]["completa"]
        linhas.append(
            [
                nome,
                *(e.milhoes(m["custo"]["media"]) for m in (hoje, nova)),
                *(e.porcento(m["otif"]["media"], 1) for m in (hoje, nova)),
                *(e.numero(m["avulsas"]["media"], 1) for m in (hoje, nova)),
            ]
        )
    partes = ("Custo", "OTIF", "Viagens avulsas por semana")
    return tabela(["Caso", *(f"{p}, {m}" for p in partes for m in ("hoje", "proposta"))], linhas)


@bloco
def hubs_na_demanda(r: Resultados) -> str:
    """A malha com hubs promete prazos mais longos, então o OTIF dela pede as duas promessas."""
    casos = r.json("cenarios")["simulacao"]["casos"]["demanda_acima"]
    propria, de_hoje = (
        {p: e.porcento(casos[p][m]["media"], 1) for p in ("hubs", "completa")}
        for m in ("otif", "otif_na_promessa_de_hoje")
    )
    return (
        f"Com a demanda acima do plano, a malha com hubs cumpre {propria['hubs']} das datas que "
        f"ela mesma promete, e a proposta, {propria['completa']}. Na data que a malha de hoje "
        f"promete, são {de_hoje['hubs']} e {de_hoje['completa']}."
    )


@bloco
def capacidade(r: Resultados) -> str:
    """Quanto cada CD expede contra o limite dele, que a simulação não impõe."""
    casos, malhas = r.json("cenarios")["simulacao"]["casos"], ("hoje", "completa")
    acima = {
        caso: {p: casos[caso][p]["acima_da_capacidade"] for p in malhas}
        for caso in ("normal", "demanda_acima")
    }
    carga = {}
    for p in malhas:
        c = r.tabela(f"planos/{p}/cargas")
        carga[p] = c.groupby("origem")["peso_t"].sum()
    limite = {f"cd_{c}": x["capacidade_t"] for c, x in r.cfg["cds"].items()}
    uso = {p: {cd: carga[p].get(cd, 0.0) / limite[cd] for cd in limite} for p in malhas}
    ordem = sorted(limite, key=lambda cd: -uso["completa"][cd])
    linhas = [
        [
            r.nome(cd),
            e.numero(limite[cd]),
            *(e.porcento(uso[p][cd]) for p in malhas),
            *(e.porcento(acima["normal"][p][cd]["media"]) for p in malhas),
        ]
        for cd in ordem
    ]
    cabecalho = ["CD", "Capacidade (t por semana)", "Uso no plano, hoje", "Uso no plano, proposta"]
    pior = ordem[0]
    hoje, nova = (e.porcento(acima["demanda_acima"][p][pior]["media"]) for p in malhas)
    return (
        tabela([*cabecalho, "Semanas acima, hoje", "Semanas acima, proposta"], linhas)
        + f"\n\nCom a demanda acima do plano, o {r.nome(pior)} passaria do limite em {nova} das "
        f"semanas na proposta e em {hoje} na malha de hoje."
    )


@bloco
def folga(r: Resultados) -> str:
    """O plano que enche o veículo até o limite, no papel e no dia a dia."""
    casos = r.json("cenarios")["simulacao"]["casos"]
    com, sem = casos["normal"]["completa"], casos["sem_folga"]["sem_folga"]
    papel, plano = r.json("cenarios")["sensibilidade"]["sem_folga"]["hub"], r.planos["completa"]
    ganho = 1 - papel["custo"] / plano["custo"]
    de, ate = (e.porcento(x, 1) for x in faixa_do_ganho(plano, papel))
    return (
        f"Planejar o veículo cheio até o limite parece {e.porcento(ganho, 1)} mais barato no "
        f"plano (entre {de} e {ate}, porque {longe_do_otimo(plano, papel)}). Na simulação, custa "
        f"{e.milhoes(sem['custo']['media'])}, contra {e.milhoes(com['custo']['media'])} do plano "
        f"com folga, e o OTIF vai de {e.porcento(com['otif']['media'], 1)} para "
        f"{e.porcento(sem['otif']['media'], 1)}."
    )


@bloco
def hub_parado(r: Resultados) -> str:
    x = r.json("cenarios")["simulacao"]["hub_parado"]
    if x is None:
        return "Com uma loja por viagem, a melhor malha não abre hub, então não há o que parar."
    antes, depois = x["funcionando"], x["parado"]
    return (
        f"Na malha com hubs, fechar o maior deles ({x['nome']}) por uma semana leva o custo de "
        f"{e.milhoes(antes['custo']['media'])} para {e.milhoes(depois['custo']['media'])} por "
        f"semana, na semana da parada e na seguinte. O OTIF vai de "
        f"{e.porcento(antes['otif']['media'], 1)} para {e.porcento(depois['otif']['media'], 1)}."
    )


# --- Provas e execução ---------------------------------------------------------------------------


@bloco
def provas(r: Resultados) -> str:
    limpos, pt = r.json("diagnostico")["limpeza"], r.json("transporte")["exemplo_pt"]
    orlib, cmt1 = r.json("hubs")["orlib"], r.json("rotas")["cmt1"]
    n = orlib["instancias"]
    linhas = [
        [
            "Limpeza dos dados",
            "erros inseridos de propósito",
            e.numero(limpos["inseridos"]),
            f"{e.numero(limpos['achados'])}, {limpos['a_mais']} a mais",
        ],
        [
            "Problema de transporte",
            "exemplo P&T de Hillier e Lieberman",
            e.numero(pt["otimo_publicado"]),
            e.numero(pt["otimo"]),
        ],
        [
            "Localização de hubs",
            f"{n} ótimos publicados na OR-Library",
            f"{n} iguais",
            f"{orlib['direto_igual']} iguais",
        ],
        ["Decomposição de Benders", "os mesmos", f"{n} iguais", f"{orlib['benders_igual']} iguais"],
        [
            "Roteirização",
            "instância CMT1, ótimo publicado",
            e.numero(cmt1["otimo_publicado"], 2),
            e.numero(cmt1["achado"], 2),
        ],
    ]
    return tabela(["Método", "Prova", "Resposta certa", "Obtido"], linhas)


@bloco
def execucao(r: Resultados) -> str:
    if not (r.cfg.resultados / "execucao.json").exists():
        return "Tempo e memória ainda não medidos: quem mede é `malha tudo`."
    x = r.json("execucao")
    linhas = [
        [f"`{etapa}`", e.numero(m["segundos"]), e.numero(m["pico_mb"])]
        for etapa, m in x["etapas"].items()
    ]
    minutos, gb = e.numero(x["segundos"] / 60, 1), e.numero(x["pico_mb"] / 1024, 1)
    linhas.append(["**Total, e maior pico**", e.numero(x["segundos"]), e.numero(x["pico_mb"])])
    return (
        f"A rodada completa levou {minutos} minutos e usou até {gb} GB de memória. A etapa "
        "`relatorio`, que publica estes números, não entra na conta.\n\n"
        + tabela(["Etapa", "Segundos", "Pico de memória (MB)"], linhas)
    )
