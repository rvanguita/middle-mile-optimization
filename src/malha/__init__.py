"""Otimização de uma malha middle mile de produtos pesados."""

import os

# A ordem que o `argpartition` do NumPy devolve muda com as instruções do processador. Na geração de
# colunas isso basta para o solver parar em outra malha, também perto do ótimo. Os resultados
# publicados são do AVX2, então o que veio depois dele fica desligado. O NumPy lê a variável ao
# abrir: ela tem de vir antes.
INSTRUCOES_DESLIGADAS = "X86_V4 AVX512_ICL AVX512_SPR"
os.environ.setdefault("NPY_DISABLE_CPU_FEATURES", INSTRUCOES_DESLIGADAS)
