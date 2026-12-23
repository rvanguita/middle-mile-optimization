"""Linha de comando: `malha <etapa> [--rapido]`.

Cada etapa é um módulo de `malha.etapas` com `executar(cfg)`, carregado só quando é pedido.
"""

from __future__ import annotations

import argparse
from importlib import import_module

from malha.config import carregar

ETAPAS = {
    "dados": "gera o histórico da malha atual, com erros inseridos",
    "diagnostico": "limpa e mede a malha atual em SQL",
    "transporte": "problema de transporte e preços-sombra",
    "hubs": "localização de hubs, direto e por Benders",
    "malha": "o modelo integrado e os passos até ele",
    "cargas": "empacotamento em paletes inteiros",
    "rotas": "entregas com mais de uma parada",
    "cenarios": "curva custo × prazo, sensibilidade e simulação",
    "relatorio": "figuras, textos e tabelas do Power BI",
}
OUTROS = {
    "fontes": "refaz os downloads e o recorte das fontes públicas",
    "tudo": "todas as etapas, na ordem, medindo tempo e memória",
}


def main() -> None:
    leitor = argparse.ArgumentParser(prog="malha", description="Malha de produtos pesados.")
    leitor.add_argument(
        "etapa",
        choices=[*ETAPAS, *OUTROS],
        metavar="etapa",
        help="; ".join(f"{nome}: {o_que}" for nome, o_que in (ETAPAS | OUTROS).items()),
    )
    leitor.add_argument(
        "--rapido", action="store_true", help="versão reduzida, gravada em data/rapido/"
    )
    args = leitor.parse_args()
    import_module(f"malha.etapas.{args.etapa}").executar(carregar(rapido=args.rapido))


if __name__ == "__main__":
    main()
