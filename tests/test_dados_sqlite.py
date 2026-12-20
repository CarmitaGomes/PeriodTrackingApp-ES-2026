"""Testes de persistência (CRUD) em SQLite e adaptadores externos."""

import sqlite3
from datetime import date, datetime, time, timedelta

import pytest

from dados.adaptadores_externos import AdaptadorRelatorioPDF, ClienteSincronizacaoE2EE
from dados.contexto_db import ContextoBaseDadosLocal
from dados.repositorios_sqlite import (
    RepositorioCatalogosSQLite,
    RepositorioPerfilSQLite,
    RepositorioRegistosSQLite,
)
from dominio.entidades import (
    Lembrete,
    NotaClinica,
    ProfissionalSaude,
    RegistoDiario,
    RegistoSintoma,
    SintomaBase,
    Utilizadora,
)
from dominio.servicos_clinicos import GeradorRelatorioClinico

HOJE = date(2026, 5, 31)


@pytest.fixture
def contexto():
    ctx = ContextoBaseDadosLocal(":memory:")
    yield ctx
    ctx.fechar()


@pytest.fixture
def registos(contexto):
    return RepositorioRegistosSQLite(contexto, hoje=lambda: HOJE)


@pytest.fixture
def catalogos(contexto):
    return RepositorioCatalogosSQLite(contexto)


@pytest.fixture
def completo(catalogos):
    return RegistoDiario(
        HOJE,
        True,
        [
            RegistoSintoma(catalogos.obterSintoma("COLICAS"), "Severo"),
            RegistoSintoma(catalogos.obterSintoma("FLUXO"), "Ligeiro"),
        ],
        NotaClinica(
            "Dormi mal",
            "Ibuprofeno",
            [Lembrete("Medicação", time(8, 30), "Diária", "Tomar ibuprofeno")],
        ),
    )


def contar(contexto, tabela):
    with contexto.transacao() as con:
        return con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


# --- Seed ---


def test_seed_sintomas_por_fase(catalogos):
    assert [s.codigo for s in catalogos.obterSintomasAtivos(True)] == ["FLUXO", "COLICAS"]
    assert [s.codigo for s in catalogos.obterSintomasAtivos(False)] == [
        "CORRIMENTO", "ENERGIA", "DIGESTAO", "HUMOR",
    ]


def test_seed_profissionais_em_regioes_distintas(catalogos):
    profissionais = catalogos.obterProfissionais()
    assert 3 <= len(profissionais) <= 5
    assert {p.regiao for p in profissionais} == {
        "Norte", "Centro", "Lisboa", "Alentejo", "Algarve",
    }


def test_reabrir_ficheiro_preserva_dados_e_nao_repete_seed(tmp_path):
    caminho = str(tmp_path / "bd.sqlite")
    ctx = ContextoBaseDadosLocal(caminho)
    RepositorioCatalogosSQLite(ctx).eliminarSintoma("HUMOR")
    RepositorioRegistosSQLite(ctx).guardarRegisto(RegistoDiario(HOJE, True))
    ctx.fechar()

    ctx = ContextoBaseDadosLocal(caminho)
    try:
        assert contar(ctx, "sintoma_base") == 5
        assert contar(ctx, "profissional_saude") == 5
        lido = RepositorioRegistosSQLite(ctx).obterRegisto(HOJE)
        assert lido == RegistoDiario(HOJE, True)
    finally:
        ctx.fechar()


# --- CRUD de registos ---


def test_criar_e_ler_registo_completo(registos, completo):
    assert registos.guardarRegisto(completo) is True
    assert registos.obterRegisto(HOJE) == completo


def test_ler_registo_inexistente(registos):
    assert registos.obterRegisto(HOJE) is None


def test_atualizar_substitui_registo_do_dia(registos, completo, contexto):
    registos.guardarRegisto(completo)
    novo = RegistoDiario(HOJE, False)
    assert registos.guardarRegisto(novo) is True
    assert registos.obterRegisto(HOJE) == novo
    assert contar(contexto, "registo_diario") == 1
    assert contar(contexto, "registo_sintoma") == 0
    assert contar(contexto, "lembrete") == 0


def test_eliminar_registo_em_cascata(registos, completo, contexto):
    registos.guardarRegisto(completo)
    assert registos.eliminarRegisto(HOJE) is True
    assert registos.eliminarRegisto(HOJE) is False
    for tabela in ("registo_diario", "registo_sintoma", "nota_clinica", "lembrete"):
        assert contar(contexto, tabela) == 0


# --- Lembretes: edição e migração ---


def test_atualizar_lembrete_preserva_criado_em_mesmo_que_venha_alterado(registos, completo):
    criado = datetime(2026, 5, 31, 8, 0)
    completo.nota.lembretes[0].criadoEm = criado
    registos.guardarRegisto(completo)
    guardado = registos.obterRegisto(HOJE).nota.lembretes[0]
    assert (guardado.criadoEm, guardado.editadoEm) == (criado, None)

    editado = datetime(2026, 6, 2, 10, 30)
    novo = Lembrete(
        "Hidratação", time(9, 0), "Semanal", "Água", False,
        id=guardado.id, criadoEm=datetime(1999, 1, 1), editadoEm=editado,
    )
    assert registos.atualizarLembrete(novo) is True
    lido = registos.obterRegisto(HOJE).nota.lembretes[0]
    assert lido == novo
    assert (lido.id, lido.criadoEm, lido.editadoEm) == (guardado.id, criado, editado)


