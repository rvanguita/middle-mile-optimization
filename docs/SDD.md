# SDD — middle-mile-optimization

**Versão:** 0.1 · **Data:** 2026-12-23 · **Status:** especificação

Requisitos no [PRD](PRD.md) · resumo no [README](../README.md).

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
malha         modelo integrado: hubs, fluxos, veículos, frequência e prazo ──► planos
cargas        os planos cabem em paletes inteiros?
rotas         entregas com mais de uma parada
cenarios      curva custo × prazo, sensibilidade, simulação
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
├── dados/            # downloads, recorte, demanda, histórico e erros
├── modelos/          # transporte, hubs, cargas, rotas, padrões e o modelo integrado
├── cenarios/         # curva, sensibilidade e simulador
├── etapas/           # uma por comando: lê arquivos, chama o modelo, grava o resultado
└── relatorio/        # figuras, textos, Power BI e painel
sql/                  # limpeza e diagnóstico, na ordem dos nomes
tests/                # uma prova por método e os testes de texto
```

## 4. Fontes e contratos

| Fonte | O que entra | Licença |
| --- | --- | --- |
| Saldanha (2024), *Road distances and trip duration matrix for Brazilian municipalities*, [Zenodo 11400243](https://doi.org/10.5281/zenodo.11400243) | distância rodoviária entre os municípios usados | CC-BY 4.0; malha viária do OpenStreetMap |
| IBGE, SIDRA, tabelas [6579](https://sidra.ibge.gov.br/tabela/6579) e [5938](https://sidra.ibge.gov.br/tabela/5938) | população de 2026 e PIB de 2023 por município | dados públicos |
| IBGE, API de malhas | contorno dos estados | dados públicos |
| [`kelvins/municipios-brasileiros`](https://github.com/kelvins/municipios-brasileiros) | latitude e longitude | MIT |
| Portaria SUROC 22/2026, tabela A, carga geral | piso mínimo de frete por número de eixos | norma |
| Resolução ANTT 5.867/2020, art. 5º, § 6º | retorno vazio: 92% do custo de deslocamento | norma |
| Resolução CONTRAN 882/2021, art. 6º | limite de peso por conjunto de eixos | norma |
| Lei 13.103/2015 | jornada do motorista | norma |
| Beasley, [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/info.html) | 37 instâncias de localização e 1 de roteirização | MIT |

**Contrato das distâncias:** 15.481.830 pares, sempre com origem menor que destino; metros e minutos.
O recorte exige todos os pares entre os municípios usados, sem vazios. O arquivo original é conferido
por MD5.

**Contrato das duas tabelas digitadas** (`piso_frete.csv` e `limites_peso.csv`): os valores foram
digitados da norma e conferidos em mais de uma transcrição, porque a página da ANTT recusou o acesso
automático.

## 5. Modelo de dados

**`data/operacao/` (fora do git, refeito por `malha dados`):**

| Tabela | Grão | Colunas principais |
| --- | --- | --- |
| `pedidos` | pedido de uma família por uma loja | loja, família, quantidade, criado em, prometido para |
| `viagens` | viagem | origem, destino, veículo, saída, chegada, km, frete, volta vazia |
| `remessas` | parte de um pedido numa viagem | viagem, pedido, quantidade, peso, volume |
| `gabarito` | erro inserido | tabela, identificador, tipo |

**`data/resultados/` (no git):** um JSON de indicadores e as tabelas CSV de cada etapa. Os planos ficam em
`planos/<nome>/`, com `viagens`, `cargas` e `frequencia`.

**`data/powerbi/` (no git):** modelo estrela em CSV, com fatos de fluxo, viagem e indicador e dimensões de
local, família, veículo e plano.

## 6. Pipeline e execução

| Comando | O que faz |
| --- | --- |
| `malha fontes` | refaz os downloads e o recorte; só é preciso para trocar lojas, CDs ou hubs |
| `malha dados` | gera o histórico da malha atual e insere os erros |
| `malha diagnostico` | limpa e mede em SQL; grava a demanda média que os modelos usam |
| `malha transporte` | problema de transporte e preços-sombra |
| `malha hubs` | OR-Library e localização na malha, direto e por Benders |
| `malha malha` | hoje, veículo certo, malha direta revista e malha com hubs |
| `malha cargas` | empacotamento exato e heurístico; confere os planos em paletes inteiros |
| `malha rotas` | entregas com mais de uma parada |
| `malha cenarios` | curva, ordem de abertura, sensibilidade e simulação |
| `malha relatorio` | figuras, blocos de texto e Power BI |
| `malha tudo` | todas, na ordem, cada uma num processo próprio; registra tempo e pico de memória |

`--rapido` roda uma versão reduzida, que grava em `data/rapido/` e serve à CI.

## 7. Formulação

### 7.1 Conjuntos e dados

| Símbolo | Significado |
| --- | --- |
| $i \in I$, $k \in K$ | lojas e famílias de produto |
| $o \in O$, $h \in H$ | CDs e hubs candidatos |
| $v \in V$ | tipos de veículo; $V^L$ entram em loja |
| $f \in F$ | dias de entrega por semana |
| $d_{ik}$ | demanda, em toneladas por semana |
| $q_v$, $u_v$ | capacidade em peso e volume; $\rho_k$ é o volume de uma tonelada da família |
| $\eta$ | ocupação de projeto: o plano enche até aqui |
| $Q_o$, $Q_h$ | capacidade semanal do CD e do hub |
| $G$, $g$ | custo fixo semanal do hub e manuseio por tonelada |

### 7.2 A régua de custo e de prazo

Uma viagem de $a$ para $b$ com o veículo $v$ paga o piso da ANTT na ida e, em uma parte $r$ das vezes, a
volta vazia a 92% do custo de deslocamento:

$$c_{abv} = \mathrm{CCD}_v \, L_{ab} \, (1 + 0{,}92 \, r) + \mathrm{CC}_v$$

- O tempo de estrada é $\tau_{ab} = L_{ab} / 600$ dias: 60 km/h por 10 h, a jornada máxima da lei.
- O pedido chega a qualquer hora e espera metade do intervalo entre duas saídas: $w_f = 7 / (2f)$ dias.
- No caminho CD → hub, a espera conta 3 saídas por semana, o mínimo exigido. Se o plano tem mais, o prazo
  real é menor.
- O hub acrescenta meio dia de permanência.

### 7.3 Problema de transporte

$x_{oik} \ge 0$ é a carga da família $k$ que vai do CD $o$ para a loja $i$, e $\bar{c}_{oik}$ o frete por
tonelada com a carreta cheia até $\eta$:

$$\min \sum_{o,i,k} \bar{c}_{oik} \, x_{oik} \quad \text{com} \quad \sum_o x_{oik} = d_{ik}, \quad \sum_{i,k} x_{oik} \le Q_o$$

O preço-sombra da capacidade de $o$ diz quanto o custo cai com uma tonelada a mais por semana ali.

### 7.4 Localização de hubs com capacidade

$y_h$ abre o hub e $x_{ih}$ é a parte da loja $i$ atendida por ele. A malha direta entra como uma opção sem
custo fixo nem limite:

$$\min \sum_h G_h y_h + \sum_{i,h} c_{ih} x_{ih} \quad \text{com} \quad \sum_h x_{ih} = 1, \quad \sum_i D_i x_{ih} \le Q_h y_h, \quad x_{ih} \le y_h$$

**Benders.** Com os hubs fixados, sobra um problema de transporte. Os duais dele dão um corte no custo de
atendimento $\theta$. O mestre escolhe os hubs com os cortes já conhecidos; o laço para quando o limite
inferior do mestre encontra a melhor solução.

### 7.5 Modelo integrado

**Padrão de entrega.** Um padrão $p$ junta uma loja $i_p$, uma origem $o_p$ (CD ou hub), um conjunto de
famílias $K_p$ e uma grade: $f_p$ dias por semana, com os mesmos veículos em cada dia. O frete $c_p$ é o da
frota mais barata que leva a carga, achada por enumeração antes do modelo. Se entregar mais vezes custa o
mesmo, o padrão de menor frequência é descartado.

**Variáveis**

| Variável | Significado |
| --- | --- |
| $z_p \in \{0,1\}$ | o padrão é usado |
| $y_h \in \{0,1\}$ | o hub abre |
| $a_{oh} \in \{0,1\}$ | o CD $o$ manda carga para o hub $h$ |
| $x_{ohk} \ge 0$ | toneladas por semana da família $k$ de $o$ para $h$ |
| $n_{ohv} \in \mathbb{Z}_+$ | viagens por semana de $o$ para $h$ com o veículo $v$ |
| $b_{ohk} \in \{0,1\}$ | $o$ manda a família $k$ para $h$ (só onde o prazo pode estourar) |

**Objetivo:** frete das entregas, manuseio, frete até os hubs e custo fixo.

$$\min \sum_p \left( c_p + g \, t_p \, [o_p \in H] \right) z_p + \sum_{o,h,v} c_{ohv} \, n_{ohv} + \sum_h G \, y_h$$

em que $t_p = \sum_{k \in K_p} d_{i_p k}$.

**Restrições**

1. Cada família de cada loja sai de um lugar só: $\sum_{p:\, i_p = i,\, k \in K_p} z_p = 1$.
2. A loja usa no máximo um hub, e só se ele abrir: $\sum_{p:\, i_p = i,\, o_p \in H} z_p \le 1$ e
   $\sum_{p:\, i_p = i,\, o_p = h} z_p \le y_h$.
3. O que entra no hub é o que sai, família por família:
   $\sum_o x_{ohk} = \sum_{p:\, o_p = h,\, k \in K_p} d_{i_p k} \, z_p$.
4. Capacidade do hub e do CD: $\sum_{o,k} x_{ohk} \le Q_h \, y_h$ e
   $\sum_{p:\, o_p = o} t_p \, z_p + \sum_{h,k} x_{ohk} \le Q_o$.
5. Ligação CD → hub: $\sum_k x_{ohk} \le M_{oh} \, a_{oh}$, $a_{oh} \le y_h$ e
   $\sum_v n_{ohv} \ge 3 \, a_{oh}$. As famílias longas têm a mesma regra, contando só os veículos
   longos, para que a frequência delas também seja de 3 por semana.
6. Peso e volume das viagens CD → hub: $\sum_k x_{ohk} \le \eta \sum_v q_v \, n_{ohv}$ e
   $\sum_k \rho_k \, x_{ohk} \le \eta \sum_v u_v \, n_{ohv}$. As duas valem também só para as famílias
   longas e os veículos longos.
7. Frota limitada: os dias de ciclo das viagens com o veículo $v$ cabem em 6 dias por veículo disponível.
8. Prazo máximo por loja: se $o$ manda $k$ para $h$ ($b_{ohk} = 1$), nenhuma loja que receberia essa carga
   depois do limite pode pegá-la ali.
9. Prazo médio da rede, em toneladas × dias:
   $\sum_p t_p \, (w_{f_p} + \tau_{o_p i_p}) \, z_p + \sum_{o,h,k} (w_3 + \tau_{oh} + 0{,}5) \, x_{ohk} \le T \sum_{i,k} d_{ik}$.

### 7.6 Os passos do ganho

| Passo | O que muda em relação ao anterior |
| --- | --- |
| Hoje | direto do CD fixo de cada estado, carreta de 5 eixos, 2 dias por semana |
| Veículo certo | mesmos trechos e dias; cada entrega usa a frota mais barata que serve |
| Malha direta revista | o modelo escolhe CD, frequência e frota, ainda sem hub |
| Malha com hubs | o modelo completo, com o prazo médio de hoje como limite |
| Com rotas | as mesmas cargas, com mais de uma parada onde compensa |

### 7.7 Curva custo × prazo

O limite $T$ da restrição 9 varia do prazo mais curto que a rede consegue até não ter efeito
(*epsilon-constraint*). As soluções vão do prazo **apertado para o folgado**: uma solução que cumpre um
prazo curto cumpre também um mais longo, e serve de partida. Os limites inferiores andam no sentido
contrário: o que vale para o prazo folgado vale para o apertado.

### 7.8 Empacotamento

$m_{bk} \in \mathbb{Z}_+$ é o número de paletes da família $k$ no veículo $b$ e $s_b$ diz se ele é usado.
Minimiza-se o frete dos veículos usados, com limite de peso e volume em cada um e barras longas só em
veículo longo. A heurística é a *first-fit decreasing*. O limite inferior é o maior entre peso total e
volume total ÷ capacidade.

### 7.9 Rotas

Para cada origem e cada grade, um problema de roteirização com frota heterogênea. Só entram lojas que
recebem um veículo por dia. A volta ao hub custa menos que a ida (seção 7.2), então a matriz de distâncias
é assimétrica e uma rota de uma parada custa exatamente o que custa no modelo integrado. Limites: peso,
volume, barras longas e número de paradas.

### 7.10 Simulação

- Cada loja pede cada família uma vez por dia, em hora sorteada e em paletes inteiros.
- As saídas seguem a grade do plano; a carga entra por ordem de chegada e o que não cabe espera a próxima.
- Carga que sobrou e já esperou mais de 3,5 dias, o intervalo de hoje, vai em viagem avulsa, mais cara.
- Variam: a demanda da semana, o tamanho do pedido e o tempo de viagem. Há também veículo que falta, fila
  nas docas do hub e, num cenário, um hub parado por uma semana.
- As malhas são comparadas com os mesmos pedidos (números aleatórios comuns) e intervalo de 95%.

O histórico da etapa `dados` sai do mesmo simulador, com a malha atual.

## 8. Interfaces

- **CLI:** `malha <etapa> [--rapido]`.
- **Docker:** `docker compose run --rm malha <etapa>` e `docker compose up painel`, na porta 8510.
- **Configuração:** `config.yaml`. Toda hipótese diz "hipótese"; o resto cita a fonte.
- **Painel:** mapa da malha atual e da otimizada, curva, sensibilidade e simulação. Só lê
  `data/resultados/`.

## 9. Infraestrutura, CI/CD e segredos

- **Imagem:** `python:3.13-slim` com o `uv`, usuário sem privilégio e 3 GB de limite. O contêiner grava em
  `data/` com o dono da máquina.
- **CI:** estilo, testes, construção da imagem e a versão reduzida dentro dela, sem rede.
- **Segredos:** nenhum.

## 10. Observabilidade e custo

- Cada solução registra objetivo, limite inferior, distância até o ótimo e se parou pelo tempo.
- `tudo` grava tempo e pico de memória por etapa em `data/resultados/execucao.json`.
- Custo: zero.

## 11. Segurança e conformidade

- Sem dado pessoal: lojas e pedidos são inventados.
- Fontes creditadas com a licença de cada uma; o recorte mantém só os municípios usados.
- Os valores em reais usam o piso legal de frete, não o preço de mercado. O projeto não recomenda preço
  de contrato.

## 12. Testes

| Teste | O que guarda |
| --- | --- |
| Transporte | o exemplo P&T de Hillier e Lieberman dá 152.535 |
| Hubs | 37 ótimos publicados; Benders dá os mesmos |
| Cargas | exato igual à força bruta em casos pequenos; heurística nunca melhor que o limite inferior |
| Rotas | CMT1 chega a 524,61; rota de uma parada custa o mesmo que no modelo |
| Padrões | em casos sorteados, a frota escolhida é a mais barata entre todas |
| Modelo integrado | mesmo ótimo da formulação direta num caso pequeno |
| Conferidor | aprova os planos e reprova planos estragados de propósito |
| Limpeza | acha exatamente os erros do gabarito |
| Simulação | sem variabilidade, repete o custo e o prazo do plano |
| Coerência | cada passo custa no máximo o anterior; prazo mais folgado nunca custa mais |
| Texto | todo número do README e do estudo está em `data/resultados/` |

## 13. Decisões

| Decisão | Motivo | Alternativa descartada |
| --- | --- | --- |
| Formulação por padrões | nos protótipos ficou a cerca de 1% do ótimo em menos de um minuto | viagens inteiras em cada trecho, que parou a 12% no mesmo tempo |
| Grade com os mesmos veículos em cada dia | nenhum dia fica sem espaço, e a simulação repete o modelo | viagens soltas na semana |
| *Epsilon-constraint* na curva | acha também os pontos que a soma ponderada pula | soma ponderada de custo e prazo |
| Do prazo apertado ao folgado | a solução anterior é sempre uma partida válida | do folgado ao apertado |
| Frota dimensionada, não cobrada | o piso da ANTT já inclui o custo fixo do veículo | custo fixo por veículo, contado duas vezes |
| Parar pela distância até o ótimo | duas rodadas dão o mesmo resultado | parar pelo relógio |
| Erros de dado inseridos com gabarito | a limpeza vira algo que se pode provar | dado gerado limpo |

## 14. Riscos técnicos e controles

| Risco | Controle |
| --- | --- |
| Solver lento em algum cenário | limite de tempo, partida da solução anterior e intervalo publicado |
| Memória | um processo por etapa e teto do contêiner |
| Resultado diferente entre máquinas | versões fixas, sementes e parada pela distância até o ótimo |
| Arredondamento no roteirizador | custos em centésimos de centavo e comparação com a régua |

## 15. Definição de pronto

- **Mínima:** critérios 1 a 6, 8 e 9 do PRD.
- **Completa:** todos os critérios do PRD, estudo e painel conferidos no navegador, e duas rodadas iguais.

## 16. Referências

- Beasley, J. E. (1990). OR-Library: distributing test problems by electronic mail.
  [10.1057/jors.1990.166](https://doi.org/10.1057/jors.1990.166)
- Benders, J. F. (1962). Partitioning procedures for solving mixed-variables programming problems.
  [10.1007/BF01386316](https://doi.org/10.1007/BF01386316)
- Crainic, T. G. (2000). Service network design in freight transportation.
  [10.1016/S0377-2217(99)00233-7](https://doi.org/10.1016/S0377-2217(99)00233-7)
- Daskin, M. S. (2013). Network and Discrete Location.
  [10.1002/9781118537015](https://doi.org/10.1002/9781118537015)
- Geoffrion, A. M.; Graves, G. W. (1974). Multicommodity distribution system design by Benders
  decomposition. [10.1287/mnsc.20.5.822](https://doi.org/10.1287/mnsc.20.5.822)
- Golden, B. et al. (1984). The fleet size and mix vehicle routing problem.
  [10.1016/0305-0548(84)90007-8](https://doi.org/10.1016/0305-0548(84)90007-8)
- Magnanti, T. L.; Wong, R. T. (1984). Network design and transportation planning: models and algorithms.
  [10.1287/trsc.18.1.1](https://doi.org/10.1287/trsc.18.1.1)
- Mavrotas, G. (2009). Effective implementation of the ε-constraint method in multi-objective mathematical
  programming problems. [10.1016/j.amc.2009.03.037](https://doi.org/10.1016/j.amc.2009.03.037)
- Toth, P.; Vigo, D. (2014). Vehicle Routing: Problems, Methods, and Applications.
  [10.1137/1.9781611973594](https://doi.org/10.1137/1.9781611973594)
- Ferramentas: Hart, Watson e Woodruff (2011), Pyomo,
  [10.1007/s12532-011-0026-8](https://doi.org/10.1007/s12532-011-0026-8); Huangfu e Hall (2017), HiGHS,
  [10.1007/s12532-017-0130-5](https://doi.org/10.1007/s12532-017-0130-5); Wouda, Lan e Kool (2024), PyVRP,
  [10.1287/ijoc.2023.0055](https://doi.org/10.1287/ijoc.2023.0055).
