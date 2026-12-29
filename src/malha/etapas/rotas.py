"""`malha rotas` (exercício 5): juntar lojas na mesma viagem depois de decidir a malha.

O modelo integrado decide as rotas junto com o resto. Aqui elas são decididas por último, como é
comum, para medir quanto isso custa. O mesmo roteirizador, aplicado à malha final, procura rotas que
o modelo integrado tenha perdido.
"""

from __future__ import annotations

from malha.config import Config
from malha.dominio import Instancia
from malha.etapas.comum import (
    gravar,
    gravar_plano,
    ler_plano,
    medir_mesmo_que_nao_caiba,
    operacao,
)
from malha.etapas.malha import FINAL
from malha.modelos.rotas import distancia_total, roteirizar
from malha.paralelo import em_paralelo
from malha.plano import Plano, linhas, medir
from malha.relatorio import estilo as e

DEPOIS = ("direta", "hubs", FINAL)
OTIMO_CMT1 = 524.61  # CVRPLIB, conjunto CMT (Christofides, Mingozzi e Toth, 1979)
ITERACOES = 3000


def executar(cfg: Config) -> None:
    inst = operacao(cfg)
    planos = [ler_plano(cfg, nome) for nome in DEPOIS]
    tarefas = [(inst, p, ITERACOES, cfg["semente"]) for p in planos]
    roteados = em_paralelo(roteirizar, tarefas, cfg["solver"]["processos"])
    resumo = {}
    for antes, depois in zip(planos, roteados, strict=True):
        # O roteirizador não olha o prazo: com um limite mais curto, a malha dele pode não caber.
        medidas = gravar_plano(cfg, inst, depois, medir_mesmo_que_nao_caiba(inst, depois))
        resumo[antes.nome] = _comparar(inst, antes, depois, medidas)
    prova = distancia_total(cfg.referencia / "orlib" / "vrpnc1.txt", ITERACOES)
    gravar(cfg, "rotas", {"cmt1": {"otimo_publicado": OTIMO_CMT1, "achado": prova}, **resumo})
    print(f"CMT1 {e.numero(prova, 2)} (ótimo {e.numero(OTIMO_CMT1, 2)})")
    for nome, r in resumo.items():
        custos = f"{e.reais(r['custo_antes'])} → {e.reais(r['custo'])}"
        print(f"{nome}: {custos}, {e.dias(r['prazo_medio'], 2)}")


def _comparar(inst: Instancia, antes: Plano, depois: Plano, medidas: dict[str, float]) -> dict:
    de_antes, rotas = medir(inst, antes), linhas(inst, depois)
    juntas = rotas[rotas["paradas"] > 1]
    return {
        "custo_antes": de_antes["custo"],
        "prazo_antes": de_antes["prazo_medio"],
        "custo": medidas["custo"],
        "prazo_medio": medidas["prazo_medio"],
        "cabe": medidas["cabe"],
        "reducao": 1 - medidas["custo"] / de_antes["custo"],
        "linhas": len(rotas),
        "linhas_com_mais_de_uma": len(juntas),
        "lojas_em_rota": juntas["paradas"].sum(),
        "maior_atraso_dias": max(
            (max(inst.atrasos(r.origem, r.linha)) for r in juntas.itertuples()), default=0.0
        ),
    }
