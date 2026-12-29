"""README.md e docs/: blocos em dia, números com origem e links que levam a algum lugar."""

from __future__ import annotations

import re

import pytest
import yaml

from conftest import RAIZ, prosa
from malha.cli import ETAPAS, OUTROS
from malha.etapas.relatorio import TEXTOS
from malha.relatorio.blocos import BLOCOS, MARCADOR, Resultados, preencher

DOCUMENTOS = [
    "README.md",
    "docs/PRD.md",
    "docs/SDD.md",
    "docs/estudo.md",
    "data/README.md",
    "data/powerbi/README.md",
]


@pytest.mark.parametrize("nome", TEXTOS)
def test_os_blocos_sao_os_dos_resultados_publicados(cfg, nome):
    texto = (RAIZ / nome).read_text(encoding="utf-8")
    assert preencher(texto, Resultados(cfg)) == texto


def test_todo_bloco_e_usado():
    usados = {m[2] for nome in TEXTOS for m in MARCADOR.finditer((RAIZ / nome).read_text("utf-8"))}
    assert usados == set(BLOCOS)


# --- Números -------------------------------------------------------------------------------------

# Todo número medido fica num bloco gerado. Os que podem estar na prosa, e de onde saem:
A_MAO = {
    "12 m": ("config.yaml", "barra de 12 m"),
    "700 km": ("config.yaml", "raio_do_hub_km: 700 #"),
    "95%": ("src/malha/cenarios/replicas.py", "confianca: float = 0.95"),
    "3 GB": ("compose.yaml", "mem_limit: 3g"),
    "(1989)": ("docs/SDD.md", "Salhi, S.; Rand, G. K. (1989)"),
    "Portaria SUROC 22, de 28/09/2026": ("docs/SDD.md", "Portaria SUROC 22, de 28/09/2026"),
    "da portaria de 28/09/2026": ("docs/SDD.md", "Portaria SUROC 22, de 28/09/2026"),
    "em qualquer x86 com AVX2": ("src/malha/__init__.py", "publicados são do AVX2"),
    "no máximo 1% do ótimo": ("tests/test_malha.py", 'otimo.solucao["custo"] * 1.01'),
    "a menos de 0,5%": ("tests/test_planos.py", "rel=0.005 if plano.hubs else 1e-9"),
    "menos de 0,1 dia": ("tests/test_planos.py", "abs=0.1"),
}
NAO_E_MEDIDA = re.compile(
    r"^#.*$"  # título
    r"|^ {0,3}\d+\. "  # item de lista numerada
    r"|(?:exercício|Exercício|seção|seções|Parte|item) \d+(?: e \d+)?"
    r"|\[\d+\. |CMT1"
    r"|\]\([^)]*\)|`[^`]*`",  # links, código e fórmulas
    re.MULTILINE,
)


@pytest.mark.parametrize("nome", TEXTOS)
def test_numero_escrito_a_mao_tem_origem(nome):
    texto = re.sub(r"```.*?```", "", (RAIZ / nome).read_text(encoding="utf-8"), flags=re.DOTALL)
    texto = NAO_E_MEDIDA.sub("", MARCADOR.sub("", texto))
    for numero in A_MAO:
        texto = re.sub(r"\s+".join(map(re.escape, numero.split())), "", texto)
    assert re.findall(r".{0,40}\d.{0,20}", texto) == []


@pytest.mark.parametrize("numero", A_MAO)
def test_a_origem_do_numero_continua_la(numero):
    arquivo, trecho = A_MAO[numero]
    assert trecho in (RAIZ / arquivo).read_text(encoding="utf-8")
    assert any(numero in prosa(nome) for nome in TEXTOS)


def test_a_formula_da_volta_usa_o_valor_do_config(cfg):
    assert "0{,}92" in prosa("docs/estudo.md")
    assert cfg["custos"]["fator_retorno"] == 0.92


# --- Links e comandos ----------------------------------------------------------------------------


def _ancoras(arquivo: str) -> set[str]:
    """As âncoras que o GitHub cria para os títulos de um arquivo."""
    titulos = re.findall(r"^#+ (.+)$", (RAIZ / arquivo).read_text(encoding="utf-8"), re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", t.strip().lower()).replace(" ", "-") for t in titulos}


def _links(arquivo: str) -> list[str]:
    texto = (RAIZ / arquivo).read_text(encoding="utf-8")
    return [x for x in re.findall(r"\]\(([^)\s]+)\)", texto) if not x.startswith("http")]


@pytest.mark.parametrize("documento", DOCUMENTOS)
def test_todo_link_interno_leva_a_algum_lugar(documento):
    for link in _links(documento):
        caminho, _, ancora = link.partition("#")
        alvo = (RAIZ / documento).parent / caminho if caminho else RAIZ / documento
        assert alvo.exists(), link
        if ancora:
            assert ancora in _ancoras(str(alvo.resolve().relative_to(RAIZ))), link


def test_os_comandos_do_readme_existem():
    servicos = yaml.safe_load((RAIZ / "compose.yaml").read_text(encoding="utf-8"))["services"]
    readme = (RAIZ / "README.md").read_text(encoding="utf-8")
    citados = set(re.findall(r"docker compose (?:run --rm|up) (\w+)", readme))
    assert citados == set(servicos)
    etapas = set(re.findall(r"docker compose run --rm malha (\w+)", readme))
    assert etapas <= {*ETAPAS, *OUTROS}


@pytest.mark.parametrize("documento", DOCUMENTOS)
def test_toda_formula_usa_a_sintaxe_que_o_github_protege(documento):
    """Com `$x$`, o GitHub apaga barras invertidas: `\\{0,1\\}` perde as chaves."""
    texto = (RAIZ / documento).read_text(encoding="utf-8")
    protegidas = r"```.*?```|\$`[^`]+`\$|`[^`\n]*`"
    sobra = re.sub(protegidas, "", texto, flags=re.DOTALL)
    assert re.findall(r"\$\$|\$[^\s\d|*]", sobra) == []
