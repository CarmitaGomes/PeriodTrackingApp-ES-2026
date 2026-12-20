"""Serviços de domínio: previsões, triagem, relatórios e recomendações."""

from __future__ import annotations

import unicodedata
from collections import Counter
from collections.abc import Iterable
from datetime import date, timedelta
from math import floor
from typing import Optional

from dominio.entidades import (
    ADVERTENCIA_CLINICA,
    CODIGO_FLUXO,
    OBJETIVO_MONITORIZACAO,
    PERIODOS_RELATORIO,
    AlertaTriagem,
    EscalaIntensidade,
    FaseAplicavel,
    PrevisaoCiclo,
    ProfissionalSaude,
    Recomendacao,
    RegistoDiario,
    Relatorio,
    SintomaBase,
    SugestaoBemEstar,
)
from dominio.interfaces import IHistoricoClinico

TITULO_HISTOGRAMA = "Frequência de sintomas (dias)"


class MotorPrevisoes:
    """Estimativas de calendário (R6)."""

    DURACAO_PADRAO = 28
    # Durações fora deste intervalo indicam, em regra, ciclos por registar.
    DURACAO_MINIMA = 15
    DURACAO_MAXIMA = 45
    # Intervalo entre dias menstruais a partir do qual começa um novo ciclo;
    # tolera dias esquecidos a meio da menstruação.
    INTERVALO_NOVO_CICLO = 10
    CICLOS_CONSIDERADOS = 6
    FASE_LUTEA = 14
    DIAS_FERTEIS_ANTES = 5
    DIAS_FERTEIS_DEPOIS = 1

    @classmethod
    def identificarIniciosCiclo(cls, diasMenstruais: Iterable[date]) -> list[date]:
        inicios: list[date] = []
        anterior: Optional[date] = None
        for dia in sorted(set(diasMenstruais)):
            if anterior is None or (dia - anterior).days >= cls.INTERVALO_NOVO_CICLO:
                inicios.append(dia)
            anterior = dia
        return inicios

    def recalcularEstimativas(
        self, historico: list[RegistoDiario], objetivo: str
    ) -> PrevisaoCiclo:
        if objetivo != OBJETIVO_MONITORIZACAO:
            raise ValueError(f"Objetivo de saúde não suportado: {objetivo!r}")

        inicios = self.identificarIniciosCiclo(
            r.data for r in historico if r.emFaseMenstrual
        )
        if not inicios:
            return PrevisaoCiclo(self.DURACAO_PADRAO, baseadaEmHistorico=False)

        duracoes = [(b - a).days for a, b in zip(inicios, inicios[1:])]
        validas = [
            d for d in duracoes if self.DURACAO_MINIMA <= d <= self.DURACAO_MAXIMA
        ][-self.CICLOS_CONSIDERADOS :]
        media = (
            floor(sum(validas) / len(validas) + 0.5) if validas else self.DURACAO_PADRAO
        )

        ultima = inicios[-1]
        proxima = ultima + timedelta(days=media)
        ovulacao = proxima - timedelta(days=self.FASE_LUTEA)
        return PrevisaoCiclo(
            duracaoMediaCiclo=media,
            baseadaEmHistorico=bool(validas),
            ultimaMenstruacao=ultima,
            proximaMenstruacao=proxima,
            inicioJanelaFertil=max(
                ultima, ovulacao - timedelta(days=self.DIAS_FERTEIS_ANTES)
            ),
            fimJanelaFertil=ovulacao + timedelta(days=self.DIAS_FERTEIS_DEPOIS),
        )


