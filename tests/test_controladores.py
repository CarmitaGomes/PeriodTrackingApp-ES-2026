"""Transição de estados e integração por caso de utilização (CU02, CU05, CU06)."""

import ast
import json
import time as relogio
from datetime import date, time, timedelta
from pathlib import Path

import pytest

from controlo.ctrl_acomp_relatorios import ControladorRelatorios
from controlo.ctrl_admin import ControladorAdmin
from controlo.ctrl_perfil_sintomas import ErroSessao
from dominio.entidades import ADVERTENCIA_CLINICA, Lembrete
from dominio.interfaces import IGeradorPDF
from dominio.servicos_clinicos import GeradorRelatorioClinico
from main import AplicacaoPeriodTracking

HOJE = date(2026, 5, 31)


@pytest.fixture
def app():
    aplicacao = AplicacaoPeriodTracking(":memory:", hoje=lambda: HOJE)
    yield aplicacao
    aplicacao.fechar()


@pytest.fixture
def ctrl(app):
    return app.ctrlSintomas


def registar(ctrl, dia, sintomas=None, notas="", **extra):
    ctrl.obterDadosParaData(dia)
    return ctrl.submeterRegistoDiario(dia, sintomas or {}, notas, **extra)


def esperarEstado(ctrl, estado, limite=3.0):
    fim = relogio.monotonic() + limite
    while ctrl.estado != estado and relogio.monotonic() < fim:
        relogio.sleep(0.01)
    assert ctrl.estado == estado


# --- Transição de estados: caminhos válidos ---


def test_sessao_pausada_expira_e_descarta_rascunho(ctrl):
    assert ctrl.estado == "SemSessao"
    ctrl.obterDadosParaData(HOJE)
    assert ctrl.estado == "EmRegisto"
    ctrl.atualizarRascunho({"HUMOR": "Severo"}, "privado")
    ctrl.pausarSessaoTemporaria(0.2)
    assert ctrl.estado == "Pausado"
    esperarEstado(ctrl, "Expirado")
    assert ctrl._rascunhoAtual is None

    dados = ctrl.obterDadosParaData(HOJE)
    assert ctrl.estado == "EmRegisto"
    assert dados["notas"] == ""
    assert all(s["intensidade"] is None for s in dados["sintomas"])


def test_sessao_submetida(ctrl):
    registar(ctrl, HOJE)
    assert ctrl.estado == "Submetido"
    assert ctrl._rascunhoAtual is None


def test_retomar_preserva_rascunho_e_cancela_timeout(ctrl):
    ctrl.obterDadosParaData(HOJE)
    ctrl.atualizarRascunho({"HUMOR": "Ligeiro"}, "nota", medicacao="Ibuprofeno")
    ctrl.pausarSessaoTemporaria(0.2)
    dados = ctrl.retomarSessao()
    relogio.sleep(0.4)
    assert ctrl.estado == "EmRegisto"
    assert (dados["notas"], dados["medicacao"]) == ("nota", "Ibuprofeno")
    assert {s["codigo"]: s["intensidade"] for s in dados["sintomas"]}["HUMOR"] == "Ligeiro"


def test_timer_ultrapassado_nao_descarta_sessao_retomada(ctrl):
    """Simula um Timer que disparou mas só obteve o lock depois de retomar."""
    ctrl.obterDadosParaData(HOJE)
    ctrl.pausarSessaoTemporaria(60)
    ctrl.retomarSessao()
    ctrl._descartarSessaoExpirada()
    assert ctrl.estado == "EmRegisto"


def test_reabrir_a_mesma_data_em_pausa_retoma(ctrl):
    ctrl.obterDadosParaData(HOJE)
    ctrl.atualizarRascunho({}, "por terminar")
    ctrl.pausarSessaoTemporaria(60)
    assert ctrl.obterDadosParaData(HOJE)["notas"] == "por terminar"
    assert ctrl.estado == "EmRegisto"


