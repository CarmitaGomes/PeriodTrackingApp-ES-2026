"""Acompanhamento do ciclo: previsões, lembretes, recomendações e relatórios."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, time
from typing import Optional

from dominio.entidades import (
    FREQUENCIAS_LEMBRETE,
    OBJETIVO_MONITORIZACAO,
    Lembrete,
    NotaClinica,
    PrevisaoCiclo,
    Recomendacao,
    RegistoDiario,
    TipoLembrete,
)
from dominio.interfaces import (
    IGeradorPDF,
    IHistoricoClinico,
    IRepositorioCatalogos,
    IRepositorioPerfil,
    IRepositorioRegistos,
)
from dominio.servicos_clinicos import (
    GeradorRelatorioClinico,
    MotorPrevisoes,
    ServicoRecomendacoes,
)

MESES_HISTORICO = 12


class ControladorPrevisoes:
    """Estimativas do ciclo (R6)."""

    def __init__(
        self,
        repositorioRegistos: IRepositorioRegistos,
        repositorioPerfil: IRepositorioPerfil,
        motorPrevisoes: MotorPrevisoes,
    ) -> None:
        self._registos = repositorioRegistos
        self._perfil = repositorioPerfil
        self._motor = motorPrevisoes

    def obterHistorico(self) -> list[RegistoDiario]:
        """Registos a apresentar no calendário."""
        return self._registos.obterHistorico(MESES_HISTORICO)

    def obterPrevisao(self) -> PrevisaoCiclo:
        """Sem dias menstruais registados, parte da data indicada no perfil."""
        historico = self.obterHistorico()
        if not any(r.emFaseMenstrual for r in historico):
            perfil = self._perfil.obterPerfil()
            if perfil is not None and perfil.dataReferenciaCiclo is not None:
                historico = [RegistoDiario(perfil.dataReferenciaCiclo, True)]
        return self._motor.recalcularEstimativas(historico, OBJETIVO_MONITORIZACAO)


class ControladorLembretes:
    """Lembretes R7, criados manualmente e associados à nota de um dia."""

    DIAS_AVISO_CICLO = 3

    def __init__(
        self,
        repositorioRegistos: IRepositorioRegistos,
        controladorPrevisoes: ControladorPrevisoes,
        hoje: Callable[[], date] = date.today,
        agora: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._registos = repositorioRegistos
        self._previsoes = controladorPrevisoes
        self._hoje = hoje
        self._agora = agora

    def adicionarLembrete(self, dataRegisto: date, lembrete: Lembrete) -> None:
        self._exigirFrequencia(lembrete)
        registo = self._registos.obterRegisto(dataRegisto)
        if registo is None:
            raise ValueError("Não existe registo diário nessa data.")
        if registo.nota is None:
            registo.nota = NotaClinica()
        registo.nota.lembretes.append(
            replace(lembrete, id=None, criadoEm=self._instante(), editadoEm=None)
        )
        if not self._registos.guardarRegisto(registo):
            raise RuntimeError("Não foi possível guardar o lembrete.")

    def editarLembrete(self, idLembrete: int, lembrete: Lembrete) -> None:
        """Substitui o conteúdo, mantendo a data de criação e o dia associado."""
        self._exigirFrequencia(lembrete)
        alterado = replace(lembrete, id=idLembrete, editadoEm=self._instante())
        if not self._registos.atualizarLembrete(alterado):
            raise LookupError("O lembrete já não existe.")

    def obterLembretes(self) -> list[Lembrete]:
        """Todos os lembretes guardados, incluindo os inativos."""
        return [
            lembrete
            for registo in self._registos.obterHistorico(MESES_HISTORICO)
            if registo.nota is not None
            for lembrete in registo.nota.lembretes
        ]

    def obterLembreteAproximacao(self) -> Optional[Lembrete]:
        """Aviso calculado a partir da previsão: não é guardado nem tem id."""
        proxima = self._previsoes.obterPrevisao().proximaMenstruacao
        if proxima is None:
            return None
        if not 0 <= (proxima - self._hoje()).days <= self.DIAS_AVISO_CICLO:
            return None
        return Lembrete(
            TipoLembrete.APROXIMACAO_CICLO,
            time(9, 0),
            "Única",
            f"Próxima menstruação estimada para {proxima:%d/%m/%Y}.",
        )

    def obterLembretesAtivos(self) -> list[Lembrete]:
        """Lembretes guardados e, se for o caso, o de aproximação do ciclo."""
        ativos = [m for m in self.obterLembretes() if m.ativo]
        aproximacao = self.obterLembreteAproximacao()
        return [*ativos, aproximacao] if aproximacao else ativos

    def obterLembretesDoDia(self) -> list[Lembrete]:
        """Lembretes ativos que tocam hoje, segundo a frequência de cada um."""
        hoje = self._hoje()
        return [m for m in self.obterLembretesAtivos() if m.ocorreEm(hoje)]

    def _instante(self) -> datetime:
        return self._agora().replace(microsecond=0)

    @staticmethod
    def _exigirFrequencia(lembrete: Lembrete) -> None:
        if lembrete.frequencia not in FREQUENCIAS_LEMBRETE:
            raise ValueError(f"Frequência não suportada: {lembrete.frequencia!r}")


class ControladorRecomendacoes:
    """Recomendação de profissionais de saúde (CU05, R10)."""

    def __init__(
        self,
        repositorioCatalogos: IRepositorioCatalogos,
        repositorioPerfil: IRepositorioPerfil,
        servicoRecomendacoes: ServicoRecomendacoes,
    ) -> None:
        self._catalogos = repositorioCatalogos
        self._perfil = repositorioPerfil
        self._servico = servicoRecomendacoes

    def necessitaRegiao(self) -> bool:
        """Se True, a interface pode pedir a região, com consentimento explícito."""
        return self._obterRegiao() is None

    def obterRecomendacoes(self, motivoTriagem: str) -> list[Recomendacao]:
        return self._servico.gerarRecomendacoes(
            motivoTriagem, self._catalogos.obterProfissionais(), self._obterRegiao()
        )

    def _obterRegiao(self) -> str | None:
        perfil = self._perfil.obterPerfil()
        return perfil.regiao if perfil is not None else None


class ControladorRelatorios:
    """Relatório clínico em PDF (CU06, R9)."""

    def __init__(
        self, geradorRelatorio: GeradorRelatorioClinico, geradorPDF: IGeradorPDF
    ) -> None:
        self._gerador = geradorRelatorio
        self._pdf = geradorPDF

    def solicitarRelatorio(
        self, fonte: IHistoricoClinico, periodoMeses: int, caminhoSaida: str
    ) -> str:
        relatorio = self._gerador.compilarRelatorio(fonte, periodoMeses)
        return self._pdf.exportarPDF(relatorio, caminhoSaida)
