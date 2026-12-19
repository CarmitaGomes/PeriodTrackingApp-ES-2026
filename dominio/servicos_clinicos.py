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
    OBJETIVO_MONITORIZACAO,
    PERIODOS_RELATORIO,
    AlertaTriagem,
    EscalaIntensidade,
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
    def avaliarSintomatologiaCicloAtual(
        self, registosCiclo: list[RegistoDiario], catalogo: list[SintomaBase]
    ) -> Optional[AlertaTriagem]:
        """Alerta R8.1 se algum sintoma atingir o limiar definido no catálogo."""
        porCodigo = {s.codigo: s for s in catalogo}
        # dict em vez de set: elimina repetidos mantendo a ordem
        menstruais: dict[str, None] = {}
        intermenstruais: dict[str, None] = {}
        for registo in registosCiclo:
            for rs in registo.sintomas:
                # Um sintoma ausente do catálogo recebido (ex.: desativado)
                # é avaliado pelo seu próprio limiar, para não perder alertas.
                base = porCodigo.get(rs.sintoma.codigo, rs.sintoma)
                if base.atingeLimiar(rs.intensidade):
                    if registo.emFaseMenstrual:
                        menstruais[base.designacao] = None
                    else:
                        intermenstruais[base.designacao] = None

        motivos = []
        if menstruais:
            motivos.append(f"na fase menstrual: {', '.join(menstruais)}")
        if intermenstruais:
            motivos.append(f"fora da fase menstrual: {', '.join(intermenstruais)}")
        if not motivos:
            return None
        return AlertaTriagem(
            motivo=f"Sintomas fora da norma {'; '.join(motivos)}.",
            sintomas=list(menstruais | intermenstruais),
        )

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