def test_abrir_outra_data_em_pausa_cancela_o_timer(ctrl):
    ctrl.obterDadosParaData(HOJE)
    ctrl.pausarSessaoTemporaria(0.2)
    ontem = HOJE - timedelta(days=1)
    assert ctrl.obterDadosParaData(ontem)["data"] == ontem.isoformat()
    relogio.sleep(0.4)
    assert ctrl.estado == "EmRegisto"


# --- Transição de estados: caminhos inválidos ---


def colocarEm(ctrl, estado):
    if estado == "SemSessao":
        return
    ctrl.obterDadosParaData(HOJE)
    if estado == "Pausado":
        ctrl.pausarSessaoTemporaria(60)
    elif estado == "Expirado":
        ctrl.pausarSessaoTemporaria(0.01)
        esperarEstado(ctrl, "Expirado")
    elif estado == "Submetido":
        ctrl.submeterRegistoDiario(HOJE, {}, "")


OPERACOES = {
    "atualizar": lambda c: c.atualizarRascunho({}, ""),
    "submeter": lambda c: c.submeterRegistoDiario(HOJE, {}, ""),
    "pausar": lambda c: c.pausarSessaoTemporaria(60),
    "retomar": lambda c: c.retomarSessao(),
}
INVALIDAS = [
    (estado, operacao)
    for estado in ("SemSessao", "Pausado", "Expirado", "Submetido")
    for operacao in OPERACOES
    if (estado, operacao) != ("Pausado", "retomar")
] + [("EmRegisto", "retomar")]


@pytest.mark.parametrize("estado, operacao", INVALIDAS)
def test_transicoes_invalidas_mantem_o_estado(ctrl, estado, operacao):
    colocarEm(ctrl, estado)
    with pytest.raises(ErroSessao):
        OPERACOES[operacao](ctrl)
    assert ctrl.estado == estado


@pytest.mark.parametrize("segundos", [0, -1])
def test_pausa_rejeita_timeout_invalido(ctrl, segundos):
    ctrl.obterDadosParaData(HOJE)
    with pytest.raises(ValueError):
        ctrl.pausarSessaoTemporaria(segundos)
    assert ctrl.estado == "EmRegisto"


# --- CU02: registo diário ---


def test_data_por_omissao_e_hoje(ctrl):
    assert ctrl.obterDadosParaData()["data"] == HOJE.isoformat()


def test_data_futura_rejeitada(ctrl):
    with pytest.raises(ValueError):
        ctrl.obterDadosParaData(HOJE + timedelta(days=1))
    assert ctrl.estado == "SemSessao"


def test_mudar_de_fase_filtra_sintomas(ctrl):
    dados = ctrl.obterDadosParaData(HOJE)
    assert [s["codigo"] for s in dados["sintomas"]] == [
        "CORRIMENTO", "ENERGIA", "DIGESTAO", "HUMOR",
    ]
    dados = ctrl.atualizarRascunho({}, "", emFaseMenstrual=True)
    # em período, os sintomas base continuam disponíveis, depois de fluxo e cólicas
    assert [s["codigo"] for s in dados["sintomas"]] == [
        "FLUXO", "COLICAS", "CORRIMENTO", "ENERGIA", "DIGESTAO", "HUMOR",
    ]
    dados = ctrl.atualizarRascunho({}, "", emFaseMenstrual=False)
    assert "FLUXO" not in [s["codigo"] for s in dados["sintomas"]]


def test_sintomas_base_aceites_durante_o_periodo(ctrl):
    registar(ctrl, HOJE, {"FLUXO": "Ligeiro", "HUMOR": "Moderado"}, emFaseMenstrual=True)
    sintomas = ctrl.obterDadosParaData(HOJE)["sintomas"]
    assert {s["codigo"]: s["intensidade"] for s in sintomas if s["intensidade"]} == {
        "FLUXO": "Ligeiro", "HUMOR": "Moderado",
    }