def test_atualizar_lembrete_inexistente(registos):
    lembrete = Lembrete("Hidratação", time(9, 0), "Diária", "Água", id=99)
    assert registos.atualizarLembrete(lembrete) is False


def test_migracao_acrescenta_datas_e_preserva_lembretes(tmp_path):
    caminho = str(tmp_path / "antiga.sqlite")
    ContextoBaseDadosLocal(caminho).fechar()
    con = sqlite3.connect(caminho)
    con.executescript("""
        DROP TABLE lembrete;
        CREATE TABLE lembrete (
            id INTEGER PRIMARY KEY, data_nota TEXT NOT NULL, tipo TEXT NOT NULL,
            horario TEXT NOT NULL, frequencia TEXT NOT NULL, mensagem TEXT NOT NULL,
            ativo INTEGER NOT NULL
        );
        INSERT INTO registo_diario VALUES ('2026-05-31', 0);
        INSERT INTO nota_clinica VALUES ('2026-05-31', '', '');
        INSERT INTO lembrete VALUES
            (7, '2026-05-31', 'Hidratação', '14:43:00', 'Diária', 'Beba água', 1);
    """)
    con.close()

    for _ in range(2):  # a segunda abertura não pode falhar nem repetir a migração
        ctx = ContextoBaseDadosLocal(caminho)
        try:
            lido = RepositorioRegistosSQLite(ctx).obterRegisto(HOJE).nota.lembretes[0]
        finally:
            ctx.fechar()
        assert lido == Lembrete("Hidratação", time(14, 43), "Diária", "Beba água")
        # sem data original, assume-se a do registo associado
        assert (lido.id, lido.criadoEm, lido.editadoEm) == (7, datetime(2026, 5, 31), None)


def test_falha_ao_guardar_preserva_registo_anterior(registos, completo):
    registos.guardarRegisto(completo)
    desconhecido = SintomaBase("NAO_EXISTE", "?", "?", "Menstrual", "Severo")
    invalido = RegistoDiario(HOJE, False, [RegistoSintoma(desconhecido, "Ligeiro")])
    assert registos.guardarRegisto(invalido) is False
    assert registos.obterRegisto(HOJE) == completo


def test_base_de_dados_rejeita_intensidade_fora_da_escala(registos, contexto):
    registos.guardarRegisto(RegistoDiario(HOJE, True))
    with pytest.raises(sqlite3.IntegrityError):
        with contexto.transacao() as con:
            con.execute(
                "INSERT INTO registo_sintoma VALUES (?, 'COLICAS', 'Extremo', 0)",
                (HOJE.isoformat(),),
            )


def test_texto_com_sql_e_guardado_literalmente(registos):
    texto = "'); DROP TABLE registo_diario; --"
    registos.guardarRegisto(RegistoDiario(HOJE, True, nota=NotaClinica(texto)))
    assert registos.obterRegisto(HOJE).nota.textoLivre == texto


# --- Histórico e ciclo atual ---


def test_historico_respeita_limites_e_ordem(registos):
    # 31/05 menos 3 meses = 28/02 (fim de mês ajustado)
    dias = [HOJE + timedelta(days=1), HOJE, date(2026, 2, 28), date(2026, 2, 27)]
    for dia in dias:
        registos.guardarRegisto(RegistoDiario(dia, False))
    assert [r.data for r in registos.obterHistorico(3)] == [date(2026, 2, 28), HOJE]


def test_historico_atravessa_o_ano(registos):
    registos.guardarRegisto(RegistoDiario(date(2025, 5, 31), False))
    assert len(registos.obterHistorico(12)) == 1
    assert registos.obterHistorico(9) == []


@pytest.mark.parametrize("meses", [0, -1])
def test_historico_rejeita_meses_invalidos(registos, meses):
    with pytest.raises(ValueError):
        registos.obterHistorico(meses)


def test_ciclo_atual_comeca_na_ultima_menstruacao(registos):
    inicio = HOJE - timedelta(days=10)
    for dia, menstrual in [
        (inicio - timedelta(days=28), True),
        (inicio - timedelta(days=1), False),
        (inicio, True),
        (inicio + timedelta(days=1), True),
        (HOJE, False),
    ]:
        registos.guardarRegisto(RegistoDiario(dia, menstrual))
    assert [r.data for r in registos.obterRegistosCicloAtual()] == [
        inicio, inicio + timedelta(days=1), HOJE,
    ]


