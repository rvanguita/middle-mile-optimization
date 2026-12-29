# Dados

| Pasta | O que tem | Quem escreve | No git |
| --- | --- | --- | --- |
| `referencia/` | o recorte das fontes públicas que o projeto usa | `malha fontes` | sim |
| `resultados/` | indicadores em JSON, tabelas em CSV e os planos de malha | cada etapa | sim |
| [`powerbi/`](powerbi/README.md) | modelo estrela em CSV | `malha relatorio` | sim |
| `operacao/` | o histórico simulado, em Parquet, e o banco do DuckDB | `malha dados` e `malha diagnostico` | não |
| `bruto/` | os arquivos originais das fontes | `malha fontes` | não |
| `rapido/` | o mesmo que as outras, na versão reduzida | `--rapido` | não |

O que está fora do git volta com `docker compose run --rm malha tudo`. O contrato de cada tabela está no
[SDD, seções 4 e 5](../docs/SDD.md#4-fontes-e-contratos).

## Fontes e licenças

| Arquivo | Fonte | Licença |
| --- | --- | --- |
| `referencia/distancias.csv` | Saldanha, R. (2024). *Road distances and trip duration matrix for Brazilian municipalities*. Zenodo. [10.5281/zenodo.11400243](https://doi.org/10.5281/zenodo.11400243) | [CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `referencia/municipios.csv`: população e PIB (este, nenhum cálculo usa) | IBGE, SIDRA, tabelas [6579](https://sidra.ibge.gov.br/tabela/6579) e [5938](https://sidra.ibge.gov.br/tabela/5938) | dados públicos |
| `referencia/municipios.csv`: coordenadas | [kelvins/municipios-brasileiros](https://github.com/kelvins/municipios-brasileiros) | [MIT](referencia/licencas/municipios-brasileiros.txt), © 2016 Kelvin S. do Prado |
| `referencia/ufs.geojson` | IBGE, API de malhas territoriais | dados públicos |
| `referencia/piso_frete.csv` | Portaria SUROC 22, de 28/09/2026, tabela A, carga geral | norma |
| `referencia/limites_peso.csv` | Resolução CONTRAN 882/2021, art. 6º | norma |
| `referencia/orlib/` | Beasley, J. E., [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/info.html) | [MIT](referencia/licencas/or-library.txt), © 2010 J. E. Beasley ([aviso original](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/legal.html)) |

**O que foi mudado:** da matriz de distâncias ficaram só os pares entre os municípios usados, em
quilômetros. Ela foi calculada sobre a malha viária do OpenStreetMap,
[© colaboradores do OpenStreetMap](https://www.openstreetmap.org/copyright). As duas normas foram digitadas
e conferidas em transcrições públicas (ver o [SDD, seção 4](../docs/SDD.md#4-fontes-e-contratos)).

O que este projeto gera (`resultados/` e `powerbi/`) descreve uma operação hipotética.
