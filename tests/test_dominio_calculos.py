"""Testes de unidade do domínio (caixa fechada, caixa aberta IF-IF, negativos)."""

import ast
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from dominio.entidades import (
    ADVERTENCIA_CLINICA,
    OBJETIVO_MONITORIZACAO,
    EscalaIntensidade,
    NotaClinica,
    ProfissionalSaude,
    Recomendacao,
    RegistoDiario,
    RegistoSintoma,
    Relatorio,
    SintomaBase,
    Utilizadora,
)
from dominio.interfaces import IHistoricoClinico
from dominio.servicos_clinicos import (
    TITULO_HISTOGRAMA,
    GeradorRelatorioClinico,
    MotorPrevisoes,
    ServicoRecomendacoes,
    ServicoTriagem,
)

COLICAS = SintomaBase("COLICAS", "Cólicas", "Dor", "Menstrual", "Severo")
HUMOR = SintomaBase("HUMOR", "Alterações de humor", "Humor", "Intermenstrual", "Moderado")
CATALOGO = [COLICAS, HUMOR]


def menstruacao(inicio: date, dias: int = 5) -> list[RegistoDiario]:
    return [RegistoDiario(inicio + timedelta(days=i), True) for i in range(dias)]


def registo(dia: date, menstrual: bool, *sintomas) -> RegistoDiario:
    return RegistoDiario(dia, menstrual, [RegistoSintoma(s, i) for s, i in sintomas])


# --- Escala R5 ---


@pytest.mark.parametrize(
    "valor, nivel", [("Ausente", 0), ("Ligeiro", 1), ("Moderado", 2), ("Severo", 3)]
)
def test_escala_aceita_valores_r5(valor, nivel):
    rs = RegistoSintoma(COLICAS, valor)
    assert rs.intensidade == valor
    assert rs.intensidade.nivel == nivel


def test_escala_tem_exatamente_quatro_valores():
    assert [str(e) for e in EscalaIntensidade] == [
        "Ausente", "Ligeiro", "Moderado", "Severo",
    ]


@pytest.mark.parametrize("valor", ["severo", "Extremo", "", " Severo", None, 3])
def test_escala_rejeita_valores_invalidos(valor):
    with pytest.raises(ValueError):
        RegistoSintoma(COLICAS, valor)


# --- Entidades: negativos ---


@pytest.mark.parametrize(
    "intensidade, esperado", [("Ligeiro", False), ("Moderado", True), ("Severo", True)]
)
def test_fora_da_norma_derivado_do_limiar(intensidade, esperado):
    assert RegistoSintoma(HUMOR, intensidade).foraDaNorma is esperado


def test_limiar_ausente_rejeitado():
    with pytest.raises(ValueError):
        SintomaBase("X", "X", "X", "Menstrual", "Ausente")


def test_registo_rejeita_sintoma_repetido():
    with pytest.raises(ValueError):
        registo(date(2026, 1, 1), True, (COLICAS, "Ligeiro"), (COLICAS, "Severo"))


def test_registo_rejeita_datetime():
    with pytest.raises(TypeError):
        RegistoDiario(datetime(2026, 1, 1, 10), True)


def test_utilizadora_so_aceita_monitorizacao_menstrual():
    with pytest.raises(ValueError):
        Utilizadora("Ana", date(2000, 1, 1), objetivoSaude="Outro")


def test_utilizadora_sem_regiao_por_omissao():
    assert Utilizadora("Ana", date(2000, 1, 1)).regiao is None


# --- MotorPrevisoes (R6) ---


def test_previsao_com_ciclos_regulares_de_28_dias():
    historico = [
        *menstruacao(date(2026, 1, 1)),
        *menstruacao(date(2026, 1, 29)),
        *menstruacao(date(2026, 2, 26)),
    ]
    p = MotorPrevisoes().recalcularEstimativas(historico, OBJETIVO_MONITORIZACAO)
    assert p.duracaoMediaCiclo == 28
    assert p.baseadaEmHistorico is True
    assert p.ultimaMenstruacao == date(2026, 2, 26)
    assert p.proximaMenstruacao == date(2026, 3, 26)
    # ovulação estimada a 12/03: 5 dias antes até 1 dia depois
    assert p.inicioJanelaFertil == date(2026, 3, 7)
    assert p.fimJanelaFertil == date(2026, 3, 13)


