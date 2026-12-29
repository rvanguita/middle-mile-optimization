# Malha de transporte de produtos pesados

Uma rede de material de construção abastece as lojas direto de quatro centros de distribuição (CDs).
Este projeto decide, num modelo só, de onde sai cada produto, por quais hubs ele passa, em que veículo,
em que rota e em quantos dias da semana. Depois testa a resposta numa simulação do dia a dia.

**Feito com** Python, Pyomo e HiGHS (otimização), PyVRP (rotas), SimPy (simulação), DuckDB (SQL), Streamlit
(painel) e Docker.

> **A operação é hipotética.** Lojas, demanda, hubs, custos fixos e a malha de hoje são inventados por
> regra declarada em [`config.yaml`](config.yaml). São públicos: as distâncias rodoviárias, a população
> dos municípios, o piso de frete da ANTT e os limites de peso do CONTRAN.

## O que o modelo achou

<!-- tabela:resumo -->
- **41% mais barata que a de hoje, com quase o mesmo prazo.** A malha proposta custa R$ 2,36 mi por semana, contra R$ 4,00 mi. O prazo médio é de 2,8 dias no plano, contra 2,9 dias hoje; na simulação, de 3,0 dias, contra 2,9 dias. A melhor malha sem hub e com uma loja por viagem custa R$ 3,45 mi em 2,8 dias; contra ela, a economia é de 32%.
- **Nenhum hub, se a loja recebe carreta.** Quando cada viagem atende uma loja só, abrir hubs economiza 15%. Quando pode atender até 3, nenhuma malha com hubs economiza mais que 0,9%, ou 2,9% se o hub puder atender loja a até 3.000 km. Sem carreta na loja, a conta muda: a melhor malha abre 3 e economiza 5,0%.
- **Decidir tudo junto vale 9%.** Escolher os hubs primeiro e o resto depois leva a R$ 2,59 mi por semana, com prazo médio de 2,9 dias. O ganho exato fica entre 7,8% e 9,5%, porque as duas malhas podem estar a até 1,0% do ótimo.
- **O preço é ter menos folga.** Na simulação do dia a dia, 98,9% dos pedidos chegam inteiros e no prazo, contra 99,8% na malha de hoje. Se a demanda vier 10% acima do plano, são 90,6%, contra 99,2%.
<!-- fim:resumo -->

O ganho sobre a malha de hoje depende de uma malha inventada. Por isso ele aparece por passo, e cada
passo muda uma decisão a mais que o anterior:

![Custo da malha por semana em cada passo, de hoje até a proposta](docs/figuras/passos.png)

<!-- tabela:passos -->
| Malha | Custo por semana | Sobre a anterior | Prazo médio | Ocupação | Hubs | Distância máxima do ótimo |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Hoje | R$ 4,00 mi |  | 2,9 dias | 50% | 0 |  |
| Veículo certo | R$ 3,50 mi | −12,3% | 2,9 dias | 63% | 0 |  |
| CD e frequência revistos | R$ 3,45 mi | −1,5% | 2,8 dias | 65% | 0 | 0,0% |
| Hubs, uma loja por viagem | R$ 2,94 mi | −14,7% | 2,9 dias | 69% | 4 | 0,4% |
| Proposta: tudo decidido junto | R$ 2,36 mi | −19,8% | 2,8 dias | 83% | 0 | 0,9% |
<!-- fim:passos -->

A última coluna diz quanto ainda daria para melhorar, no máximo. É um limite que o solver prova.

![Mapa das linhas de entrega de hoje e das linhas da proposta](docs/figuras/mapa.png)

## Abrir hub ou juntar lojas na mesma viagem?

O hub junta cargas pequenas e enche o veículo, mas cobra aluguel, manuseio e tempo. Uma viagem que para em
duas ou três lojas também enche o veículo, e não paga aluguel. Quem compara só a malha direta com a malha
com hubs conclui que deve abrir hubs. Com as duas saídas no mesmo modelo, a conclusão muda.

![Economia dos hubs conforme o número de lojas por viagem e o custo fixo do hub](docs/figuras/quando_vale_o_hub.png)

<!-- tabela:hub -->
| Lojas por viagem | Hub a R$ 15 mil por semana | Hub a R$ 30 mil por semana | Hub a R$ 60 mil por semana |
| --- | ---: | ---: | ---: |
| uma | 20,9% a 21,3% | 18,6% a 19,1% | 14,7% a 15,0% |
| até 2 | 6,1% a 7,3% | 3,9% a 5,4% | 1,3% a 2,8% |
| até 3 | 1,8% a 2,7% | 0,9% a 1,9% | 0,0% a 0,9% |
<!-- fim:hub -->

