"""`malha cenarios` (exercício 7): quanto custa o prazo, o que muda a decisão e o que a quebra."""

from __future__ import annotations

import pandas as pd

from malha.cenarios.otimizacao import envoltoria, grade_dos_hubs, trocar
from malha.cenarios.replicas import intervalo, parada_no_meio, replica
from malha.conferidor import conferir
from malha.config import Config
from malha.dominio import Instancia
from malha.etapas.comum import (
    COMO_PAROU,
    aprovar,
    buscar,
    do_solver,
    gravar,
    gravar_tabela,
    ler,
    ler_plano,
    operacao,
)
from malha.etapas.malha import FINAL
from malha.modelos.colunas import otimizar_com_rotas
from malha.modelos.diretas import malha_de_hoje
from malha.modelos.malha import otimizar
from malha.paralelo import em_paralelo
from malha.plano import Plano, e_hub, medir
from malha.relatorio import estilo as e

SEM_LIMITE = 99.0  # dias
SIMULADOS = ("hoje", "direta", "hubs", FINAL)
MEDIDAS = (
    "custo",
    "prazo_medio",
    "otif",
    "otif_na_promessa_de_hoje",
    "avulsas",
    "ocupacao",
    "espera_na_doca_h",
)


def executar(cfg: Config) -> None:
    inst = operacao(cfg)
    malha, c = ler(cfg, "malha")["planos"], cfg["cenarios"]
    igual_a_hoje = {"prazo_medio": malha["hoje"]["prazo_medio"]}
    hipoteses = {nome: trocar(inst, troca) for nome, troca in c["sensibilidade"].items()}
    grade = {
        f"hub_{custo}_{n}": trocar(
            inst, {"limites": {"paradas_por_rota": n}, "custos": {"hub_fixo_semana": custo}}
        )
        for n, custo in grade_dos_hubs(cfg)
    }
    # Duas células da grade são malhas que a etapa anterior já resolveu.
    custo_base = cfg["custos"]["hub_fixo_semana"]
    prontas = {
        f"hub_{custo_base}_1": malha["hubs"] | {"custo_sem_hub": malha["direta"]["custo"]},
        f"hub_{custo_base}_{cfg['limites']['paradas_por_rota']}": malha[FINAL],
    }
    tarefas = [
        (otimizar_com_rotas, inst, f"prazo_{t}", {"prazo_medio": t}) for t in c["prazos"]
    ] + [(otimizar_com_rotas, inst, "livre", {})]
    for nome, x in (hipoteses | grade).items():
        if nome not in prontas:
            uma_loja = x.cfg["limites"]["paradas_por_rota"] == 1
            tarefas.append((otimizar if uma_loja else otimizar_com_rotas, x, nome, igual_a_hoje))
    achados = em_paralelo(buscar, tarefas, cfg["solver"]["processos"])
    operacoes = hipoteses | grade
    medidas = {
        p.nome: p.solucao | aprovar(operacoes.get(p.nome, inst), p) | {"hubs_abertos": p.hubs}
        for p in achados
    } | prontas

    sem_folga = next(p for p in achados if p.nome == "sem_folga")
    gravar(
        cfg,
        "cenarios",
        {
            "curva": _curva(cfg, malha, medidas),
            "quando_vale_o_hub": _grade(cfg, malha, medidas),
            "sensibilidade": _sensibilidade(cfg, malha, hipoteses, medidas),
            "simulacao": _simular(cfg, inst, (hipoteses["sem_folga"], sem_folga)),
            "solucoes": {p.nome: do_solver(p, "custo", *COMO_PAROU) for p in achados},
        },
    )


