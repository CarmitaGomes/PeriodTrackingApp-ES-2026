"""Perfil da utilizadora e sessão de registo diário de sintomas (CU02)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from datetime import date
from enum import StrEnum
from threading import RLock, Timer, current_thread
from typing import Optional

from controlo.ctrl_acomp_relatorios import ControladorPrevisoes
from dominio.entidades import (
    AlertaTriagem,
    FaseAplicavel,
    NotaClinica,
    RegistoDiario,
    RegistoSintoma,
    SintomaBase,
    Utilizadora,
)
from dominio.interfaces import (
    IRepositorioCatalogos,
    IRepositorioPerfil,
    IRepositorioRegistos,
)
from dominio.servicos_clinicos import ServicoTriagem

CANAIS = ("Tátil", "Voz")


class ControladorPerfil:
    def __init__(
        self,
        repositorioPerfil: IRepositorioPerfil,
        repositorioRegistos: IRepositorioRegistos,
        hoje: Callable[[], date] = date.today,
    ) -> None:
        self._perfil = repositorioPerfil
        self._registos = repositorioRegistos
        self._hoje = hoje

    def criarPerfil(
        self,
        primeiroNome: str,
        dataNascimento: date,
        dataReferenciaCiclo: Optional[date] = None,
    ) -> Utilizadora:
        """Não recebe a região: só é pedida mais tarde, com consentimento (RGPD)."""
        if self._perfil.obterPerfil() is not None:
            raise ValueError("Já existe um perfil neste dispositivo.")
        if not primeiroNome.strip():
            raise ValueError("O primeiro nome é obrigatório.")
        if dataNascimento >= self._hoje():
            raise ValueError("A data de nascimento tem de ser anterior a hoje.")
        if dataReferenciaCiclo is not None and not (
            dataNascimento < dataReferenciaCiclo <= self._hoje()
        ):
            raise ValueError("A data de referência do ciclo é inválida.")
        return self._guardar(
            Utilizadora(primeiroNome.strip(), dataNascimento, dataReferenciaCiclo)
        )

    def obterPerfil(self) -> Optional[Utilizadora]:
        """Devolve o perfil já ligado ao histórico, apto a ser fonte de relatórios."""
        utilizadora = self._perfil.obterPerfil()
        if utilizadora is not None:
            utilizadora.repositorioRegistos = self._registos
        return utilizadora

    def definirPreferenciasVoz(
        self, permissaoVoz: bool, canalDefault: str
    ) -> Utilizadora:
        if canalDefault not in CANAIS:
            raise ValueError(f"Canal não suportado: {canalDefault!r}")
        if canalDefault == "Voz" and not permissaoVoz:
            raise ValueError("O canal de voz exige permissão de utilização da voz.")
        utilizadora = self._exigirPerfil()
        utilizadora.permissaoVoz = permissaoVoz
        utilizadora.canalDefault = canalDefault
        return self._guardar(utilizadora)

    def definirRegiao(self, regiao: str, consentimento: bool) -> Utilizadora:
        if consentimento is not True:
            raise PermissionError("Guardar a região exige consentimento explícito.")
        if not regiao.strip():
            raise ValueError("A região não pode estar vazia.")
        utilizadora = self._exigirPerfil()
        utilizadora.regiao = regiao.strip()
        return self._guardar(utilizadora)

    def revogarRegiao(self) -> Utilizadora:
        utilizadora = self._exigirPerfil()
        utilizadora.regiao = None
        return self._guardar(utilizadora)

    def _exigirPerfil(self) -> Utilizadora:
        utilizadora = self.obterPerfil()
        if utilizadora is None:
            raise ValueError("Ainda não existe um perfil.")
        return utilizadora

    def _guardar(self, utilizadora: Utilizadora) -> Utilizadora:
        if not self._perfil.guardarPerfil(utilizadora):
            raise RuntimeError("Não foi possível guardar o perfil.")
        utilizadora.repositorioRegistos = self._registos
        return utilizadora


class EstadoSessao(StrEnum):
    SEM_SESSAO = "SemSessao"
    EM_REGISTO = "EmRegisto"
    PAUSADO = "Pausado"
    EXPIRADO = "Expirado"
    SUBMETIDO = "Submetido"


class ErroSessao(RuntimeError):
    """Operação não permitida no estado atual da sessão de registo."""


class ControladorSintomas:
    """Sessão única de registo diário.

    SemSessao -> EmRegisto <-> Pausado -> Expirado
                 EmRegisto -> Submetido
    Qualquer estado volta a EmRegisto com `obterDadosParaData`.
    O lock serializa os pedidos web e a thread do Timer.
    """

    def __init__(
        self,
        repositorioRegistos: IRepositorioRegistos,
        repositorioCatalogos: IRepositorioCatalogos,
        servicoTriagem: ServicoTriagem,
        controladorPrevisoes: ControladorPrevisoes,
        hoje: Callable[[], date] = date.today,
    ) -> None:
        self._registos = repositorioRegistos
        self._catalogos = repositorioCatalogos
        self._triagem = servicoTriagem
        self._previsoes = controladorPrevisoes
        self._hoje = hoje
        self._lock = RLock()
        self._estado = EstadoSessao.SEM_SESSAO
        self._rascunhoAtual: Optional[RegistoDiario] = None
        self._timerAbandono: Optional[Timer] = None

    @property
    def estado(self) -> EstadoSessao:
        with self._lock:
            return self._estado

    def obterDadosParaData(self, dataAlvo: Optional[date] = None) -> dict:
        """Abre a sessão para a data indicada ou, por omissão, para hoje (R4.1)."""
        hoje = self._hoje()
        dataAlvo = dataAlvo or hoje
        if dataAlvo > hoje:
            raise ValueError("Não é possível registar datas futuras.")
        with self._lock:
            if (
                self._estado is EstadoSessao.PAUSADO
                and self._rascunhoAtual.data == dataAlvo
            ):
                return self.retomarSessao()
            rascunho = self._registos.obterRegisto(dataAlvo) or RegistoDiario(
                dataAlvo, emFaseMenstrual=False
            )
            self._cancelarTimer()
            self._rascunhoAtual = rascunho
            self._estado = EstadoSessao.EM_REGISTO
            return self._descreverRascunho()

    def atualizarRascunho(
        self,
        sintomas: dict[str, str],
        notas: str,
        *,
        dataAlvo: Optional[date] = None,
        medicacao: Optional[str] = None,
        emFaseMenstrual: Optional[bool] = None,
    ) -> dict:
        """Guarda o preenchimento parcial em memória, sem persistir.

        `medicacao` e `emFaseMenstrual` a None mantêm o valor do rascunho.
        `dataAlvo`, se indicada, tem de ser a da sessão aberta.
        """
        with self._lock:
            self._exigirEstado(EstadoSessao.EM_REGISTO)
            if dataAlvo is not None:
                self._exigirData(dataAlvo)
            self._rascunhoAtual = self._construirRegisto(
                sintomas, notas, medicacao, emFaseMenstrual
            )
            return self._descreverRascunho()

    def submeterRegistoDiario(
        self,
        dataAlvo: date,
        sintomas: dict[str, str],
        notas: str,
        *,
        medicacao: Optional[str] = None,
        emFaseMenstrual: Optional[bool] = None,
    ) -> dict:
        """Persiste o registo, faz a triagem (R8.1) e recalcula a previsão (R6).

        Se a validação ou a persistência falharem, a sessão continua EmRegisto
        para permitir nova tentativa sem perder o rascunho.
        """
        with self._lock:
            self._exigirEstado(EstadoSessao.EM_REGISTO)
            self._exigirData(dataAlvo)
            registo = self._construirRegisto(
                sintomas, notas, medicacao, emFaseMenstrual
            )
            if not self._registos.guardarRegisto(registo):
                raise RuntimeError("Não foi possível guardar o registo diário.")
            self._rascunhoAtual = None
            self._estado = EstadoSessao.SUBMETIDO

        alerta = self.obterAlertaAtivo()
        previsao = asdict(self._previsoes.obterPrevisao())
        return {
            "data": dataAlvo.isoformat(),
            "alerta": asdict(alerta) if alerta is not None else None,
            "previsao": {
                campo: valor.isoformat() if isinstance(valor, date) else valor
                for campo, valor in previsao.items()
            },
        }

    def obterAlertaAtivo(self) -> Optional[AlertaTriagem]:
        """Triagem dos registos guardados do ciclo atual (R8.1)."""
        return self._triagem.avaliarSintomatologiaCicloAtual(
            self._registos.obterRegistosCicloAtual(),
            self._catalogos.obterSintomasAtivos(True)
            + self._catalogos.obterSintomasAtivos(False),
        )

    def pausarSessaoTemporaria(self, segundosTimeout: int) -> None:
        if segundosTimeout <= 0:
            raise ValueError("O tempo limite tem de ser positivo.")
        with self._lock:
            self._exigirEstado(EstadoSessao.EM_REGISTO)
            self._timerAbandono = Timer(segundosTimeout, self._descartarSessaoExpirada)
            self._timerAbandono.daemon = True  # não impede o fecho da aplicação
            self._estado = EstadoSessao.PAUSADO
            self._timerAbandono.start()

    def retomarSessao(self) -> dict:
        with self._lock:
            self._exigirEstado(EstadoSessao.PAUSADO)
            self._cancelarTimer()
            self._estado = EstadoSessao.EM_REGISTO
            return self._descreverRascunho()

    def _descartarSessaoExpirada(self) -> None:
        with self._lock:
            # cancel() não trava um Timer que já disparou e aguarda o lock;
            # só o timer ainda em vigor pode descartar o rascunho.
            if self._timerAbandono is not current_thread():
                return
            self._timerAbandono = None
            self._rascunhoAtual = None
            self._estado = EstadoSessao.EXPIRADO

    def _cancelarTimer(self) -> None:
        if self._timerAbandono is not None:
            self._timerAbandono.cancel()
            self._timerAbandono = None

    def _exigirEstado(self, esperado: EstadoSessao) -> None:
        if self._estado is not esperado:
            raise ErroSessao(
                f"Operação inválida no estado {self._estado} (exige {esperado})."
            )

    def _exigirData(self, dataAlvo: date) -> None:
        """Impede substituir às cegas um registo que não foi apresentado."""
        if dataAlvo != self._rascunhoAtual.data:
            raise ValueError("A data não corresponde à sessão aberta.")

    def _sintomasDisponiveis(self, faseMenstrual: bool) -> dict[str, SintomaBase]:
        """Sintomas ativos da fase (R4.4).

        Fluxo e cólicas só se aplicam ao período; os sintomas base aplicam-se
        sempre e, durante o período, surgem depois daqueles.

        Inclui os já presentes no rascunho mesmo que entretanto desativados,
        para ser possível editar registos antigos sem os perder.
        """
        disponiveis = {
            s.codigo: s
            for fase in ((True, False) if faseMenstrual else (False,))
            for s in self._catalogos.obterSintomasAtivos(fase)
        }
        for rs in self._rascunhoAtual.sintomas:
            if faseMenstrual or rs.sintoma.faseAplicavel is FaseAplicavel.INTERMENSTRUAL:
                disponiveis.setdefault(rs.sintoma.codigo, rs.sintoma)
        return disponiveis

    def _construirRegisto(
        self,
        sintomas: dict[str, str],
        notas: str,
        medicacao: Optional[str],
        emFaseMenstrual: Optional[bool],
    ) -> RegistoDiario:
        rascunho = self._rascunhoAtual
        if emFaseMenstrual is None:
            emFaseMenstrual = rascunho.emFaseMenstrual
        if medicacao is None:
            medicacao = rascunho.nota.medicacao if rascunho.nota else ""

        disponiveis = self._sintomasDisponiveis(emFaseMenstrual)
        invalidos = sorted(set(sintomas) - set(disponiveis))
        if invalidos:
            raise ValueError(
                f"Sintomas não aplicáveis a esta fase: {', '.join(invalidos)}"
            )

        # Lidos da base de dados, pois podem ter sido criados com a sessão aberta.
        guardado = self._registos.obterRegisto(rascunho.data)
        lembretes = guardado.nota.lembretes if guardado and guardado.nota else []
        nota = None
        if notas.strip() or medicacao.strip() or lembretes:
            nota = NotaClinica(notas.strip(), medicacao.strip(), lembretes)
        return RegistoDiario(
            rascunho.data,
            emFaseMenstrual,
            [RegistoSintoma(disponiveis[c], i) for c, i in sintomas.items()],
            nota,
        )

    def _descreverRascunho(self) -> dict:
        rascunho = self._rascunhoAtual
        intensidades = {
            rs.sintoma.codigo: str(rs.intensidade) for rs in rascunho.sintomas
        }
        return {
            "data": rascunho.data.isoformat(),
            "emFaseMenstrual": rascunho.emFaseMenstrual,
            "sintomas": [
                {
                    "codigo": s.codigo,
                    "designacao": s.designacao,
                    "categoria": s.categoria,
                    "intensidade": intensidades.get(s.codigo),
                }
                for s in self._sintomasDisponiveis(rascunho.emFaseMenstrual).values()
            ],
            "notas": rascunho.nota.textoLivre if rascunho.nota else "",
            "medicacao": rascunho.nota.medicacao if rascunho.nota else "",
        }
