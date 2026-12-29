# PRD — middle-mile-optimization

**Versão:** 1.0 · **Data:** 2026-12-23 · **Status:** implementado

Resumo no [README](../README.md) · desenho técnico e formulação no [SDD](SDD.md) · resultados no
[estudo](estudo.md).

## 1. Contexto e problema

**No negócio.** Uma rede de material de construção abastece as lojas direto dos centros de
distribuição (CDs). Cada CD guarda só parte das famílias de produto, então cada loja recebe de três ou
quatro CDs. Os produtos são pesados, a carreta viaja longe e boa parte do espaço vai vazio.

Existem quatro saídas, e todas mexem umas nas outras:
- trocar o veículo pelo do tamanho certo;
- mudar de qual CD cada loja compra;
- juntar as cargas num *cross-docking* (hub) perto das lojas;
- entregar em mais de uma loja na mesma viagem.

O hub enche o veículo e baixa o frete, mas cobra aluguel, manuseio e tempo. Decidir uma coisa de cada
vez deixa dinheiro na mesa ou piora o prazo sem ninguém ver.

**As perguntas de negócio:** vale abrir hubs? O que passa por eles, em que veículos, em que rotas e quantas
vezes por semana? E quanto custa cada dia de prazo?

**No portfólio.** Programação inteira mista está nas competências declaradas sem projeto público que a
prove. Este projeto cobre essa lacuna e a de logística: localização de hubs, consolidação de carga,
roteirização e simulação.

## 2. Objetivos

- **O1.** Um diagnóstico da malha atual em SQL: onde se gasta, quais fluxos são ruins e o que dá para
  consolidar.
- **O2.** Um modelo integrado que decide hubs, fluxos, veículos, rotas, frequência e prazo juntos, com a
  distância até o ótimo publicada ao lado do resultado.
- **O3.** A curva custo × prazo, para a decisão ser tomada com os dois números à vista.
- **O4.** Uma simulação que mostre se a malha escolhida aguenta demanda variável, atraso, falta de
  veículo e hub parado.
- **O5.** Cada método provado num caso de resposta conhecida antes de ser usado na malha.

## 3. Perguntas que o projeto responde

| # | Pergunta | Etapa |
| --- | --- | --- |
| Q1 | Onde a malha atual perde dinheiro? | `diagnostico` |
| Q2 | De qual CD deve sair cada produto, e quanto vale mais capacidade em cada CD? | `transporte` |
| Q3 | Quais hubs abrir, olhando só localização e capacidade? | `hubs` |
| Q4 | Quais hubs, fluxos, veículos, rotas e frequências dão o menor custo para um prazo dado? | `malha` |
| Q5 | As cargas do plano cabem nos veículos quando o palete é inteiro? | `cargas` |
| Q6 | O que muda quando uma viagem pode atender mais de uma loja? | `malha` e `rotas` |
| Q7 | Quando um hub vale a pena? | `cenarios` |
| Q8 | Quanto custa um dia a menos de prazo, e o que muda se o frete ou a demanda mudarem? | `cenarios` |
| Q9 | A malha otimizada aguenta a variação do dia a dia? | `cenarios` |

## 4. Público

- **Recrutador ou líder técnico** de otimização, ciência de dados ou engenharia logística. Quer ver a
  formulação, a prova de que ela está certa e o que ela não cobre.
- **Gerente de malha (personagem).** Quer saber se abre hubs, quais, quanto economiza e o que acontece com
  o prazo.
- **Analista de transportes (personagem).** Quer rodar outro cenário trocando valores num arquivo.

## 5. Escopo

**Versão mínima:** dados, diagnóstico, transporte, hubs, cargas, rotas, modelo integrado, testes,
Docker, README e CI.

**Versão completa,** acrescenta: decomposição de Benders, curva custo × prazo, sensibilidade, simulação,
painel, estudo escrito e tabelas prontas para o Power BI.

**Fora do escopo:**
- dados de uma empresa real;
- previsão de demanda: a demanda média sai do histórico;
- estoque em loja e *inventory routing*;
- otimização robusta, gêmeo digital e IA generativa;
- o arquivo `.pbix`: o projeto entrega as tabelas, não o relatório do Power BI.

## 6. Requisitos funcionais

- **RF-01** [mínima] Recorte versionado das fontes públicas: distâncias rodoviárias, população, PIB,
  piso de frete e limites de peso. Um comando refaz o recorte a partir da origem. O PIB vem no recorte,
  mas nenhum cálculo o usa: o tamanho da loja sai só da população.
- **RF-02** [mínima] Gerador de 52 semanas de pedidos, viagens e remessas da malha atual, com semente
  fixa e erros inseridos de propósito, listados num gabarito.
