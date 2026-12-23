"""`malha rotas` (exercício 5): quando compensa entregar em mais de uma loja por viagem."""

from __future__ import annotations

import pandas as pd

from malha.config import Config
from malha.dominio import Instancia
from malha.etapas.comum import gravar, gravar_tabela, ler, ler_plano, operacao
from malha.modelos.rotas import Entrega, distancia_total, rotear
from malha.plano import Plano, trechos

PLANOS = ("direta", "hubs")
OTIMO_CMT1 = 524.61  # CVRPLIB, instância CMT1
ITERACOES = 3000


def executar(cfg: Config) -> None:
    inst = operacao(cfg)
    medidas = ler(cfg, "malha")["planos"]
    resumo, tabelas = {}, []
    for nome in PLANOS:
        rotas = tracar(inst, ler_plano(cfg, nome), cfg["semente"])
        tabelas.append(rotas.assign(plano=nome))
        resumo[nome] = _resumir(rotas, medidas[nome])
    gravar_tabela(cfg, "rotas", pd.concat(tabelas, ignore_index=True))
    prova = distancia_total(cfg.referencia / "orlib" / "vrpnc1.txt", ITERACOES)
    gravar(cfg, "rotas", {"cmt1": {"otimo_publicado": OTIMO_CMT1, "achado": prova}, **resumo})
    print(f"CMT1 {prova:.2f} (ótimo {OTIMO_CMT1})")
    for nome, r in resumo.items():
        print(f"{nome}: {r['economia']:,.0f} a menos por semana, {r['prazo_medio']:.2f} dias")


def tracar(inst: Instancia, plano: Plano, semente: int) -> pd.DataFrame:
    """Uma linha por parada. Junta lojas da mesma origem que recebem no mesmo número de dias.

    Só entram as lojas que recebem um veículo por dia: as outras já enchem mais de um.
    """
    t = trechos(inst, plano)
    t = t[t["destino"].str.startswith("loja_") & (t["viagens"] == t["saidas"])]
    longas = [f.id for f in inst.familias.values() if f.longo]
    c = plano.cargas[plano.cargas["familia"].isin(longas)]
    longo = c.groupby(["origem", "destino"])["peso_t"].sum()
    paradas = []
    for (origem, dias), grupo in t.groupby(["origem", "saidas"]):
        entregas = [
            Entrega(
                r.destino,
                r.peso_t / dias,
                r.volume_m3 / dias,
                longo.get((origem, r.destino), 0.0) / dias,
            )
            for r in grupo.itertuples()
        ]
        antes = grupo.set_index("destino")["frete"]
        peso = grupo.set_index("destino")["peso_t"]
        for n, rota in enumerate(rotear(inst, origem, entregas, ITERACOES, semente)):
            for ordem, (loja, atraso) in enumerate(
                zip(rota.lojas, _atrasos(inst, origem, rota.lojas), strict=True)
            ):
                paradas.append(
                    {
                        "origem": origem,
                        "dias_por_semana": dias,
                        "rota": n,
                        "parada": ordem + 1,
                        "loja": loja,
                        "veiculo": rota.veiculo,
                        "t_por_semana": peso[loja],
                        "frete_antes": antes[loja],
                        # O frete da rota fica na primeira parada, para a coluna somar certo.
                        "frete_depois": dias * rota.frete if ordem == 0 else 0.0,
                        "dias_a_mais": atraso,
                    }
                )
    return pd.DataFrame(paradas)


def _atrasos(inst: Instancia, origem: str, lojas: tuple[str, ...]) -> list[float]:
    """Quantos dias cada loja espera a mais do que se o veículo fosse direto até ela."""
    s = inst.cfg["servico"]
    descarga = s["horas_por_parada"] / s["horas_por_dia"]
    atrasos, chegada, de = [], 0.0, origem
    for loja in lojas:
        chegada += inst.transito(de, loja)
        atrasos.append(chegada - inst.transito(origem, loja))
        chegada += descarga
        de = loja
    return atrasos


def _resumir(rotas: pd.DataFrame, plano: dict) -> dict:
    economia = rotas["frete_antes"].sum() - rotas["frete_depois"].sum()
    paradas = rotas.groupby(["origem", "dias_por_semana", "rota"])["loja"].size()
    atraso = (rotas["dias_a_mais"] * rotas["t_por_semana"]).sum() / plano["toneladas"]
    return {
        "economia": economia,
        "reducao_do_frete_roteado": economia / rotas["frete_antes"].sum(),
        "custo": plano["custo"] - economia,
        "prazo_medio": plano["prazo_medio"] + atraso,
        "maior_atraso_dias": rotas["dias_a_mais"].max(),
        "rotas": len(paradas),
        "rotas_com_mais_de_uma": (paradas > 1).sum(),
        "lojas_em_rota": paradas[paradas > 1].sum(),
        "entregas_antes": len(rotas),
    }