def _curva(cfg: Config, malha: dict, medidas: dict[str, dict]) -> list[dict]:
    """O custo mínimo para cada limite de prazo médio, com o de hoje entre eles."""
    limites = {f"prazo_{t}": t for t in cfg["cenarios"]["prazos"]}
    limites |= {FINAL: malha["hoje"]["prazo_medio"], "livre": SEM_LIMITE}
    pontos = medidas | {FINAL: malha[FINAL]}
    curva = envoltoria(
        pd.DataFrame(
            {
                "plano": nome,
                "prazo_maximo": limite,
                "hubs": len(pontos[nome]["hubs_abertos"]),
                **{k: pontos[nome][k] for k in ("custo", "prazo_medio", "limite")},
            }
            for nome, limite in limites.items()
        )
    )
    gravar_tabela(cfg, "curva", curva)
    for r in curva.itertuples():
        livre = r.prazo_maximo == SEM_LIMITE
        prazo = "sem limite" if livre else f"até {e.dias(r.prazo_maximo, 2)}"
        print(f"{prazo:<14} {e.reais(r.custo):>14}  {r.hubs} hubs  gap {e.porcento(r.gap, 2)}")
    return curva.to_dict("records")


def _grade(cfg: Config, malha: dict, medidas: dict[str, dict]) -> list[dict]:
    """O ganho dos hubs para cada custo fixo deles e cada número de lojas por viagem."""
    linhas = []
    for n, custo in grade_dos_hubs(cfg):
        m = medidas[f"hub_{custo}_{n}"]
        sem_hub = m.get("custo_sem_hub", malha["direta"]["custo"])
        linhas.append(
            {"paradas_por_rota": n, "hub_fixo_semana": custo, **_ganho_do_hub(sem_hub, m)}
        )
    tabela = pd.DataFrame(linhas)
    gravar_tabela(cfg, "quando_vale_o_hub", tabela.assign(abertos=tabela["abertos"].str.join(" ")))
    for r in tabela.itertuples():
        print(
            f"até {r.paradas_por_rota} por viagem, hub a {e.mil(r.hub_fixo_semana)}: "
            f"{len(r.abertos)} hubs economizam {e.porcento(r.parte, 1)} "
            f"(no máximo {e.porcento(r.parte_maxima, 1)})"
        )
    return linhas


def _ganho_do_hub(sem_hub: float, m: dict) -> dict:
    """Quanto a melhor malha com hubs economiza, e quanto nenhuma conseguiria passar."""
    if not m["hubs_abertos"]:  # a busca com hubs achou outra malha sem hub, às vezes melhor
        sem_hub = min(sem_hub, m["custo"])
    return {
        "custo_sem_hub": sem_hub,
        "custo": m["custo"],
        "limite": m["limite"],
        "economia": sem_hub - m["custo"],
        "parte": 1 - m["custo"] / sem_hub,
        "parte_maxima": 1 - m["limite"] / sem_hub,
        "abertos": m["hubs_abertos"],
    }


def _sensibilidade(
    cfg: Config, malha: dict, hipoteses: dict[str, Instancia], medidas: dict[str, dict]
) -> dict[str, dict]:
    """O ganho sobre a malha de hoje, com as duas medidas sob a mesma hipótese.

    A de hoje entra mesmo que a hipótese a torne inviável: `hoje_cabe` diz se é o caso.
    """
    hoje = malha["hoje"]
    casos = {"base": ("Como está", hoje["custo"], hoje["cabe"], malha[FINAL])}
    for nome, inst in hipoteses.items():
        hoje = malha_de_hoje(inst)
        rotulo = cfg["cenarios"]["sensibilidade"][nome]["nome"]
        cabe = not conferir(inst, hoje)
        casos[nome] = rotulo, medir(inst, hoje)["custo"], cabe, medidas[nome]
    linhas = {
        nome: {
            "nome": rotulo,
            "hoje": hoje,
            "hoje_cabe": cabe,
            "reducao": 1 - m["custo"] / hoje,
            "gap": max(0.0, 1 - m["limite"] / m["custo"]),
            "hub": _ganho_do_hub(m["custo_sem_hub"], m),
        }
        for nome, (rotulo, hoje, cabe, m) in casos.items()
    }
    tabela = pd.json_normalize(list(linhas.values()), sep="_").assign(cenario=list(linhas))
    gravar_tabela(
        cfg, "sensibilidade", tabela.assign(hub_abertos=tabela["hub_abertos"].str.join(" "))
    )
    for x in linhas.values():
        print(
            f"{x['nome']:<36} {e.porcento(x['reducao'], 1)} abaixo de hoje, "
            f"gap {e.porcento(x['gap'], 2)}, "
            f"{len(x['hub']['abertos'])} hubs"
        )
    return linhas


