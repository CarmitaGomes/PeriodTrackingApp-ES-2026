"""Contratos abstratos (I4) que invertem as dependências do domínio."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:  # evita o ciclo de importação com entidades.py
    from dominio.entidades import (
        Lembrete,
        ProfissionalSaude,
        RegistoDiario,
        Relatorio,
        SintomaBase,
        Utilizadora,
    )


class IHistoricoClinico(ABC):
    """Barreira RGPD (R13): única via de acesso aos dados para relatórios."""

    @abstractmethod
    def obterDadosAnonimizados(self, meses: int) -> list[RegistoDiario]: ...


class IRepositorioRegistos(ABC):
    @abstractmethod
    def guardarRegisto(self, registo: RegistoDiario) -> bool: ...

    @abstractmethod
    def obterRegisto(self, data: date) -> Optional[RegistoDiario]: ...

    @abstractmethod
    def obterHistorico(self, meses: int) -> list[RegistoDiario]: ...

    @abstractmethod
    def obterRegistosCicloAtual(self) -> list[RegistoDiario]: ...

    @abstractmethod
    def atualizarLembrete(self, lembrete: Lembrete) -> bool:
        """Altera o lembrete com esse `id`, sem tocar na data de criação."""


class IRepositorioCatalogos(ABC):
    @abstractmethod
    def obterSintomasAtivos(self, faseMenstrual: bool) -> list[SintomaBase]: ...

    @abstractmethod
    def obterProfissionais(self) -> list[ProfissionalSaude]: ...


class IRepositorioPerfil(ABC):
    """Perfil único do dispositivo (local-first, sem contas)."""

    @abstractmethod
    def guardarPerfil(self, utilizadora: Utilizadora) -> bool: ...

    @abstractmethod
    def obterPerfil(self) -> Optional[Utilizadora]: ...


class IGeradorPDF(ABC):
    @abstractmethod
    def exportarPDF(self, relatorio: Relatorio, destino: str) -> str: ...


class ISincronizacaoRemota(ABC):
    """Apenas contrato: a sincronização E2EE (R3.1) está fora do núcleo."""

    @abstractmethod
    def sincronizar(self, registos: list[RegistoDiario]) -> bool: ...
