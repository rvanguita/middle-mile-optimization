# middle-mile-optimization · Malha de transporte de produtos pesados

Uma rede de material de construção abastece as lojas direto dos centros de distribuição. Este projeto
decide se vale abrir hubs, quais, o que passa por eles, com que veículos e quantas vezes por semana. A
resposta vem de programação inteira mista e é testada numa simulação.

> **A operação é hipotética.** Lojas, demanda, hubs, custos fixos e a malha atual são inventados por regra
> declarada em `config.yaml`. As distâncias rodoviárias, a população, o piso de frete e os limites de peso
> são públicos.

> **Status: em planejamento.** Ainda não há código publicado nem resultado medido.

**Documentos:** [PRD](docs/PRD.md) (requisitos) e [SDD](docs/SDD.md) (desenho técnico e formulação).

## O que o projeto responde

1. Onde a malha atual perde dinheiro?
2. De qual CD deve sair cada produto?
3. Quais hubs abrir, e em que ordem?
4. Quanto custa um dia a menos de prazo?
5. A malha escolhida aguenta demanda variável, atraso e hub parado?

## Como vai rodar

```bash
docker compose run --rm malha tudo   # gera os dados, resolve, simula e escreve os resultados em data/
docker compose up painel             # abre o painel em http://localhost:8510
```

Tudo roda na máquina local, sem conta em nuvem.

## Como sei que está certo

Cada método é provado num caso de resposta conhecida antes de ser usado na malha:

| Método | Prova |
| --- | --- |
| Transporte | exemplo P&T de Hillier e Lieberman |
| Localização de hubs, direto e por Benders | 37 instâncias da OR-Library, com ótimo publicado |
| Roteirização | instância CMT1, com ótimo publicado |
| Modelo integrado | mesmo ótimo de outra formulação num caso pequeno |
| Plano final | um conferidor recalcula custo, prazo e restrições sem usar o modelo |

## Licença

Código sob [MIT](LICENSE). As fontes de dados e as licenças delas estão no
[SDD, seção 4](docs/SDD.md#4-fontes-e-contratos).
