"""`malha cenarios` (exercício 7): quanto custa o prazo, o que muda a decisão e o que a quebra."""

from __future__ import annotations

import pandas as pd

from malha.cenarios.otimizacao import envoltoria, ordem_de_abertura, trocar
from malha.cenarios.replicas import intervalo, parada_no_meio, replica
from malha.config import Config
from malha.dominio import Instancia
from malha.etapas.comum import gravar, gravar_plano, gravar_tabela, ler, ler_plano, operacao
from malha.etapas.malha import resumir
from malha.modelos.malha import otimizar
from malha.paralelo import em_paralelo
from malha.plano import Plano, medir

SEM_LIMITE = 99.0  # dias
MEDIDAS = ("custo", "prazo_medio", "otif", "avulsas", "ocupacao", "espera_na_doca_h")


def executar(cfg: Config) -> None:
    inst = operacao(cfg)
    malha = ler(cfg, "malha")["planos"]
    prazo = malha["hoje"]["prazo_medio"]
    final = ler_plano(cfg, "hubs")

    trocas = cfg["cenarios"]["sensibilidade"]
    operacoes = {nome: trocar(inst, troca) for nome, troca in trocas.items()}
    tarefas = [
        (otimizar, inst, f"prazo_{t}", {"prazo_medio": t}) for t in cfg["cenarios"]["prazos"]
    ]
    tarefas.append((otimizar, inst, "livre", {}))
    tarefas += [(otimizar, x, nome, {"prazo_medio": prazo}) for nome, x in operacoes.items()]
    tarefas.append((ordem_de_abertura, inst, final, prazo))
    # Os planos sem hub saem em segundos; vão no fim, quando sobra processo livre.
    tarefas += [
        (otimizar, x, f"{nome}_direta", {"prazo_medio": prazo, "hubs": []})
        for nome, x in operacoes.items()
    ]
    *planos, ordem = _separar(em_paralelo(_rodar, tarefas, cfg["solver"]["processos"]))
    por_nome = {p.nome: p for p in planos}

    curva = _curva(cfg, inst, malha, final, por_nome)
    sensibilidade = _sensibilidade(cfg, malha, operacoes, por_nome)
    abertura = _abertura(cfg, inst, malha, final, ordem)
    simulados = [ler_plano(cfg, "hoje"), ler_plano(cfg, "direta"), final, por_nome["livre"]]
    simulacao = _simular(cfg, inst, simulados, (operacoes["sem_folga"], por_nome["sem_folga"]))
    gravar(
        cfg,
        "cenarios",
        {"curva": curva, "ordem": abertura, "sensibilidade": sensibilidade, "simulacao": simulacao},
    )


def _rodar(funcao, *argumentos):
    return funcao(*argumentos)


def _separar(saidas: list) -> list:
    """Os planos soltos e, por último, a lista da ordem de abertura."""
    lista = next(s for s in saidas if isinstance(s, list))
    return [*(s for s in saidas if isinstance(s, Plano)), lista]


def _curva(
    cfg: Config, inst: Instancia, malha: dict, final: Plano, por_nome: dict[str, Plano]
) -> list[dict]:
    """Junta as soluções de cada prazo, incluindo as que a etapa anterior já tinha."""
    pontos = [("hubs", malha["hoje"]["prazo_medio"], malha["hubs"])]
    for t in cfg["cenarios"]["prazos"]:
        pontos.append((f"prazo_{t}", t, resumir(cfg, inst, por_nome[f"prazo_{t}"])))
    pontos.append(("livre", SEM_LIMITE, resumir(cfg, inst, por_nome["livre"])))
    tabela = pd.DataFrame(
        {
            "plano": nome,
            "prazo_maximo": limite,
            "custo": m["custo"],
            "prazo_medio": m["prazo_medio"],
            "limite": m["limite"],
            "hubs": len(m["hubs_abertos"]),
        }
        for nome, limite, m in pontos
    )
    curva = envoltoria(tabela)
    gravar_tabela(cfg, "curva", curva)
    for r in curva.itertuples():
        print(f"até {r.prazo_maximo:5.2f} dias  R$ {r.custo:>11,.0f}  gap {r.gap:.2%}")
    return curva.to_dict("records")


