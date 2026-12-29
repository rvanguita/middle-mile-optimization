"""`malha malha` (exercício 6): a malha de hoje e os passos até a otimizada."""

from __future__ import annotations

import numpy as np
import pandas as pd

from malha.config import Config
from malha.dominio import Instancia
from malha.etapas.comum import (
    COMO_PAROU,
    buscar,
    do_solver,
    gravar,
    gravar_plano,
    gravar_tabela,
    ler,
    medir_mesmo_que_nao_caiba,
    operacao,
)
from malha.modelos.colunas import otimizar_com_rotas
from malha.modelos.diretas import malha_de_hoje, veiculo_certo
from malha.modelos.malha import otimizar
from malha.paralelo import em_paralelo
from malha.plano import Plano, linhas, prazos
from malha.relatorio import estilo as e

FINAL = "completa"


def executar(cfg: Config) -> None:
    inst = operacao(cfg)
    hoje, certo = malha_de_hoje(inst), veiculo_certo(inst)
    comparacao = {p.nome: medir_mesmo_que_nao_caiba(inst, p) for p in (hoje, certo)}
    prazo = comparacao[hoje.nome]["prazo_medio"]
    localizacao = ler(cfg, "hubs")["malha"]["abertos"]
    igual_a_hoje = {"prazo_medio": prazo}
    tarefas = [
        (otimizar, inst, "hubs", igual_a_hoje),
        (otimizar_com_rotas, inst, FINAL, igual_a_hoje),
        # Os hubs que a etapa anterior escolheu, já abertos, e o resto decidido da melhor forma.
        (
            otimizar_com_rotas,
            inst,
            "localizacao",
            igual_a_hoje | {"hubs": localizacao, "abertos": localizacao},
        ),
        (otimizar, inst, "direta", igual_a_hoje | {"hubs": []}),
    ]
    achados = {p.nome: p for p in em_paralelo(buscar, tarefas, cfg["solver"]["processos"])}
    ordem = [hoje, certo, *(achados[n] for n in ("direta", "hubs", "localizacao", FINAL))]
    medidas = {p.nome: resumir(cfg, inst, p, comparacao.get(p.nome)) for p in ordem}

    final = achados[FINAL]
    lojas = comparar_lojas(inst, hoje, final)
    gravar_tabela(cfg, "lojas", lojas)
    gravar_tabela(cfg, "linhas", listar_linhas(inst, final))
    diferenca = lojas["prazo_novo"] - lojas["prazo_hoje"]
    gravar(
        cfg,
        "malha",
        {
            "planos": medidas,
            "por_cd": {
                cd: {"nome": inst.nome(cd), **fretes}
                for cd, fretes in _frete_por_cd(inst, {"hoje": hoje, "novo": final}).items()
            },
            "lojas": {
                "mais_lentas": (diferenca > 0.05).sum(),
                "mais_rapidas": (diferenca < -0.05).sum(),
                "maior_atraso_dias": diferenca.max(),
                "maior_ganho_dias": -diferenca.min(),
            },
        },
    )
    for nome, m in medidas.items():
        print(
            f"{nome:<14} {e.reais(m['custo']):>14}  {e.dias(m['prazo_medio'], 2)}  "
            f"{len(m['hubs_abertos'])} hubs  gap {e.porcento(m.get('gap', 0), 2)}"
        )


def resumir(cfg: Config, inst: Instancia, plano: Plano, medidas: dict | None = None) -> dict:
    """Grava o plano e devolve as medidas, com a distância até o ótimo se ele veio do solver."""
    medidas = gravar_plano(cfg, inst, plano, medidas)
    extras = do_solver(plano, *COMO_PAROU, "custo_sem_hub", "limite_sem_hub", "rotas_criadas")
    return medidas | extras | {"hubs_abertos": plano.hubs}


def comparar_lojas(inst: Instancia, hoje: Plano, nova: Plano) -> pd.DataFrame:
    """O prazo médio de cada loja e quantas entregas ela recebe por semana, nas duas malhas."""

    def prazo(plano: Plano) -> pd.Series:
        por_loja = prazos(inst, plano).groupby("loja")[["dias", "peso_t"]]
        return por_loja.apply(lambda g: np.average(g["dias"], weights=g["peso_t"]))

    def recebimentos(plano: Plano) -> pd.Series:
        onde = plano.cargas[["origem", "linha", "destino"]].drop_duplicates()
        quantas = plano.viagens.groupby(["origem", "linha"])["por_semana"].sum().rename("n")
        return onde.merge(quantas.reset_index()).groupby("destino")["n"].sum()

    tabela = pd.DataFrame(
        {
            "nome": inst.locais["nome"],
            "uf": inst.locais["uf"],
            "t_por_semana": inst.demanda.sum(axis=1),
            "prazo_hoje": prazo(hoje),
            "prazo_novo": prazo(nova),
            "recebimentos_hoje": recebimentos(hoje),
            "recebimentos_novo": recebimentos(nova),
        }
    )
    return tabela.loc[inst.lojas].rename_axis("loja").reset_index()


def listar_linhas(inst: Instancia, plano: Plano) -> pd.DataFrame:
    """As linhas do plano, da que leva mais carga à que leva menos: é a grade a implantar."""
    veiculos = plano.viagens.groupby(["origem", "linha"])["veiculo"].agg("+".join)
    t = linhas(inst, plano).join(veiculos, on=["origem", "linha"])
    colunas = ["origem", "linha", "paradas", "saidas", "viagens", "veiculo", "km_ida", "km_volta"]
    colunas += ["peso_t", "ocupacao", "frete"]
    return t[colunas].sort_values("peso_t", ascending=False)


def _frete_por_cd(inst: Instancia, planos: dict[str, Plano]) -> dict[str, dict[str, float]]:
    fretes = {n: linhas(inst, p).groupby("origem")["frete"].sum() for n, p in planos.items()}
    return {cd: {n: float(f.get(cd, 0.0)) for n, f in fretes.items()} for cd in inst.cds}
