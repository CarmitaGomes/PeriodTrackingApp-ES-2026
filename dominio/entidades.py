"""Entidades e objetos de valor do modelo de domínio."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Optional
from uuid import UUID, uuid4

from dominio.interfaces import IHistoricoClinico, IRepositorioRegistos

OBJETIVO_MONITORIZACAO = "Monitorização Menstrual"
PERIODOS_RELATORIO = (3, 6, 9, 12)
FREQUENCIAS_LEMBRETE = ("Diária", "Semanal", "Única")
CODIGO_FLUXO = "FLUXO"
ADVERTENCIA_CLINICA = (
    "Aviso: esta triagem é meramente informativa e não substitui o "
    "diagnóstico médico presencial."
)


class EscalaIntensidade(StrEnum):
    """Escala ordinal R5. Comparar sempre por `nivel`, nunca pelo texto."""

    AUSENTE = "Ausente"
    LIGEIRO = "Ligeiro"
    MODERADO = "Moderado"
    SEVERO = "Severo"

    @property
    def nivel(self) -> int:
        return list(EscalaIntensidade).index(self)


class FaseAplicavel(StrEnum):
    MENSTRUAL = "Menstrual"
    INTERMENSTRUAL = "Intermenstrual"


class TipoLembrete(StrEnum):
    HIDRATACAO = "Hidratação"
    MEDICACAO = "Medicação"
    APROXIMACAO_CICLO = "Aproximação do ciclo"


def _exigirAdvertencia(texto: str) -> None:
    if not texto or not texto.strip():
        raise ValueError("A advertência clínica é obrigatória (R10).")


@dataclass
class SintomaBase:
    codigo: str
    designacao: str
    categoria: str
    faseAplicavel: FaseAplicavel
    limiarAlerta: EscalaIntensidade
    ativo: bool = True

    def __post_init__(self) -> None:
        self.faseAplicavel = FaseAplicavel(self.faseAplicavel)
        self.limiarAlerta = EscalaIntensidade(self.limiarAlerta)
        if self.limiarAlerta is EscalaIntensidade.AUSENTE:
            raise ValueError("Um limiar 'Ausente' geraria alerta em todos os registos.")

    def atingeLimiar(self, intensidade: EscalaIntensidade) -> bool:
        return intensidade.nivel >= self.limiarAlerta.nivel


@dataclass
class RegistoSintoma:
    """Se `foraDaNorma` for omitido, é derivado do limiar do sintoma."""

    sintoma: SintomaBase
    intensidade: EscalaIntensidade
    foraDaNorma: Optional[bool] = None

    def __post_init__(self) -> None:
        self.intensidade = EscalaIntensidade(self.intensidade)
        if self.foraDaNorma is None:
            self.foraDaNorma = self.sintoma.atingeLimiar(self.intensidade)


@dataclass
class Lembrete:
    tipo: TipoLembrete
    horario: time
    frequencia: str
    mensagem: str
    ativo: bool = True
    # Metadados de persistência: não contam para a igualdade entre lembretes.
    id: Optional[int] = field(default=None, compare=False)
    criadoEm: Optional[datetime] = field(default=None, compare=False)
    editadoEm: Optional[datetime] = field(default=None, compare=False)

    def __post_init__(self) -> None:
        self.tipo = TipoLembrete(self.tipo)

    def ocorreEm(self, dia: date) -> bool:
        """Se o lembrete toca nesse dia, segundo a frequência.

        A primeira ocorrência é a próxima vez que o relógio marca `horario`
        depois da criação (ou da última edição). O semanal repete-se no dia da
        semana em que foi criado.
        """
        referencia = self.editadoEm or self.criadoEm
        if referencia is None:
            return True
        primeira = referencia.date()
        if self.horario < referencia.time().replace(second=0, microsecond=0):
            primeira += timedelta(days=1)
        if self.frequencia == "Única":
            return dia == primeira
        if self.frequencia == "Semanal":
            criacao = self.criadoEm or referencia
            return dia >= primeira and dia.weekday() == criacao.weekday()
        return dia >= primeira


@dataclass
class NotaClinica:
    # Segue tal como foi escrito para o relatório PDF; registo.html avisa para
    # não incluir dados pessoais (R13).
    textoLivre: str = ""
    medicacao: str = ""
    lembretes: list[Lembrete] = field(default_factory=list)


@dataclass
class RegistoDiario:
    data: date
    emFaseMenstrual: bool
    sintomas: list[RegistoSintoma] = field(default_factory=list)
    nota: Optional[NotaClinica] = None

    def __post_init__(self) -> None:
        # datetime herda de date, mas a hora quebraria a unicidade por dia.
        if type(self.data) is not date:
            raise TypeError("A data do registo tem de ser do tipo date.")
        codigos = [s.sintoma.codigo for s in self.sintomas]
        if len(codigos) != len(set(codigos)):
            raise ValueError("Cada sintoma só pode ser registado uma vez por dia.")


@dataclass
class Utilizadora(IHistoricoClinico):
    primeiroNome: str
    dataNascimento: date
    dataReferenciaCiclo: Optional[date] = None
    objetivoSaude: str = OBJETIVO_MONITORIZACAO
    regiao: Optional[str] = None  # só após consentimento explícito
    modoArmazenamento: str = "Local"
    permissaoVoz: bool = False
    canalDefault: str = "Tátil"
    id: UUID = field(default_factory=uuid4)
    repositorioRegistos: Optional[IRepositorioRegistos] = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if self.objetivoSaude != OBJETIVO_MONITORIZACAO:
            raise ValueError(f"Objetivo de saúde não suportado: {self.objetivoSaude!r}")

    def obterDadosAnonimizados(self, meses: int) -> list[RegistoDiario]:
        """Devolve só registos clínicos, que não têm campos identificativos."""
        if self.repositorioRegistos is None:
            raise RuntimeError("Utilizadora sem repositório de registos injetado.")
        return self.repositorioRegistos.obterHistorico(meses)


@dataclass
class Relatorio:
    periodoMeses: int
    dataEmissao: date
    # título do gráfico -> {designação do sintoma: n.º de dias}
    graficosGerados: dict[str, dict[str, int]] = field(default_factory=dict)
    caminhoFicheiro: Optional[str] = None
    anomalias: list[tuple[date, str, EscalaIntensidade]] = field(default_factory=list)
    historicoNotas: list[tuple[date, NotaClinica]] = field(default_factory=list)
    advertenciaClinica: str = ADVERTENCIA_CLINICA

    def __post_init__(self) -> None:
        if self.periodoMeses not in PERIODOS_RELATORIO:
            raise ValueError("O período do relatório tem de ser 3, 6, 9 ou 12 meses.")
        _exigirAdvertencia(self.advertenciaClinica)


@dataclass
class ProfissionalSaude:
    numCedula: str
    nome: str
    especialidade: str
    clinica: str
    contacto: str
    regiao: str


@dataclass
class Recomendacao:
    data: date
    tipoRecomendacao: str
    motivoTriagem: str
    advertenciaClinica: str
    profissional: Optional[ProfissionalSaude] = None

    def __post_init__(self) -> None:
        _exigirAdvertencia(self.advertenciaClinica)


@dataclass(frozen=True)
class PrevisaoCiclo:
    """Datas a None quando não há qualquer dia menstrual registado."""

    duracaoMediaCiclo: int
    baseadaEmHistorico: bool  # False: usou a duração padrão
    ultimaMenstruacao: Optional[date] = None
    proximaMenstruacao: Optional[date] = None
    inicioJanelaFertil: Optional[date] = None
    fimJanelaFertil: Optional[date] = None


@dataclass(frozen=True)
class AlertaTriagem:
    motivo: str
    sintomas: list[str]
    advertenciaClinica: str = ADVERTENCIA_CLINICA

    def __post_init__(self) -> None:
        _exigirAdvertencia(self.advertenciaClinica)


@dataclass(frozen=True)
class SugestaoBemEstar:
    """Resultado da análise trimestral (R8), fora do núcleo atual."""

    descricao: str