def _sensibilidade(
    cfg: Config, malha: dict, operacoes: dict[str, Instancia], por_nome: dict[str, Plano]
) -> dict[str, dict]:
    """O ganho do hub sobre a melhor malha direta, em cada hipótese."""
    linhas = {
        "base": _comparar(
            "Como está", malha["direta"], malha["hubs"], malha["hubs"]["hubs_abertos"]
        )
    }
    for nome, inst in operacoes.items():
        direta, hubs = por_nome[f"{nome}_direta"], por_nome[nome]
        medidas = [gravar_plano(cfg, inst, p) | p.solucao for p in (direta, hubs)]
        rotulo = cfg["cenarios"]["sensibilidade"][nome]["nome"]
        linhas[nome] = _comparar(rotulo, *medidas, hubs.hubs)
    tabela = pd.DataFrame.from_dict(linhas, orient="index").rename_axis("cenario").reset_index()
    gravar_tabela(cfg, "sensibilidade", tabela.assign(abertos=tabela["abertos"].str.join(" ")))
    for r in tabela.itertuples():
        print(
            f"{r.nome:<36} hub economiza {r.economia:>9,.0f} ({r.parte:.1%}), {len(r.abertos)} hubs"
        )
    return linhas


def _comparar(nome: str, direta: dict, hubs: dict, abertos: list[str]) -> dict:
    economia = direta["custo"] - hubs["custo"]
    return {
        "nome": nome,
        "custo_direta": direta["custo"],
        "custo_hubs": hubs["custo"],
        "limite_hubs": hubs["limite"],
        "economia": economia,
        "parte": economia / direta["custo"],
        "abertos": abertos,
    }


def _abertura(
    cfg: Config, inst: Instancia, malha: dict, final: Plano, ordem: list[Plano]
) -> list[dict]:
    """O custo e o hub novo de cada passo, do zero à malha final."""
    passos = [{"hubs": 0, "abre": "", "custo": malha["direta"]["custo"]}]
    antes: set[str] = set()
    for p in [*ordem, final]:
        novos = sorted(set(p.hubs) - antes)
        antes |= set(p.hubs)
        passos.append(
            {"hubs": len(p.hubs), "abre": " ".join(novos), "custo": medir(inst, p)["custo"]}
        )
    tabela = pd.DataFrame(passos)
    tabela["economia_do_passo"] = -tabela["custo"].diff().fillna(0.0)
    gravar_tabela(cfg, "ordem", tabela)
    for r in tabela.itertuples():
        print(f"{r.hubs} hubs  R$ {r.custo:>11,.0f}  {r.abre}")
    return tabela.to_dict("records")


def _simular(
    cfg: Config, inst: Instancia, planos: list[Plano], sem_folga: tuple[Instancia, Plano]
) -> dict:
    """Cada malha com os mesmos pedidos; e a de hubs com o hub mais usado parado uma semana."""
    final = next(p for p in planos if p.nome == "hubs")
    c = final.cargas[final.cargas["destino"].str.startswith("hub_")]
    maior = c.groupby("destino")["peso_t"].sum().idxmax()
    parada = parada_no_meio(inst, maior)
    n = range(cfg["simulacao"]["replicas"])
    tarefas = [(inst, p, k, parada if p is final else None, False) for p in planos for k in n]
    tarefas += [(*sem_folga, k, None, False) for k in n]
    tarefas += [(inst, final, k, parada, True) for k in n]
    linhas = em_paralelo(replica, tarefas, cfg["simulacao"]["processos"])
    tabela = pd.DataFrame([linha for saida in linhas for linha in saida])
    gravar_tabela(cfg, "simulacao", tabela)

    periodo = tabela[(tabela["janela"] == "periodo") & ~tabela["hub_fechado"]]
    por_plano = {
        nome: {m: intervalo(g[m]) for m in MEDIDAS} for nome, g in periodo.groupby("plano")
    }
    base = periodo.pivot(index="replica", columns="plano")
    janela = tabela[tabela["janela"] == "parada"].pivot(index="replica", columns="hub_fechado")
    resumo = {
        "replicas": len(n),
        "planos": por_plano,
        "hubs_menos_hoje": {
            m: intervalo(base[m]["hubs"] - base[m]["hoje"])
            for m in ("custo", "prazo_medio", "otif")
        },
        "hubs_menos_direta": {
            m: intervalo(base[m]["hubs"] - base[m]["direta"])
            for m in ("custo", "prazo_medio", "otif")
        },
        "hub_parado": {
            "hub": maior,
            "nome": inst.nome(maior),
            "funcionando": {m: intervalo(janela[m][False]) for m in MEDIDAS},
            "parado": {m: intervalo(janela[m][True]) for m in MEDIDAS},
            "diferenca": {m: intervalo(janela[m][True] - janela[m][False]) for m in MEDIDAS},
        },
    }
    for nome, m in por_plano.items():
        print(
            f"{nome:<10} R$ {m['custo']['media']:>11,.0f}  {m['prazo_medio']['media']:.2f} dias  "
            f"OTIF {m['otif']['media']:.1%}  {m['avulsas']['media']:.1f} avulsas"
        )
    return resumo