def test_cu02_persiste_tria_e_recalcula(app, ctrl):
    registar(ctrl, HOJE - timedelta(days=28), emFaseMenstrual=True)
    resultado = registar(
        ctrl, HOJE, {"COLICAS": "Severo", "FLUXO": "Moderado"}, "Dor forte",
        medicacao="Ibuprofeno", emFaseMenstrual=True,
    )

    assert resultado["data"] == "2026-05-31"
    assert resultado["alerta"]["sintomas"] == ["Cólicas"]
    assert resultado["alerta"]["advertenciaClinica"] == ADVERTENCIA_CLINICA
    assert resultado["previsao"]["duracaoMediaCiclo"] == 28
    assert resultado["previsao"]["baseadaEmHistorico"] is True
    assert resultado["previsao"]["proximaMenstruacao"] == "2026-06-28"
    json.dumps(resultado)  # tem de ser serializável para a API web

    dados = ctrl.obterDadosParaData(HOJE)
    assert dados["emFaseMenstrual"] is True
    assert {s["codigo"]: s["intensidade"] for s in dados["sintomas"] if s["intensidade"]} == {
        "FLUXO": "Moderado", "COLICAS": "Severo",
    }
    assert (dados["notas"], dados["medicacao"]) == ("Dor forte", "Ibuprofeno")


def test_cu02_sem_alerta_nem_previsao(ctrl):
    resultado = registar(ctrl, HOJE, {"HUMOR": "Ligeiro"})
    assert resultado["alerta"] is None
    assert resultado["previsao"]["proximaMenstruacao"] is None


@pytest.mark.parametrize(
    "sintomas",
    [{"HUMOR": "Extremo"}, {"COLICAS": "Ligeiro"}, {"NAO_EXISTE": "Ligeiro"}],
    ids=["fora_da_escala", "fase_errada", "desconhecido"],
)
def test_submissao_invalida_mantem_sessao_e_nao_persiste(app, ctrl, sintomas):
    ctrl.obterDadosParaData(HOJE)
    with pytest.raises(ValueError):
        ctrl.submeterRegistoDiario(HOJE, sintomas, "")
    assert ctrl.estado == "EmRegisto"
    assert ctrl._registos.obterRegisto(HOJE) is None


def test_submissao_para_data_diferente_da_sessao_rejeitada(ctrl):
    ctrl.obterDadosParaData(HOJE)
    with pytest.raises(ValueError):
        ctrl.submeterRegistoDiario(HOJE - timedelta(days=1), {}, "")
    assert ctrl.estado == "EmRegisto"


def test_falha_de_persistencia_permite_nova_tentativa(ctrl, monkeypatch):
    ctrl.obterDadosParaData(HOJE)
    with monkeypatch.context() as m:
        m.setattr(ctrl._registos, "guardarRegisto", lambda registo: False)
        with pytest.raises(RuntimeError):
            ctrl.submeterRegistoDiario(HOJE, {"HUMOR": "Ligeiro"}, "")
    assert ctrl.estado == "EmRegisto"
    ctrl.submeterRegistoDiario(HOJE, {"HUMOR": "Ligeiro"}, "")
    assert ctrl.estado == "Submetido"


def test_editar_registo_mantem_sintoma_desativado(ctrl):
    registar(ctrl, HOJE, {"HUMOR": "Ligeiro"})
    humor = ctrl._catalogos.obterSintoma("HUMOR")
    humor.ativo = False
    ctrl._catalogos.guardarSintoma(humor)
    registar(ctrl, HOJE, {"HUMOR": "Moderado"})
    assert ctrl._registos.obterRegisto(HOJE).sintomas[0].intensidade == "Moderado"
    with pytest.raises(ValueError):
        registar(ctrl, HOJE - timedelta(days=1), {"HUMOR": "Ligeiro"})


# --- Perfil ---


