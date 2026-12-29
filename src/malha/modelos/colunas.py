"""Viagens com mais de uma loja dentro do modelo integrado, por geração de colunas.

São milhões de rotas possíveis: a origem, duas ou três lojas em ordem, as famílias de cada uma, a
frequência e o veículo. Em vez de listar todas, o modelo linear começa com os padrões de uma loja,
e os preços-sombra dele dizem que rotas o melhorariam. Quando nenhuma melhora, o valor do modelo
linear é um limite inferior: nenhuma malha com até três lojas por viagem custa menos.

Depois, as colunas mais promissoras vão para o modelo inteiro. A solução dele é viável, e a
distância dela até o limite inferior é publicada.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from itertools import combinations

import highspy
import numpy as np

from malha.dominio import Instancia, Veiculo
from malha.modelos.malha import Chave, ModeloDaMalha
from malha.modelos.padroes import Padrao, rota
from malha.modelos.solver import SemSolucao, abrir
from malha.plano import Plano

FOLGA = 1e-9
TOLERANCIA = 1.0  # R$ por semana: rota que melhora menos que isto não interessa
POR_VEICULO = 25  # rotas novas de cada origem, frequência e veículo, por rodada
POR_RODADA = 3000
PARES_POR_VEZ = 300  # quantos pares são estendidos a três lojas, fora da última rodada
COLUNAS_NO_FINAL = 5000
INVIAVEL = (
    highspy.HighsModelStatus.kInfeasible,
    highspy.HighsModelStatus.kUnboundedOrInfeasible,  # ilimitado não é: o custo nunca é negativo
)


@dataclass
class _Entregas:
    """O que uma origem pode deixar em cada loja, numa frequência: loja × conjunto de famílias."""

    origem: str
    frequencia: int
    lojas: np.ndarray  # posição da loja
    familias: list[tuple[str, ...]]
    toneladas: np.ndarray  # por semana
    peso: np.ndarray  # por dia de entrega
    volume: np.ndarray
    longo: np.ndarray
    folga: np.ndarray  # dias a mais que a loja aguenta esperar
    manuseio: np.ndarray  # R$ por semana
    efeitos: tuple[np.ndarray, np.ndarray, np.ndarray]  # entrega, restrição, coeficiente

    def valores(self, precos: np.ndarray) -> np.ndarray:
        """Quanto o modelo linear pagaria, por semana, para ter cada entrega feita."""
        qual, linha, coeficiente = self.efeitos
        pago = np.bincount(qual, coeficiente * precos[linha], minlength=len(self.lojas))
        return pago - self.manuseio


@dataclass(frozen=True)
class _Candidata:
    reduzido: float  # custo reduzido: quanto a rota melhora o modelo linear, se negativo
    entregas: _Entregas
    veiculo: int
    paradas: tuple[int, ...]


class Precificador:
    """Acha as rotas de duas e três lojas com custo reduzido negativo, em todas as origens."""

    def __init__(self, modelo: ModeloDaMalha, linhas: dict[Chave, int]) -> None:
        inst = self.inst = modelo.inst
        self.modelo, self.linhas = modelo, linhas
        self.maximo = inst.cfg["limites"]["paradas_por_rota"]
        if not 1 <= self.maximo <= 3:
            raise ValueError("paradas_por_rota vai de 1 a 3")
        custos = inst.cfg["custos"]
        self.volta = custos["fator_retorno"] * custos["retorno_vazio"]
        self.parada = custos["parada_extra"]  # em partes do CC; a primeira parada também paga
        self.uso = inst.cfg["servico"]["ocupacao_de_projeto"]
        self.km = np.array([[inst.km(a, b) for b in inst.lojas] for a in inst.lojas])
        origens = [*inst.cds, *modelo.hubs]
        self.da_origem = {o: np.array([inst.km(o, i) for i in inst.lojas]) for o in origens}
        self.entregas = [
            e
            for o in origens
            for f in inst.cfg["servico"]["frequencias"]
            if (e := self._listar(o, f))
        ]

    def _listar(self, origem: str, frequencia: int) -> _Entregas | None:
        inst, modelo = self.inst, self.modelo
        do_lugar = inst.estoque.get(origem, tuple(inst.familias))
        quais, folgas, efeitos = [], [], []
        for n, loja in enumerate(inst.lojas):
            if ("um_padrao", origem, loja) not in self.linhas:
                continue
            pedidas = [f for f in do_lugar if inst.demanda_de[loja, f] > FOLGA]
            for k in range(1, len(pedidas) + 1):
                for familias in combinations(pedidas, k):
                    folga = modelo.folga_do_prazo(origem, loja, familias, frequencia)
                    if folga < 0:
                        continue
                    for chave, c in modelo.efeitos_da_parada(origem, loja, familias, frequencia):
                        efeitos.append((len(quais), self.linhas[chave], c))
                    quais.append((n, familias))
                    folgas.append(folga)
        if not quais:
            return None
        demanda = inst.demanda.to_numpy()
        coluna = {f: k for k, f in enumerate(inst.familias)}
        densidade = {f.id: f.m3_por_t for f in inst.familias.values()}
        peso = np.array([sum(demanda[n, coluna[f]] for f in fs) for n, fs in quais])
        volume = np.array(
            [sum(demanda[n, coluna[f]] * densidade[f] for f in fs) for n, fs in quais]
        )
        por_t = inst.cfg["custos"]["hub_manuseio_t"] if origem in modelo.hubs else 0.0
        qual, linha, coeficiente = zip(*efeitos, strict=True)
        return _Entregas(
            origem=origem,
            frequencia=frequencia,
            lojas=np.array([n for n, _ in quais]),
            familias=[fs for _, fs in quais],
            toneladas=peso,
            peso=peso / frequencia,
            volume=volume / frequencia,
            longo=np.array([any(inst.familias[f].longo for f in fs) for _, fs in quais]),
            folga=np.array(folgas),
            manuseio=por_t * peso,
            efeitos=(np.array(qual), np.array(linha), np.array(coeficiente)),
        )

    def procurar(self, precos: np.ndarray, *, tudo: bool) -> list[_Candidata]:
        """As melhores rotas, da mais negativa em diante. Com `tudo`, não deixa par sem estender."""
        if self.maximo == 1:
            return []
        dia = -precos[self.linhas["prazo",]]  # R$ por tonelada e dia de espera
        achadas: list[_Candidata] = []
        for e in self.entregas:
            valores = e.valores(precos)
            for n, v in enumerate(self.inst.de_loja):
                ganho = valores - e.frequencia * v.cc * self.parada
                achadas += self._do_veiculo(e, n, v, ganho, dia, tudo)
        return sorted(achadas, key=lambda c: c.reduzido)

    def _do_veiculo(
        self, e: _Entregas, n: int, v: Veiculo, ganho: np.ndarray, dia: float, tudo: bool
    ) -> list[_Candidata]:
        """`ganho` é o que cada entrega rende, já paga a descarga dela."""
        teto_t, teto_m3 = self.uso * v.carga_t + FOLGA, self.uso * v.volume_m3 + FOLGA
        cabe = (e.peso <= teto_t) & (e.volume <= teto_m3) & (v.longo | ~e.longo) & (ganho > 0)
        quais = _sem_dominadas(e, ganho, np.flatnonzero(cabe))
        if len(np.unique(e.lojas[quais])) < 2:
            return []
        loja, peso, volume = e.lojas[quais], e.peso[quais], e.volume[quais]
        rende, t, folga = ganho[quais], e.toneladas[quais], e.folga[quais]
        por_km = e.frequencia * v.ccd
        ate, entre = self.da_origem[e.origem][loja], self.km[np.ix_(loja, loja)]

        # Duas paradas: x na linha, y na coluna. `atraso` é quanto y espera por causa de x.
        atraso = (ate[:, None] + entre - ate) / self.inst.km_por_dia + self.inst.descarga_dias
        junto_t, junto_m3 = peso[:, None] + peso, volume[:, None] + volume
        pode = (loja[:, None] != loja) & (junto_t <= teto_t) & (junto_m3 <= teto_m3)
        pode &= atraso <= folga
        saida = e.frequencia * v.cc * (1 - self.parada)
        aberta = por_km * (ate[:, None] + entre) + saida  # sem a volta
        aberta = aberta - rende[:, None] - rende + dia * t * atraso
        pares = np.where(pode, aberta + por_km * self.volta * ate, np.inf)
        achadas = [
            _Candidata(c, e, n, (int(quais[x]), int(quais[y])))
            for c, (x, y) in _melhores(pares, lambda x, y: loja[x] * 1000 + loja[y])
        ]
        if self.maximo < 3:
            return achadas

        # Três paradas: só os pares que, com a melhor terceira parada possível, ficariam negativos.
        trecho = por_km * (entre + self.volta * ate)  # de y até z, e a volta de z
        antes_de_y = np.where(loja[:, None] != loja, atraso, np.inf).min(axis=0)
        depois = rende - trecho - dia * t * (atraso + antes_de_y[:, None])
        depois[loja[:, None] == loja] = -np.inf
        promessa = aberta - depois.max(axis=1)
        sobra = (junto_t + peso.min() <= teto_t) & (junto_m3 + volume.min() <= teto_m3)
        x, y = np.nonzero(pode & sobra & (promessa < -TOLERANCIA))
        if not tudo and len(x) > PARES_POR_VEZ:
            primeiros = np.argpartition(promessa[x, y], PARES_POR_VEZ)[:PARES_POR_VEZ]
            x, y = x[primeiros], y[primeiros]
        if not len(x):
            return achadas
        espera = atraso[x, y][:, None] + atraso[y]
        trios = aberta[x, y][:, None] + trecho[y] - rende + dia * t * espera
        pode = (junto_t[x, y][:, None] + peso <= teto_t) & (
            junto_m3[x, y][:, None] + volume <= teto_m3
        )
        pode &= (loja[x][:, None] != loja) & (loja[y][:, None] != loja) & (espera <= folga)
        trios = np.where(pode, trios, np.inf)

        def conjunto(p: np.ndarray, z: np.ndarray) -> np.ndarray:
            a, b, c = np.sort(np.stack([loja[x[p]], loja[y[p]], loja[z]]), axis=0)
            return a * 1_000_000 + b * 1000 + c

        return achadas + [
            _Candidata(c, e, n, (int(quais[x[p]]), int(quais[y[p]]), int(quais[z])))
            for c, (p, z) in _melhores(trios, conjunto)
        ]

    def padrao(self, c: _Candidata) -> Padrao:
        e = c.entregas
        entregas = [(self.inst.lojas[e.lojas[p]], e.familias[p]) for p in c.paradas]
        return rota(self.inst, e.origem, entregas, e.frequencia, c.veiculo)


def _sem_dominadas(e: _Entregas, ganho: np.ndarray, quais: np.ndarray) -> np.ndarray:
    """Tira a entrega que rende menos e pesa mais do que outra da mesma loja."""
    if len(quais) < 2:
        return quais
    colunas = [ganho[quais], -e.peso[quais], -e.volume[quais], e.folga[quais]]
    mesma = e.lojas[quais][:, None] == e.lojas[quais]
    melhor, estrita = mesma, np.zeros_like(mesma)
    for c in colunas:
        melhor = melhor & (c >= c[:, None] - FOLGA)
        estrita = estrita | (c > c[:, None] + FOLGA)
    return quais[~(melhor & estrita).any(axis=1)]


def _melhores(
    custos: np.ndarray, conjunto: Callable[[np.ndarray, np.ndarray], np.ndarray]
) -> list[tuple[float, tuple[int, int]]]:
    """As posições mais negativas, uma por conjunto de lojas.

    `conjunto` numera as lojas de cada posição. Só as negativas pedem essa conta, e são poucas.
    """
    negativas = np.flatnonzero(custos < -TOLERANCIA)
    if not len(negativas):
        return []
    ordem = negativas[np.argsort(custos.ravel()[negativas], kind="stable")]
    _, primeiras = np.unique(conjunto(*np.divmod(ordem, custos.shape[1])), return_index=True)
    ordem = ordem[np.sort(primeiras)[:POR_VEICULO]]
    return [
        (float(custos.ravel()[i]), tuple(int(p) for p in np.unravel_index(i, custos.shape)))
        for i in ordem
    ]


@dataclass(frozen=True)
class Relaxado:
    """O modelo linear resolvido com todas as rotas que importam."""

    limite: float
    padroes: list[Padrao]  # os melhores, na ordem em que entraram
    rotas: int
    rodadas: int


def relaxar(modelo: ModeloDaMalha, iniciais: Iterable[Padrao] = ()) -> Relaxado:
    """Gera rotas até nenhuma melhorar o modelo linear. `iniciais` ficam no resultado."""
    highs, linhas, colunas = abrir(modelo.m, modelo.m.regras, modelo.m.escolhe)
    inteiras = np.arange(highs.getNumCol(), dtype=np.int32)
    highs.changeColsIntegrality(
        len(inteiras), inteiras, np.full(len(inteiras), highspy.HighsVarType.kContinuous)
    )
    padroes = list(modelo.padroes)
    posicoes = [colunas[j] for j in range(len(padroes))]
    # Sem teto: a cobertura já impede passar de 1, e uma coluna presa no teto teria custo reduzido
    # negativo, que se confundiria com o de uma rota que falta.
    for j in posicoes:
        highs.changeColBounds(j, 0.0, highspy.kHighsInf)
    conhecidos = set(padroes)

    def incluir(p: Padrao) -> bool:
        if p in conhecidos:
            return False
        soma: dict[int, float] = {}
        for chave, c in modelo.efeitos(p):
            soma[linhas[chave]] = soma.get(linhas[chave], 0.0) + c
        onde, quanto = np.array(list(soma), dtype=np.int32), np.array(list(soma.values()))
        highs.addCol(modelo.custo(p), 0.0, highspy.kHighsInf, len(onde), onde, quanto)
        conhecidos.add(p)
        posicoes.append(highs.getNumCol() - 1)
        padroes.append(p)
        return True

    iniciais = list(iniciais)
    for p in iniciais:
        incluir(p)
    precificador = Precificador(modelo, linhas)
    antes, rodadas, tudo = len(padroes), 0, False
    while True:
        rodadas += 1
        highs.run()
        estado = highs.getModelStatus()
        if estado in INVIAVEL:
            raise SemSolucao("modelo linear: nenhuma malha atende às restrições")
        if estado != highspy.HighsModelStatus.kOptimal:
            raise RuntimeError(f"modelo linear: {highs.modelStatusToString(estado)}")
        solucao = highs.getSolution()
        achadas = precificador.procurar(np.array(solucao.row_dual), tudo=tudo)
        novas = sum(incluir(precificador.padrao(c)) for c in achadas[:POR_RODADA])
        if not novas and tudo:
            break
        tudo = not novas  # sem novidade, a rodada seguinte confere sem atalho
    # Cada rota atende duas entregas ou mais, então há no máximo metade delas em rotas.
    pior = min((c.reduzido for c in achadas), default=-TOLERANCIA)
    rotas_no_maximo = (modelo.inst.demanda.to_numpy() > FOLGA).sum() / 2
    limite = highs.getObjectiveValue() + rotas_no_maximo * min(pior, -TOLERANCIA)

    reduzidos = np.array(solucao.col_dual)[posicoes]
    ficam = set(np.argsort(reduzidos, kind="stable")[:COLUNAS_NO_FINAL].tolist())
    ficam |= {i for i, p in enumerate(padroes) if p in set(iniciais)}
    return Relaxado(limite, [padroes[i] for i in sorted(ficam)], len(padroes) - antes, rodadas)


def otimizar_com_rotas(inst: Instancia, nome: str, opcoes: dict) -> Plano:
    """O modelo integrado com até `paradas_por_rota` lojas por viagem.

    Resolve primeiro sem hub, o que leva segundos. A solução serve de partida para a versão com
    hubs, que assim nunca fica pior do que ela. `hubs` são os candidatos.
    """
    opcoes = dict(opcoes)
    hubs = opcoes.pop("hubs", None)
    abertos = opcoes.pop("abertos", ())
    direta, usados = _resolver(inst, nome, [], [], opcoes)
    if hubs is not None and not hubs:
        return direta
    plano, _ = _resolver(inst, nome, hubs, usados, opcoes | {"abertos": abertos})
    sem_hub = {f"{k}_sem_hub": direta.solucao[k] for k in ("custo", "limite", "parou_no_tempo")}
    return replace(plano, solucao=plano.solucao | sem_hub)


def _resolver(
    inst: Instancia, nome: str, hubs: list[str] | None, partida: list[Padrao], condicoes: dict
) -> tuple[Plano, list[Padrao]]:
    completo = ModeloDaMalha(inst, hubs)
    completo.preparar(**condicoes)
    linear = relaxar(completo, partida)
    final = ModeloDaMalha(inst, hubs, linear.padroes)
    comecar = bool(partida) and not condicoes.get("abertos")
    if comecar:
        final.partir_de(partida)
    parar = {"gap": inst.cfg["solver"]["gap_com_rotas"]}
    plano = final.resolver(nome, partida=comecar, opcoes=parar, **condicoes)
    # O limite que vale é o do modelo linear, que viu todas as rotas, e não o do modelo final.
    custo = plano.solucao["custo"]
    distancia = max(0.0, custo - linear.limite) / custo
    extra = {"rotas_criadas": linear.rotas, "rodadas": linear.rodadas}
    solucao = plano.solucao | {"limite": linear.limite, "gap": distancia} | extra
    return replace(plano, solucao=solucao), final.usados()
