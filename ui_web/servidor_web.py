"""Servidor HTTP local: páginas HTML e API JSON sobre os controladores."""

from __future__ import annotations

import mimetypes
from calendar import Calendar
from collections.abc import Callable
from datetime import date, time, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from werkzeug.exceptions import HTTPException

from controlo.ctrl_acomp_relatorios import (
    ControladorLembretes,
    ControladorPrevisoes,
    ControladorRecomendacoes,
    ControladorRelatorios,
)
from controlo.ctrl_perfil_sintomas import (
    ControladorPerfil,
    ControladorSintomas,
    ErroSessao,
)
from dominio.entidades import (
    ADVERTENCIA_CLINICA,
    FREQUENCIAS_LEMBRETE,
    PERIODOS_RELATORIO,
    Lembrete,
    TipoLembrete,
)
from ui_web.anel_ciclo import descreverAnel

# O registo do Windows pode associar .js a text/plain, o que bloquearia os módulos.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")

REGIOES = ("Norte", "Centro", "Lisboa", "Alentejo", "Algarve", "Açores", "Madeira")
MESES = (
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho",
    "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
)
_OBRIGATORIO = object()


def _campo(payload: dict, nome: str, tipo: type, omissao: Any = _OBRIGATORIO) -> Any:
    valor = payload.get(nome)
    if valor is None:
        if omissao is _OBRIGATORIO:
            raise ValueError(f"O campo '{nome}' é obrigatório.")
        return omissao
    if type(valor) is not tipo:
        raise ValueError(f"O campo '{nome}' tem um tipo inválido.")
    return valor


def _paraData(texto: str) -> date:
    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise ValueError("Data inválida: use o formato AAAA-MM-DD.") from None


def _porExtenso(dia: date) -> str:
    return f"{dia.day} de {MESES[dia.month - 1].lower()}"


def _lerPayload() -> dict:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ValueError("O pedido tem de conter um objeto JSON.")
    return payload


def _lerRegisto(payload: dict) -> dict:
    """Valida os campos comuns à submissão e ao rascunho."""
    sintomas = _campo(payload, "sintomas", dict)
    if not all(isinstance(i, str) for i in sintomas.values()):
        raise ValueError("A intensidade de cada sintoma tem de ser texto.")
    return {
        "dataAlvo": _paraData(_campo(payload, "data", str)),
        "sintomas": sintomas,
        "notas": _campo(payload, "notas", str, ""),
        "medicacao": _campo(payload, "medicacao", str, None),
        "emFaseMenstrual": _campo(payload, "emFaseMenstrual", bool, None),
    }


def _lerLembrete(payload: dict) -> Lembrete:
    """Valida os campos comuns à criação e à edição de um lembrete."""
    mensagem = _campo(payload, "mensagem", str).strip()
    if not mensagem:
        raise ValueError("A mensagem do lembrete é obrigatória.")
    return Lembrete(
        _campo(payload, "tipo", str),
        time.fromisoformat(_campo(payload, "horario", str)),
        _campo(payload, "frequencia", str),
        mensagem,
        _campo(payload, "ativo", bool, True),
    )


