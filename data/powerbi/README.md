# Modelo estrela para o Power BI

Sete tabelas em CSV: três fatos e quatro dimensões. Cada linha de fato vale para um plano de malha e uma
semana.

| Tabela | Uma linha é |
| --- | --- |
| `fato_viagem` | uma linha de transporte do plano, com um tipo de veículo; o destino é a última parada |
| `fato_fluxo` | a carga de uma família entre uma origem e um destino, com a parte dela no frete |
| `fato_indicador` | um indicador de um plano, como custo ou prazo médio |
| `dim_plano` | uma malha: a de hoje, os passos e a proposta |
| `dim_local` | um CD, hub candidato ou loja, com coordenadas |
| `dim_veiculo`, `dim_familia` | um tipo de veículo, uma família de produto |

## Como importar

1. Em **Obter dados → Texto/CSV**, escolha **Transformar dados** e defina a localidade **Inglês (Estados
   Unidos)**: os decimais usam ponto.
2. Crie as relações, todas de muitos para um:

| De | Para | Ativa |
| --- | --- | --- |
| `fato_viagem[plano]`, `fato_fluxo[plano]`, `fato_indicador[plano]` | `dim_plano[plano]` | sim |
| `fato_viagem[origem]`, `fato_fluxo[origem]` | `dim_local[local]` | sim |
| `fato_viagem[destino]`, `fato_fluxo[destino]` | `dim_local[local]` | não |
| `fato_viagem[veiculo]` | `dim_veiculo[veiculo]` | sim |
| `fato_fluxo[familia]` | `dim_familia[familia]` | sim |

3. Ordene `dim_plano[nome]` por `dim_plano[ordem]`.

## Medidas para começar

```dax
Frete por semana = SUM ( fato_viagem[frete_por_semana] )

-- A carga que passa por hub aparece duas vezes no fluxo; só a entrega conta.
Toneladas = CALCULATE ( SUM ( fato_fluxo[t_por_semana] ), fato_fluxo[etapa] = "Entrega" )

Frete por tonelada = DIVIDE ( [Frete por semana], [Toneladas] )

Ocupação média =
DIVIDE (
    SUMX ( fato_viagem, fato_viagem[ocupacao] * fato_viagem[viagens_por_semana] ),
    SUM ( fato_viagem[viagens_por_semana] )
)

Frete sobre hoje =
DIVIDE (
    [Frete por semana],
    CALCULATE ( [Frete por semana], REMOVEFILTERS ( dim_plano ), dim_plano[plano] = "hoje" )
) - 1

Frete que chega =
CALCULATE (
    SUM ( fato_fluxo[frete_por_semana] ),
    USERELATIONSHIP ( fato_fluxo[destino], dim_local[local] )
)
```

Quatro cuidados:

- **Frete por loja sai de `fato_fluxo`.** Uma viagem pode parar em até três lojas, e `fato_viagem[destino]` é só
  a última. Em `fato_fluxo`, o frete da viagem é dividido pelas cargas dela, em toneladas × km rodados. As
  duas tabelas têm o mesmo total.
- **Não some planos.** Use sempre um filtro ou um eixo de `dim_plano`.
- **O frete não é o custo todo.** Aluguel e manuseio dos hubs estão em `fato_indicador`, em "Custo por
  semana".
- **Percentuais são frações.** Em `fato_indicador`, 0,83 com a unidade `%` quer dizer 83%.

Um teste confere que o frete e as toneladas destas tabelas fecham com os planos, e que toda loja tem frete. As
medidas em DAX não foram executadas no Power BI Desktop.
