"""Geometria e estado do anel SVG do ciclo atual, a partir dos dados do backend."""

from __future__ import annotations

from datetime import date, timedelta
from math import cos, pi, sin
from typing import Any, Optional

from dominio.entidades import (
    EscalaIntensidade,
    FaseAplicavel,
    PrevisaoCiclo,
    RegistoDiario,
)

CODIGO_FLUXO = "FLUXO"

# Medidas em unidades do viewBox. Os ângulos crescem no sentido dos ponteiros do
# relógio a partir do topo; o intervalo que sobra é ocupado pela gota.
LADO = 344
CENTRO = LADO / 2
RAIO = 146
ESPESSURA = 22
RAIO_PONTOS = 116
RAIO_PONTOS_SINTOMAS = 105
ABERTURA = 325.0
PONTA = (ESPESSURA / 2) / RAIO * 180 / pi  # ângulo da ponta redonda de um arco
# Sem registos recentes, o anel deixa de crescer a partir deste dia.
DIAS_MAXIMO = 45


def _ponto(angulo: float, raio: float = RAIO) -> tuple[float, float]:
    radianos = angulo * pi / 180
    return (
        round(CENTRO + raio * sin(radianos), 2),
        round(CENTRO - raio * cos(radianos), 2),
    )


def _arco(inicio: float, fim: float) -> str:
    fim = max(fim, inicio + 0.1)  # um arco nulo não seria desenhado
    (x1, y1), (x2, y2) = _ponto(inicio), _ponto(fim)
    return f"M{x1} {y1}A{RAIO} {RAIO} 0 {int(fim - inicio > 180)} 1 {x2} {y2}"


def _intensidadeFluxo(registo: RegistoDiario) -> Optional[EscalaIntensidade]:
    for rs in registo.sintomas:
        if rs.sintoma.codigo == CODIGO_FLUXO:
            return rs.intensidade
    return None


def _temSintomasBase(registo: RegistoDiario) -> bool:
    return any(
        rs.sintoma.faseAplicavel is FaseAplicavel.INTERMENSTRUAL
        and rs.intensidade is not EscalaIntensidade.AUSENTE
        for rs in registo.sintomas
    )


def descreverAnel(
    historico: list[RegistoDiario], previsao: PrevisaoCiclo, hoje: date
) -> dict[str, Any]:
    """Elementos a desenhar. Sem ciclo conhecido, só o anel cinzento e os pontos."""
    inicio = previsao.ultimaMenstruacao
    diaAtual = (hoje - inicio).days + 1 if inicio is not None else None
    total = min(max(previsao.duracaoMediaCiclo, diaAtual or 0), DIAS_MAXIMO)
    passo = ABERTURA / (total - 1)

    def angulo(dia: int) -> float:
        return (min(dia, total) - 1) * passo

    registos: dict[int, RegistoDiario] = {}
    if inicio is not None:
        for registo in historico:
            dia = (registo.data - inicio).days + 1
            if 1 <= dia <= total and registo.data <= hoje:
                registos[dia] = registo

    pontos = []
    for dia in range(1, total + 1):
        registo = registos.get(dia)
        periodo = registo is not None and registo.emFaseMenstrual
        sintomas = registo is not None and _temSintomasBase(registo)
        if periodo or not sintomas:
            x, y = _ponto(angulo(dia), RAIO_PONTOS)
            pontos.append({"dia": dia, "x": x, "y": y, "tipo": "periodo" if periodo else "vazio"})
        if sintomas:
            raio = RAIO_PONTOS_SINTOMAS if periodo else RAIO_PONTOS
            x, y = _ponto(angulo(dia), raio)
            pontos.append({"dia": dia, "x": x, "y": y, "tipo": "sintomas"})

    # Cada dia ocupa meio passo para cada lado. Desenham-se do último para o
    # primeiro, para a ponta redonda de cada dia se sobrepor à do seguinte.
    fluxo = []
    for dia in sorted(registos, reverse=True):
        if not registos[dia].emFaseMenstrual:
            continue
        intensidade = _intensidadeFluxo(registos[dia])
        anterior = registos.get(dia - 1)
        contiguo = anterior is not None and anterior.emFaseMenstrual
        comeco = angulo(dia) - passo / 2 + (-PONTA if contiguo else PONTA)
        fluxo.append(
            {
                "dia": dia,
                "intensidade": str(intensidade) if intensidade else None,
                "classe": str(intensidade).lower() if intensidade else "indefinido",
                "d": _arco(max(comeco, 0), angulo(dia) + passo / 2 - PONTA),
            }
        )

    fertil = None
    if inicio is not None and previsao.inicioJanelaFertil is not None:
        primeiro = (previsao.inicioJanelaFertil - inicio).days + 1
        ultimo = (previsao.fimJanelaFertil - inicio).days + 1
        if primeiro <= total:
            fertil = {
                "inicio": previsao.inicioJanelaFertil,
                "fim": previsao.fimJanelaFertil,
                "d": _arco(angulo(primeiro), angulo(ultimo)),
            }

    marcador = None
    if diaAtual is not None:
        x, y = _ponto(angulo(diaAtual))
        marcador = {"dia": diaAtual, "x": x, "y": y}

    return {
        "lado": LADO,
        "espessura": ESPESSURA,
        "base": _arco(0, ABERTURA),
        "gota": _ponto((ABERTURA + 360) / 2 - 2),
        "pontos": pontos,
        "fluxo": fluxo,
        "fertil": fertil,
        "marcador": marcador,
        "duracao": previsao.duracaoMediaCiclo,
        "proxima": previsao.proximaMenstruacao,
        "atrasada": (
            previsao.proximaMenstruacao is not None
            and previsao.proximaMenstruacao < hoje
        ),
    }