def test_ciclo_atual_sem_menstruacao_recente_limita_a_45_dias(registos):
    registos.guardarRegisto(RegistoDiario(HOJE - timedelta(days=100), True))
    registos.guardarRegisto(RegistoDiario(HOJE - timedelta(days=46), False))
    registos.guardarRegisto(RegistoDiario(HOJE - timedelta(days=45), False))
    assert [r.data for r in registos.obterRegistosCicloAtual()] == [
        HOJE - timedelta(days=45)
    ]


def test_ciclo_atual_vazio(registos):
    assert registos.obterRegistosCicloAtual() == []


# --- CRUD de catálogos ---


def test_crud_sintoma(catalogos):
    sintoma = SintomaBase("ACNE", "Acne", "Pele", "Intermenstrual", "Severo")
    catalogos.guardarSintoma(sintoma)
    assert catalogos.obterSintoma("ACNE") == sintoma
    assert sintoma in catalogos.obterSintomasAtivos(False)
    assert sintoma not in catalogos.obterSintomasAtivos(True)

    sintoma.designacao, sintoma.ativo = "Acne facial", False
    catalogos.guardarSintoma(sintoma)
    assert catalogos.obterSintoma("ACNE") == sintoma
    assert sintoma not in catalogos.obterSintomasAtivos(False)

    assert catalogos.eliminarSintoma("ACNE") is True
    assert catalogos.eliminarSintoma("ACNE") is False
    assert catalogos.obterSintoma("ACNE") is None


def test_sintoma_em_uso_pode_ser_desativado_mas_nao_eliminado(
    catalogos, registos, completo
):
    registos.guardarRegisto(completo)
    with pytest.raises(ValueError):
        catalogos.eliminarSintoma("COLICAS")
    colicas = catalogos.obterSintoma("COLICAS")
    colicas.ativo = False
    catalogos.guardarSintoma(colicas)
    assert [s.codigo for s in catalogos.obterSintomasAtivos(True)] == ["FLUXO"]
    assert len(registos.obterRegisto(HOJE).sintomas) == 2


def test_crud_profissional(catalogos):
    p = ProfissionalSaude(
        "DEMO-999", "Dra. Teste", "Ginecologia", "Clínica Demo", "t@example.com", "Norte"
    )
    catalogos.guardarProfissional(p)
    assert p in catalogos.obterProfissionais()
    p.regiao = "Centro"
    catalogos.guardarProfissional(p)
    assert [x for x in catalogos.obterProfissionais() if x.numCedula == "DEMO-999"] == [p]
    assert catalogos.eliminarProfissional("DEMO-999") is True
    assert catalogos.eliminarProfissional("DEMO-999") is False


# --- Perfil ---


def test_perfil_inexistente(contexto):
    assert RepositorioPerfilSQLite(contexto).obterPerfil() is None


def test_criar_e_atualizar_perfil_unico(contexto):
    repositorio = RepositorioPerfilSQLite(contexto)
    pessoa = Utilizadora("Ana", date(2000, 1, 1))
    assert repositorio.guardarPerfil(pessoa) is True
    assert repositorio.obterPerfil() == pessoa

    pessoa.regiao = "Norte"
    pessoa.dataReferenciaCiclo = date(2026, 5, 1)
    pessoa.permissaoVoz, pessoa.canalDefault = True, "Voz"
    assert repositorio.guardarPerfil(pessoa) is True
    assert repositorio.obterPerfil() == pessoa
    assert contar(contexto, "utilizadora") == 1


def test_falha_ao_guardar_perfil_preserva_o_anterior(contexto):
    repositorio = RepositorioPerfilSQLite(contexto)
    repositorio.guardarPerfil(Utilizadora("Ana", date(2000, 1, 1)))
    assert repositorio.guardarPerfil(Utilizadora(None, date(2000, 1, 1))) is False
    assert repositorio.obterPerfil().primeiroNome == "Ana"


# --- Adaptadores externos ---


def test_pdf_real_a_partir_do_sqlite(registos, completo, tmp_path):
    completo.nota.textoLivre = "Cólicas — muito fortes 😀 “hoje”"
    registos.guardarRegisto(completo)
    pessoa = Utilizadora("Ana", date(2000, 1, 1), repositorioRegistos=registos)
    relatorio = GeradorRelatorioClinico().compilarRelatorio(pessoa, 3)
    destino = tmp_path / "sub" / "relatorio.pdf"

    assert AdaptadorRelatorioPDF().exportarPDF(relatorio, str(destino)) == str(destino)
    assert destino.read_bytes().startswith(b"%PDF")
    assert relatorio.caminhoFicheiro == str(destino)


def test_pdf_de_relatorio_vazio(registos, tmp_path):
    pessoa = Utilizadora("Ana", date(2000, 1, 1), repositorioRegistos=registos)
    relatorio = GeradorRelatorioClinico().compilarRelatorio(pessoa, 12)
    destino = tmp_path / "vazio.pdf"
    AdaptadorRelatorioPDF().exportarPDF(relatorio, str(destino))
    assert destino.read_bytes().startswith(b"%PDF")


def test_sincronizacao_stub_nunca_reporta_sucesso():
    assert ClienteSincronizacaoE2EE().sincronizar([]) is False
