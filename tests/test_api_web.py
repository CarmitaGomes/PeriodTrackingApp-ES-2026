"""Testes de sistema sobre a API Flask: válidos, negativos, R11 e PDF real."""

import re
import time as relogio
from datetime import date, datetime, timedelta

import pytest

from dominio.entidades import ADVERTENCIA_CLINICA
from main import AplicacaoPeriodTracking

HOJE = date(2026, 5, 31)
HOJE_ISO = HOJE.isoformat()
PERFIL = {"primeiroNome": "Zulmira", "dataNascimento": "1991-07-23"}


@pytest.fixture
def app():
    aplicacao = AplicacaoPeriodTracking(
        ":memory:", hoje=lambda: HOJE, agora=lambda: datetime(2026, 5, 31, 10, 0)
    )
    yield aplicacao
    aplicacao.fechar()


@pytest.fixture
def semPerfil(app):
    return app.servidor.test_client()


@pytest.fixture
def web(semPerfil):
    assert semPerfil.post("/api/perfil", json=PERFIL).status_code == 201
    return semPerfil


def payload(**campos):
    return {"data": HOJE_ISO, "sintomas": {}, "notas": ""} | campos


def submeter(web, **campos):
    dados = payload(**campos)
    assert web.post("/api/registo/abrir", json={"data": dados["data"]}).status_code == 200
    return web.post("/api/registo", json=dados)


# --- Páginas ---


def test_primeiro_arranque_pede_perfil_mas_nunca_a_regiao(semPerfil):
    assert semPerfil.get("/").location == "/ciclo"
    html = semPerfil.get("/registo").text
    assert 'id="form-perfil"' in html
    assert "região" not in html.lower()
    for pagina in ("/ciclo", "/calendario", "/relatorio"):
        assert semPerfil.get(pagina).location == "/registo"


def test_criar_conta_tem_campos_etiquetados_e_voz_disponivel(semPerfil):
    html = semPerfil.get("/registo").text
    for nome, etiqueta in (
        ("primeiroNome", "Nome"),
        ("dataNascimento", "Data de nascimento"),
        ("dataReferenciaCiclo", "Última menstruação"),
    ):
        assert f'<label for="{nome}">{etiqueta}</label>' in html
        assert f'id="{nome}" name="{nome}"' in html
    # a voz pode ser ativada já, mas o cliente sabe que ainda não há perfil
    assert 'data-tem-perfil="false"' in html
    assert "Ativar modo de voz" in html
    assert 'name="vozAtiva" value="false"' in html


def test_paginas_nao_dependem_de_recursos_externos(semPerfil):
    paginas = [semPerfil.get("/registo").text]
    assert semPerfil.post("/api/perfil", json=PERFIL).status_code == 201
    paginas += [semPerfil.get(p).text for p in ("/ciclo", "/registo", "/calendario")]
    for html in paginas:
        assert "<svg" in html
        assert "http://" not in html and "https://" not in html


def test_preferencia_de_voz_enviada_apos_criar_perfil(semPerfil):
    assert semPerfil.post("/api/perfil", json=PERFIL).status_code == 201
    assert semPerfil.put("/api/perfil/voz", json={"ativa": True}).status_code == 200
    html = semPerfil.get("/registo").text
    assert 'data-tem-perfil="true"' in html
    assert 'data-voz-ativa="true"' in html
    assert "Modo de voz ativo" in html


@pytest.mark.parametrize("pagina", ["/ciclo", "/registo", "/calendario", "/relatorio", "/admin"])
def test_paginas_tem_botao_de_silenciar_e_advertencia(web, pagina):
    resposta = web.get(pagina)
    assert resposta.status_code == 200
    assert 'id="botao-voz"' in resposta.text
    assert ADVERTENCIA_CLINICA in resposta.text


def test_formulario_assume_hoje_e_avisa_sobre_privacidade(web):
    html = web.get("/registo").text
    assert f'value="{HOJE_ISO}"' in html
    assert 'id="aviso-privacidade"' in html
    assert "evite escrever o seu nome" in html
    assert 'aria-describedby="aviso-privacidade"' in html
    # a região só é pedida na página de recomendação, após um alerta (R10)
    assert 'id="form-regiao"' not in html


