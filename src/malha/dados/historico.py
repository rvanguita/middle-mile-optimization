"""52 semanas da malha atual, como um sistema de transportes as registraria.

A operação vem do simulador. Depois, parte dos registros é estragada de propósito, e o gabarito
guarda quais: é contra ele que a limpeza em SQL é conferida.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from malha.cenarios.simulador import Simulacao, promessa, sortear_pedidos, tabelas
from malha.dominio import Instancia
from malha.modelos.diretas import malha_de_hoje

SEMANAS_DO_ANO = 52
SEMANA_DE_PICO = 43  # começo de outubro, contando do início de dezembro


def sazonalidade(inst: Instancia, semanas: int) -> np.ndarray:
    """Fator de cada semana, com média 1 em um ano."""
    amplitude = inst.cfg["historico"]["sazonalidade"]
    n = np.arange(semanas)
    return 1 + amplitude * np.cos(2 * np.pi * (n - SEMANA_DE_PICO) / SEMANAS_DO_ANO)


def operar(inst: Instancia) -> dict[str, pd.DataFrame]:
    """O histórico certo, sem erro nenhum: pedidos, viagens e remessas."""
    regra = inst.cfg["historico"]
    semanas, semente = regra["semanas"], inst.cfg["semente"]
    plano = malha_de_hoje(inst)
    pedidos = sortear_pedidos(
        inst, semanas, np.random.default_rng([semente, 2]), sazonalidade(inst, semanas)
    )
    simulacao = Simulacao(
        inst, plano, pedidos, semanas, np.random.default_rng([semente, 3]), volta_sorteada=True
    )
    viagens, remessas = tabelas(inst, pedidos, simulacao.rodar())

    zero = pd.Timestamp(regra["inicio"])

    def quando(dias: pd.Series) -> pd.Series:
        return (zero + pd.to_timedelta(dias, unit="D")).dt.round("s")

    dias = promessa(inst, plano).reindex(pd.MultiIndex.from_frame(pedidos[["loja", "familia"]]))
    codigo = {
        "pedido": "P" + pedidos.index.astype(str).str.zfill(7),
        "viagem": "V" + viagens.index.astype(str).str.zfill(6),
        "remessa": "R" + remessas.index.astype(str).str.zfill(7),
    }
    return {
        "pedidos": pd.DataFrame(
            {
                "pedido_id": codigo["pedido"],
                "loja": pedidos["loja"],
                "familia": pedidos["familia"],
                "unidades": pedidos["unidades"].astype(int),
                "criado_em": quando(pedidos["criado"]),
                "prometido_em": quando(pedidos["criado"] + dias.to_numpy()),
            }
        ),
        "viagens": pd.DataFrame(
            {
                "viagem_id": codigo["viagem"],
                "origem": viagens["origem"],
                "destino": viagens["destino"],
                "veiculo": viagens["veiculo"],
                "saida_em": quando(viagens["saida"]),
                "chegada_em": quando(viagens["chegada"]),
                "km": [
                    inst.km(a, b)
                    for a, b in zip(viagens["origem"], viagens["destino"], strict=True)
                ],
                "frete_rs": viagens["frete"].round(2),
                "volta_vazia": viagens["volta_vazia"].astype(bool),
                "avulsa": viagens["avulsa"],
            }
        ),
        "remessas": pd.DataFrame(
            {
                "remessa_id": codigo["remessa"],
                "viagem_id": codigo["viagem"][remessas["viagem"]],
                "pedido_id": codigo["pedido"][remessas["pedido"]],
                "unidades": remessas["unidades"].astype(int),
                "peso_t": remessas["peso_t"].round(4),
                "volume_m3": remessas["volume_m3"].round(4),
                "registrado_em": quando(viagens["saida"])[remessas["viagem"]].to_numpy(),
            }
        ),
    }


def estragar(inst: Instancia, certo: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """As mesmas tabelas com os erros de `historico.erros`, mais o gabarito deles.

    Cada registro recebe no máximo um erro, para o gabarito não ter dúvida.
    """
    parte = inst.cfg["historico"]["erros"]
    sorteio = np.random.default_rng([inst.cfg["semente"], 4])
    t = {nome: df.copy() for nome, df in certo.items()}
    gabarito: list[pd.DataFrame] = []
    livres = {nome: sorteio.permutation(len(df)) for nome, df in t.items()}

    def escolher(tabela: str, erro: str) -> np.ndarray:
        n = max(1, round(parte[erro] * len(t[tabela])))
        linhas, livres[tabela] = np.sort(livres[tabela][:n]), livres[tabela][n:]
        ids = t[tabela].iloc[linhas, 0].to_numpy()
        gabarito.append(pd.DataFrame({"tabela": tabela, "registro": ids, "erro": erro}))
        return linhas

    def coluna(tabela: str, nome: str) -> int:
        return t[tabela].columns.get_loc(nome)

    repetidas = t["remessas"].iloc[escolher("remessas", "remessa_duplicada")].copy()
    repetidas["registrado_em"] += pd.to_timedelta(sorteio.integers(1, 90, len(repetidas)), "min")
    linhas = escolher("remessas", "peso_em_quilos")
    t["remessas"].iloc[linhas, coluna("remessas", "peso_t")] *= 1000
    linhas = escolher("remessas", "volume_ausente")
    t["remessas"].iloc[linhas, coluna("remessas", "volume_m3")] = np.nan
    linhas = escolher("remessas", "remessa_sem_viagem")
    t["remessas"].iloc[linhas, coluna("remessas", "viagem_id")] = "V999999"

    linhas = escolher("pedidos", "loja_pelo_nome")
    nomes = t["pedidos"].iloc[linhas]["loja"].map(inst.nome)
    jeitos = [str.upper, lambda n: f" {n} ", str.lower]
    t["pedidos"].iloc[linhas, coluna("pedidos", "loja")] = [
        jeitos[k](n) for k, n in zip(sorteio.integers(0, 3, len(nomes)), nomes, strict=True)
    ]

    linhas = escolher("viagens", "datas_trocadas")
    datas = [coluna("viagens", "saida_em"), coluna("viagens", "chegada_em")]
    t["viagens"].iloc[linhas, datas] = t["viagens"].iloc[linhas, datas[::-1]].to_numpy()
    linhas = escolher("viagens", "frete_zerado")
    t["viagens"].iloc[linhas, coluna("viagens", "frete_rs")] = 0.0

    # As repetidas entram fora de ordem, como chegariam de uma integração.
    juntas = pd.concat([t["remessas"], repetidas], ignore_index=True)
    t["remessas"] = juntas.iloc[sorteio.permutation(len(juntas))].reset_index(drop=True)
    return {**t, "gabarito": pd.concat(gabarito, ignore_index=True)}