Cada célula traz a economia encontrada e a máxima possível, sempre com o prazo médio de hoje como limite. A
leitura para esta operação: hub vale a pena quando as lojas não podem dividir viagem. Com até duas por
viagem, ele ainda se paga, mas rende bem menos. Com até três, só um hub barato se paga, e por pouco.

Tudo isso supõe que um hub só atenda loja a até 700 km. Com um alcance bem maior, um hub passa a compensar,
também por pouco ([análise de sensibilidade](docs/estudo.md#7-análise-de-sensibilidade)). E supõe que a loja
receba carreta, a primeira coisa a confirmar numa operação de verdade:

<!-- tabela:sem_carreta -->
Se só truck e bitruck entram na loja, com o aço dobrado para caber neles, a melhor malha abre hub em Uberlândia, Duque de Caxias e Feira de Santana, e custa 5,0% menos que a melhor sem hub. Nenhuma com hubs passaria de 5,7%.
<!-- fim:sem_carreta -->

Nesse caso, só o hub permite usar veículo grande em parte do caminho.

## Quanto custa entregar mais rápido

<!-- tabela:prazo -->
Tirar 0,35 dia do prazo médio custa R$ 83 mil por semana (+3,5%). O valor exato fica entre R$ 74 mil e R$ 104 mil, porque as duas malhas podem estar a até 0,9% do ótimo. Tirar mais que isso encarece rápido: entregar em 1,9 dia custa R$ 3,98 mi. Hoje se gastam R$ 4,00 mi para entregar em 2,9 dias.
<!-- fim:prazo -->

![Custo mínimo por semana para cada prazo médio](docs/figuras/curva.png)

## A proposta aguenta o dia a dia?

A simulação sorteia o tamanho dos pedidos, o tempo de estrada e os veículos que faltam, com os mesmos
pedidos para todas as malhas. OTIF é a parte dos pedidos que chega inteira e até a data prometida.

<!-- tabela:simulacao -->
| Malha | Custo no plano | Custo simulado | Prazo médio | OTIF | OTIF na promessa de hoje |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hoje | R$ 4,00 mi | R$ 4,00 mi | 2,92 dias | 99,8% | 99,8% |
| CD e frequência revistos | R$ 3,45 mi | R$ 3,45 mi | 3,01 dias | 98,9% | 98,4% |
| Hubs, uma loja por viagem | R$ 2,94 mi | R$ 2,95 mi | 3,06 dias | 98,7% | 94,2% |
| Proposta: tudo decidido junto | R$ 2,36 mi | R$ 2,36 mi | 3,02 dias | 98,9% | 98,1% |

Média de 30 réplicas. Com os mesmos pedidos, a proposta custa R$ 1.635 mil a menos que a de hoje por semana (intervalo de 95%: R$ 1.634 mil a R$ 1.635 mil). O prazo médio sobe 0,11 dia (0,10 a 0,11), e o OTIF cai 0,89 ponto percentual (0,84 a 0,94).
<!-- fim:simulacao -->

A última coluna mede todas as malhas com a data que a de hoje promete. A de hoje quase não falha porque
roda com metade do veículo vazia. A proposta usa esse espaço, e por isso sente mais quando algo sai do
previsto:

<!-- tabela:estresse -->
| Caso | Custo, hoje | Custo, proposta | OTIF, hoje | OTIF, proposta | Viagens avulsas por semana, hoje | Viagens avulsas por semana, proposta |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Dia a dia normal | R$ 4,00 mi | R$ 2,36 mi | 99,8% | 98,9% | 0,0 | 0,4 |
| Demanda 10% acima do plano | R$ 4,00 mi | R$ 2,39 mi | 99,2% | 90,6% | 0,2 | 3,5 |
| 1 em cada 10 veículos falta | R$ 4,00 mi | R$ 2,36 mi | 99,7% | 98,5% | 0,0 | 0,7 |
| Tempo de estrada 2 vezes mais variável | R$ 4,00 mi | R$ 2,36 mi | 99,4% | 98,1% | 0,0 | 0,4 |
<!-- fim:estresse -->

## Como sei que está certo

Cada método foi provado num caso de resposta conhecida antes de entrar na malha:

<!-- tabela:provas -->
| Método | Prova | Resposta certa | Obtido |
| --- | --- | ---: | ---: |
| Limpeza dos dados | erros inseridos de propósito | 2.640 | 2.640, 0 a mais |
| Problema de transporte | exemplo P&T de Hillier e Lieberman | 152.535 | 152.535 |
| Localização de hubs | 37 ótimos publicados na OR-Library | 37 iguais | 37 iguais |
| Decomposição de Benders | os mesmos | 37 iguais | 37 iguais |
| Roteirização | instância CMT1, ótimo publicado | 524,61 | 524,61 |
<!-- fim:provas -->

Os testes também conferem que:

- o modelo integrado dá o mesmo ótimo de uma formulação escrita de outro jeito, num caso pequeno;
- a geração de colunas dá o mesmo limite inferior de quem enumera todas as rotas, e um custo a no máximo 1%
  do ótimo;
- sem sorteio, a simulação repete o plano: o mesmo custo (com hubs, a menos de 0,5%) e menos de 0,1 dia de
  diferença no prazo;
- um conferidor que não conhece o modelo recalcula custo, prazo e restrições de cada plano publicado;
- cada número deste texto é o do arquivo em [`data/resultados/`](data/resultados/).

## Como rodar

Só é preciso ter Docker.

```bash
docker compose build                 # única parte que usa a internet
docker compose run --rm malha tudo   # gera os dados, resolve, simula e refaz os textos e as figuras
docker compose up painel             # painel em http://localhost:8510
```

<!-- tabela:execucao -->
A rodada completa levou 12,5 minutos e usou até 2,1 GB de memória. A etapa `relatorio`, que publica estes números, não entra na conta.

| Etapa | Segundos | Pico de memória (MB) |
| --- | ---: | ---: |
| `dados` | 4 | 242 |
| `diagnostico` | 3 | 388 |
| `transporte` | 3 | 126 |
| `hubs` | 20 | 1.049 |
| `malha` | 103 | 1.226 |
| `cargas` | 10 | 857 |
| `rotas` | 17 | 393 |
| `cenarios` | 592 | 2.148 |
| **Total, e maior pico** | 753 | 2.148 |
<!-- fim:execucao -->

O tempo muda com a máquina e com o que mais estiver rodando nela. Os resultados, não, em qualquer x86 com
AVX2: a cada mudança, a CI refaz em outra máquina todas as etapas menos `cenarios`, a mais longa, e compara
com o que está publicado.

- **Outro cenário:** mude `config.yaml` (por exemplo `reajuste_frete`, `media_t`, `hub_fixo_semana` ou
  `prazo_maximo_dias`) e rode de novo. As tabelas dos textos acompanham. As frases escritas à mão são do
  cenário publicado, e `uv run pytest` mostra quais deixaram de valer.
- **Uma etapa só:** `docker compose run --rm malha <etapa>`. `docker compose run --rm malha --help` lista
  todas.
- **Versão reduzida:** `docker compose run --rm malha tudo --rapido`. Ela grava em `data/rapido/` e não
  toca nos resultados publicados.
- **Outras cidades:** trocar lojas, CDs ou hubs pede distâncias novas. `docker compose run --rm fontes`
  baixa as fontes e refaz o recorte.

## Limites

- Lojas, demanda e a malha de hoje são inventadas. O que se leva daqui é o método e a ordem de grandeza
  de cada decisão, não o valor da economia.
- O frete é o piso legal da portaria de 28/09/2026, não o preço de mercado.
- A resposta sobre os hubs depende de duas hipóteses: a loja recebe carreta, e um hub só atende loja a até
  700 km.
- O plano é para uma semana média, repetida. A sazonalidade pede refazer a grade.
- O modelo não decide estoque nem horário de descarga em cada loja.

O [estudo](docs/estudo.md#8-riscos-e-limitações) traz a lista completa.

## Documentos

| Documento | O que traz |
| --- | --- |
| [Estudo](docs/estudo.md) | os sete exercícios, a comparação dos cenários e a recomendação de implantação |
| [PRD](docs/PRD.md) | o problema, os requisitos e os critérios de aceite |
| [SDD](docs/SDD.md) | a formulação completa, as fontes e as decisões técnicas |
| [`data/`](data/README.md) | o que há em cada pasta e a licença de cada fonte |
| [Power BI](data/powerbi/README.md) | o modelo estrela pronto para importar |

## Licença

Código sob [MIT](LICENSE). Os dados públicos seguem a licença de cada fonte, listada em
[`data/README.md`](data/README.md).