@pytest.mark.parametrize(
    "url",
    [
        "/registo?data=ontem",
        "/registo?data=2026-06-01",
        "/calendario?mes=2026-13",
        "/calendario?mes=0001-01",
    ],
)
def test_paginas_rejeitam_parametros_invalidos(web, url):
    assert web.get(url).status_code == 400


def test_calendario_mostra_registos_e_previsao(web):
    submeter(web, data="2026-05-10", emFaseMenstrual=True)
    assert "Menstruação</span>" in web.get("/calendario").text
    assert "Prevista</span>" in web.get("/calendario?mes=2026-06").text


def test_ficheiros_js_servidos_com_tipo_correto(web):
    for nome in (
        "cliente_browser",
        "comum",
        "interpretar_perfil",
        "perfil",
        "registo",
        "interpretar_registo",
        "calendario",
        "ciclo",
        "lembretes",
        "recomendacao",
    ):
        resposta = web.get(f"/static/{nome}.js")
        assert resposta.status_code == 200
        assert resposta.mimetype == "text/javascript"


def test_pedidos_com_host_externo_rejeitados(web):
    assert web.get("/registo", headers={"Host": "exemplo.com"}).status_code == 400


# --- Anel do ciclo ---


def registar_dia(web, diasAtras, **campos):
    data = (HOJE - timedelta(days=diasAtras)).isoformat()
    assert submeter(web, data=data, **campos).status_code == 200


def elementos(html, classe):
    """Atributos dos elementos SVG com a classe indicada, por dia do ciclo."""
    padrao = rf'class="{classe} ?([a-z]*)" data-dia="(\d+)"'
    return {(int(dia), tipo) for tipo, dia in re.findall(padrao, html)}


def test_anel_sem_historico(web):
    html = web.get("/ciclo").text
    assert 'class="arco base"' in html
    assert 'class="marcador"' not in html
    assert "Próxima menstruação" not in html
    assert "31 de maio" in html
    assert elementos(html, "arco fluxo") == set()
    assert elementos(html, "ponto") == {(d, "vazio") for d in range(1, 29)}


def test_anel_no_primeiro_dia_de_menstruacao(web):
    registar_dia(web, 0, emFaseMenstrual=True)
    html = web.get("/ciclo").text
    assert '<text class="numero" y="12">1</text>' in html
    assert (1, "periodo") in elementos(html, "ponto")
    assert "Próxima menstruação<br>28 de junho" in html
    assert elementos(html, "arco fluxo") == {(1, "indefinido")}


def test_anel_mapeia_fluxo_e_sintomas_por_dia(web):
    for diasAtras, fluxo in ((5, "Ligeiro"), (4, "Severo"), (3, "Moderado"), (2, "Ausente")):
        registar_dia(
            web, diasAtras, emFaseMenstrual=True,
            sintomas={"FLUXO": fluxo, "HUMOR": "Ligeiro" if diasAtras == 4 else "Ausente"},
        )
    registar_dia(web, 1, sintomas={"ENERGIA": "Moderado"})
    html = web.get("/ciclo").text
    assert '<text class="numero" y="12">6</text>' in html
    assert elementos(html, "arco fluxo") == {
        (1, "ligeiro"), (2, "severo"), (3, "moderado"), (4, "ausente"),
    }
    pontos = elementos(html, "ponto")
    assert {p for p in pontos if p[1] == "periodo"} == {(d, "periodo") for d in range(1, 5)}
    # "Ausente" não conta como sintoma
    assert {p for p in pontos if p[1] == "sintomas"} == {(2, "sintomas"), (5, "sintomas")}


def test_anel_so_mostra_o_ciclo_atual(web):
    registar_dia(web, 28, emFaseMenstrual=True, sintomas={"FLUXO": "Severo"})
    registar_dia(web, 0, emFaseMenstrual=True, sintomas={"FLUXO": "Ligeiro"})
    assert elementos(web.get("/ciclo").text, "arco fluxo") == {(1, "ligeiro")}


