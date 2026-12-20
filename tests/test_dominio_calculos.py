"""Testes de unidade do domínio (caixa fechada, caixa aberta IF-IF, negativos)."""

import ast
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest

from dominio.entidades import (
    ADVERTENCIA_CLINICA,
    OBJETIVO_MONITORIZACAO,
    EscalaIntensidade,
    Lembrete,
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


# --- ServicoTriagem (R8.1): ramos IF-IF e casos limite ---

D1, D2 = date(2026, 1, 2), date(2026, 1, 15)
FLUXO = SintomaBase("FLUXO", "Fluxo menstrual", "Fluxo", "Menstrual", "Severo")


def triar(registos, catalogo=(FLUXO, COLICAS, HUMOR)):
    return ServicoTriagem().avaliarSintomatologiaCicloAtual(registos, list(catalogo))


def periodo(sintoma, *intensidades, inicio=D1):
    """Um dia de período por intensidade; None é um dia sem esse sintoma."""
    return [
        registo(inicio + timedelta(days=i), True, *([(sintoma, v)] if v else []))
        for i, v in enumerate(intensidades)
    ]


@pytest.mark.parametrize("sintoma", [COLICAS, FLUXO], ids=lambda s: s.codigo)
@pytest.mark.parametrize(
    "intensidades, razao",
    [
        (["Severo"], "intensidade severa no único dia de período registado"),
        (["Severo"] * 3, "intensidade severa em todos os 3 dias de período registados"),
        (["Severo", "Severo", "Moderado"], None),
        (["Severo", None], None),
        (["Moderado"] * 3, None),
    ],
    ids=["um_dia", "todos", "nem_todos", "dia_sem_resposta", "nenhum_severo"],
)
def test_triagem_a_severo_em_todos_os_dias_de_periodo(sintoma, intensidades, razao):
    alerta = triar(periodo(sintoma, *intensidades))
    if razao is None:
        assert alerta is None
    else:
        assert alerta.motivo == f"{sintoma.designacao}: {razao}."
        assert alerta.sintomas == [sintoma.designacao]
        assert alerta.advertenciaClinica == ADVERTENCIA_CLINICA


def test_triagem_a_ignora_dias_fora_do_periodo():
    registos = [*periodo(COLICAS, "Severo", "Severo"), registo(D2, False, (HUMOR, "Ligeiro"))]
    assert triar(registos).sintomas == ["Cólicas"]


def test_triagem_a_exige_o_mesmo_sintoma_em_todos_os_dias():
    registos = [registo(D1, True, (COLICAS, "Severo")),
                registo(D1 + timedelta(days=1), True, (FLUXO, "Severo"))]
    assert triar(registos) is None


@pytest.mark.parametrize("dias, alerta", [(7, False), (8, True)])
def test_triagem_b_limite_de_dias_de_fluxo(dias, alerta):
    resultado = triar(periodo(FLUXO, *["Ligeiro"] * dias))
    if alerta:
        assert resultado.motivo == "Fluxo menstrual: presente durante 8 dias consecutivos."
        assert resultado.sintomas == ["Fluxo menstrual"]
    else:
        assert resultado is None


@pytest.mark.parametrize("meio", ["Ausente", None], ids=["ausente", "sem_resposta"])
def test_triagem_b_interrupcao_quebra_a_sequencia(meio):
    assert triar(periodo(FLUXO, *["Moderado"] * 5, meio, *["Moderado"] * 5)) is None


def test_triagem_b_dia_por_registar_quebra_a_sequencia():
    registos = periodo(FLUXO, *["Moderado"] * 4)
    registos += periodo(FLUXO, *["Moderado"] * 4, inicio=D1 + timedelta(days=5))
    assert triar(registos) is None


def test_triagem_b_nao_depende_da_ordem_e_atravessa_o_mes():
    registos = periodo(FLUXO, *["Ligeiro"] * 8, inicio=date(2026, 1, 28))
    assert triar(registos[::-1]) is not None


def diasSeveros(quantos, sintoma=HUMOR):
    # alternados e em ambas as fases: a regra conta dias, seguidos ou não
    return [
        registo(D1 + timedelta(days=2 * i), i == 0, (sintoma, "Severo"))
        for i in range(quantos)
    ]


@pytest.mark.parametrize("dias, alerta", [(3, False), (4, True)])
def test_triagem_c_limite_de_dias_severos(dias, alerta):
    resultado = triar(diasSeveros(dias))
    if alerta:
        assert resultado.motivo == (
            "Alterações de humor: intensidade severa em 4 dias do ciclo atual."
        )
        assert resultado.sintomas == ["Alterações de humor"]
    else:
        assert resultado is None


def test_triagem_c_moderado_nao_conta():
    registos = diasSeveros(3) + [registo(D2, False, (HUMOR, "Moderado"))]
    assert triar(registos) is None


def test_triagem_c_nao_soma_sintomas_diferentes():
    energia = SintomaBase("ENERGIA", "Falta de energia", "Energia", "Intermenstrual", "Severo")
    registos = diasSeveros(3) + [registo(D2, False, (energia, "Severo"))]
    assert triar(registos, [HUMOR, energia]) is None


@pytest.mark.parametrize(
    "registos",
    [[], [registo(D1, True)], [registo(D2, False)]],
    ids=["sem_registos", "periodo_sem_sintomas", "fora_do_periodo_sem_sintomas"],
)
def test_triagem_sem_dados_nao_alerta(registos):
    assert triar(registos) is None


def test_triagem_junta_todos_os_motivos_sem_repetir_sintomas():
    registos = periodo(FLUXO, *["Severo"] * 8) + [
        registo(D1 + timedelta(days=10 + i), False, (HUMOR, "Severo")) for i in range(4)
    ]
    alerta = triar(registos)
    assert alerta.sintomas == ["Fluxo menstrual", "Alterações de humor"]
    assert "em todos os 8 dias de período" in alerta.motivo
    assert "em 4 dias do ciclo atual" in alerta.motivo
    assert "durante 8 dias consecutivos" in alerta.motivo


def test_triagem_nao_perde_sintoma_fora_do_catalogo():
    assert triar(periodo(COLICAS, "Severo"), []).sintomas == ["Cólicas"]


# --- Lembrete: frequência (R7) ---

QUARTA = date(2026, 1, 7)


def lembrete(horario, frequencia, criado, editado=None):
    return Lembrete("Hidratação", horario, frequencia, "Água", criadoEm=criado, editadoEm=editado)


@pytest.mark.parametrize(
    "horario, frequencia, dias",
    [
        # criado quarta-feira às 14:00:30; dias desde a criação em que toca
        (time(15, 0), "Diária", [0, 1, 2, 3, 4, 5, 6, 7]),
        (time(14, 0), "Diária", [0, 1, 2, 3, 4, 5, 6, 7]),
        (time(9, 0), "Diária", [1, 2, 3, 4, 5, 6, 7]),
        (time(15, 0), "Semanal", [0, 7]),
        (time(9, 0), "Semanal", [7]),
        (time(15, 0), "Única", [0]),
        (time(9, 0), "Única", [1]),
    ],
)
def test_lembrete_ocorre_segundo_a_frequencia(horario, frequencia, dias):
    m = lembrete(horario, frequencia, datetime(2026, 1, 7, 14, 0, 30))
    assert [d for d in range(-1, 8) if m.ocorreEm(QUARTA + timedelta(days=d))] == dias


def test_lembrete_unico_volta_a_tocar_depois_de_editado():
    m = lembrete(time(15, 0), "Única", datetime(2026, 1, 7, 14), datetime(2026, 1, 9, 10))
    assert not m.ocorreEm(QUARTA)
    assert m.ocorreEm(date(2026, 1, 9))


def test_lembrete_semanal_mantem_o_dia_da_semana_depois_de_editado():
    m = lembrete(time(15, 0), "Semanal", datetime(2026, 1, 7, 14), datetime(2026, 1, 9, 10))
    assert not m.ocorreEm(date(2026, 1, 9))
    assert m.ocorreEm(date(2026, 1, 14))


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