def test_perfil_persiste_entre_arranques(tmp_path):
    caminho = str(tmp_path / "bd.sqlite")
    app = AplicacaoPeriodTracking(caminho, hoje=lambda: HOJE)
    assert app.ctrlPerfil.obterPerfil() is None
    criado = app.ctrlPerfil.criarPerfil(" Ana ", date(2000, 1, 1), date(2026, 5, 10))
    app.ctrlPerfil.definirPreferenciasVoz(True, "Voz")
    app.fechar()

    app = AplicacaoPeriodTracking(caminho, hoje=lambda: HOJE)
    try:
        lido = app.ctrlPerfil.obterPerfil()
        assert (lido.id, lido.primeiroNome, lido.regiao) == (criado.id, "Ana", None)
        assert (lido.permissaoVoz, lido.canalDefault) == (True, "Voz")
        assert lido.obterDadosAnonimizados(3) == []
        # sem registos menstruais, a previsão parte da data de referência
        previsao = app.ctrlPrevisoes.obterPrevisao()
        assert previsao.proximaMenstruacao == date(2026, 6, 7)
        assert previsao.baseadaEmHistorico is False
    finally:
        app.fechar()


@pytest.mark.parametrize(
    "argumentos",
    [
        ("  ", date(2000, 1, 1)),
        ("Ana", HOJE),
        ("Ana", date(2000, 1, 1), HOJE + timedelta(days=1)),
        ("Ana", date(2000, 1, 1), date(1999, 1, 1)),
    ],
    ids=["sem_nome", "nascimento_hoje", "referencia_futura", "referencia_antiga"],
)
def test_perfil_invalido_nao_e_criado(app, argumentos):
    with pytest.raises(ValueError):
        app.ctrlPerfil.criarPerfil(*argumentos)
    assert app.ctrlPerfil.obterPerfil() is None


def test_perfil_existente_nao_e_substituido(app):
    app.ctrlPerfil.criarPerfil("Ana", date(2000, 1, 1))
    with pytest.raises(ValueError):
        app.ctrlPerfil.criarPerfil("Rita", date(2001, 1, 1))
    assert app.ctrlPerfil.obterPerfil().primeiroNome == "Ana"


@pytest.mark.parametrize("permissao, canal", [(False, "Voz"), (True, "Telepatia")])
def test_preferencias_de_voz_invalidas(app, permissao, canal):
    app.ctrlPerfil.criarPerfil("Ana", date(2000, 1, 1))
    with pytest.raises(ValueError):
        app.ctrlPerfil.definirPreferenciasVoz(permissao, canal)


def test_alterar_perfil_inexistente_rejeitado(app):
    with pytest.raises(ValueError):
        app.ctrlPerfil.definirRegiao("Norte", True)


# --- CU05: recomendações e consentimento da região ---


def test_regiao_exige_consentimento_e_filtra_profissionais(app):
    app.ctrlPerfil.criarPerfil("Ana", date(2000, 1, 1))
    assert app.ctrlRecomendacoes.necessitaRegiao() is True
    genericas = app.ctrlRecomendacoes.obterRecomendacoes("Cólicas")
    assert [r.profissional for r in genericas] == [None]

    with pytest.raises(PermissionError):
        app.ctrlPerfil.definirRegiao("Norte", False)
    assert app.ctrlPerfil.obterPerfil().regiao is None

    app.ctrlPerfil.definirRegiao("Norte", True)
    assert app.ctrlRecomendacoes.necessitaRegiao() is False
    locais = app.ctrlRecomendacoes.obterRecomendacoes("Cólicas")
    assert [r.profissional.numCedula for r in locais] == ["DEMO-001"]
    assert locais[0].advertenciaClinica == ADVERTENCIA_CLINICA

    app.ctrlPerfil.revogarRegiao()
    assert app.ctrlRecomendacoes.necessitaRegiao() is True


# --- Lembretes (R7) ---


