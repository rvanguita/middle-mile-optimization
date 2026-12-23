"""`malha malha` (exercício 6): a malha de hoje e os passos até a otimizada."""

from __future__ import annotations

import numpy as np
import pandas as pd

from malha.config import Config
from malha.dominio import Instancia
from malha.etapas.comum import gravar, gravar_plano, gravar_tabela, ler, operacao
from malha.modelos.diretas import malha_de_hoje, veiculo_certo
from malha.modelos.malha import otimizar
from malha.paralelo import em_paralelo
from malha.plano import Plano, medir, prazos


def executar(cfg: Config) -> None:
    inst = operacao(cfg)
    hoje = malha_de_hoje(inst)
    prazo = medir(inst, hoje)["prazo_medio"]
    # Com hubs, duas vezes: tudo decidido junto, e só com os hubs da etapa anterior, já abertos.
    antes = ler(cfg, "hubs")["malha"]["abertos"]
    casos = {
        "direta": {"hubs": [], "prazo_medio": prazo},
        "hubs": {"prazo_medio": prazo},
        "em_partes": {"hubs": antes, "abertos": antes, "prazo_medio": prazo},
    }
    planos = [hoje, veiculo_certo(inst)]
    planos += em_paralelo(
        otimizar, [(inst, nome, x) for nome, x in casos.items()], cfg["solver"]["processos"]
    )
    medidas = {p.nome: resumir(cfg, inst, p) for p in planos}
    com_hubs = next(p for p in planos if p.nome == "hubs")
    lojas = comparar_lojas(inst, hoje, com_hubs)
    gravar_tabela(cfg, "lojas", lojas)
    diferenca = lojas["prazo_hubs"] - lojas["prazo_hoje"]
    gravar(
        cfg,
        "malha",
        {
            "planos": medidas,
            "lojas": {
                "mais_lentas": (diferenca > 0.05).sum(),
                "mais_rapidas": (diferenca < -0.05).sum(),
                "maior_atraso_dias": diferenca.max(),
                "maior_ganho_dias": -diferenca.min(),
            },
        },
    )
    for nome, m in medidas.items():
        print(f"{nome:<14} R$ {m['custo']:>11,.0f}  {m['prazo_medio']:.2f} dias")


def resumir(cfg: Config, inst: Instancia, plano: Plano) -> dict:
    """Confere e grava o plano, e devolve as medidas com a distância até o ótimo."""
    medidas = gravar_plano(cfg, inst, plano)
    if "limite" in plano.solucao:
        medidas |= {"limite": plano.solucao["limite"], "gap": plano.solucao["gap"]}
    return medidas | {"hubs_abertos": plano.hubs}


def comparar_lojas(inst: Instancia, hoje: Plano, nova: Plano) -> pd.DataFrame:
    """O prazo médio de cada loja nas duas malhas, e por onde ela é atendida na nova."""

    def prazo(plano: Plano) -> pd.Series:
        return (
            prazos(inst, plano)
            .groupby("loja")[["dias", "peso_t"]]
            .apply(lambda g: np.average(g["dias"], weights=g["peso_t"]))
        )

    pelo_hub = nova.cargas[
        nova.cargas["origem"].str.startswith("hub_") & nova.cargas["destino"].str.startswith("loja")
    ]
    tabela = pd.DataFrame(
        {
            "nome": inst.locais["nome"],
            "uf": inst.locais["uf"],
            "t_por_semana": inst.demanda.sum(axis=1),
            "prazo_hoje": prazo(hoje),
            "prazo_hubs": prazo(nova),
            "hub": pelo_hub.groupby("destino")["origem"].first(),
            "t_pelo_hub": pelo_hub.groupby("destino")["peso_t"].sum(),
        }
    ).loc[inst.lojas]
    return tabela.fillna({"t_pelo_hub": 0.0}).rename_axis("loja").reset_index()