- **RF-03** [mínima] Limpeza em SQL que acha os erros do gabarito e registra o que fez com cada um.
- **RF-04** [mínima] Diagnóstico em SQL: matriz origem–destino, custo por tonelada e por viagem,
  ocupação, quilômetros vazios, prazo, OTIF, fluxos ruins, oportunidades de consolidação e as medidas de
  acompanhamento por CD e por semana.
- **RF-05** [mínima] Problema de transporte em Pyomo, com os preços-sombra da capacidade dos CDs e o
  efeito da troca de CD no frete que se paga.
- **RF-06** [mínima] Localização de hubs com capacidade, conferida nas 37 instâncias da OR-Library.
- **RF-07** [completa] Decomposição de Benders para o mesmo problema, com o mesmo ótimo.
- **RF-08** [mínima] Empacotamento de paletes por peso, volume e compatibilidade: exato e heurística.
- **RF-09** [mínima] Roteirização com frota heterogênea, conferida numa instância publicada.
- **RF-10** [mínima] Modelo integrado, com o ganho separado por passo: veículo certo, CD e frequência
  revistos, hubs com uma loja por viagem e, por fim, tudo decidido junto, com rotas.
- **RF-11** [mínima] Conferidor que recalcula custo, prazo e restrições de cada plano sem usar o modelo.
- **RF-12** [completa] Curva custo × prazo, e a economia dos hubs conforme o custo fixo deles e o número de
  lojas por viagem.
- **RF-13** [completa] Sensibilidade a frete, demanda, retorno vazio, capacidade, custo da parada, distância
  entre hub e loja, acesso da carreta à loja e folga de projeto.
- **RF-14** [completa] Simulação da malha atual e da otimizada com os mesmos sorteios e intervalo de
  confiança.
- **RF-15** [completa] Painel com o mapa de cada malha, a curva, os hubs, a sensibilidade e a simulação.
- **RF-16** [completa] Modelo estrela em CSV, pronto para o Power BI.
- **RF-17** [completa] `docs/estudo.md`: os sete exercícios (dados, formulação, estratégia,
  implementação, resultado e leitura gerencial) e a recomendação final.
- **RF-18** [mínima] Um comando roda tudo, e outro abre o painel.

## 7. Requisitos não funcionais

- **RNF-01 Reprodutibilidade:** semente, versões e configuração fixas; duas rodadas geram os mesmos
  resultados, fora os tempos.
- **RNF-02 Execução local:** Docker, sem conta em nuvem e sem internet depois da imagem pronta.
- **RNF-03 Recursos:** até 3 GB de memória e meta de 15 minutos para a rodada completa. O tempo e o pico
  medidos são publicados.
- **RNF-04 Honestidade:** a operação é hipotética, e o README abre dizendo isso. Economia só aparece ao
  lado do prazo e da distância até o ótimo.
- **RNF-05 Rastreabilidade:** todo número do README e do estudo sai de um arquivo em `data/resultados/`,
  e um teste compara os dois.
- **RNF-06 Licenças:** código MIT; cada fonte creditada com a licença dela.
- **RNF-07 Custo:** zero.

## 8. Critérios de aceite

1. `docker compose run --rm malha tudo` roda do zero, sem rede, dentro de 3 GB.
2. A limpeza acha exatamente os erros do gabarito: nenhum a mais, nenhum a menos.
3. O problema de transporte reproduz o exemplo P&T de Hillier e Lieberman (152.535).
4. A localização de hubs reproduz os 37 ótimos publicados da OR-Library; Benders dá os mesmos valores.
5. O roteirizador chega ao ótimo publicado da CMT1 (524,61).
6. Num caso pequeno, o modelo integrado dá o mesmo ótimo de outra formulação, e a geração de colunas dá o
   mesmo limite inferior da enumeração de todas as rotas.
7. Sem variabilidade, a simulação repete o plano: o mesmo custo (com hubs, a menos de 0,5%) e menos de 0,1
   dia de diferença no prazo médio.
8. O conferidor aprova todos os planos publicados.
9. A CI passa: estilo, testes, imagem, a versão reduzida e os resultados refeitos em outra máquina, menos
   os cenários.

## 9. Métricas medidas e publicadas

| Métrica | Definição |
| --- | --- |
| Custo por semana | frete + custo fixo dos hubs + manuseio, em R$ |
| Custo por tonelada | custo por semana ÷ toneladas entregues |
| Custo por viagem | frete ÷ número de viagens |
| Ocupação | por viagem, o maior entre peso e volume usados ÷ capacidade; a média é por viagem |
| Quilômetros vazios | km de volta sem carga ÷ (km de ida + km de volta sem carga) |
| Prazo médio | dias do pedido à entrega, ponderados por tonelada |
| OTIF | pedidos entregues inteiros e até a data prometida ÷ pedidos |
| Distância até o ótimo (*gap*) | (custo − limite inferior) ÷ custo |

