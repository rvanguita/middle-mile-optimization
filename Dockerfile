# A versão exata, para a imagem refeita daqui a um ano usar o mesmo Python.
FROM python:3.13.18-slim-trixie

COPY --from=ghcr.io/astral-sh/uv:0.12.0 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    MALHA_RAIZ=/projeto \
    HOME=/tmp

WORKDIR /projeto

# As dependências vêm antes do código, para mudar o código não refazer esta camada.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

COPY .streamlit ./.streamlit
COPY sql ./sql
COPY src ./src
RUN uv sync --locked --no-dev --no-editable --no-cache

# config.yaml, data/, docs/ e o README entram pelo compose.yaml.
USER 1000:1000
ENTRYPOINT ["malha"]
CMD ["--help"]