def test_previsao_usa_media_e_nao_depende_da_ordem():
    # ciclos de 26 e 31 dias: média 28,5 arredondada para 29
    inicio = date(2026, 1, 1)
    historico = [
        *menstruacao(inicio + timedelta(days=57)),
        *menstruacao(inicio),
        *menstruacao(inicio + timedelta(days=26)),
    ]
    p = MotorPrevisoes().recalcularEstimativas(historico, OBJETIVO_MONITORIZACAO)
    assert p.duracaoMediaCiclo == 29
    assert p.proximaMenstruacao == inicio + timedelta(days=57 + 29)


@pytest.mark.parametrize(
    "historico", [[], [RegistoDiario(date(2026, 1, 1), False)]], ids=["vazio", "sem_fluxo"]
)
def test_previsao_sem_menstruacoes_nao_inventa_datas(historico):
    p = MotorPrevisoes().recalcularEstimativas(historico, OBJETIVO_MONITORIZACAO)
    assert p.baseadaEmHistorico is False
    assert p.ultimaMenstruacao is None
    assert p.proximaMenstruacao is None
    assert p.inicioJanelaFertil is None
    assert p.fimJanelaFertil is None


def test_previsao_com_um_unico_dia_usa_duracao_padrao():
    p = MotorPrevisoes().recalcularEstimativas(
        menstruacao(date(2026, 1, 1), 1), OBJETIVO_MONITORIZACAO
    )
    assert p.baseadaEmHistorico is False
    assert p.proximaMenstruacao == date(2026, 1, 29)


def test_dia_esquecido_nao_inicia_novo_ciclo():
    dias = [date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 5)]
    assert MotorPrevisoes.identificarIniciosCiclo(dias) == [date(2026, 1, 1)]


@pytest.mark.parametrize("intervalo, inicios", [(9, 1), (10, 2)])
def test_fronteira_de_novo_ciclo(intervalo, inicios):
    dias = [date(2026, 1, 1), date(2026, 1, 1) + timedelta(days=intervalo)]
    assert len(MotorPrevisoes.identificarIniciosCiclo(dias)) == inicios


@pytest.mark.parametrize(
    "duracao, media, valida",
    [(14, 28, False), (15, 15, True), (45, 45, True), (46, 28, False)],
)
def test_fronteiras_de_duracao_plausivel(duracao, media, valida):
    inicio = date(2026, 1, 1)
    historico = [
        RegistoDiario(inicio, True),
        RegistoDiario(inicio + timedelta(days=duracao), True),
    ]
    p = MotorPrevisoes().recalcularEstimativas(historico, OBJETIVO_MONITORIZACAO)
    assert (p.duracaoMediaCiclo, p.baseadaEmHistorico) == (media, valida)
    assert p.ultimaMenstruacao <= p.inicioJanelaFertil <= p.fimJanelaFertil


def test_previsao_rejeita_objetivo_desconhecido():
    with pytest.raises(ValueError):
        MotorPrevisoes().recalcularEstimativas([], "Outro")


# --- ServicoTriagem (R8.1): ramos IF-IF ---

D1, D2 = date(2026, 1, 2), date(2026, 1, 15)


@pytest.mark.parametrize(
    "registos, sintomas, excertos, excluidos",
    [
        pytest.param(
            [registo(D1, True, (COLICAS, "Severo"))],
            ["Cólicas"], ["na fase menstrual: Cólicas"], ["fora da fase"],
            id="alerta_menstrual",
        ),
        pytest.param(
            [registo(D2, False, (HUMOR, "Moderado"))],
            ["Alterações de humor"], ["fora da fase menstrual: Alterações de humor"],
            ["na fase"], id="alerta_intermenstrual",
        ),
        pytest.param(
            [registo(D1, True, (COLICAS, "Severo")), registo(D2, False, (HUMOR, "Severo"))],
            ["Cólicas", "Alterações de humor"],
            ["na fase menstrual: Cólicas", "fora da fase menstrual: Alterações de humor"],
            [], id="alerta_ambas_as_fases",
        ),
    ],
)
def test_triagem_com_alerta(registos, sintomas, excertos, excluidos):
    alerta = ServicoTriagem().avaliarSintomatologiaCicloAtual(registos, CATALOGO)
    assert alerta is not None
    assert alerta.sintomas == sintomas
    assert all(e in alerta.motivo for e in excertos)
    assert not any(e in alerta.motivo for e in excluidos)
    assert alerta.advertenciaClinica == ADVERTENCIA_CLINICA


