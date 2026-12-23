"""A operação como os modelos a veem: locais, famílias, veículos, distâncias, custos e prazos.

Toda conta de custo e de prazo do projeto passa por `Instancia`. Assim, a malha de hoje e a
otimizada são medidas com a mesma régua.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from functools import cached_property

import pandas as pd

from malha.config import Config

DIAS_DA_SEMANA = 7


@dataclass(frozen=True)
class Familia:
    """Uma família de produtos, medida pelo seu palete ou feixe típico."""

    id: str
    nome: str
    unidade: str
    peso_t: float
    volume_m3: float
    participacao: float
    longo: bool = False  # barra de 12 m: só cabe em veículo longo

    @property
    def m3_por_t(self) -> float:
        return self.volume_m3 / self.peso_t


@dataclass(frozen=True)
class Veiculo:
    id: str
    nome: str
    eixos: int
    carga_t: float
    volume_m3: float
    ccd: float  # R$ por km
    cc: float  # R$ por viagem
    longo: bool
    na_loja: bool


def apelido(nome: str) -> str:
    """'São José do Rio Preto' → 'sao_jose_do_rio_preto'."""
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", sem_acento.lower()).strip("_")


def espera_dias(saidas_por_semana: float) -> float:
    """Pedido chega a qualquer hora e espera, em média, metade do intervalo entre duas saídas."""
    return DIAS_DA_SEMANA / saidas_por_semana / 2


@dataclass(frozen=True)
class Instancia:
    """Os dados de um problema. `demanda` é em toneladas por semana: lojas × famílias."""

    cfg: Config
    locais: pd.DataFrame
    familias: dict[str, Familia]
    veiculos: dict[str, Veiculo]
    distancias: dict[tuple[int, int], float]
    demanda: pd.DataFrame

    # --- Conjuntos ----------------------------------------

    @cached_property
    def lojas(self) -> list[str]:
        return list(self.demanda.index)

    @cached_property
    def cds(self) -> list[str]:
        return [f"cd_{c}" for c in self.cfg["cds"]]

    @cached_property
    def hubs(self) -> list[str]:
        return [f"hub_{h}" for h in self.cfg["hubs"]]

    @cached_property
    def estoque(self) -> dict[str, tuple[str, ...]]:
        return {f"cd_{c}": tuple(d["familias"]) for c, d in self.cfg["cds"].items()}

    @cached_property
    def capacidade_cd(self) -> dict[str, float]:
        return {f"cd_{c}": float(d["capacidade_t"]) for c, d in self.cfg["cds"].items()}

    @cached_property
    def de_loja(self) -> list[Veiculo]:
        return [v for v in self.veiculos.values() if v.na_loja]

    def nome(self, local: str) -> str:
        return self.locais.at[local, "nome"]

    # --- Régua ----------------------------------------

    @cached_property
    def _codigo(self) -> dict[str, int]:
        return self.locais["codigo_ibge"].to_dict()

    def km(self, a: str, b: str) -> float:
        i, j = sorted((self._codigo[a], self._codigo[b]))
        return self.cfg["servico"]["km_local"] if i == j else self.distancias[i, j]

    @cached_property
    def _fator_km(self) -> float:
        """Quantos quilômetros de ida cada viagem paga, contando a parte das voltas vazias."""
        c = self.cfg["custos"]
        return 1 + c["fator_retorno"] * c["retorno_vazio"]

    def custo_km(self, km: float, v: Veiculo) -> float:
        """R$ de uma viagem de ida de `km`, pelo piso da ANTT."""
        return v.ccd * km * self._fator_km + v.cc

    def custo(self, a: str, b: str, v: Veiculo) -> float:
        return self.custo_km(self.km(a, b), v)

    @cached_property
    def km_por_dia(self) -> float:
        s = self.cfg["servico"]
        return s["velocidade_kmh"] * s["horas_por_dia"]

    def transito(self, a: str, b: str) -> float:
        """Dias de estrada."""
        return self.km(a, b) / self.km_por_dia

    def ciclo(self, a: str, b: str) -> float:
        """Dias em que uma viagem ocupa o veículo: ida, volta, carga e descarga."""
        s = self.cfg["servico"]
        return 2 * self.transito(a, b) + 2 * s["horas_por_parada"] / s["horas_por_dia"]

    def prazo_direto(self, cd: str, loja: str, frequencia: float) -> float:
        return espera_dias(frequencia) + self.transito(cd, loja)

    def prazo_ate_o_hub(self, cd: str, hub: str) -> float:
        """Do pedido até a carga estar separada no hub."""
        s = self.cfg["servico"]
        espera = espera_dias(s["frequencia_transferencia"])
        return espera + self.transito(cd, hub) + s["permanencia_hub_dias"]

    def com_demanda(self, demanda: pd.DataFrame) -> Instancia:
        return replace(self, demanda=demanda)

    def com_config(self, **trocas) -> Instancia:
        """A mesma operação com outras hipóteses. Refaz o que depende do config."""
        return montar(self.cfg.com(**trocas), self.demanda)


def _veiculos(cfg: Config) -> dict[str, Veiculo]:
    """Carga útil = soma dos limites por eixo menos a tara; frete pelo número de eixos."""
    piso = pd.read_csv(cfg.referencia / "piso_frete.csv", index_col="eixos")
    limites = pd.read_csv(cfg.referencia / "limites_peso.csv", index_col="grupo")["limite_t"]
    ajuste = cfg["custos"].get("reajuste_frete", 1.0)
    return {
        nome: Veiculo(
            id=nome,
            nome=v["nome"],
            eixos=v["eixos"],
            carga_t=float(sum(limites[g] for g in v["grupos"]) - v["tara_t"]),
            volume_m3=float(v["volume_m3"]),
            ccd=float(piso.at[v["eixos"], "ccd_rs_km"]) * ajuste,
            cc=float(piso.at[v["eixos"], "cc_rs"]) * ajuste,
            longo=v["longo"],
            na_loja=v["na_loja"],
        )
        for nome, v in cfg["veiculos"].items()
    }


def _locais(cfg: Config) -> pd.DataFrame:
    municipios = pd.read_csv(cfg.referencia / "municipios.csv")
    ponto = municipios.drop_duplicates("codigo_ibge").set_index("codigo_ibge")
    linhas = {}
    for papel in ("cd", "hub"):
        for chave, d in cfg[f"{papel}s"].items():
            m = ponto.loc[d["municipio"]]
            linhas[f"{papel}_{chave}"] = {
                "papel": papel,
                "nome": d["nome"],
                "codigo_ibge": d["municipio"],
                "uf": m["uf"],
                "latitude": m["latitude"],
                "longitude": m["longitude"],
            }
    lojas = municipios[municipios["papel"] == "loja"].nsmallest(cfg["selecao"]["lojas"], "ordem")
    for _, m in lojas.iterrows():
        linhas[f"loja_{apelido(m['nome'])}"] = {
            "papel": "loja",
            "nome": m["nome"],
            "codigo_ibge": m["codigo_ibge"],
            "uf": m["uf"],
            "latitude": m["latitude"],
            "longitude": m["longitude"],
            "populacao_area": m["populacao_area"],
        }
    return pd.DataFrame.from_dict(linhas, orient="index").rename_axis("local")


def montar(cfg: Config, demanda: pd.DataFrame | None = None) -> Instancia:
    """A instância do config. Sem `demanda`, ela vem vazia: só a régua funciona."""
    locais = _locais(cfg)
    familias = {f: Familia(id=f, **d) for f, d in cfg["familias"].items()}
    if demanda is None:
        lojas = locais.index[locais["papel"] == "loja"]
        demanda = pd.DataFrame(0.0, index=lojas, columns=list(familias))
    pares = pd.read_csv(cfg.referencia / "distancias.csv")
    distancias = dict(
        zip(zip(pares["origem"], pares["destino"], strict=True), pares["km"], strict=True)
    )
    return Instancia(cfg, locais, familias, _veiculos(cfg), distancias, demanda)