**Regras de leitura:**
- duas malhas só são comparadas com o prazo ao lado;
- quando o solver não fecha a distância, o texto traz o intervalo, não um número só;
- o ganho sobre a malha atual depende de uma malha inventada, por isso o ganho sobre a melhor malha
  direta aparece junto.

## 10. Premissas e restrições

- **Público:** distâncias rodoviárias, população, PIB, piso mínimo de frete da ANTT e limites de peso por
  eixo do CONTRAN.
- **Hipótese:** lojas, demanda, famílias, CDs, hubs, custos fixos, volumes dos veículos e a malha atual.
  Cada hipótese está em `config.yaml`, marcada como tal.
- **Frete:** o piso da ANTT é o mínimo legal, não o preço de mercado. Ele já inclui o custo fixo do
  veículo, então a frota é dimensionada sem ser cobrada de novo.
- **Combinações acima de 57 t** exigem autorização especial de trânsito; por isso o rodotrem tem frota
  limitada e só anda entre CD e hub.
- **Acesso à loja:** toda loja recebe carreta. É a hipótese que mais pesa na decisão sobre os hubs, e a
  sensibilidade testa o contrário, com o aço dobrado para caber no truck.
- **Alcance do hub:** um hub só atende loja a até 700 km. A sensibilidade testa 3.000 km.
- **Horizonte:** uma semana média, repetida. A variação entra na simulação.

## 11. Riscos e ameaças à validade

| Risco | Efeito | Controle |
| --- | --- | --- |
| Malha atual inventada | ganho inflado | ganho por passo e comparação com a melhor malha direta |
| Economia que só piora o prazo | conclusão errada | a proposta mantém o prazo médio de hoje, e a curva mostra o custo dos outros prazos |
| Loja que não recebe carreta | os hubs voltam a compensar | caso próprio na sensibilidade; a condição vai junto da conclusão |
| Limite de distância do hub | esconde um hub que se pagaria | caso próprio na sensibilidade; o limite vai junto da conclusão |
| Modelo certo no papel e errado no código | número falso | casos de resposta conhecida e conferidor independente |
| Média que não aguenta a variação | plano inviável na prática | folga de projeto e simulação |
| Solver parado longe do ótimo | comparação injusta | *gap* publicado e testes de coerência entre cenários |
| Piso de frete muda | valores velhos | data da portaria no texto e sensibilidade ao frete |

## 12. Marcos

| Marco | Entrega que o fecha |
| --- | --- |
| M1 Dados | recorte, gerador, limpeza e gabarito |
| M2 Diagnóstico | SQL e indicadores da malha atual |
| M3 Métodos | transporte, hubs, Benders, cargas e rotas, cada um com a sua prova |
| M4 Malha | modelo integrado e conferidor: fecha a versão mínima |
| M5 Cenários | curva, sensibilidade e simulação |
| M6 Entrega | painel, estudo, README, Power BI, Docker e CI: fecha a completa |

## 13. Entrada no portfólio

- **Condição:** repositório público, com a versão mínima pronta e a CI verde.
- **Tipo de resultado:** `arquitetura`. Os valores em reais são de uma operação hipotética; o que é medido
  é a prova dos métodos (ótimos reproduzidos e distância até o ótimo).
- **Ressalva literal:** "operação hipotética sobre distâncias, piso de frete e limites de peso públicos".

## 14. Decisões tomadas antes do código

- **Solver livre.** HiGHS pelo Pyomo. Os protótipos mostraram que a formulação por padrões fecha perto
  do ótimo nesta escala.
- **Formulação por padrões de entrega,** e não por viagens em cada trecho, que parou longe do ótimo no
  mesmo tempo (SDD, seção 13).
- **Frequência mínima e prazo entram no modelo.** Sem eles, o protótipo "economizava" atrasando a
  entrega.

## 15. O que mudou em relação à especificação

- **As rotas entraram no modelo integrado.** A especificação previa roteirizar a malha pronta. Feito assim,
  o resultado se inverteu: a malha com hubs, que era a mais barata, passou a ser a mais cara. Decidir hubs
  sem olhar as rotas levava à escolha errada.
- **A ordem de abertura dos hubs saiu.** A melhor malha não abre nenhum, então a pergunta útil passou a ser
  quando um hub vale a pena (RF-12).
- **Os pontos da curva são resolvidos separados,** e não um a partir do outro.
- **As distâncias são as do caminho mais curto** entre as cidades usadas. A fonte traz o caminho mais rápido.
