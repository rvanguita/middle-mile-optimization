# SDD — middle-mile-optimization

**Versão:** 1.0 · **Data:** 2026-12-23 · **Status:** implementado

Requisitos no [PRD](PRD.md) · resultados no [estudo](estudo.md) · resumo no [README](../README.md).

## 1. Visão geral

```text
fontes públicas ──► data/referencia (recorte no git)
                          │
config.yaml ──────────────┤
                          ▼
dados         52 semanas da malha atual, com erros inseridos ──► data/operacao
diagnostico   SQL: limpeza, matriz OD, indicadores, demanda média ──► data/resultados
transporte    PL: de qual CD sai cada produto, preços-sombra
hubs          localização com capacidade: direto e Benders
malha         modelo integrado: hubs, fluxos, veículos, rotas, frequência e prazo ──► planos
cargas        os planos cabem em paletes inteiros?
rotas         quanto se ganha roteirizando depois de decidir a malha
cenarios      curva custo × prazo, quando o hub vale a pena, sensibilidade, simulação
relatorio     figuras, blocos do README e do estudo, tabelas do Power BI
```

**O que o desenho garante:**
- cada etapa lê só arquivos gravados pelas anteriores, então dá para refazer uma sem as outras;
- custo e prazo são calculados num lugar só (`dominio.py`), iguais para a malha atual e a otimizada;
- um plano é uma tabela de viagens e cargas; quem mede e quem confere o plano não conhece o modelo.

## 2. Stack e versões

| Componente | Escolha | Versão | Para quê |
| --- | --- | --- | --- |
| Linguagem | Python | 3.13 | — |
| Modelagem | Pyomo | 6.11.0 | escrever os modelos |
| Solver | HiGHS (`highspy`) | 1.16.1 | programação linear e inteira mista |
| Roteirização | PyVRP | 0.14.1 | frota heterogênea |
| Simulação | SimPy | 4.1.2 | eventos discretos |
| SQL | DuckDB | 2.0.1 | limpeza e diagnóstico |
| Dados | pandas, pyarrow | 3.1.2, 26.0.1 | tabelas e Parquet |
| Gráficos | matplotlib, Plotly | 3.11.2, 7.2.0 | figuras e painel |
| Painel | Streamlit | 1.68.0 | — |
| Qualidade | pytest, ruff | 9.2.0, 0.17.7 | — |
| Ambiente | uv, Docker | 0.12.0 | `uv.lock` fixa o resto |

## 3. Estrutura e módulos

```text
src/malha/
├── cli.py            # malha <etapa> [--rapido]
├── config.py         # config.yaml e as pastas de data/
├── dominio.py        # locais, famílias, veículos e a régua de custo e prazo
├── plano.py          # um plano de malha e a medição dele
├── conferidor.py     # confere um plano sem usar o modelo
├── paralelo.py       # vários modelos lado a lado, um por processo
├── geo.py            # distância em linha reta, para escolher as lojas
├── dados/            # downloads, recorte, demanda, histórico e erros
├── modelos/
│   ├── transporte.py, hubs.py, cargas.py, rotas.py   # um por exercício
│   ├── diretas.py    # a malha de hoje e a do veículo certo, que seguem regra e não solver
│   ├── padroes.py    # entregas prontas e a frota mais barata de cada uma
│   ├── malha.py      # o modelo integrado
│   ├── colunas.py    # rotas com várias lojas dentro dele, por geração de colunas
│   └── solver.py     # o HiGHS pelo Pyomo: custo, limite inferior e se parou pelo relógio
├── cenarios/         # simulador, réplicas e troca de hipóteses
├── etapas/           # uma por comando: lê arquivos, chama o modelo, grava o resultado
└── relatorio/        # figuras, blocos de texto, Power BI e painel
sql/                  # limpeza e diagnóstico, na ordem dos nomes
tests/                # uma prova por método e os testes dos resultados e dos textos
```

## 4. Fontes e contratos