def test_lembrete_sobrevive_a_edicao_do_registo(app, ctrl):
    lembrete = Lembrete("Medicação", time(8, 0), "Diária", "Tomar")
    with pytest.raises(ValueError):
        app.ctrlLembretes.adicionarLembrete(HOJE, lembrete)
    registar(ctrl, HOJE)

    ctrl.obterDadosParaData(HOJE)  # sessão aberta antes de o lembrete existir
    app.ctrlLembretes.adicionarLembrete(HOJE, lembrete)
    ctrl.submeterRegistoDiario(HOJE, {"HUMOR": "Ligeiro"}, "editado")
    assert app.ctrlLembretes.obterLembretesAtivos() == [lembrete]


@pytest.mark.parametrize(
    "diasAteProxima, avisa", [(4, False), (3, True), (0, True), (-1, False)]
)
def test_lembrete_de_aproximacao_do_ciclo(app, ctrl, diasAteProxima, avisa):
    inicio = HOJE + timedelta(days=diasAteProxima - 28)
    registar(ctrl, inicio, emFaseMenstrual=True)
    tipos = [m.tipo for m in app.ctrlLembretes.obterLembretesAtivos()]
    assert tipos == (["Aproximação do ciclo"] if avisa else [])


# --- CU06: relatórios ---


@pytest.mark.parametrize("meses", [3, 6, 9, 12])
def test_cu06_gera_pdf_real(app, ctrl, tmp_path, meses):
    app.ctrlPerfil.criarPerfil("Ana", date(2000, 1, 1))
    registar(ctrl, HOJE, {"HUMOR": "Severo"}, "nota")
    destino = tmp_path / f"relatorio_{meses}.pdf"
    caminho = app.ctrlRelatorios.solicitarRelatorio(
        app.ctrlPerfil.obterPerfil(), meses, str(destino)
    )
    assert caminho == str(destino)
    assert destino.read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize("meses", [0, 5, 13])
def test_cu06_rejeita_janela_invalida_sem_criar_ficheiro(app, tmp_path, meses):
    app.ctrlPerfil.criarPerfil("Ana", date(2000, 1, 1))
    destino = tmp_path / "relatorio.pdf"
    with pytest.raises(ValueError):
        app.ctrlRelatorios.solicitarRelatorio(
            app.ctrlPerfil.obterPerfil(), meses, str(destino)
        )
    assert not destino.exists()


class GeradorPDFStub(IGeradorPDF):
    def exportarPDF(self, relatorio, destino):
        self.relatorio = relatorio
        return destino


def test_cu06_entrega_ao_gerador_o_relatorio_compilado(app, ctrl):
    app.ctrlPerfil.criarPerfil("Ana", date(2000, 1, 1))
    registar(ctrl, HOJE, {"HUMOR": "Severo"})
    stub = GeradorPDFStub()
    controlador = ControladorRelatorios(GeradorRelatorioClinico(), stub)
    perfil = app.ctrlPerfil.obterPerfil()
    assert controlador.solicitarRelatorio(perfil, 6, "x.pdf") == "x.pdf"
    assert stub.relatorio.periodoMeses == 6
    assert stub.relatorio.anomalias == [(HOJE, "Alterações de humor", "Severo")]


# --- Arquitetura e stubs ---


def test_admin_e_stub_explicito():
    with pytest.raises(NotImplementedError):
        ControladorAdmin().gerirSintoma(None)
    with pytest.raises(NotImplementedError):
        ControladorAdmin().gerirProfissional(None)


def test_controlo_depende_apenas_de_dominio():
    proibidos = {"ui_web", "dados", "flask", "sqlite3", "fpdf", "main"}
    ficheiros = list((Path(__file__).parent.parent / "controlo").glob("*.py"))
    assert ficheiros
    for ficheiro in ficheiros:
        for no in ast.walk(ast.parse(ficheiro.read_text(encoding="utf-8"))):
            nomes = []
            if isinstance(no, ast.Import):
                nomes = [a.name for a in no.names]
            elif isinstance(no, ast.ImportFrom):
                nomes = [no.module or ""]
            assert not proibidos & {n.split(".")[0] for n in nomes}, ficheiro.name