def test_anel_mostra_janela_fertil_estimada(web):
    registar_dia(web, 13, emFaseMenstrual=True)
    html = web.get("/ciclo").text
    assert '<text class="numero" y="12">14</text>' in html
    assert 'class="arco fertil"' in html
    assert "Janela fértil estimada de 27 de maio a 2 de junho" in html


def test_anel_com_menstruacao_atrasada_ou_muito_antiga(web):
    registar_dia(web, 99, emFaseMenstrual=True)
    html = web.get("/ciclo").text
    assert "Menstruação prevista para<br>" in html
    assert '<text class="numero" y="12">100</text>' in html
    assert max(d for d, _ in elementos(html, "ponto")) == 45


# --- CU02: registo ---


def test_submissao_valida_com_alerta(web):
    resposta = submeter(
        web, sintomas={"COLICAS": "Severo"}, notas="Dor", emFaseMenstrual=True
    )
    assert resposta.status_code == 200
    assert resposta.json["alerta"]["sintomas"] == ["Cólicas"]
    assert resposta.json["alerta"]["advertenciaClinica"] == ADVERTENCIA_CLINICA
    assert resposta.json["previsao"]["proximaMenstruacao"] == "2026-06-28"

    dados = web.post("/api/registo/abrir", json={}).json
    assert (dados["data"], dados["notas"]) == (HOJE_ISO, "Dor")


def test_submissao_valida_sem_alerta(web):
    assert submeter(web, sintomas={"HUMOR": "Ligeiro"}).json["alerta"] is None


@pytest.mark.parametrize(
    "campos",
    [
        {"data": None},
        {"data": "31/05/2026"},
        {"data": 20260531},
        {"sintomas": None},
        {"sintomas": ["HUMOR"]},
        {"sintomas": {"HUMOR": 3}},
        {"sintomas": {"HUMOR": "Extremo"}},
        {"sintomas": {"COLICAS": "Ligeiro"}},
        {"notas": 5},
        {"medicacao": []},
        {"emFaseMenstrual": "false"},
    ],
    ids=str,
)
def test_payload_invalido_devolve_400_e_nada_persiste(web, campos):
    web.post("/api/registo/abrir", json={"data": HOJE_ISO})
    resposta = web.post("/api/registo", json=payload(**campos))
    assert resposta.status_code == 400
    assert resposta.json["erro"]
    # a sessão continua aberta: corrigir e voltar a submeter funciona
    assert web.post("/api/registo", json=payload()).status_code == 200


@pytest.mark.parametrize(
    "argumentos",
    [
        {"data": "{mal", "content_type": "application/json"},
        {"data": "texto", "content_type": "text/plain"},
        {"data": ""},
        {"json": ["lista"]},
        {"json": None},
    ],
    ids=["json_truncado", "tipo_errado", "vazio", "lista", "null"],
)
def test_corpo_malformado_devolve_400(web, argumentos):
    for rota in ("/api/registo", "/api/registo/abrir", "/api/perfil"):
        resposta = web.post(rota, **argumentos)
        assert resposta.status_code == 400
        assert resposta.json["erro"]


def test_rota_inexistente_da_api_devolve_json(web):
    resposta = web.get("/api/nao-existe")
    assert resposta.status_code == 404
    assert resposta.json["erro"]


def test_submeter_sem_sessao_devolve_409(web):
    resposta = web.post("/api/registo", json=payload())
    assert resposta.status_code == 409
    assert resposta.json["estado"] == "SemSessao"


def test_pausar_e_retomar_preserva_rascunho(web):
    web.post("/api/registo/abrir", json={"data": HOJE_ISO})
    rascunho = payload(sintomas={"HUMOR": "Moderado"}, notas="a meio")
    assert web.post("/api/registo/pausa", json=rascunho).status_code == 200
    dados = web.post("/api/registo/retoma", json={}).json
    assert dados["notas"] == "a meio"
    assert {s["codigo"]: s["intensidade"] for s in dados["sintomas"]}["HUMOR"] == "Moderado"


def test_rascunho_de_outra_data_nao_contamina_a_sessao(web):
    web.post("/api/registo/abrir", json={"data": HOJE_ISO})
    resposta = web.post(
        "/api/registo/rascunho", json=payload(data="2026-05-30", notas="outro dia")
    )
    assert resposta.status_code == 400
    assert web.post("/api/registo/abrir", json={}).json["notas"] == ""