@pytest.mark.parametrize(
    "registos",
    [
        pytest.param([], id="sem_registos"),
        pytest.param([registo(D1, True)], id="sem_sintomas"),
        pytest.param([registo(D1, True, (COLICAS, "Moderado"))], id="menstrual_abaixo"),
        pytest.param([registo(D2, False, (HUMOR, "Ligeiro"))], id="intermenstrual_abaixo"),
    ],
)
def test_triagem_sem_alerta(registos):
    assert ServicoTriagem().avaliarSintomatologiaCicloAtual(registos, CATALOGO) is None


def test_triagem_usa_limiar_do_catalogo():
    maisSensivel = SintomaBase("COLICAS", "Cólicas", "Dor", "Menstrual", "Ligeiro")
    registos = [registo(D1, True, (COLICAS, "Ligeiro"))]
    servico = ServicoTriagem()
    assert servico.avaliarSintomatologiaCicloAtual(registos, CATALOGO) is None
    assert servico.avaliarSintomatologiaCicloAtual(registos, [maisSensivel]) is not None


def test_triagem_nao_perde_sintoma_fora_do_catalogo():
    registos = [registo(D1, True, (COLICAS, "Severo"))]
    assert ServicoTriagem().avaliarSintomatologiaCicloAtual(registos, []) is not None


def test_triagem_nao_repete_sintomas():
    registos = [
        registo(D1, True, (COLICAS, "Severo")),
        registo(D1 + timedelta(days=1), True, (COLICAS, "Severo")),
    ]
    alerta = ServicoTriagem().avaliarSintomatologiaCicloAtual(registos, CATALOGO)
    assert alerta.sintomas == ["Cólicas"]


def test_analise_trimestral_e_stub_explicito():
    with pytest.raises(NotImplementedError):
        ServicoTriagem().analisarPadroesTrimestrais([])


# --- GeradorRelatorioClinico (R9.1, R13) ---


class FonteEspia(IHistoricoClinico):
    """Regista todos os atributos acedidos e rebenta nos identificativos."""

    PROIBIDOS = {"id", "primeiroNome", "dataNascimento", "regiao"}

    def __init__(self, registos):
        self._registos = registos
        self.acessos = []

    def __getattribute__(self, nome):
        if nome in FonteEspia.PROIBIDOS:
            raise AssertionError(f"Acesso proibido a {nome} (R13)")
        if not nome.startswith("_") and nome != "acessos":
            self.acessos.append(nome)
        return super().__getattribute__(nome)

    def obterDadosAnonimizados(self, meses):
        self._meses = meses
        return self._registos


def test_relatorio_consome_apenas_dados_anonimizados():
    nota = NotaClinica("Dormi mal", "Paracetamol")
    maisRecente = registo(D2, False, (HUMOR, "Ligeiro"), (COLICAS, "Ausente"))
    maisRecente.nota = nota
    fonte = FonteEspia([
        maisRecente,
        registo(D1, True, (COLICAS, "Severo"), (HUMOR, "Moderado")),
    ])
    rel = GeradorRelatorioClinico().compilarRelatorio(fonte, 6)

    assert fonte.acessos == ["obterDadosAnonimizados"]
    assert fonte._meses == 6
    assert rel.periodoMeses == 6
    assert rel.dataEmissao == date.today()
    assert rel.graficosGerados == {
        TITULO_HISTOGRAMA: {"Alterações de humor": 2, "Cólicas": 1}
    }
    assert rel.anomalias == [
        (D1, "Cólicas", "Severo"), (D1, "Alterações de humor", "Moderado"),
    ]
    assert rel.historicoNotas == [(D2, nota)]
    assert rel.advertenciaClinica == ADVERTENCIA_CLINICA