class ServicoTriagem:
    """Triagem imediata do ciclo atual (R8.1)."""

    DIAS_FLUXO_MAXIMO = 7
    DIAS_SEVEROS_MAXIMO = 3

    def avaliarSintomatologiaCicloAtual(
        self, registosCiclo: list[RegistoDiario], catalogo: list[SintomaBase]
    ) -> Optional[AlertaTriagem]:
        """Alerta se se verificar pelo menos uma destas regras:

        a) o mesmo sintoma menstrual (fluxo ou cólicas) foi Severo em todos os
           dias de período registados;
        b) houve fluxo em mais de 7 dias consecutivos;
        c) o mesmo sintoma base foi Severo em mais de 3 dias, seguidos ou não.
        """
        # As designações vêm do catálogo, mas um sintoma que lá não esteja (ex.:
        # desativado) continua a ser avaliado, para não perder alertas.
        sintomas = {s.codigo: s for s in catalogo}
        diasSeveros: Counter[str] = Counter()
        diasComFluxo: list[date] = []
        diasPeriodo = 0
        for registo in registosCiclo:
            diasPeriodo += registo.emFaseMenstrual
            for rs in registo.sintomas:
                codigo = rs.sintoma.codigo
                sintomas.setdefault(codigo, rs.sintoma)
                if rs.intensidade is EscalaIntensidade.SEVERO:
                    diasSeveros[codigo] += 1
                if (
                    codigo == CODIGO_FLUXO
                    and rs.intensidade is not EscalaIntensidade.AUSENTE
                ):
                    diasComFluxo.append(registo.data)

        motivos: list[tuple[str, str]] = []
        for codigo, dias in diasSeveros.items():
            sintoma = sintomas[codigo]
            if sintoma.faseAplicavel is FaseAplicavel.MENSTRUAL:
                if dias == diasPeriodo:
                    quando = (
                        "no único dia de período registado"
                        if dias == 1
                        else f"em todos os {dias} dias de período registados"
                    )
                    motivos.append(
                        (sintoma.designacao, f"intensidade severa {quando}")
                    )
            elif dias > self.DIAS_SEVEROS_MAXIMO:
                motivos.append(
                    (sintoma.designacao, f"intensidade severa em {dias} dias do ciclo atual")
                )
        seguidos = self._maiorSequencia(diasComFluxo)
        if seguidos > self.DIAS_FLUXO_MAXIMO:
            motivos.append(
                (sintomas[CODIGO_FLUXO].designacao, f"presente durante {seguidos} dias consecutivos")
            )

        if not motivos:
            return None
        return AlertaTriagem(
            motivo=" ".join(f"{designacao}: {razao}." for designacao, razao in motivos),
            # dict em vez de set: elimina repetidos mantendo a ordem
            sintomas=list(dict.fromkeys(designacao for designacao, _ in motivos)),
        )

    @staticmethod
    def _maiorSequencia(dias: Iterable[date]) -> int:
        """Maior número de dias de calendário seguidos."""
        maior = atual = 0
        anterior: Optional[date] = None
        for dia in sorted(set(dias)):
            seguido = anterior is not None and dia - anterior == timedelta(days=1)
            atual = atual + 1 if seguido else 1
            maior = max(maior, atual)
            anterior = dia
        return maior

    def analisarPadroesTrimestrais(
        self, historico: list[RegistoDiario]
    ) -> list[SugestaoBemEstar]:
        """Stub: falha explicitamente para não sugerir que não há padrões."""
        raise NotImplementedError("Análise trimestral (R8) fora do núcleo atual.")


class GeradorRelatorioClinico:
    def compilarRelatorio(self, fonte: IHistoricoClinico, meses: int) -> Relatorio:
        """Compila o relatório R9.1 apenas com dados anonimizados (R13)."""
        if meses not in PERIODOS_RELATORIO:
            raise ValueError("O período do relatório tem de ser 3, 6, 9 ou 12 meses.")

        registos = sorted(fonte.obterDadosAnonimizados(meses), key=lambda r: r.data)
        frequencias = Counter(
            rs.sintoma.designacao
            for r in registos
            for rs in r.sintomas
            if rs.intensidade is not EscalaIntensidade.AUSENTE
        )
        return Relatorio(
            periodoMeses=meses,
            dataEmissao=date.today(),
            graficosGerados={TITULO_HISTOGRAMA: dict(frequencias.most_common())},
            anomalias=[
                (r.data, rs.sintoma.designacao, rs.intensidade)
                for r in registos
                for rs in r.sintomas
                if rs.foraDaNorma
            ],
            historicoNotas=[(r.data, r.nota) for r in registos if r.nota is not None],
        )


def _normalizar(texto: str) -> str:
    """Ignora maiúsculas, acentos e espaços exteriores (ex.: 'évora ' = 'Evora')."""
    decomposto = unicodedata.normalize("NFKD", texto.strip().casefold())
    return "".join(c for c in decomposto if not unicodedata.combining(c))


class ServicoRecomendacoes:
    ESPECIALIDADE_PADRAO = "Ginecologia"

    def gerarRecomendacoes(
        self,
        motivoTriagem: str,
        profissionais: list[ProfissionalSaude],
        regiao: Optional[str] = None,
        especialidade: str = ESPECIALIDADE_PADRAO,
    ) -> list[Recomendacao]:
        """Cruza especialidade e região (R10).

        Sem região consentida ou sem correspondências, devolve uma única
        recomendação genérica de consulta presencial.
        """
        compativeis = []
        if regiao and regiao.strip():
            compativeis = [
                p
                for p in profissionais
                if _normalizar(p.regiao) == _normalizar(regiao)
                and _normalizar(p.especialidade) == _normalizar(especialidade)
            ]
        hoje = date.today()
        if not compativeis:
            return [
                Recomendacao(
                    hoje,
                    f"Consulta presencial de {especialidade}",
                    motivoTriagem,
                    ADVERTENCIA_CLINICA,
                )
            ]
        return [
            Recomendacao(
                hoje, "Profissional de saúde", motivoTriagem, ADVERTENCIA_CLINICA, p
            )
            for p in compativeis
        ]
