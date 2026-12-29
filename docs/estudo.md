# Estudo: da malha de hoje à malha proposta

Este estudo percorre sete exercícios, do diagnóstico à simulação, e fecha com a recomendação. Cada
exercício tem seis partes: dados, formulação, estratégia, implementação, resultado e leitura gerencial.

A formulação completa e as fontes estão no [SDD](SDD.md). As tabelas com números medidos são refeitas por
`malha relatorio` a partir de [`data/resultados/`](../data/resultados/).

> **A operação é hipotética.** As distâncias, a população, o piso de frete e os limites de peso são
> públicos. O resto é inventado por regra declarada em [`config.yaml`](../config.yaml).

**Parte 1, os exercícios:** [1. Diagnóstico](#exercício-1-diagnóstico-da-malha) ·
[2. Transporte](#exercício-2-problema-de-transporte) ·
[3. Hubs](#exercício-3-localização-de-hubs) ·
[4. Cargas](#exercício-4-consolidação-de-cargas) ·
[5. Rotas](#exercício-5-roteirização) ·
[6. Malha integrada](#exercício-6-otimização-integrada) ·
[7. Cenários](#exercício-7-simulação-de-cenários)

**Parte 2, o projeto:** [diagnóstico](#1-diagnóstico-da-malha-atual) ·
[formulação](#2-formulação-matemática) ·
[implementação](#3-implementação-computacional) ·
[resultados](#4-resultados-da-otimização) ·
[comparação](#5-comparação-entre-as-malhas) ·
[indicadores](#6-indicadores-econômicos-e-operacionais) ·
[sensibilidade](#7-análise-de-sensibilidade) ·
[riscos](#8-riscos-e-limitações) ·
[implantação](#9-recomendações-de-implantação)

## A operação

<!-- tabela:operacao -->
| O que existe | Quanto |
| --- | ---: |
| Lojas, em municípios reais | 60, em 11 estados |
| Centros de distribuição | 4 |
| Hubs candidatos | 14 |
| Famílias de produto | 5 |
| Tipos de veículo | 6 |
| Carga por semana | 5.382 t |
| Histórico | 52 semanas |
| Pedidos no histórico | 102.246 |
| Viagens no histórico | 22.464 |
<!-- fim:operacao -->

As lojas ficam em municípios reais do Centro-Sul e da Bahia. O tamanho de cada uma sai da população em
volta. Cada CD guarda só parte das famílias, então a mesma loja recebe de mais de um CD:

<!-- tabela:familias -->
| Família | Unidade | Peso (t) | Volume (m³) | CDs que têm |
| --- | --- | ---: | ---: | --- |
| Tintas e impermeabilizantes | palete | 1,05 | 1,55 | Cajamar, Contagem e Simões Filho |
| Pisos e porcelanatos | palete | 1,30 | 1,20 | Joinville e Simões Filho |
| Vergalhões e perfis de aço | feixe | 2,00 | 1,10 | Contagem |
| Louças e caixas d'água | palete | 0,25 | 2,10 | Joinville |
| Linha branca | palete | 0,35 | 2,10 | Cajamar |
<!-- fim:familias -->

O frete é o piso da ANTT, na tabela da Portaria SUROC 22, de 28/09/2026: um valor por quilômetro e um por
viagem, conforme o número de eixos. A carga útil é o limite de peso dos eixos menos a tara:

<!-- tabela:veiculos -->
| Veículo | Carga (t) | Volume (m³) | Por km | Por viagem | Entra em loja |
| --- | ---: | ---: | ---: | ---: | --- |
| Truck | 14,0 | 45 | R$ 5,22 | R$ 542 | sim |
| Bitruck | 18,5 | 52 | R$ 5,92 | R$ 589 | sim |
| Carreta de 5 eixos | 26,0 | 100 | R$ 6,83 | R$ 658 | sim |
| Carreta de 6 eixos | 32,0 | 105 | R$ 7,53 | R$ 672 | sim |
| Bitrem de 7 eixos | 38,0 | 110 | R$ 8,27 | R$ 832 | não |
| Rodotrem de 9 eixos | 49,0 | 150 | R$ 9,41 | R$ 903 | não |
<!-- fim:veiculos -->

# Parte 1: os exercícios

## Exercício 1: diagnóstico da malha

**Dados.** Um ano de pedidos, viagens e remessas da malha de hoje, gerado por um simulador com semente
fixa. O gerador estraga parte dos registros de propósito e guarda um gabarito que a limpeza não lê.

**Formulação.** Três medidas sustentam o diagnóstico:

- ocupação de uma viagem: o maior entre o peso e o volume usados, cada um dividido pela capacidade;
- frete do vazio: o frete da viagem vezes a parte do veículo que foi vazia;
- OTIF: pedidos entregues inteiros e até a data prometida, divididos pelo total de pedidos.

**Estratégia.** Primeiro limpar, depois medir. A limpeza usa junções, CTEs e funções de janela, e registra
cada correção numa tabela de ocorrências. Os trechos são ordenados pelo frete do vazio, com a parte
acumulada, para achar os poucos que concentram a perda.

**Implementação.** SQL no DuckDB, um arquivo por pergunta, em [`sql/`](../sql). A etapa
[`diagnostico.py`](../src/malha/etapas/diagnostico.py) roda os arquivos na ordem e compara a limpeza com o
gabarito.

**Resultado.**

<!-- tabela:limpeza -->
| Erro | O que a limpeza faz | Inseridos | Achados |
| --- | --- | ---: | ---: |
| Remessa registrada duas vezes | fica o primeiro registro | 525 | 525 |
| Peso em quilos, e não em toneladas | divide por mil | 315 | 315 |
| Volume em branco | refaz pela quantidade de paletes | 1.050 | 1.050 |
| Remessa de uma viagem que não existe | sai da análise de viagens | 105 | 105 |
| Loja escrita pelo nome, com variações | troca pelo código | 511 | 511 |
| Chegada antes da saída | inverte as duas | 67 | 67 |
| Frete zerado | refaz pela tabela de frete | 67 | 67 |
| **Total** |  | 2.640 | 2.640 |

Sem a limpeza, a soma do peso daria 4,1 vezes o valor certo, quase tudo por causa das remessas registradas em quilos.
<!-- fim:limpeza -->

A malha de hoje, depois da limpeza:

<!-- tabela:diagnostico -->
| Média das semanas do histórico | Valor |
| --- | ---: |
| Frete por semana | R$ 4,05 mi |
| Viagens por semana | 432 |
| Custo por tonelada | R$ 756 |
| Custo por viagem | R$ 9.365 |
| Ocupação média | 49% |
| Quilômetros vazios | 41% |
| Prazo médio | 3,0 dias |
| OTIF | 99,7% |
<!-- fim:diagnostico -->

Nas tabelas seguintes, a malha de hoje custa um pouco menos. Elas usam a demanda média medida no histórico, e
com ela um dos trechos cabe em uma carreta por dia, em vez de duas. O resto da diferença é a volta vazia, que o
histórico sorteia viagem a viagem.

A matriz origem–destino, em toneladas por semana. O detalhe por loja está em
[`matriz_od.csv`](../data/resultados/matriz_od.csv):

<!-- tabela:matriz_od -->
| Destino | CD Cajamar | CD Contagem | CD Joinville | CD Simões Filho | Total | Frete por tonelada |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| SP | 623 | 206 | 796 | – | 1.625 | R$ 447 |
| MG | 118 | 278 | 344 | – | 740 | R$ 671 |
| RJ | 238 | 70 | 290 | – | 598 | R$ 713 |
| PR | 196 | 62 | 257 | – | 515 | R$ 671 |
| RS | 155 | 54 | 205 | – | 413 | R$ 1.103 |
| SC | 156 | 45 | 187 | – | 388 | R$ 716 |
| BA | 55 | 43 | 26 | 223 | 346 | R$ 1.568 |
| GO | 50 | 100 | 136 | – | 286 | R$ 1.121 |
| ES | 22 | 76 | 78 | – | 176 | R$ 935 |
| MS | 51 | 18 | 65 | – | 134 | R$ 1.210 |
| DF | 19 | 52 | 57 | – | 129 | R$ 1.004 |
<!-- fim:matriz_od -->

<!-- tabela:fluxos -->
De cada R$ 100 de frete, R$ 55 pagam espaço que vai vazio. Metade disso está em 43 dos 184 trechos. Os cinco piores, por semana:

| Trecho | km | Ocupação | Frete por tonelada | Pago por espaço vazio |
| --- | ---: | ---: | ---: | ---: |
| CD Joinville → Juazeiro | 2.684 | 18% | R$ 14.805 | R$ 51 mil |
| CD Joinville → Feira de Santana | 2.329 | 24% | R$ 9.232 | R$ 41 mil |
| CD Cajamar → Juazeiro | 2.169 | 23% | R$ 6.835 | R$ 40 mil |
| CD Joinville → Serra | 1.417 | 43% | R$ 1.488 | R$ 39 mil |
| CD Contagem → Pelotas | 1.904 | 18% | R$ 4.832 | R$ 37 mil |
<!-- fim:fluxos -->

<!-- tabela:consolidacao -->
Se cada CD juntasse as cargas de um mesmo estado, 432 viagens por semana virariam 229. É um teto: ignora a distância entre as lojas e o prazo. Onde há mais a juntar:

| CD e estado | Lojas | Viagens hoje | Viagens cheias |
| --- | ---: | ---: | ---: |
| CD Contagem → SP | 15 | 30 | 8 |
| CD Joinville → SP | 15 | 48 | 31 |
| CD Cajamar → SP | 15 | 40 | 24 |
| CD Cajamar → MG | 9 | 20 | 8 |
| CD Contagem → RJ | 7 | 14 | 3 |
<!-- fim:consolidacao -->

A expedição de cada CD contra a capacidade dele:

<!-- tabela:gargalos -->
| CD | Capacidade (t por semana) | Uso médio | Pior semana | Semanas acima |
| --- | ---: | ---: | ---: | ---: |
| CD Contagem | 1.050 | 94% | 112% | 19 |
| CD Cajamar | 1.850 | 91% | 106% | 10 |
| CD Joinville | 2.700 | 89% | 103% | 11 |
| CD Simões Filho | 600 | 37% | 47% | 0 |
<!-- fim:gargalos -->

**Leitura gerencial.** O serviço é bom e caro. A malha entrega no prazo porque manda carreta de cada CD para
cada loja duas vezes por semana, cheia ou não. O problema não é o preço do frete, que já é o piso legal: é o
número de viagens. Há também um aviso de capacidade: três dos quatro CDs passam do limite em algumas semanas
do ano.

## Exercício 2: problema de transporte

**Dados.** A demanda média por loja e família, tirada do histórico limpo, a capacidade de expedição de cada
CD e o frete por tonelada com a carreta cheia.

**Formulação.** $`x_{oik}`$ é a carga da família $`k`$ que vai do CD $`o`$ para a loja $`i`$:

```math
\min \sum_{o,i,k} \bar{c}_{oik} \, x_{oik} \quad \text{com} \quad \sum_o x_{oik} = d_{ik}, \quad \sum_{i,k} x_{oik} \le Q_o, \quad x_{oik} \ge 0
```

**Estratégia.** Programação linear. O preço-sombra da capacidade diz quanto o custo cai com uma tonelada a
mais em cada CD.

**Implementação.** Pyomo e HiGHS, em [`transporte.py`](../src/malha/modelos/transporte.py). O mesmo código
resolve o exemplo P&T de Hillier e Lieberman, com ótimo conhecido.

**Resultado.**

<!-- tabela:transporte -->
Com a carreta sempre cheia, trocar o CD de 15 lojas baixaria o frete em 1,1%. São 330 t por semana que mudam de origem.

| CD | Capacidade (t) | Hoje (t) | Ótimo (t) | Vale 1 t a mais |
| --- | ---: | ---: | ---: | ---: |
| CD Cajamar | 1.850 | 1.692 | 1.651 | – |
| CD Contagem | 1.050 | 1.010 | 1.050 | R$ 11 |
| CD Joinville | 2.700 | 2.457 | 2.272 | – |
| CD Simões Filho | 600 | 224 | 409 | – |

Mas a carreta de hoje não anda cheia. Com os mesmos dias e o mesmo veículo, essa troca aumenta o frete pago em 3,7%: as viagens vão de 430 para 442 por semana.
<!-- fim:transporte -->

**Leitura gerencial.** O mapa de "qual CD atende qual estado" já é quase o melhor possível. Trocar só o CD de
algumas lojas ganharia pouco com a carreta cheia e, do jeito que a malha roda hoje, encarece. Ampliar um CD
também ajuda pouco: o preço-sombra é baixo perto do custo por tonelada. Investir em capacidade não resolve o
que o diagnóstico mostrou.

## Exercício 3: localização de hubs

**Dados.** Os municípios candidatos, com custo fixo, capacidade e raio de atendimento de até 700 km, e o custo
de levar a carga de cada loja por cada hub com o veículo cheio.

**Formulação.** $`y_h`$ abre o hub e $`x_{ih}`$ é a parte da loja $`i`$ atendida por ele. A entrega direta entra
como mais uma opção, sem custo fixo:

```math
\min \sum_h G_h y_h + \sum_{i,h} c_{ih} x_{ih} \quad \text{com} \quad \sum_h x_{ih} = 1, \quad \sum_i D_i x_{ih} \le Q_h y_h, \quad x_{ih} \le y_h
```

**Estratégia.** Dois métodos lado a lado: o modelo inteiro direto e a decomposição de Benders. Com os hubs
fixados sobra um problema de transporte, e os duais dele viram cortes para quem escolhe os hubs.

**Implementação.** [`hubs.py`](../src/malha/modelos/hubs.py). Os dois métodos foram conferidos nas
instâncias da OR-Library que têm ótimo publicado.

**Resultado.**

<!-- tabela:localizacao -->
O modelo de localização abre 5 hubs e baixa o custo de R$ 3,50 mi para R$ 2,87 mi por semana. Benders chega ao mesmo valor em 25 iterações; nas 37 instâncias da OR-Library, a mediana foi de 28.

| Por onde passa | t por semana |
| --- | ---: |
| Hub Ribeirão Preto | 974 |
| Hub Londrina | 652 |
| Hub Duque de Caxias | 584 |
| Hub Feira de Santana | 349 |
| Hub Passo Fundo | 559 |
| Direto do CD | 2.264 |
<!-- fim:localizacao -->

**Leitura gerencial.** Esta é a resposta clássica, e quem para aqui abre os hubs. Ela tem um ponto cego: o
modelo supõe que cada veículo atende uma loja só. O exercício 6 mostra o que acontece quando essa
suposição cai.

## Exercício 4: consolidação de cargas

**Dados.** As cargas de uma semana do histórico, em paletes e feixes inteiros, por CD e loja.

**Formulação.** $`m_{bk}`$ é o número de paletes da família $`k`$ no veículo $`b`$, e $`s_b`$ diz se ele é usado:

```math
\min \sum_b c_b \, s_b \quad \text{com} \quad \sum_b m_{bk} = n_k, \quad \sum_k p_k \, m_{bk} \le q_b \, s_b, \quad \sum_k u_k \, m_{bk} \le U_b \, s_b
```

Barra de aço de 12 m só entra em veículo longo. O caso sem carreta na loja, no exercício 7, supõe o aço
dobrado, que cabe no truck.

**Estratégia.** O modelo exato ao lado da heurística *first-fit decreasing*, que uma planilha faz. O limite
inferior vem do peso e do volume totais. Depois, uma pergunta prática: os planos, feitos em toneladas,
cabem em paletes inteiros?

**Implementação.** [`cargas.py`](../src/malha/modelos/cargas.py), conferido por força bruta em casos
pequenos.

**Resultado.**

<!-- tabela:cargas -->
Foram 184 cargas, as da semana 41 do histórico. A heurística acertou o ótimo em 131 delas. No total, gastou 3,9% a mais de frete; no pior caso, 44%.

Os erros por tamanho: 0 nas 100 cargas que cabem em um veículo e 53 nas 84 que pedem dois ou mais.

Os planos cabem em paletes inteiros:

| Malha | Linhas | Cabem no pior dia | Cabem na semana |
| --- | ---: | ---: | ---: |
| CD e frequência revistos | 182 | 182 | 182 |
| Hubs, uma loja por viagem | 145 | 145 | 145 |
| Proposta: tudo decidido junto | 99 | 92 | 99 |
<!-- fim:cargas -->

**Leitura gerencial.** Quando a carga cabe num veículo só, a regra simples basta. Vale rodar o modelo exato
nas que pedem dois ou mais: todos os erros estão nelas. A folga de projeto cumpre o papel dela: o que não
cabe no pior dia cabe no resto da semana.

## Exercício 5: roteirização

**Dados.** As entregas de cada malha, por CD ou hub e por dia de saída, com a frota toda à escolha.

**Formulação.** Roteirização com frota heterogênea. Cada loja entra em uma rota só, a carga respeita peso e
volume, e uma rota para em no máximo três lojas. A rota $`R`$, com $`n`$ paradas, custa

```math
c_R = \mathrm{CCD}_v \, (L^{\text{ida}}_R + 0{,}92 \, r \, L^{\text{volta}}_R) + \mathrm{CC}_v \, (1 + s \, (n - 1))
```

em que $`r`$ é a parte das viagens que volta vazia e $`s`$, a parte do CC que cada parada a mais paga: metade,
por ser só mais uma descarga.

**Estratégia.** Metaheurística do PyVRP, partindo das rotas que a malha já tem. A volta custa menos que a
ida, então as distâncias entram assimétricas.

**Implementação.** [`rotas.py`](../src/malha/modelos/rotas.py), conferido na instância CMT1, de ótimo
publicado, e contra todas as divisões possíveis em casos pequenos.

**Resultado.**

<!-- tabela:rotas -->
| Malha | Antes do roteirizador | Depois | Variação | Prazo médio depois |
| --- | ---: | ---: | ---: | ---: |
| CD e frequência revistos | R$ 3,45 mi | R$ 2,51 mi | −27,2% | 2,97 dias |
| Hubs, uma loja por viagem | R$ 2,94 mi | R$ 2,67 mi | −9,2% | 2,97 dias |
| Proposta: tudo decidido junto | R$ 2,36 mi | R$ 2,36 mi | 0,0% | 2,85 dias |
<!-- fim:rotas -->

**Leitura gerencial.** Juntar lojas na mesma viagem é o que mais economiza, e muda a decisão anterior: com
rotas, a malha **sem** hub fica mais barata que a malha com hubs. Escolher os hubs antes das rotas leva à
malha errada, um efeito já descrito por Salhi e Rand (1989). Por isso as rotas passaram para dentro do
modelo integrado. Na malha proposta, que já nasce com rotas, o roteirizador quase não acha o que melhorar.

## Exercício 6: otimização integrada

**Dados.** Tudo o que veio antes: demanda, distâncias, frete, veículos, CDs, hubs candidatos e o prazo médio
de hoje, que vira limite.

**Formulação.** Um padrão $`p`$ é uma entrega pronta: a origem (CD ou hub), a sequência de uma a três lojas, as
famílias que cada uma recebe, os dias da semana e o veículo. $`z_p`$ diz se ele é usado, $`n_{ohv}`$ conta as
viagens do CD $`o`$ ao hub $`h`$ com o veículo $`v`$ e $`y_h`$ abre o hub:

```math
\min \sum_p c_p \, z_p + \sum_{o,h,v} c_{ohv} \, n_{ohv} + \sum_h G \, y_h
```

As restrições garantem que:

- cada família de cada loja sai de um lugar só;
- o que entra no hub é o que sai, família por família;
- CDs e hubs respeitam a capacidade;
- um hub só atende loja a até 700 km, e uma loja recebe no máximo quatro veículos por dia de cada origem;
- a ligação CD → hub tem frequência mínima e veículo para o peso, o volume e as barras longas;
- a frota limitada não passa do que existe;
- nenhuma loja espera mais que o prazo máximo, e o prazo médio não passa do de hoje.

**Estratégia.** Há padrões demais para listar. A geração de colunas começa com as entregas de uma loja só e
pergunta, a cada rodada, quais rotas novas baixariam o custo. Quando não há mais nenhuma, o valor do
modelo linear é um limite inferior para **todas** as rotas, não só para as geradas. O modelo inteiro
escolhe entre as colunas geradas, primeiro sem hub e depois com hubs, a partir da melhor malha sem hub.

**Implementação.** [`malha.py`](../src/malha/modelos/malha.py) e
[`colunas.py`](../src/malha/modelos/colunas.py), em Pyomo e HiGHS. O
[conferidor](../src/malha/conferidor.py) refaz as contas de cada plano sem importar o modelo.

**Resultado.**

<!-- tabela:passos -->
| Malha | Custo por semana | Sobre a anterior | Prazo médio | Ocupação | Hubs | Distância máxima do ótimo |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Hoje | R$ 4,00 mi |  | 2,9 dias | 50% | 0 |  |
| Veículo certo | R$ 3,50 mi | −12,3% | 2,9 dias | 63% | 0 |  |
| CD e frequência revistos | R$ 3,45 mi | −1,5% | 2,8 dias | 65% | 0 | 0,0% |
| Hubs, uma loja por viagem | R$ 2,94 mi | −14,7% | 2,9 dias | 69% | 4 | 0,4% |
| Proposta: tudo decidido junto | R$ 2,36 mi | −19,8% | 2,8 dias | 83% | 0 | 0,9% |
<!-- fim:passos -->

<!-- tabela:linhas_da_proposta -->
A proposta tem 99 linhas, contra 184 hoje: 39 param em 1 loja, 33 param em 2 lojas e 27 param em 3 lojas. A mais longa roda 3.031 km até a última parada.
<!-- fim:linhas_da_proposta -->

A grade a implantar, linha por linha, está em [`linhas.csv`](../data/resultados/linhas.csv).

![Mapa das linhas de entrega de hoje e das linhas da proposta](figuras/mapa.png)

**Leitura gerencial.** A melhor malha encontrada não abre hub. Ela junta em cada viagem as lojas que ficam no
mesmo caminho e usa a carreta de seis eixos onde há carga para ela. O hub faria o mesmo trabalho, que é
encher o veículo, mas cobrando aluguel e manuseio. O último número da tabela é a garantia: mesmo uma malha
perfeita, com ou sem hubs, não ficaria muito mais barata que esta.

## Exercício 7: simulação de cenários

**Dados.** As hipóteses de [`config.yaml`](../config.yaml), nas seções `cenarios` e `simulacao`.

**Formulação.** Três perguntas:

- *quanto custa o prazo?* O limite do prazo médio varia, e o modelo minimiza o custo para cada valor
  (*epsilon-constraint*);
- *o que muda a decisão?* Cada hipótese troca um dado, e o modelo inteiro é resolvido de novo;
- *o que quebra a malha?* Uma simulação de eventos discretos sorteia pedidos, tempo de estrada, veículos que
  faltam e fila nas docas.

**Estratégia.** Todas as malhas recebem os mesmos pedidos sorteados. Assim, a diferença entre elas não é
sorte. A comparação da proposta com a malha de hoje traz o intervalo de 95%; os das outras médias estão em
[`cenarios.json`](../data/resultados/cenarios.json).

**Implementação.** [`cenarios.py`](../src/malha/etapas/cenarios.py) e o
[simulador](../src/malha/cenarios/simulador.py), em SimPy. Sem sorteio, ele tem de repetir o plano, e é
assim que é conferido.

**Resultado: o prazo.**

<!-- tabela:prazo -->
Tirar 0,35 dia do prazo médio custa R$ 83 mil por semana (+3,5%). O valor exato fica entre R$ 74 mil e R$ 104 mil, porque as duas malhas podem estar a até 0,9% do ótimo. Tirar mais que isso encarece rápido: entregar em 1,9 dia custa R$ 3,98 mi. Hoje se gastam R$ 4,00 mi para entregar em 2,9 dias.
<!-- fim:prazo -->

![Custo mínimo por semana para cada prazo médio](figuras/curva.png)

<!-- tabela:curva -->
| Prazo médio de até | Custo por semana | Prazo obtido | Hubs | Distância máxima do ótimo |
| --- | ---: | ---: | ---: | ---: |
| 1,9 dia | R$ 3,98 mi | 1,90 dia | 0 | 0,8% |
| 2,1 dias | R$ 3,10 mi | 2,10 dias | 0 | 1,2% |
| 2,3 dias | R$ 2,68 mi | 2,30 dias | 0 | 0,9% |
| 2,5 dias | R$ 2,45 mi | 2,50 dias | 0 | 0,4% |
| 2,7 dias | R$ 2,37 mi | 2,70 dias | 0 | 0,7% |
| 2,9 dias | R$ 2,36 mi | 2,85 dias | 0 | 0,9% |
| sem limite | R$ 2,36 mi | 2,86 dias | 0 | 1,0% |
<!-- fim:curva -->

**Resultado: quando o hub vale a pena.** Cada célula traz a economia encontrada e a máxima possível sobre a
melhor malha sem hub, todas com o prazo médio de hoje como limite:

<!-- tabela:hub -->
| Lojas por viagem | Hub a R$ 15 mil por semana | Hub a R$ 30 mil por semana | Hub a R$ 60 mil por semana |
| --- | ---: | ---: | ---: |
| uma | 20,9% a 21,3% | 18,6% a 19,1% | 14,7% a 15,0% |
| até 2 | 6,1% a 7,3% | 3,9% a 5,4% | 1,3% a 2,8% |
| até 3 | 1,8% a 2,7% | 0,9% a 1,9% | 0,0% a 0,9% |
<!-- fim:hub -->

![Economia dos hubs conforme o número de lojas por viagem e o custo fixo do hub](figuras/quando_vale_o_hub.png)

Tudo isso supõe que um hub só atenda loja a até 700 km e que a loja receba carreta. A segunda hipótese pesa
mais:

<!-- tabela:sem_carreta -->
Se só truck e bitruck entram na loja, com o aço dobrado para caber neles, a melhor malha abre hub em Uberlândia, Duque de Caxias e Feira de Santana, e custa 5,0% menos que a melhor sem hub. Nenhuma com hubs passaria de 5,7%.
<!-- fim:sem_carreta -->

**Resultado: o dia a dia.**

<!-- tabela:simulacao -->
| Malha | Custo no plano | Custo simulado | Prazo médio | OTIF | OTIF na promessa de hoje |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hoje | R$ 4,00 mi | R$ 4,00 mi | 2,92 dias | 99,8% | 99,8% |
| CD e frequência revistos | R$ 3,45 mi | R$ 3,45 mi | 3,01 dias | 98,9% | 98,4% |
| Hubs, uma loja por viagem | R$ 2,94 mi | R$ 2,95 mi | 3,06 dias | 98,7% | 94,2% |
| Proposta: tudo decidido junto | R$ 2,36 mi | R$ 2,36 mi | 3,02 dias | 98,9% | 98,1% |

Média de 30 réplicas. Com os mesmos pedidos, a proposta custa R$ 1.635 mil a menos que a de hoje por semana (intervalo de 95%: R$ 1.634 mil a R$ 1.635 mil). O prazo médio sobe 0,11 dia (0,10 a 0,11), e o OTIF cai 0,89 ponto percentual (0,84 a 0,94).
<!-- fim:simulacao -->

O que acontece quando algo sai do previsto:

<!-- tabela:estresse -->
| Caso | Custo, hoje | Custo, proposta | OTIF, hoje | OTIF, proposta | Viagens avulsas por semana, hoje | Viagens avulsas por semana, proposta |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Dia a dia normal | R$ 4,00 mi | R$ 2,36 mi | 99,8% | 98,9% | 0,0 | 0,4 |
| Demanda 10% acima do plano | R$ 4,00 mi | R$ 2,39 mi | 99,2% | 90,6% | 0,2 | 3,5 |
| 1 em cada 10 veículos falta | R$ 4,00 mi | R$ 2,36 mi | 99,7% | 98,5% | 0,0 | 0,7 |
| Tempo de estrada 2 vezes mais variável | R$ 4,00 mi | R$ 2,36 mi | 99,4% | 98,1% | 0,0 | 0,4 |
<!-- fim:estresse -->

<!-- tabela:hubs_na_demanda -->
Com a demanda acima do plano, a malha com hubs cumpre 93,3% das datas que ela mesma promete, e a proposta, 90,6%. Na data que a malha de hoje promete, são 85,3% e 91,8%.
<!-- fim:hubs_na_demanda -->

A malha com hubs só parece aguentar melhor a demanda extra porque promete prazos mais longos. Com a mesma
promessa para todas, ela fica atrás da proposta.

<!-- tabela:folga -->
Planejar o veículo cheio até o limite parece 7,1% mais barato no plano (entre 6,2% e 7,8%, porque as duas malhas podem estar a até 0,9% do ótimo). Na simulação, custa R$ 2,22 mi, contra R$ 2,36 mi do plano com folga, e o OTIF vai de 98,9% para 89,8%.
<!-- fim:folga -->

<!-- tabela:hub_parado -->
Na malha com hubs, fechar o maior deles (Hub Ribeirão Preto) por uma semana leva o custo de R$ 2,95 mi para R$ 2,96 mi por semana, na semana da parada e na seguinte. O OTIF vai de 98,8% para 98,2%.
<!-- fim:hub_parado -->

A simulação não barra a carga que passa da capacidade de um CD. Ela só conta em que parte das semanas isso
aconteceria. Como ela não tem a sazonalidade do histórico, os excessos aparecem menos que no exercício 1:

<!-- tabela:capacidade -->
| CD | Capacidade (t por semana) | Uso no plano, hoje | Uso no plano, proposta | Semanas acima, hoje | Semanas acima, proposta |
| --- | ---: | ---: | ---: | ---: | ---: |
| CD Contagem | 1.050 | 96% | 98% | 10% | 20% |
| CD Cajamar | 1.850 | 91% | 92% | 0% | 0% |
| CD Joinville | 2.700 | 91% | 89% | 0% | 0% |
| CD Simões Filho | 600 | 37% | 43% | 0% | 0% |

Com a demanda acima do plano, o CD Contagem passaria do limite em 100% das semanas na proposta e em 97% na malha de hoje.
<!-- fim:capacidade -->

**Leitura gerencial.** São quatro recados:

- tirar um terço de dia do prazo custa pouco, e tirar um dia inteiro devolve toda a economia;
- a decisão sobre o hub depende mais da operação que do aluguel. As perguntas são quantas lojas podem dividir
  uma viagem e se elas recebem carreta;
- a malha proposta troca folga por economia. Falta de veículo e estrada incerta quase não a afetam;
  demanda acima do plano afeta;
- o CD Contagem é o ponto fraco das duas malhas, e a proposta pede um pouco mais dele. Com demanda acima do
  plano ele não daria conta, e o serviço seria pior do que a tabela mostra.

# Parte 2: o projeto

## 1. Diagnóstico da malha atual

A malha de hoje entrega bem e gasta muito, porque mais da metade do frete paga espaço vazio. A causa é a
regra de operação: todo CD vai a toda loja duas vezes por semana, com o mesmo veículo. Os números estão no
[exercício 1](#exercício-1-diagnóstico-da-malha).

## 2. Formulação matemática

O modelo integrado está resumido no [exercício 6](#exercício-6-otimização-integrada) e completo na
[seção 7 do SDD](SDD.md#7-formulação), com os conjuntos, as variáveis, as restrições e o limite inferior da
geração de colunas.

## 3. Implementação computacional

Cada etapa é um comando que lê arquivos e grava arquivos. Um plano de malha é uma tabela de viagens e
cargas, igual para a malha de hoje e para a proposta. Quem mede e quem confere o plano não conhece o modelo
que o gerou.

As provas de cada método:

<!-- tabela:provas -->
| Método | Prova | Resposta certa | Obtido |
| --- | --- | ---: | ---: |
| Limpeza dos dados | erros inseridos de propósito | 2.640 | 2.640, 0 a mais |
| Problema de transporte | exemplo P&T de Hillier e Lieberman | 152.535 | 152.535 |
| Localização de hubs | 37 ótimos publicados na OR-Library | 37 iguais | 37 iguais |
| Decomposição de Benders | os mesmos | 37 iguais | 37 iguais |
| Roteirização | instância CMT1, ótimo publicado | 524,61 | 524,61 |
<!-- fim:provas -->

O custo de rodar tudo, num contêiner com 3 GB de limite:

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

## 4. Resultados da otimização

<!-- tabela:resumo -->
- **41% mais barata que a de hoje, com quase o mesmo prazo.** A malha proposta custa R$ 2,36 mi por semana, contra R$ 4,00 mi. O prazo médio é de 2,8 dias no plano, contra 2,9 dias hoje; na simulação, de 3,0 dias, contra 2,9 dias. A melhor malha sem hub e com uma loja por viagem custa R$ 3,45 mi em 2,8 dias; contra ela, a economia é de 32%.
- **Nenhum hub, se a loja recebe carreta.** Quando cada viagem atende uma loja só, abrir hubs economiza 15%. Quando pode atender até 3, nenhuma malha com hubs economiza mais que 0,9%, ou 2,9% se o hub puder atender loja a até 3.000 km. Sem carreta na loja, a conta muda: a melhor malha abre 3 e economiza 5,0%.
- **Decidir tudo junto vale 9%.** Escolher os hubs primeiro e o resto depois leva a R$ 2,59 mi por semana, com prazo médio de 2,9 dias. O ganho exato fica entre 7,8% e 9,5%, porque as duas malhas podem estar a até 1,0% do ótimo.
- **O preço é ter menos folga.** Na simulação do dia a dia, 98,9% dos pedidos chegam inteiros e no prazo, contra 99,8% na malha de hoje. Se a demanda vier 10% acima do plano, são 90,6%, contra 99,2%.
<!-- fim:resumo -->

![Custo da malha por semana em cada passo, de hoje até a proposta](figuras/passos.png)

## 5. Comparação entre as malhas

De onde vem o custo de cada uma:

<!-- tabela:custos -->
| R$ mil por semana | Hoje | CD e frequência revistos | Hubs, uma loja por viagem | Hubs decididos antes, com rotas | Proposta: tudo decidido junto |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frete do CD às lojas | 3.997 | 3.451 | 1.721 | 1.626 | 2.362 |
| Frete do CD ao hub | – | – | 544 | 380 | – |
| Frete do hub às lojas | – | – | 393 | 242 | – |
| Custo fixo dos hubs | – | – | 240 | 300 | – |
| Manuseio nos hubs | – | – | 47 | 40 | – |
| **Total** | 3.997 | 3.451 | 2.944 | 2.587 | 2.362 |
| Prazo médio | 2,9 dias | 2,8 dias | 2,9 dias | 2,9 dias | 2,8 dias |
| Distância máxima do ótimo | – | 0,0% | 0,4% | 1,0% | 0,9% |
<!-- fim:custos -->

As duas malhas com hubs gastam menos no trecho direto, e o que economizam ali vai embora no trecho até o
hub, no aluguel e no manuseio. A coluna dos hubs decididos antes usa os da localização do exercício 3, já
abertos, com todo o resto otimizado em volta deles.

## 6. Indicadores econômicos e operacionais

<!-- tabela:indicadores -->
| Indicador | Hoje | Proposta | Variação |
| --- | ---: | ---: | ---: |
| Custo por semana | R$ 3.996.632 | R$ 2.361.793 | −41% |
| Custo por tonelada | R$ 743 | R$ 439 | −41% |
| Frete por viagem | R$ 9.294 | R$ 10.093 | +9% |
| Viagens por semana | 430 | 234 | −46% |
| Quilômetros carregados por semana | 330.832 | 189.401 | −43% |
| Quilômetros vazios | 41% | 39% | −2 p.p. |
| Ocupação média dos veículos | 50% | 83% | +33 p.p. |
| Lojas por viagem de entrega | 1,0 | 1,8 | +84% |
| Entregas por loja e semana | 7,2 | 7,2 | 0% |
| Prazo médio (dias) | 2,9 | 2,8 | −1% |
| Prazo da pior entrega (dias) | 6,2 | 7,4 | +19% |
<!-- fim:indicadores -->

A frota, contada pelo tempo de ciclo das viagens da semana:

<!-- tabela:frota -->
| Veículos ocupados na semana | Hoje | Proposta |
| --- | ---: | ---: |
| Truck | 0 | 1 |
| Bitruck | 0 | 2 |
| Carreta de 5 eixos | 227 | 76 |
| Carreta de 6 eixos | 0 | 56 |
| Bitrem de 7 eixos | 0 | 0 |
| Rodotrem de 9 eixos | 0 | 0 |
<!-- fim:frota -->

O piso da ANTT já inclui o custo fixo do veículo, então a frota menor não é uma economia a mais: ela já está
no custo por semana.

No plano, o prazo médio fica igual, mas não para cada loja:

<!-- tabela:lojas -->
Das 60 lojas, 23 passam a receber mais rápido (até 0,7 dia a menos), 7 ficam como estão e 30 esperam mais (até 0,9 dia a mais).
<!-- fim:lojas -->

## 7. Análise de sensibilidade

Cada linha troca uma hipótese, refaz a malha de hoje e resolve o modelo de novo, com o prazo médio de hoje
como limite:

<!-- tabela:sensibilidade -->
| Hipótese | Hoje | Melhor malha | Diferença | Hubs | Economia dos hubs | Distância máxima do ótimo |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Como está | R$ 4,00 mi | R$ 2,36 mi | −41% | 0 | 0,0% a 0,9% | 0,9% |
| Frete 20% menor | R$ 3,20 mi | R$ 1,89 mi | −41% | 0 | 0,0% a 0,6% | 0,6% |
| Frete 20% maior | R$ 4,80 mi | R$ 2,83 mi | −41% | 1 | 0,2% a 1,4% | 1,2% |
| Metade da demanda | R$ 3,64 mi | R$ 1,69 mi | −54% | 0 | 0,0% a 1,7% | 1,7% |
| Demanda 10% maior | R$ 4,19 mi ¹ | R$ 2,57 mi | −39% | 0 | 0,0% a 0,8% | 0,8% |
| 4 em 10 viagens voltam vazias | R$ 3,37 mi | R$ 2,02 mi | −40% | 0 | 0,0% a 0,8% | 0,8% |
| Todas as viagens voltam vazias | R$ 4,62 mi | R$ 2,70 mi | −42% | 0 | 0,0% a 1,1% | 1,1% |
| CD Contagem 20% maior | R$ 4,00 mi | R$ 2,36 mi | −41% | 0 | 0,0% a 0,9% | 0,9% |
| Parada a mais paga o dobro | R$ 4,00 mi | R$ 2,43 mi | −39% | 0 | 0,0% a 1,1% | 1,1% |
| Só carreta de 5 eixos na loja | R$ 4,00 mi | R$ 2,50 mi | −38% | 0 | 0,0% a 1,1% | 1,1% |
| Hub atende loja a até 3.000 km | R$ 4,00 mi | R$ 2,34 mi | −41% | 1 | 1,0% a 2,9% | 1,9% |
| Carreta não entra na loja | R$ 4,21 mi ¹ | R$ 2,89 mi | −31% | 3 | 5,0% a 5,7% | 0,7% |
| Veículos cheios até o limite | R$ 3,84 mi | R$ 2,19 mi | −43% | 0 | 0,0% a 0,8% | 0,8% |

¹ Não caberia na operação: passa de um limite, como a capacidade de um CD, o número de veículos por dia numa loja ou o prazo máximo.
<!-- fim:sensibilidade -->

A economia dos hubs vai da encontrada à máxima possível.

**O custo.** A economia sobre a malha de hoje quase não se mexe com o frete, com a volta vazia ou com a
capacidade do CD. Ela depende de duas coisas. Quanto menor a carga de cada loja, mais vazia anda a malha de
hoje e mais se ganha ao juntar lojas. E quanto menor o veículo que entra na loja, menos se ganha.

**Os hubs.** Duas linhas pesam na decisão. A primeira é a da loja que não recebe carreta: ali o hub é o único
jeito de usar veículo grande em parte do caminho. A segunda é a do hub que alcança lojas bem mais longe: um
deles passa a se pagar, mas por pouco. Nas outras, o ganho dele é quase nada, mesmo onde o modelo abre um. Nem
a parada pelo dobro do preço nem a loja que só recebe a carreta de cinco eixos mudam isso.

## 8. Riscos e limitações

**O que a economia pressupõe**

- A malha de hoje é inventada. Se a de verdade já junta lojas ou já usa veículos menores, o ganho é menor.
- A demanda é uma semana média. Obra tem estação, e a grade precisa ser refeita quando a média muda.
- O frete é o piso legal. Um contrato pode cobrar por parada ou por diária de um jeito diferente.

**O que o modelo não vê**

- Horário de recebimento, doca pequena ou restrição de veículo em cada loja. O modelo supõe que todas
  recebem carreta, e é a hipótese que mais pesa na decisão sobre os hubs.
- Estoque: receber de um CD em outros dias pode exigir mais estoque na loja.
- Carga de retorno: a parte das viagens que volta cheia é um número só, igual em todos os trechos.
- Diferença entre cidades no custo do hub, que aqui é o mesmo em todas.
- Hub a mais de 700 km da loja. O limite é uma hipótese, e a sensibilidade mostra o que muda com outro.
- Pico de carga num CD. O modelo respeita a capacidade na semana média, e a simulação não barra o que passa
  dela.

**O que a proposta piora**

- Cerca de metade das lojas espera mais, e a pior entrega demora mais do que hoje.
- O prazo médio, que no plano fica igual, sobe um pouco na simulação: com o veículo mais cheio, parte da carga
  espera a saída seguinte.
- Com menos folga, um aumento de demanda sem replanejamento vira atraso.
- Uma viagem com três lojas depende das três: um atraso na primeira passa para as outras.

**O que ainda pode estar na mesa.** A solução não é o ótimo provado. A distância máxima está na tabela dos
passos.

## 9. Recomendações de implantação

A ordem segue o risco: primeiro o que não muda nada para a loja.

1. **Trocar o veículo de cada entrega.** Não muda dia, origem nem prazo. É a economia mais segura e pode
   começar pelos contratos que vencem antes.
2. **Fazer um piloto de viagens com mais de uma loja.** Começar pelo CD em que o frete mais cai, com as lojas
   que passam a receber mais rápido:

<!-- tabela:por_cd -->
| Frete por semana que sai de | Hoje | Proposta | Diferença |
| --- | ---: | ---: | ---: |
| CD Contagem | R$ 1.212 mil | R$ 532 mil | −R$ 680 mil |
| CD Joinville | R$ 1.625 mil | R$ 1.084 mil | −R$ 540 mil |
| CD Cajamar | R$ 1.124 mil | R$ 680 mil | −R$ 443 mil |
| CD Simões Filho | R$ 36 mil | R$ 65 mil | R$ 29 mil |
<!-- fim:por_cd -->

3. **Confirmar com as lojas o que o modelo não vê:** quais recebem carreta, em que horário e quanto demora a
   descarga. Se parte delas não recebe, incluir essa restrição no modelo e resolver de novo.
4. **Combinar o prazo novo com as lojas que vão esperar mais,** ou pagar por mais dias de entrega nelas. A
   curva diz quanto isso custa.
5. **Não encher o plano até o limite.** A folga de projeto é o que segura o serviço.
6. **Refazer a grade quando a demanda média mudar.** O sinal é a média de quatro semanas passar do plano, não
   uma semana ruim. O CD Contagem é o primeiro a olhar: ele já trabalha perto do limite.
7. **Não contratar hub antes da resposta do item 3.** Se as lojas recebem carreta e até três podem dividir a
   viagem, o hub não se paga. Se só duas podem, ou se boa parte delas não recebe carreta, é a primeira conta a
   refazer.

**Como acompanhar:** carga, custo por tonelada, ocupação, OTIF e viagens avulsas, por CD e por semana. A
consulta [`09_acompanhamento.sql`](../sql/09_acompanhamento.sql) já calcula tudo isso para a malha de hoje, com
a média de quatro semanas da carga. Para a proposta falta um dado: numa viagem com várias lojas, o sistema
precisa registrar a chegada em cada uma, e não só o fim da viagem.

## Referências

As fontes de dados e as referências de método estão no [SDD, seções 4 e 16](SDD.md#4-fontes-e-contratos).