def _simular(cfg: Config, inst: Instancia, sem_folga: tuple[Instancia, Plano]) -> dict:
    """As malhas com os mesmos pedidos, e o que acontece quando algo sai do previsto."""
    planos = {nome: ler_plano(cfg, nome) for nome in SIMULADOS}
    troncos = planos["hubs"].cargas[e_hub(planos["hubs"].cargas["destino"])]
    maior = troncos.groupby("destino")["peso_t"].sum().idxmax() if len(troncos) else None
    parada = parada_no_meio(inst, maior) if maior else None
    estresse = cfg["cenarios"]["estresse"]
    casos = [(inst, p, "normal", parada if p.hubs else None, False) for p in planos.values()]
    casos.append((*sem_folga, "sem_folga", None, False))
    if parada:
        casos.append((inst, planos["hubs"], "hub_parado", parada, True))
    for nome, troca in estresse.items():
        casos += [
            (trocar(inst, troca), planos[p], nome, None, False) for p in ("hoje", "hubs", FINAL)
        ]
    n = cfg["simulacao"]["replicas"]
    tarefas = [(*caso, k) for caso in casos for k in range(n)]
    saidas = em_paralelo(replica, tarefas, cfg["simulacao"]["processos"])
    tabela = pd.DataFrame([linha for saida in saidas for linha in saida])
    gravar_tabela(cfg, "simulacao", tabela)

    periodo = tabela[tabela["janela"] == "periodo"].set_index(["caso", "plano", "replica"])
    grupos = periodo.groupby(["caso", "plano"], sort=False)
    resumo: dict[str, dict] = {}
    for (caso, plano), g in grupos:
        r = {m: intervalo(g[m]) for m in MEDIDAS}
        r["acima_da_capacidade"] = {cd: intervalo(g[f"acima_{cd}"]) for cd in inst.cds}
        resumo.setdefault(caso, {})[plano] = r
        print(
            f"{caso:<16} {plano:<10} {e.reais(r['custo']['media']):>14}  "
            f"{e.dias(r['prazo_medio']['media'], 2)}  OTIF {e.porcento(r['otif']['media'], 1)} "
            f"({e.porcento(r['otif_na_promessa_de_hoje']['media'], 1)} na de hoje)  "
            f"{e.numero(r['avulsas']['media'], 1)} avulsas"
        )
    normal = periodo.loc["normal"]
    return {
        "replicas": n,
        "casos": resumo,
        "nomes": {nome: troca["nome"] for nome, troca in estresse.items()},
        "final_menos_hoje": {
            m: intervalo(normal.loc[FINAL, m] - normal.loc["hoje", m]) for m in MEDIDAS
        },
        "hub_parado": _hub_parado(inst, maior, tabela) if maior else None,
    }


def _hub_parado(inst: Instancia, hub: str, tabela: pd.DataFrame) -> dict:
    """A malha com hubs na semana da parada e na seguinte, com o maior deles aberto e fechado."""
    janela = tabela[(tabela["janela"] == "parada") & (tabela["plano"] == "hubs")]
    aberto, fechado = (
        janela[janela["caso"] == caso].set_index("replica") for caso in ("normal", "hub_parado")
    )
    return {
        "hub": hub,
        "nome": inst.nome(hub),
        "funcionando": {m: intervalo(aberto[m]) for m in MEDIDAS},
        "parado": {m: intervalo(fechado[m]) for m in MEDIDAS},
        "diferenca": {m: intervalo(fechado[m] - aberto[m]) for m in MEDIDAS},
    }