def test_falha_de_persistencia_devolve_500(app, web, monkeypatch):
    monkeypatch.setattr(app.ctrlSintomas._registos, "guardarRegisto", lambda r: False)
    resposta = submeter(web)
    assert resposta.status_code == 500
    assert resposta.json["erro"]


# --- Voz (R4.2/R4.3) ---


def test_silenciar_voz_nao_perde_o_rascunho(app, web):
    assert web.put("/api/perfil/voz", json={"ativa": True}).status_code == 200
    assert 'data-voz-ativa="true"' in web.get("/registo").text
    web.post("/api/registo/abrir", json={"data": HOJE_ISO})
    web.post("/api/registo/rascunho", json=payload(notas="não perder"))

    assert web.put("/api/perfil/voz", json={"ativa": False}).status_code == 200
    assert 'data-voz-ativa="false"' in web.get("/registo").text
    assert app.ctrlSintomas.estado == "EmRegisto"
    assert app.ctrlSintomas._rascunhoAtual.nota.textoLivre == "não perder"


def test_silenciar_voz_sem_perfil_nao_falha(semPerfil):
    assert semPerfil.put("/api/perfil/voz", json={"ativa": False}).status_code == 200


def test_preferencia_de_voz_invalida(web):
    assert web.put("/api/perfil/voz", json={"ativa": "sim"}).status_code == 400


# --- Perfil, consentimento e recomendações (R10) ---


@pytest.mark.parametrize(
    "campos",
    [
        {"primeiroNome": None},
        {"primeiroNome": "  "},
        {"dataNascimento": "2026-02-30"},
        {"dataReferenciaCiclo": "2027-01-01"},
    ],
    ids=str,
)
def test_perfil_invalido_devolve_400(semPerfil, campos):
    assert semPerfil.post("/api/perfil", json=PERFIL | campos).status_code == 400


def test_segundo_perfil_rejeitado(web):
    assert web.post("/api/perfil", json=PERFIL).status_code == 400


@pytest.mark.parametrize(
    "pedido, codigo",
    [
        ({"regiao": "Norte"}, 403),
        ({"regiao": "Norte", "consentimento": False}, 403),
        ({"regiao": "Norte", "consentimento": "true"}, 400),
        ({"consentimento": True}, 400),
    ],
)
def test_regiao_sem_consentimento_explicito_nao_e_guardada(app, web, pedido, codigo):
    assert web.put("/api/perfil/regiao", json=pedido).status_code == codigo
    assert app.ctrlPerfil.obterPerfil().regiao is None


def criarAlerta(web):
    submeter(web, sintomas={"COLICAS": "Severo"}, emFaseMenstrual=True)


def test_recomendacao_bloqueada_sem_alerta_ativo(web):
    resposta = web.get("/recomendacao")
    assert (resposta.status_code, resposta.location) == (302, "/ciclo?aviso=sem-alerta")
    assert "Não há alertas ativos" in web.get(resposta.location).text
    assert "Não há alertas ativos" not in web.get("/ciclo").text

    criarAlerta(web)
    assert web.get("/recomendacao").status_code == 200
    assert "Não há alertas ativos" not in web.get("/ciclo?aviso=sem-alerta").text

    # corrigir o registo desfaz o alerta e volta a bloquear
    submeter(web, sintomas={"COLICAS": "Ligeiro"}, emFaseMenstrual=True)
    assert web.get("/recomendacao").status_code == 302


def test_recomendacao_sem_perfil_pede_perfil(semPerfil):
    assert semPerfil.get("/recomendacao").location == "/registo"


