"""Raiz de composição: único módulo que conhece as classes concretas de dados/."""

from __future__ import annotations

from argparse import ArgumentParser, Namespace
from collections.abc import Callable, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Optional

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
from ui_web.servidor_web import InterfaceVisualVocalWeb

CAMINHO_BD = Path(__file__).resolve().parent / "dados_locais.sqlite"


class AplicacaoPeriodTracking:
    """Instancia e injeta todas as dependências."""

    def __init__(
        self,
        caminhoBD: str = str(CAMINHO_BD),
        hoje: Callable[[], date] = date.today,
        agora: Callable[[], datetime] = datetime.now,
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
        self.ctrlLembretes = ControladorLembretes(
            registos, self.ctrlPrevisoes, hoje, agora
        )
        self.ctrlRecomendacoes = ControladorRecomendacoes(
            catalogos, perfil, ServicoRecomendacoes()
        )
        self.ctrlRelatorios = ControladorRelatorios(
            GeradorRelatorioClinico(), AdaptadorRelatorioPDF()
        )

        self.interface = InterfaceVisualVocalWeb(
            self.ctrlPerfil,
            self.ctrlSintomas,
            self.ctrlPrevisoes,
            self.ctrlLembretes,
            self.ctrlRecomendacoes,
            self.ctrlRelatorios,
            hoje,
        )
        self.servidor = self.interface.criarServidor()

    def fechar(self) -> None:
        self._contexto.fechar()


def lerArgumentos(argv: Optional[Sequence[str]] = None) -> Namespace:
    analisador = ArgumentParser(description="Period Tracking App")
    analisador.add_argument("--porta", type=int, default=5000)
    analisador.add_argument(
        "--db",
        type=Path,
        default=CAMINHO_BD,
        metavar="CAMINHO.sqlite",
        help="ficheiro da base de dados, criado se não existir "
        "(por omissão, dados_locais.sqlite na pasta da aplicação)",
    )
    argumentos = analisador.parse_args(argv)
    if argumentos.db.is_dir() or not argumentos.db.resolve().parent.is_dir():
        analisador.error(f"--db: caminho inválido: {argumentos.db}")
    return argumentos


def main() -> None:
    argumentos = lerArgumentos()
    porta = argumentos.porta

    aplicacao = AplicacaoPeriodTracking(str(argumentos.db))
    try:
        print(f"Base de dados: {argumentos.db}")
        print(f"Abra http://localhost:{porta} no navegador (Ctrl+C para terminar).")
        # só aceita ligações deste computador
        aplicacao.servidor.run(host="127.0.0.1", port=porta)
    finally:
        aplicacao.fechar()


if __name__ == "__main__":
    main()