class RepositorioFalso:
    def obterHistorico(self, meses):
        return [registo(D1, True, (COLICAS, "Severo"))]


def test_relatorio_de_utilizadora_nao_expoe_identidade():
    pessoa = Utilizadora(
        "Zulmira", date(1991, 7, 23), regiao="Alentejo",
        repositorioRegistos=RepositorioFalso(),
    )
    conteudo = repr(GeradorRelatorioClinico().compilarRelatorio(pessoa, 3))
    assert "Cólicas" in conteudo
    for identificador in (
        "Zulmira", repr(pessoa.dataNascimento), "Alentejo", str(pessoa.id)
    ):
        assert identificador not in conteudo


def test_utilizadora_sem_repositorio_falha_explicitamente():
    with pytest.raises(RuntimeError):
        Utilizadora("Ana", date(2000, 1, 1)).obterDadosAnonimizados(3)


@pytest.mark.parametrize("meses", [3, 6, 9, 12])
def test_relatorio_vazio_em_janelas_validas(meses):
    rel = GeradorRelatorioClinico().compilarRelatorio(FonteEspia([]), meses)
    assert rel.graficosGerados == {TITULO_HISTOGRAMA: {}}
    assert rel.anomalias == []


@pytest.mark.parametrize("meses", [0, -3, 5, 13])
def test_relatorio_rejeita_janelas_sem_ler_dados(meses):
    fonte = FonteEspia([])
    with pytest.raises(ValueError):
        GeradorRelatorioClinico().compilarRelatorio(fonte, meses)
    assert fonte.acessos == []


# --- ServicoRecomendacoes (R10) ---


def profissional(cedula, especialidade, regiao):
    return ProfissionalSaude(
        cedula, "Nome", especialidade, "Clínica", "x@example.com", regiao
    )


PROFISSIONAIS = [
    profissional("1", "Ginecologia", "Évora"),
    profissional("2", "Ginecologia", "Norte"),
    profissional("3", "Cardiologia", "Norte"),
]


@pytest.mark.parametrize("regiao, cedula", [("Norte", "2"), ("  evora ", "1")])
def test_recomendacoes_filtram_regiao_e_especialidade(regiao, cedula):
    recs = ServicoRecomendacoes().gerarRecomendacoes("Cólicas", PROFISSIONAIS, regiao)
    assert [r.profissional.numCedula for r in recs] == [cedula]
    assert recs[0].motivoTriagem == "Cólicas"
    assert recs[0].advertenciaClinica == ADVERTENCIA_CLINICA


@pytest.mark.parametrize("regiao", [None, "", "Madeira"])
def test_recomendacao_generica_sem_regiao_ou_correspondencia(regiao):
    recs = ServicoRecomendacoes().gerarRecomendacoes("Cólicas", PROFISSIONAIS, regiao)
    assert len(recs) == 1
    assert recs[0].profissional is None
    assert recs[0].advertenciaClinica == ADVERTENCIA_CLINICA


@pytest.mark.parametrize("texto", ["", "   "])
def test_advertencia_clinica_obrigatoria(texto):
    with pytest.raises(ValueError):
        Recomendacao(D1, "Tipo", "Motivo", texto)
    with pytest.raises(ValueError):
        Relatorio(3, D1, advertenciaClinica=texto)


# --- Isolamento arquitetural ---


def test_dominio_nao_importa_camadas_externas():
    proibidos = {"ui_web", "controlo", "dados", "flask", "sqlite3"}
    ficheiros = list((Path(__file__).parent.parent / "dominio").glob("*.py"))
    assert ficheiros
    for ficheiro in ficheiros:
        for no in ast.walk(ast.parse(ficheiro.read_text(encoding="utf-8"))):
            nomes = []
            if isinstance(no, ast.Import):
                nomes = [a.name for a in no.names]
            elif isinstance(no, ast.ImportFrom):
                nomes = [no.module or ""]
            assert not proibidos & {n.split(".")[0] for n in nomes}, ficheiro.name