def test_recomendacao_antes_e_depois_do_consentimento(web):
    criarAlerta(web)
    antes = web.get("/recomendacao").text
    assert "consulta presencial de Ginecologia" in antes
    assert 'id="form-regiao"' in antes
    assert re.search(r'name="consentimento" type="checkbox" required>', antes)
    assert "Autorizar e procurar" in antes
    assert "Exemplo" not in antes and 'id="botao-revogar"' not in antes

    regiao = {"regiao": "Lisboa", "consentimento": True}
    assert web.put("/api/perfil/regiao", json=regiao).status_code == 200
    depois = web.get("/recomendacao").text
    assert "Dra. Exemplo Lisboa" in depois and "lisboa@example.com" in depois
    assert "Exemplo Norte" not in depois
    assert 'id="form-regiao"' not in depois
    assert "Apagar a minha região" in depois

    for html in (antes, depois):
        assert html.count(ADVERTENCIA_CLINICA) == 1

    assert web.delete("/api/perfil/regiao").status_code == 200
    assert 'id="form-regiao"' in web.get("/recomendacao").text


def test_regiao_sem_profissionais_mostra_recomendacao_generica(web):
    criarAlerta(web)
    web.put("/api/perfil/regiao", json={"regiao": "Madeira", "consentimento": True})
    html = web.get("/recomendacao").text
    assert "não temos profissionais registados na região Madeira" in html
    assert "Fale com o seu médico" in html


def test_regiao_pode_ser_apagada_mesmo_sem_alerta_ativo(web):
    assert "Apagar a minha região" not in web.get("/relatorio").text
    web.put("/api/perfil/regiao", json={"regiao": "Norte", "consentimento": True})
    assert web.get("/recomendacao").status_code == 302
    assert "Apagar a minha região" in web.get("/relatorio").text


def test_banner_de_alerta_no_ciclo_mostra_o_motivo(web):
    assert "Alerta sintomas" not in web.get("/ciclo").text
    criarAlerta(web)
    html = web.get("/ciclo").text
    assert 'class="banner sintomas' in html
    assert "Cólicas: intensidade severa no único dia de período registado." in html
    assert 'href="/recomendacao"' in html


def test_alerta_no_ciclo_pode_ser_fechado_e_reaberto(web):
    assert "ciclo.js" not in web.get("/ciclo").text
    criarAlerta(web)
    html = web.get("/ciclo").text
    assert "ciclo.js" in html
    assert 'aria-label="Fechar alerta"' in html
    assert re.search(r'id="botao-reabrir-alerta"[^>]* hidden>', html)
    # fechar é só visual: a recomendação médica continua acessível
    assert web.get("/recomendacao").status_code == 200
    # no resultado do registo, o alerta não se fecha
    assert 'aria-label="Fechar alerta"' not in web.get("/registo").text


# --- Lembretes ---

LEMBRETE = {
    "data": HOJE_ISO, "tipo": "Medicação", "horario": "08:30",
    "frequencia": "Diária", "mensagem": "Tomar <b>vitamina</b>",
}


def test_lembrete_aparece_no_calendario_com_html_escapado(web):
    submeter(web)
    assert web.post("/api/lembretes", json=LEMBRETE).status_code == 201
    html = web.get("/calendario").text
    assert "Tomar &lt;b&gt;vitamina&lt;/b&gt;" in html


@pytest.mark.parametrize(
    "campos",
    [{"tipo": "Outro"}, {"horario": "25:00"}, {"mensagem": " "}, {"data": "2026-01-01"}],
    ids=["tipo", "horario", "mensagem", "dia_sem_registo"],
)
def test_lembrete_invalido_devolve_400(web, campos):
    submeter(web)
    assert web.post("/api/lembretes", json=LEMBRETE | campos).status_code == 400


def test_editar_lembrete_pelo_calendario(web):
    submeter(web)
    web.post("/api/lembretes", json=LEMBRETE)
    idLembrete = re.search(r'data-id="(\d+)"', web.get("/calendario").text)[1]
    novo = {"tipo": "Hidratação", "horario": "14:43", "frequencia": "Semanal",
            "mensagem": "Beber água", "ativo": False}
    assert web.put(f"/api/lembretes/{idLembrete}", json=novo).status_code == 200
    html = web.get("/calendario").text
    assert "Hidratação: Beber água (14:43, Semanal, inativo)" in html
    assert "Criado em 31/05/2026." in html
    assert "Editado em 31/05/2026 às 10:00." in html
    assert web.get("/api/lembretes/hoje").json == {"lembretes": []}


