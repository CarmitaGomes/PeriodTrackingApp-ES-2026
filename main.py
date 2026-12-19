"""Raiz de composição: único módulo que conhece as classes concretas de dados/."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path

from controlo.ctrl_acomp_relatorios import (
    ControladorLembretes,
    ControladorPrevisoes,
    ControladorRecomendacoes,
    ControladorRelatorios,
)
from controlo.ctrl_perfil_sintomas import ControladorPerfil, ControladorSintomas
from dados.adaptadores_externos import AdaptadorRelatorioPDF
from dados.contexto_db import ContextoBaseDadosLocal
from dados.repositorios_sqlite import (
    RepositorioCatalogosSQLite,
    RepositorioPerfilSQLite,
    RepositorioRegistosSQLite,
)
from dominio.servicos_clinicos import (
    GeradorRelatorioClinico,
    MotorPrevisoes,
    ServicoRecomendacoes,
    ServicoTriagem,
)

CAMINHO_BD = Path(__file__).resolve().parent / "dados_locais.sqlite"


class AplicacaoPeriodTracking:
    """Instancia e injeta todas as dependências."""

    def __init__(
        self, caminhoBD: str = str(CAMINHO_BD), hoje: Callable[[], date] = date.today
    ) -> None:
        self._contexto = ContextoBaseDadosLocal(caminhoBD)
        registos = RepositorioRegistosSQLite(self._contexto, hoje)
        catalogos = RepositorioCatalogosSQLite(self._contexto)
        perfil = RepositorioPerfilSQLite(self._contexto)

        self.ctrlPerfil = ControladorPerfil(perfil, registos, hoje)
        self.ctrlPrevisoes = ControladorPrevisoes(registos, perfil, MotorPrevisoes())
        self.ctrlSintomas = ControladorSintomas(
            registos, catalogos, ServicoTriagem(), self.ctrlPrevisoes, hoje
        )
        self.ctrlLembretes = ControladorLembretes(registos, self.ctrlPrevisoes, hoje)
        self.ctrlRecomendacoes = ControladorRecomendacoes(
            catalogos, perfil, ServicoRecomendacoes()
        )
        self.ctrlRelatorios = ControladorRelatorios(
            GeradorRelatorioClinico(), AdaptadorRelatorioPDF()
        )

    def fechar(self) -> None:
        self._contexto.fechar()


def main() -> None:
    aplicacao = AplicacaoPeriodTracking()
    try:
        # TODO(ui_web): arrancar aqui o servidor Flask local.
        print(f"Base de dados local pronta em {CAMINHO_BD}")
        print("A interface web (ui_web/) ainda não está implementada.")
    finally:
        aplicacao.fechar()


if __name__ == "__main__":
    main()