class InterfaceVisualVocalWeb:
    SEGUNDOS_PAUSA = 300

    def __init__(
        self,
        ctrlPerfil: ControladorPerfil,
        ctrlSintomas: ControladorSintomas,
        ctrlPrevisoes: ControladorPrevisoes,
        ctrlLembretes: ControladorLembretes,
        ctrlRecomendacoes: ControladorRecomendacoes,
        ctrlRelatorios: ControladorRelatorios,
        hoje: Callable[[], date] = date.today,
    ) -> None:
        self._perfil = ctrlPerfil
        self._sintomas = ctrlSintomas
        self._previsoes = ctrlPrevisoes
        self._lembretes = ctrlLembretes
        self._recomendacoes = ctrlRecomendacoes
        self._relatorios = ctrlRelatorios
        self._hoje = hoje

    # --- Contrato I4 ---

    def renderizarFormularioRegisto(self, data: str) -> str:
        dataAlvo = _paraData(data)
        if dataAlvo > self._hoje():
            raise ValueError("Não é possível registar datas futuras.")
        return self._renderizar(
            "registo.html",
            data=dataAlvo.isoformat(),
            hoje=self._hoje().isoformat(),
        )

    def receberSubmissaoJSON(self, payload: dict) -> dict:
        return self._sintomas.submeterRegistoDiario(**_lerRegisto(payload))

    def silenciarVozImediatamente(self) -> None:
        """Memoriza o canal tátil. Não toca na sessão de registo (R4.2/R4.3).

        O som é cortado primeiro no navegador, sem esperar por este pedido.
        """
        perfil = self._perfil.obterPerfil()
        if perfil is not None:
            self._perfil.definirPreferenciasVoz(perfil.permissaoVoz, "Tátil")

    # --- Apoio às páginas ---

    def _renderizar(self, modelo: str, **contexto: Any) -> str:
        perfil = self._perfil.obterPerfil()
        return render_template(
            modelo,
            perfil=perfil,
            vozAtiva=perfil is not None and perfil.canalDefault == "Voz",
            advertencia=ADVERTENCIA_CLINICA,
            **contexto,
        )

    def _renderizarCiclo(self, semAlerta: bool) -> str:
        hoje = self._hoje()
        alerta = self._sintomas.obterAlertaAtivo()
        return self._renderizar(
            "ciclo.html",
            hoje=hoje,
            alerta=alerta,
            avisarSemAlerta=semAlerta and alerta is None,
            anel=descreverAnel(
                self._previsoes.obterHistorico(), self._previsoes.obterPrevisao(), hoje
            ),
        )

    def _renderizarCalendario(self, mes: str | None) -> str:
        hoje = self._hoje()
        primeiro = _paraData(f"{mes}-01") if mes else hoje.replace(day=1)
        if not 1900 <= primeiro.year <= 2200:
            raise ValueError("Mês fora do intervalo suportado.")
        previsao = self._previsoes.obterPrevisao()
        registos = {r.data: r for r in self._previsoes.obterHistorico()}

        def descreverDia(dia: date) -> dict:
            marcas = []
            if dia in registos:
                marcas.append(
                    ("menstruacao", "Menstruação")
                    if registos[dia].emFaseMenstrual
                    else ("registo", "Registo")
                )
            if dia == previsao.proximaMenstruacao:
                marcas.append(("prevista", "Prevista"))
            if (
                previsao.inicioJanelaFertil is not None
                and previsao.inicioJanelaFertil <= dia <= previsao.fimJanelaFertil
            ):
                marcas.append(("fertil", "Fértil"))
            return {
                "data": dia,
                "doMes": dia.month == primeiro.month,
                "hoje": dia == hoje,
                "editavel": dia <= hoje,
                "marcas": marcas,
            }

        return self._renderizar(
            "calendario.html",
            titulo=f"{MESES[primeiro.month - 1]} de {primeiro.year}",
            semanas=[
                [descreverDia(dia) for dia in semana]
                for semana in Calendar().monthdatescalendar(
                    primeiro.year, primeiro.month
                )
            ],
            mesAnterior=(primeiro - timedelta(days=1)).isoformat()[:7],
            mesSeguinte=(primeiro + timedelta(days=31)).isoformat()[:7],
            previsao=previsao,
            lembretes=self._lembretes.obterLembretes(),
            aproximacao=self._lembretes.obterLembreteAproximacao(),
            tiposLembrete=[str(t) for t in TipoLembrete],
            frequencias=FREQUENCIAS_LEMBRETE,
            hojeIso=hoje.isoformat(),
        )

    def _gerarPDF(self, periodoMeses: int) -> BytesIO:
        """Gera o relatório sem deixar cópias de dados clínicos no disco."""
        perfil = self._perfil.obterPerfil()
        if perfil is None:
            raise ValueError("Crie primeiro um perfil.")
        with TemporaryDirectory() as pasta:
            caminho = self._relatorios.solicitarRelatorio(
                perfil, periodoMeses, str(Path(pasta) / "relatorio.pdf")
            )
            return BytesIO(Path(caminho).read_bytes())

    # --- Aplicação Flask ---

    def criarServidor(self) -> Flask:
        app = Flask(
            __name__,
            template_folder="templates_html",
            static_folder="static_vui_js",
            static_url_path="/static",
        )
        app.config.update(
            MAX_CONTENT_LENGTH=256 * 1024,
            # impede que sites externos cheguem aos dados por DNS rebinding
            TRUSTED_HOSTS=["localhost", "127.0.0.1"],
        )
        app.add_template_filter(_porExtenso, "porExtenso")
        self._registarErros(app)
        self._registarPaginas(app)
        self._registarAPI(app)
        return app

    def _registarErros(self, app: Flask) -> None:
        def responder(mensagem: str, codigo: int, **extra: Any) -> Response:
            if request.path.startswith("/api/"):
                resposta = jsonify(erro=mensagem, **extra)
            else:
                resposta = Response(mensagem, mimetype="text/plain")
            resposta.status_code = codigo
            return resposta

        @app.errorhandler(ValueError)
        def pedidoInvalido(erro: ValueError) -> Response:
            return responder(str(erro), 400)

        @app.errorhandler(PermissionError)
        def semConsentimento(erro: PermissionError) -> Response:
            return responder(str(erro), 403)

        @app.errorhandler(ErroSessao)
        def conflitoDeSessao(erro: ErroSessao) -> Response:
            return responder(str(erro), 409, estado=str(self._sintomas.estado))

        @app.errorhandler(RuntimeError)
        def falhaInterna(erro: RuntimeError) -> Response:
            app.logger.error("Falha ao processar o pedido", exc_info=erro)
            return responder(str(erro), 500)

        @app.errorhandler(HTTPException)
        def erroHTTP(erro: HTTPException) -> Response:
            return responder(erro.description or erro.name, erro.code or 500)

        @app.after_request
        def protegerResposta(resposta: Response) -> Response:
            resposta.headers["Content-Security-Policy"] = (
                "default-src 'self'; form-action 'self'; "
                "frame-ancestors 'none'; base-uri 'none'"
            )
            resposta.headers["X-Content-Type-Options"] = "nosniff"
            resposta.headers["Cache-Control"] = "no-store"
            return resposta

    def _registarPaginas(self, app: Flask) -> None:
        @app.get("/")
        def inicio():
            return redirect(url_for("paginaCiclo"))

        @app.get("/ciclo")
        def paginaCiclo():
            if self._perfil.obterPerfil() is None:
                return redirect(url_for("paginaRegisto"))
            return self._renderizarCiclo(request.args.get("aviso") == "sem-alerta")

        @app.get("/recomendacao")
        def paginaRecomendacao():
            """Só acessível com um alerta de triagem ativo (R8.1 -> R10)."""
            if self._perfil.obterPerfil() is None:
                return redirect(url_for("paginaRegisto"))
            alerta = self._sintomas.obterAlertaAtivo()
            if alerta is None:
                return redirect(url_for("paginaCiclo", aviso="sem-alerta"))
            return self._renderizar(
                "recomendacao.html",
                recomendacoes=self._recomendacoes.obterRecomendacoes(alerta.motivo),
                regioes=REGIOES,
            )

        @app.get("/registo")
        def paginaRegisto():
            return self.renderizarFormularioRegisto(
                request.args.get("data") or self._hoje().isoformat()
            )

        @app.get("/calendario")
        def paginaCalendario():
            if self._perfil.obterPerfil() is None:
                return redirect(url_for("paginaRegisto"))
            return self._renderizarCalendario(request.args.get("mes"))

        @app.get("/relatorio")
        def paginaRelatorio():
            if self._perfil.obterPerfil() is None:
                return redirect(url_for("paginaRegisto"))
            return self._renderizar("relatorio.html", periodos=PERIODOS_RELATORIO)

        @app.get("/admin")
        def paginaAdmin():
            return self._renderizar("admin.html")

    def _registarAPI(self, app: Flask) -> None:
        @app.post("/api/perfil")
        def criarPerfil():
            payload = _lerPayload()
            referencia = _campo(payload, "dataReferenciaCiclo", str, "")
            self._perfil.criarPerfil(
                _campo(payload, "primeiroNome", str),
                _paraData(_campo(payload, "dataNascimento", str)),
                _paraData(referencia) if referencia else None,
            )
            return jsonify(sucesso=True), 201

        @app.put("/api/perfil/voz")
        def definirVoz():
            if _campo(_lerPayload(), "ativa", bool):
                self._perfil.definirPreferenciasVoz(True, "Voz")
            else:
                self.silenciarVozImediatamente()
            return jsonify(sucesso=True)

        @app.put("/api/perfil/regiao")
        def definirRegiao():
            payload = _lerPayload()
            self._perfil.definirRegiao(
                _campo(payload, "regiao", str),
                _campo(payload, "consentimento", bool, False),
            )
            return jsonify(sucesso=True)

        @app.delete("/api/perfil/regiao")
        def revogarRegiao():
            self._perfil.revogarRegiao()
            return jsonify(sucesso=True)

        @app.post("/api/registo/abrir")
        def abrirRegisto():
            texto = _campo(_lerPayload(), "data", str, "")
            return jsonify(
                self._sintomas.obterDadosParaData(_paraData(texto) if texto else None)
            )

        @app.post("/api/registo/rascunho")
        def atualizarRascunho():
            return jsonify(
                self._sintomas.atualizarRascunho(**_lerRegisto(_lerPayload()))
            )

        @app.post("/api/registo/pausa")
        def pausarRegisto():
            self._sintomas.atualizarRascunho(**_lerRegisto(_lerPayload()))
            self._sintomas.pausarSessaoTemporaria(self.SEGUNDOS_PAUSA)
            return jsonify(sucesso=True)

        @app.post("/api/registo/retoma")
        def retomarRegisto():
            _lerPayload()
            return jsonify(self._sintomas.retomarSessao())

        @app.post("/api/registo")
        def submeterRegisto():
            return jsonify(self.receberSubmissaoJSON(_lerPayload()))

        @app.get("/api/lembretes/hoje")
        def lembretesDeHoje():
            return jsonify(
                lembretes=[
                    {
                        "id": m.id,  # null no aviso calculado de aproximação do ciclo
                        "tipo": m.tipo,
                        "horario": f"{m.horario:%H:%M}",
                        "mensagem": m.mensagem,
                    }
                    for m in self._lembretes.obterLembretesDoDia()
                ]
            )

        @app.post("/api/lembretes")
        def criarLembrete():
            payload = _lerPayload()
            self._lembretes.adicionarLembrete(
                _paraData(_campo(payload, "data", str)), _lerLembrete(payload)
            )
            return jsonify(sucesso=True), 201

        @app.put("/api/lembretes/<int:idLembrete>")
        def editarLembrete(idLembrete: int):
            lembrete = _lerLembrete(_lerPayload())
            try:
                self._lembretes.editarLembrete(idLembrete, lembrete)
            except LookupError as erro:
                abort(404, description=str(erro))
            return jsonify(sucesso=True)

        @app.get("/api/relatorio")
        def descarregarRelatorio():
            meses = request.args.get("periodoMeses", type=int)
            if meses is None:
                raise ValueError("Indique o período do relatório em meses.")
            return send_file(
                self._gerarPDF(meses),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=f"relatorio_{meses}_meses.pdf",
            )
