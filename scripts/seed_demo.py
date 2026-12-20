"""Cria uma base de dados de demonstração com cerca de 3 meses de registos fictícios.

Uso: python scripts/seed_demo.py --db demo.sqlite
     python main.py --db demo.sqlite
"""

from __future__ import annotations

import sys
from argparse import ArgumentParser
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dominio.entidades import Lembrete  # noqa: E402
from main import AplicacaoPeriodTracking  # noqa: E402

CICLO = 28
INICIO_CICLO_ATUAL = 9  # dias antes de hoje
CICLOS_ANTERIORES = 3
FLUXO_NORMAL = ("Ligeiro", "Severo", "Moderado", "Moderado", "Ligeiro")
# Ciclo atual: 8 dias seguidos de fluxo, para acionar o alerta de duração.
FLUXO_PROLONGADO = ("Moderado", "Severo", "Severo", "Moderado", "Moderado",
                    "Moderado", "Ligeiro", "Ligeiro")
# Ciclo atual: 4 dias de falta de energia severa, para acionar o segundo alerta.
DIAS_ENERGIA_SEVERA = range(1, 5)


def _descreverDia(dia: int, atual: bool) -> dict:
    """Registo fictício do dia `dia` do ciclo (0 = primeiro)."""
    fluxo = FLUXO_PROLONGADO if atual else FLUXO_NORMAL
    menstrual = dia < len(fluxo)
    sintomas = {
        "CORRIMENTO": "Ligeiro" if 11 <= dia <= 15 else "Ausente",
        "ENERGIA": "Ligeiro" if menstrual else "Ausente",
        "DIGESTAO": "Moderado" if dia == 1 else "Ausente",
        "HUMOR": "Moderado" if dia >= CICLO - 3 else "Ausente",
    }
    if menstrual:
        sintomas |= {"FLUXO": fluxo[dia], "COLICAS": "Moderado" if dia < 2 else "Ligeiro"}
    if atual and dia in DIAS_ENERGIA_SEVERA:
        sintomas["ENERGIA"] = "Severo"
    return {
        "sintomas": sintomas,
        "notas": "Cansaço ao fim do dia." if dia == 1 else "",
        "medicacao": "Ibuprofeno 400 mg" if dia == 1 else "",
        "emFaseMenstrual": menstrual,
    }


def popular(
    caminho: str,
    hoje: Callable[[], date] = date.today,
    agora: Callable[[], datetime] = datetime.now,
) -> int:
    """Devolve o número de dias criados. Nunca altera uma base de dados em uso."""
    app = AplicacaoPeriodTracking(caminho, hoje, agora)
    try:
        if app.ctrlPerfil.obterPerfil() or app.ctrlPrevisoes.obterHistorico():
            raise ValueError("A base de dados já tem dados: indique um ficheiro novo.")
        app.ctrlPerfil.criarPerfil("Demonstração", date(1995, 1, 1))
        total = CICLOS_ANTERIORES * CICLO + INICIO_CICLO_ATUAL
        for diasAtras in range(total, -1, -1):
            data = hoje() - timedelta(days=diasAtras)
            ciclo, dia = divmod(total - diasAtras, CICLO)
            app.ctrlSintomas.obterDadosParaData(data)
            app.ctrlSintomas.submeterRegistoDiario(
                data, **_descreverDia(dia, atual=ciclo == CICLOS_ANTERIORES)
            )
        for lembrete in (
            Lembrete("Hidratação", time(11, 0), "Diária", "Beber um copo de água"),
            Lembrete("Medicação", time(21, 0), "Diária", "Tomar a vitamina D"),
        ):
            app.ctrlLembretes.adicionarLembrete(hoje(), lembrete)
        return total + 1
    finally:
        app.fechar()


def main() -> None:
    analisador = ArgumentParser(description="Cria uma base de dados de demonstração.")
    analisador.add_argument("--db", required=True, metavar="CAMINHO.sqlite")
    caminho = analisador.parse_args().db
    if not Path(caminho).resolve().parent.is_dir():
        analisador.error(f"a pasta de {caminho} não existe")
    try:
        dias = popular(caminho)
    except ValueError as erro:
        analisador.error(str(erro))
    print(f"{dias} dias de registos fictícios criados em {caminho}.")
    print(f"Abra com: python main.py --db {caminho}")


if __name__ == "__main__":
    main()
