"""Contratos abstratos (I4) que invertem as dependências do domínio."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # evita o ciclo de importação com entidades.py
    from dominio.entidades import RegistoDiario, Relatorio, SintomaBase


class IHistoricoClinico(ABC):
    """Barreira RGPD (R13): única via de acesso aos dados para relatórios."""

    @abstractmethod
    def obterDadosAnonimizados(self, meses: int) -> list[RegistoDiario]: ...


class IRepositorioRegistos(ABC):
    @abstractmethod
    def guardarRegisto(self, registo: RegistoDiario) -> bool: ...

    @abstractmethod
    def obterHistorico(self, meses: int) -> list[RegistoDiario]: ...

    @abstractmethod
    def obterRegistosCicloAtual(self) -> list[RegistoDiario]: ...


class IRepositorioCatalogos(ABC):
    @abstractmethod
    def obterSintomasAtivos(self, faseMenstrual: bool) -> list[SintomaBase]: ...


class IGeradorPDF(ABC):
    @abstractmethod
    def exportarPDF(self, relatorio: Relatorio, destino: str) -> str: ...


class ISincronizacaoRemota(ABC):
    """Apenas contrato: a sincronização E2EE (R3.1) está fora do núcleo."""

    @abstractmethod
    def sincronizar(self, registos: list[RegistoDiario]) -> bool: ...