@pytest.mark.parametrize(
    "campos",
    [{"tipo": "Outro"}, {"horario": "25:00"}, {"mensagem": " "}, {"frequencia": "Mensal"},
     {"ativo": "sim"}],
    ids=lambda c: next(iter(c)),
)
def test_editar_lembrete_invalido_devolve_400(web, campos):
    submeter(web)
    web.post("/api/lembretes", json=LEMBRETE)
    assert web.put("/api/lembretes/1", json=LEMBRETE | campos).status_code == 400
    assert "Tomar" in web.get("/calendario").text


def test_editar_lembrete_inexistente_devolve_404(web):
    resposta = web.put("/api/lembretes/99", json=LEMBRETE)
    assert (resposta.status_code, resposta.json["erro"]) == (404, "O lembrete já não existe.")


def test_lembretes_de_hoje_para_o_verificador_do_navegador(web):
    submeter(web, data="2026-05-03", emFaseMenstrual=True)  # previsão: 31 de maio
    submeter(web)
    web.post("/api/lembretes", json=LEMBRETE | {"horario": "14:43", "mensagem": "Tomar"})
    web.post("/api/lembretes", json=LEMBRETE)  # 08:30 já passou: só amanhã
    assert web.get("/api/lembretes/hoje").json["lembretes"] == [
        {"id": 1, "tipo": "Medicação", "horario": "14:43", "mensagem": "Tomar"},
        {"id": None, "tipo": "Aproximação do ciclo", "horario": "09:00",
         "mensagem": "Próxima menstruação estimada para 31/05/2026."},
    ]


@pytest.mark.parametrize("pagina", ["/ciclo", "/registo", "/calendario", "/relatorio"])
def test_verificador_de_lembretes_em_todas_as_paginas(web, pagina):
    html = web.get(pagina).text
    assert "lembretes.js" in html
    for modelo in ("hidratacao", "medicacao", "aproximacao"):
        assert f'<template id="modelo-{modelo}">' in html


def test_verificador_de_lembretes_ausente_sem_perfil(semPerfil):
    assert "lembretes.js" not in semPerfil.get("/registo").text


# --- Relatório PDF (R9) ---


@pytest.mark.parametrize("meses", [3, 6, 9, 12])
def test_descarregar_pdf_real(web, meses):
    submeter(web, sintomas={"HUMOR": "Severo"}, notas="nota")
    resposta = web.get(f"/api/relatorio?periodoMeses={meses}")
    assert resposta.status_code == 200
    assert resposta.mimetype == "application/pdf"
    assert "attachment" in resposta.headers["Content-Disposition"]
    assert resposta.data.startswith(b"%PDF")


@pytest.mark.parametrize("consulta", ["", "?periodoMeses=5", "?periodoMeses=abc"])
def test_relatorio_com_periodo_invalido_devolve_400(web, consulta):
    assert web.get(f"/api/relatorio{consulta}").status_code == 400


def test_relatorio_sem_perfil_devolve_400(semPerfil):
    assert semPerfil.get("/api/relatorio?periodoMeses=3").status_code == 400


# --- Desempenho (R11) ---


def test_registo_triagem_e_previsao_em_menos_de_2_segundos(tmp_path):
    """Mede o fluxo completo em ficheiro, já com um ano de histórico."""
    app = AplicacaoPeriodTracking(str(tmp_path / "bd.sqlite"), hoje=lambda: HOJE)
    try:
        for i in range(1, 365):
            dia = HOJE - timedelta(days=i)
            app.ctrlSintomas.obterDadosParaData(dia)
            menstrual = i % 28 < 5
            app.ctrlSintomas.submeterRegistoDiario(
                dia, {"COLICAS": "Severo"} if menstrual else {"HUMOR": "Ligeiro"}, "nota",
                emFaseMenstrual=menstrual,
            )
        web = app.servidor.test_client()

        inicio = relogio.perf_counter()
        resposta = submeter(web, sintomas={"COLICAS": "Severo"}, emFaseMenstrual=True)
        duracao = relogio.perf_counter() - inicio

        assert resposta.status_code == 200
        assert resposta.json["alerta"] is not None
        assert resposta.json["previsao"]["duracaoMediaCiclo"] == 28
        assert duracao < 2.0
    finally:
        app.fechar()