| Fonte | O que entra | Licença |
| --- | --- | --- |
| Saldanha (2024), *Road distances and trip duration matrix for Brazilian municipalities*, [Zenodo 11400243](https://doi.org/10.5281/zenodo.11400243) | distância rodoviária entre os municípios usados | CC-BY 4.0; malha viária do OpenStreetMap |
| IBGE, SIDRA, tabelas [6579](https://sidra.ibge.gov.br/tabela/6579) e [5938](https://sidra.ibge.gov.br/tabela/5938) | população de 2026, que dá o tamanho das lojas, e PIB de 2023, que vem no recorte e nenhum cálculo usa | dados públicos |
| IBGE, API de malhas | contorno dos estados | dados públicos |
| [`kelvins/municipios-brasileiros`](https://github.com/kelvins/municipios-brasileiros) | latitude e longitude | MIT |
| Portaria SUROC 22, de 28/09/2026, tabela A, carga geral | piso mínimo de frete por número de eixos | norma |
| Resolução ANTT 5.867/2020, art. 5º, § 6º | retorno vazio: 92% do custo de deslocamento | norma |
| Resolução CONTRAN 882/2021, art. 6º | limite de peso por conjunto de eixos | norma |
| Lei 13.103/2015 | jornada do motorista | norma |
| Beasley, [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/info.html) | 37 instâncias de localização e 1 de roteirização, a `vrpnc1` | MIT |
| [CVRPLIB](https://galgos.inf.puc-rio.br/cvrplib/index.php/en/instances) | o ótimo da `vrpnc1`, que lá se chama CMT1: 524,61 | valor citado |
| Hillier e Lieberman, *Introduction to Operations Research* | o exemplo de transporte da P&T Company, digitado em `transporte.py` | valores citados |

**Contrato das distâncias:** 15.481.830 pares, sempre com origem menor que destino; metros e minutos.
O recorte exige todos os pares entre os municípios usados, sem vazios. O arquivo original é conferido
por MD5. A fonte traz o caminho mais rápido, que nem sempre é o mais curto; por isso o projeto usa, entre
cada par, o menor caminho que passe ou não por outra cidade do recorte. Sem isso, uma parada a mais poderia
"encurtar" uma viagem.

**Contrato das duas tabelas digitadas** (`piso_frete.csv` e `limites_peso.csv`): os valores foram
digitados e conferidos em transcrições públicas, porque a página da ANTT recusou o acesso automático. A da
portaria está no [portal da CNT](https://www.contadores.cnt.br/legislacoes/portaria-suroc-no-22-de-28-09-2026.html),
e a da resolução, no [LegisWeb](https://www.legisweb.com.br/legislacao/?id=425133). O texto do Diário Oficial
não foi consultado.

## 5. Modelo de dados

**`data/operacao/` (fora do git, refeito por `malha dados`):**

| Tabela | Grão | Colunas principais |
| --- | --- | --- |
| `pedidos` | pedido de uma família por uma loja | loja, família, quantidade, criado em, prometido para |
| `viagens` | viagem | origem, destino, veículo, saída, chegada, km, frete, volta vazia |
| `remessas` | parte de um pedido numa viagem | viagem, pedido, quantidade, peso, volume |
| `gabarito` | erro inserido | tabela, identificador, tipo |
| `ocorrencias` | erro achado pela limpeza | tabela, identificador, tipo |

As consultas do diagnóstico ficam prontas em `malha.duckdb`, na mesma pasta. A última,
`09_acompanhamento.sql`, dá as medidas de cada CD por semana. Ela supõe uma loja por viagem, como na malha de
hoje: com várias, cada entrega precisa da hora em que chegou, e não só a do fim da viagem.

**`data/resultados/` (no git):** um JSON de indicadores e as tabelas CSV de cada etapa. Os planos ficam em
`planos/<nome>/`, com `viagens`, `cargas` e `frequencia`.

**`data/powerbi/` (no git):** modelo estrela em CSV, com fatos de fluxo, viagem e indicador e dimensões de
local, família, veículo e plano.

## 6. Pipeline e execução

| Comando | O que faz |
| --- | --- |
| `malha dados` | gera o histórico da malha atual e insere os erros |
| `malha diagnostico` | limpa e mede em SQL; grava a demanda média que os modelos usam |
| `malha transporte` | problema de transporte e preços-sombra |
| `malha hubs` | OR-Library e localização na malha, direto e por Benders |
| `malha malha` | os passos, da malha de hoje à proposta |
| `malha cargas` | empacotamento exato e heurístico; confere os planos em paletes inteiros |
| `malha rotas` | roteiriza cada malha pronta e mede o que ainda melhora |
| `malha cenarios` | curva, quando o hub vale a pena, sensibilidade e simulação |
| `malha relatorio` | figuras, blocos de texto e Power BI |
| `malha tudo` | todas, nesta ordem, cada uma num processo próprio; registra tempo e pico de memória |
| `malha fontes` | refaz os downloads e o recorte; só é preciso para trocar lojas, CDs ou hubs |

`--rapido` roda uma versão reduzida, que grava em `data/rapido/` e serve à CI.

## 7. Formulação

### 7.1 Conjuntos e dados

| Símbolo | Significado |
| --- | --- |
| $`i \in I`$, $`k \in K`$ | lojas e famílias de produto |
| $`o \in O`$, $`h \in H`$ | CDs e hubs candidatos |
| $`v \in V`$ | tipos de veículo; $`V^L`$ entram em loja |
| $`f \in F`$ | dias de entrega por semana |
| $`d_{ik}`$ | demanda, em toneladas por semana |
| $`q_v`$, $`u_v`$ | capacidade em peso e volume; $`\rho_k`$ é o volume de uma tonelada da família |
| $`\eta`$ | ocupação de projeto: o plano enche até aqui |
| $`Q_o`$, $`Q_h`$ | capacidade semanal do CD e do hub |
| $`G`$, $`g`$ | custo fixo semanal do hub e manuseio por tonelada |
| $`\bar{L}`$ | distância máxima entre um hub e a loja que ele atende: 700 km, uma hipótese |

### 7.2 A régua de custo e de prazo

Uma viagem paga o piso da ANTT na ida e, em uma parte $`r`$ das vezes, a volta vazia a 92% do custo de
deslocamento. Para o veículo $`v`$ na rota $`R`$, com $`n`$ paradas:

```math
c_{Rv} = \mathrm{CCD}_v \left( L^{\text{ida}}_R + 0{,}92 \, r \, L^{\text{volta}}_R \right) + \mathrm{CC}_v \left( 1 + s \, (n - 1) \right)
```

O coeficiente CC da norma cobre uma carga e uma descarga. Cada parada a mais é outra descarga e paga uma
parte $`s`$ do CC: metade (`parada_extra`, no `config.yaml`). Com uma parada só, a fórmula é a da norma.

- O tempo de estrada é $`\tau_{ab} = L_{ab} / 600`$ dias: 60 km/h por 10 h, a jornada máxima da lei.
- Numa rota, cada loja espera também o desvio e a descarga das anteriores, de 0,3 dia cada.
- O pedido chega a qualquer hora e espera metade do intervalo entre duas saídas: $`w_f = 7 / (2f)`$ dias.
- No caminho CD → hub, a espera conta 3 saídas por semana, o mínimo exigido. Se o plano tem mais, o prazo
  real é menor.
- O hub acrescenta meio dia de permanência.

### 7.3 Problema de transporte

$`x_{oik} \ge 0`$ é a carga da família $`k`$ que vai do CD $`o`$ para a loja $`i`$, e $`\bar{c}_{oik}`$ o frete por
tonelada com a carreta cheia até $`\eta`$:

```math
\min \sum_{o,i,k} \bar{c}_{oik} \, x_{oik} \quad \text{com} \quad \sum_o x_{oik} = d_{ik}, \quad \sum_{i,k} x_{oik} \le Q_o
```

O preço-sombra da capacidade de $`o`$ diz quanto o custo cai com uma tonelada a mais por semana ali.

O frete com a carreta cheia serve para comparar CDs, mas não é o que se paga. Por isso a etapa mede também a
troca com a regra de hoje: carreta de 5 eixos duas vezes por semana, cheia ou não.

### 7.4 Localização de hubs com capacidade

$`y_h`$ abre o hub e $`x_{ih}`$ é a parte da loja $`i`$ atendida por ele. A malha direta entra como uma opção sem
custo fixo nem limite:

```math
\min \sum_h G_h y_h + \sum_{i,h} c_{ih} x_{ih} \quad \text{com} \quad \sum_h x_{ih} = 1, \quad \sum_i D_i x_{ih} \le Q_h y_h, \quad x_{ih} \le y_h
```

Um hub a mais de $`\bar{L}`$ da loja não a atende: o custo do par fica alto demais para ser escolhido.

**Benders.** Com os hubs fixados, sobra um problema de transporte. Os duais dele dão um corte no custo de
atendimento $`\theta`$. O mestre escolhe os hubs com os cortes já conhecidos; o laço para quando o limite
inferior do mestre encontra a melhor solução.

### 7.5 Modelo integrado

**Padrão de entrega.** Um padrão $`p`$ é uma entrega pronta, que se repete $`f_p`$ dias por semana: a origem
$`o_p`$ (CD ou hub), a sequência de lojas $`S_p`$, as famílias $`K_{pi}`$ que cada loja recebe e os veículos. O
frete por semana $`c_p`$ é calculado antes do modelo. Padrão que sai de hub só existe para lojas a até
$`\bar{L}`$ dele.

- **Com uma loja,** usa a frota mais barata que leva a carga, com até 4 veículos por dia
  (`veiculos_por_entrega`), achada por enumeração. Se entregar mais vezes custa o mesmo, o padrão de menor
  frequência é descartado.
- **Com duas ou três lojas,** um veículo por dia faz a rota toda, e todas recebem nos mesmos dias. O atraso
  de cada parada tem de caber na folga que a loja tem até o prazo máximo.

**Variáveis**

| Variável | Significado |
| --- | --- |
| $`z_p \in \{0,1\}`$ | o padrão é usado |
| $`y_h \in \{0,1\}`$ | o hub abre |
| $`a_{oh} \in \{0,1\}`$ | o CD $`o`$ manda carga para o hub $`h`$ |
| $`x_{ohk} \ge 0`$ | toneladas por semana da família $`k`$ de $`o`$ para $`h`$ |
| $`n_{ohv} \in \mathbb{Z}_+`$ | viagens por semana de $`o`$ para $`h`$ com o veículo $`v`$ |
| $`b_{ohk} \in \{0,1\}`$ | $`o`$ manda a família $`k`$ para $`h`$ (só onde o prazo pode estourar) |

**Objetivo:** frete das entregas, manuseio, frete até os hubs e custo fixo.

```math
\min \sum_p \left( c_p + g \, t_p \, [o_p \in H] \right) z_p + \sum_{o,h,v} c_{ohv} \, n_{ohv} + \sum_h G \, y_h
```

em que $`t_{pi} = \sum_{k \in K_{pi}} d_{ik}`$ é o que a loja $`i`$ recebe no padrão e $`t_p = \sum_{i \in S_p} t_{pi}`$.

**Restrições**

1. Cada família de cada loja sai de um lugar só: $`\sum_{p:\, k \in K_{pi}} z_p = 1`$.
2. A loja tem no máximo um padrão por origem e usa no máximo um hub, e só se ele abrir:
   $`\sum_{p:\, i \in S_p,\, o_p = h} z_p \le y_h`$ e $`\sum_{p:\, i \in S_p,\, o_p \in H} z_p \le 1`$.
3. O que entra no hub é o que sai, família por família:
   $`\sum_o x_{ohk} = \sum_{p:\, o_p = h} \sum_{i:\, k \in K_{pi}} d_{ik} \, z_p`$.
4. Capacidade do hub e do CD: $`\sum_{o,k} x_{ohk} \le Q_h \, y_h`$ e
   $`\sum_{p:\, o_p = o} t_p \, z_p + \sum_{h,k} x_{ohk} \le Q_o`$.
5. Ligação CD → hub: $`\sum_k x_{ohk} \le M_{oh} \, a_{oh}`$, $`a_{oh} \le y_h`$ e
   $`\sum_v n_{ohv} \ge 3 \, a_{oh}`$. As famílias longas têm a mesma regra, contando só os veículos
   longos, para que a frequência delas também seja de 3 por semana.
6. Quem pega uma família no hub precisa de um CD que a mande:
   $`\sum_{p:\, o_p = h,\, k \in K_{pi}} z_p \le \sum_{o:\, k \in K_o} a_{oh}`$, para cada loja $`i`$. Em números
   inteiros a restrição 3 já garante isso; no modelo linear, ela aperta o limite inferior.
7. Peso e volume das viagens CD → hub: $`\sum_k x_{ohk} \le \eta \sum_v q_v \, n_{ohv}`$ e
   $`\sum_k \rho_k \, x_{ohk} \le \eta \sum_v u_v \, n_{ohv}`$. As duas valem também só para as famílias
   longas e os veículos longos.
8. Frota limitada: os dias de ciclo das viagens com o veículo $`v`$ cabem em 6 dias por veículo disponível.
9. Prazo máximo por loja: se $`o`$ manda $`k`$ para $`h`$ ($`b_{ohk} = 1`$), nenhuma loja que receberia essa carga
   depois do limite pode pegá-la ali.
10. Prazo médio da rede, em toneladas × dias, com $`\delta_{pi}`$ para o que a loja $`i`$ espera pelas paradas
    anteriores:

```math
\sum_p \sum_{i \in S_p} t_{pi} \, (w_{f_p} + \tau_{o_p i} + \delta_{pi}) \, z_p + \sum_{o,h,k} (w_3 + \tau_{oh} + 0{,}5) \, x_{ohk} \le T \sum_{i,k} d_{ik}
```

### 7.6 Geração de colunas e limite inferior

São milhões de rotas possíveis. Em vez de listar todas:

1. O modelo linear começa com os padrões de uma loja.
2. Os duais dele dizem quanto vale cada entrega. Uma rota que custa menos do que as entregas dela valem
   baixa o custo: é o custo reduzido negativo.
3. Para cada origem, frequência e veículo, a busca testa todos os pares de lojas e estende a três os que,
   com a melhor terceira parada possível, ainda seriam negativos. A última rodada não deixa par de fora.
4. Quando nenhuma rota melhora o modelo linear, o valor dele é um limite inferior: nenhuma malha com até
   três lojas por viagem custa menos. Rotas que melhorariam menos de R$ 1 por semana são ignoradas, e o
   limite já desconta isso.
5. As 5.000 colunas de menor custo reduzido vão para o modelo inteiro. A solução dele é viável. A distância
   publicada é a dela até o limite do passo 4, e não até o do modelo inteiro, que só viu essas colunas.

O modelo é resolvido primeiro sem hub. A solução serve de partida para a versão com hubs, que assim nunca
fica pior.

### 7.7 Os passos do ganho

| Passo | O que muda em relação ao anterior |
| --- | --- |
| Hoje | direto do CD fixo de cada estado, carreta de 5 eixos, 2 dias por semana |
| Veículo certo | mesmos trechos e dias; cada entrega usa a frota mais barata que serve |
| CD e frequência revistos | o modelo escolhe CD, frequência e frota, ainda sem hub |
| Hubs, uma loja por viagem | hubs liberados, com o prazo médio de hoje como limite |
| Proposta: tudo decidido junto | até três lojas por viagem, decididas junto com o resto |

Fora da sequência há mais uma malha, para medir o que se perde decidindo por partes: os hubs da seção 7.4
ficam abertos, e o modelo decide o resto em volta deles, com rotas.

Os dois primeiros passos seguem regra fixa. Se uma hipótese do `config.yaml` os faz passar de um limite, eles
são medidos assim mesmo, porque servem de comparação: `cabe` fica falso em `malha.json`, e as tabelas trazem
uma nota. As malhas otimizadas têm de passar no conferidor. Se nenhuma atende às restrições, a etapa para e
diz em que caso.

### 7.8 Curva custo × prazo

O limite $`T`$ da restrição 10 varia (*epsilon-constraint*). Cada ponto é resolvido por conta própria, lado a
lado com os outros. Depois a curva fica com o melhor que já se sabe: uma malha que cumpre um prazo curto
cumpre também um mais longo, e um limite inferior que vale para o prazo folgado vale para o apertado.

### 7.9 Quando o hub vale a pena

Para cada número de lojas por viagem e cada custo fixo, comparam-se a melhor malha sem hub, de custo $`C_0`$,
e a melhor com hubs, de custo $`C_H`$ e limite inferior $`L_H`$:

- economia encontrada: $`1 - C_H / C_0`$;
- economia máxima possível: $`1 - L_H / C_0`$.

Se a busca com hubs termina sem abrir nenhum, o que ela achou conta para $`C_0`$, e não como economia.

Todas essas malhas têm o prazo médio de hoje como limite. O custo do hub e o número de lojas por viagem da
operação entram sempre na grade, mesmo fora da lista de `quando_vale_o_hub`.

A mesma conta é feita em cada hipótese da sensibilidade. É ali que aparecem as condições da resposta: sem
carreta na loja, os hubs voltam a compensar; com $`\bar{L}`$ de 3.000 km, um se paga, por pouco. O caso sem
carreta supõe que o aço vá dobrado, porque a barra de 12 m não cabe em truck nem em bitruck.

### 7.10 Empacotamento

$`m_{bk} \in \mathbb{Z}_+`$ é o número de paletes da família $`k`$ no veículo $`b`$ e $`s_b`$ diz se ele é usado.
Minimiza-se o frete dos veículos usados, com limite de peso e volume em cada um e barras longas só em
veículo longo. A heurística é a *first-fit decreasing*. O limite inferior, em reais, é o maior entre três: o
peso total ao menor frete por tonelada, o volume total ao menor frete por metro cúbico e o frete do veículo
mais barato.

### 7.11 Rotas depois da malha

Serve para comparar com a decisão conjunta. Para cada origem e cada grade de uma malha pronta, resolve-se
uma roteirização com frota heterogênea que parte das rotas que a malha já tem. Cargas, origens e dias não
mudam, e o prazo não é olhado: se a malha passa do prazo máximo, ela é medida e sai com a nota de que não
caberia. Só entram as linhas de um veículo por dia: as outras já enchem mais de um.

A volta ao ponto de partida custa menos que a ida (seção 7.2), então a matriz de distâncias é assimétrica.
Uma rota custa aqui o mesmo que no modelo integrado. Limites: peso, volume, barras longas e número de
paradas.

### 7.12 Simulação

- Cada loja pede cada família uma vez por dia, em hora sorteada e em paletes inteiros.
- As saídas seguem a grade do plano. A carga entra por ordem de chegada, e o que não cabe espera a próxima.
- Depois que os veículos do dia carregam, a carga que sobrou e já esperou mais de 3,5 dias, o intervalo de
  hoje, vai em viagem avulsa, 20% mais cara.
- Variam a demanda da semana, o tamanho do pedido e o tempo de estrada. Há também veículo que falta e fila
  nas docas do hub.
- Quatro casos pioram o dia a dia sem mudar o plano: demanda acima, mais falta de veículo, estrada mais
  incerta e o maior hub parado por uma semana, com a carga dele indo direto do CD.
- **Duas medidas de OTIF.** Uma usa a data que o próprio plano promete: o pior prazo planejado mais um dia.
  A outra usa a data que a malha de hoje promete, igual para todas.
- **A capacidade dos CDs não é imposta.** O plano a respeita na semana média. A simulação deixa a carga
  passar e conta em que parte das semanas cada CD excederia o limite dele.
- As malhas são comparadas com os mesmos pedidos (números aleatórios comuns) e intervalo de 95%.

O histórico da etapa `dados` sai do mesmo simulador, com a malha atual.

## 8. Interfaces

- **CLI:** `malha <etapa> [--rapido]`.
- **Docker:** `docker compose run --rm malha <etapa>` e `docker compose up painel`, na porta 8510.
- **Configuração:** `config.yaml`. Toda hipótese diz "hipótese"; o que vem de norma cita a fonte.
- **Painel:** resumo, mapa de cada malha com a tabela de linhas, curva, hubs, sensibilidade e simulação. Não
  resolve nada: lê `data/resultados/`, o recorte de `data/referencia/` e o `config.yaml`.

## 9. Infraestrutura, CI/CD e segredos

- **Imagem:** `python:3.13.18-slim-trixie` com o `uv`, usuário sem privilégio e 3 GB de limite, sem swap.
- **Serviços:** `malha` roda sem rede; `painel` publica a porta só em `127.0.0.1`; `fontes` é o único que usa
  a internet.
- **Arquivos:** o contêiner escreve em `data/`, `docs/` e `README.md` com o dono 1000:1000. Para outro
  usuário, use `MALHA_UID` e `MALHA_GID`.
- **CI:** estilo, testes, construção da imagem e a versão reduzida dentro dela, sem rede. Outro job refaz
  todas as etapas menos `cenarios` e falha se um arquivo publicado mudar.
- **Segredos:** nenhum.

## 10. Observabilidade e custo

- Cada solução registra objetivo, limite inferior, distância até o ótimo e se parou pelo tempo. Isso vai
  para `malha.json` e, nos cenários, para `solucoes` em `cenarios.json`. A localização de hubs e as cargas
  são publicadas como ótimas: se o tempo acabar antes, a etapa falha.
- `tudo` grava tempo e pico de memória por etapa em `data/resultados/execucao.json`. O pico soma o processo
  e os filhos dele, lido a cada meio segundo.
- Custo: zero.

## 11. Segurança e conformidade

- Sem dado pessoal: lojas e pedidos são inventados.
- Fontes creditadas com a licença de cada uma; o recorte mantém só os municípios usados.
- Os valores em reais usam o piso legal de frete, não o preço de mercado. O projeto não recomenda preço
  de contrato.

## 12. Testes

| Teste | O que guarda |
| --- | --- |
| Fontes | o download passa numa fonte que recusa navegador, e arquivo diferente do publicado não fica; o recorte refeito é o publicado, menos as somas dos municípios vizinhos |
| Configuração | dois cenários bem diferentes do publicado rodam até o relatório; um prazo impossível diz em que caso |
| Transporte | o exemplo P&T de Hillier e Lieberman dá 152.535 |
| Hubs | 37 ótimos publicados; Benders dá os mesmos |
| Cargas | exato igual à força bruta em casos pequenos; heurística nunca melhor que o limite inferior |
| Rotas | CMT1 chega a 524,61; em casos pequenos, igual à melhor entre todas as divisões |
| Padrões | em casos sorteados, a frota escolhida é a mais barata entre todas |
| Modelo integrado | mesmo ótimo de uma formulação sem padrões, num caso pequeno |
| Geração de colunas | mesmo limite inferior de quem enumera todas as rotas; custo a no máximo 1% do ótimo |
| Afrouxar | prazo mais folgado, mais lojas por viagem ou mais hubs nunca encarecem |
| Régua | parar no caminho nunca encurta a viagem; uma viagem conferida à mão |
| Conferidor | aprova os planos e reprova planos estragados de propósito |
| Limpeza | acha exatamente os erros do gabarito e devolve os totais do gerador |
| Acompanhamento | a soma dos CDs em cada semana é a da rede inteira |
| Simulação | sem variabilidade, repete o custo do plano (com hubs, a menos de 0,5%) e fica a menos de 0,1 dia do prazo; nenhum pedido some; conta certo as semanas acima da capacidade |
| Resultados | cada plano publicado passa no conferidor, e o custo se repete; cada passo custa no máximo o anterior; nenhuma solução parou pelo relógio |
| Power BI | os CSVs publicados são os que os resultados geram; os totais fecham com os planos, toda loja tem frete, e toda chave existe na dimensão |
| Painel | as seis abas abrem sem erro; cada malha, origem e caso mostra o que está nos resultados |
| Reprodução | o NumPy só usa as instruções que geraram os resultados, e a BLAS não muda as frotas; na CI, em outra máquina, as etapas menos `cenarios` dão os mesmos números, textos e figuras |
| Textos | blocos em dia, nenhum número medido fora deles; as conclusões escritas à mão conferem com os dados |

## 13. Decisões

| Decisão | Motivo | Alternativa descartada |
| --- | --- | --- |
| Rotas dentro do modelo integrado | decididas depois, elas inverteram a conclusão sobre os hubs | roteirizar a malha pronta, como previa a especificação |
| Formulação por padrões | nos protótipos ficou a cerca de 1% do ótimo em menos de um minuto | viagens inteiras em cada trecho, que parou a 12% no mesmo tempo |
| Geração de colunas com busca completa no fim | dá um limite inferior para todas as rotas, não só para as geradas | heurística de rotas, sem saber a distância até o ótimo |
| Grade com os mesmos veículos em cada dia | nenhum dia fica sem espaço, e a simulação repete o modelo | viagens soltas na semana |
| Caminho mais curto entre cidades | uma parada a mais nunca encurta a viagem | o caminho mais rápido, como vem da fonte |
| Meio CC por parada a mais | a norma não trata de várias descargas; metade do CC é a parte da descarga. A sensibilidade testa o dobro | parada de graça, que favorece rotas longas |
| Toda loja recebe carreta | a malha de hoje já entrega de carreta. A sensibilidade testa o contrário, e a decisão sobre os hubs muda | restrição por loja, um dado que a operação hipotética não tem |
| Hub só atende loja a até 700 km | o hub serve a uma região: 700 km são pouco mais de um dia de estrada. A sensibilidade testa 3.000 km, e um hub passa a se pagar, por pouco | raio sem limite como caso base, que põe um hub para atender lojas a vários dias de estrada |
| *Epsilon-constraint* na curva | acha também os pontos que a soma ponderada pula | soma ponderada de custo e prazo |
| Pontos da curva resolvidos separados | rodam lado a lado, e a coerência entre eles é garantida depois | um partindo da solução do outro, em fila |
| Frota dimensionada, não cobrada | o piso da ANTT já inclui o custo fixo do veículo | custo fixo por veículo, contado duas vezes |
| Parar pela distância até o ótimo | duas rodadas dão o mesmo resultado | parar pelo relógio |
| Fixar o NumPy no AVX2 | a ordem do `argpartition` muda com as instruções do processador, e uma das malhas saiu 0,1% mais cara em outra máquina | ordenar todos os pares, que vale para qualquer processador, mas troca dois cenários publicados na quarta casa |
| Erros de dado inseridos com gabarito | a limpeza vira algo que se pode provar | dado gerado limpo |

## 14. Riscos técnicos e controles

| Risco | Controle |
| --- | --- |
| Solver lento em algum cenário | limite de tempo e intervalo publicado; a solução diz se parou pelo relógio |
| Memória | um processo por etapa, quatro modelos por vez (`solver.processos`) e teto do contêiner |
| CD acima da capacidade no dia a dia | a simulação conta as semanas, e o estudo publica |
| Resultado diferente entre máquinas | versões, sementes e instruções do NumPy fixas, parada pela distância até o ótimo e o job da CI que refaz os resultados |
| Arredondamento no roteirizador | custos em milésimos de real; o plano é medido de novo pela régua |

## 15. Definição de pronto

- **Mínima:** critérios 1 a 6, 8 e 9 do PRD.
- **Completa:** todos os critérios do PRD, estudo e painel conferidos no navegador, e duas rodadas iguais.

## 16. Referências

- Beasley, J. E. (1990). OR-Library: distributing test problems by electronic mail.
  [10.1057/jors.1990.166](https://doi.org/10.1057/jors.1990.166)
- Benders, J. F. (1962). Partitioning procedures for solving mixed-variables programming problems.
  [10.1007/BF01386316](https://doi.org/10.1007/BF01386316)
- Christofides, N.; Mingozzi, A.; Toth, P. (1979). The vehicle routing problem. Em *Combinatorial
  Optimization*, Wiley, cap. 11. É a origem da instância CMT1.
- Crainic, T. G. (2000). Service network design in freight transportation.
  [10.1016/S0377-2217(99)00233-7](https://doi.org/10.1016/S0377-2217(99)00233-7)
- Daskin, M. S. (2013). Network and Discrete Location.
  [10.1002/9781118537015](https://doi.org/10.1002/9781118537015)
- Geoffrion, A. M.; Graves, G. W. (1974). Multicommodity distribution system design by Benders
  decomposition. [10.1287/mnsc.20.5.822](https://doi.org/10.1287/mnsc.20.5.822)
- Golden, B. et al. (1984). The fleet size and mix vehicle routing problem.
  [10.1016/0305-0548(84)90007-8](https://doi.org/10.1016/0305-0548(84)90007-8)
- Hillier, F. S.; Lieberman, G. J. *Introduction to Operations Research*. McGraw-Hill. É a origem do
  exemplo da P&T Company.
- Lübbecke, M. E.; Desrosiers, J. (2005). Selected topics in column generation.
  [10.1287/opre.1050.0234](https://doi.org/10.1287/opre.1050.0234)
- Magnanti, T. L.; Wong, R. T. (1984). Network design and transportation planning: models and algorithms.
  [10.1287/trsc.18.1.1](https://doi.org/10.1287/trsc.18.1.1)
- Mavrotas, G. (2009). Effective implementation of the ε-constraint method in multi-objective mathematical
  programming problems. [10.1016/j.amc.2009.03.037](https://doi.org/10.1016/j.amc.2009.03.037)
- Prodhon, C.; Prins, C. (2014). A survey of recent research on location-routing problems.
  [10.1016/j.ejor.2014.01.005](https://doi.org/10.1016/j.ejor.2014.01.005)
- Salhi, S.; Rand, G. K. (1989). The effect of ignoring routes when locating depots.
  [10.1016/0377-2217(89)90188-4](https://doi.org/10.1016/0377-2217(89)90188-4)
- Toth, P.; Vigo, D. (2014). Vehicle Routing: Problems, Methods, and Applications.
  [10.1137/1.9781611973594](https://doi.org/10.1137/1.9781611973594)
- Ferramentas: Hart, Watson e Woodruff (2011), Pyomo,
  [10.1007/s12532-011-0026-8](https://doi.org/10.1007/s12532-011-0026-8); Huangfu e Hall (2017), HiGHS,
  [10.1007/s12532-017-0130-5](https://doi.org/10.1007/s12532-017-0130-5); Wouda, Lan e Kool (2024), PyVRP,
  [10.1287/ijoc.2023.0055](https://doi.org/10.1287/ijoc.2023.0055).
