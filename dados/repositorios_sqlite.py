"""Implementações SQLite dos repositórios do domínio."""

from __future__ import annotations

import logging
import sqlite3
from calendar import monthrange
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import Optional
from uuid import UUID

from dados.contexto_db import ContextoBaseDadosLocal
from dominio.entidades import (
    FaseAplicavel,
    Lembrete,
    NotaClinica,
    ProfissionalSaude,
    RegistoDiario,
    RegistoSintoma,
    SintomaBase,
    Utilizadora,
)
from dominio.interfaces import (
    IRepositorioCatalogos,
    IRepositorioPerfil,
    IRepositorioRegistos,
)
from dominio.servicos_clinicos import MotorPrevisoes

_log = logging.getLogger(__name__)


def _subtrairMeses(dia: date, meses: int) -> date:
    ano, mes0 = divmod(dia.year * 12 + dia.month - 1 - meses, 12)
    return date(ano, mes0 + 1, min(dia.day, monthrange(ano, mes0 + 1)[1]))


def _paraSintoma(linha: sqlite3.Row) -> SintomaBase:
    return SintomaBase(
        codigo=linha["codigo"],
        designacao=linha["designacao"],
        categoria=linha["categoria"],
        faseAplicavel=linha["fase_aplicavel"],
        limiarAlerta=linha["limiar_alerta"],
        ativo=bool(linha["ativo"]),
    )


def _deInstante(instante: Optional[datetime]) -> Optional[str]:
    return instante.isoformat() if instante else None


def _paraInstante(texto: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(texto) if texto else None


class RepositorioRegistosSQLite(IRepositorioRegistos):
    """Um registo por dia. `hoje` é injetável para tornar os testes determinísticos."""

    def __init__(
        self, contexto: ContextoBaseDadosLocal, hoje: Callable[[], date] = date.today
    ) -> None:
        self._contexto = contexto
        self._hoje = hoje

    def guardarRegisto(self, registo: RegistoDiario) -> bool:
        """Cria ou substitui por completo o registo do dia, de forma atómica."""
        dia = registo.data.isoformat()
        try:
            with self._contexto.transacao() as con:
                con.execute("DELETE FROM registo_diario WHERE data = ?", (dia,))
                con.execute(
                    "INSERT INTO registo_diario VALUES (?, ?)",
                    (dia, registo.emFaseMenstrual),
                )
                con.executemany(
                    "INSERT INTO registo_sintoma VALUES (?, ?, ?, ?)",
                    [
                        (dia, s.sintoma.codigo, s.intensidade, s.foraDaNorma)
                        for s in registo.sintomas
                    ],
                )
                if registo.nota is not None:
                    con.execute(
                        "INSERT INTO nota_clinica VALUES (?, ?, ?)",
                        (dia, registo.nota.textoLivre, registo.nota.medicacao),
                    )
                    con.executemany(
                        "INSERT INTO lembrete "
                        "(id, data_nota, tipo, horario, frequencia, mensagem, ativo, "
                        "criado_em, editado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [
                            # os já existentes mantêm o id e as datas
                            (m.id, dia, m.tipo, m.horario.isoformat(), m.frequencia,
                             m.mensagem, m.ativo, _deInstante(m.criadoEm),
                             _deInstante(m.editadoEm))
                            for m in registo.nota.lembretes
                        ],
                    )
            return True
        except sqlite3.Error:
            _log.exception("Falha ao guardar um registo diário")
            return False

    def obterRegisto(self, data: date) -> Optional[RegistoDiario]:
        registos = self._obterEntre(data, data)
        return registos[0] if registos else None

    def obterHistorico(self, meses: int) -> list[RegistoDiario]:
        if meses < 1:
            raise ValueError("O número de meses tem de ser positivo.")
        hoje = self._hoje()
        return self._obterEntre(_subtrairMeses(hoje, meses), hoje)

    def obterRegistosCicloAtual(self) -> list[RegistoDiario]:
        """Registos desde o último início de menstruação até hoje.

        Limitado à duração máxima de um ciclo, o que também cobre o caso de
        ainda não haver qualquer menstruação registada.
        """
        hoje = self._hoje()
        limite = hoje - timedelta(days=MotorPrevisoes.DURACAO_MAXIMA)
        with self._contexto.transacao() as con:
            linhas = con.execute(
                "SELECT data FROM registo_diario "
                "WHERE em_fase_menstrual = 1 AND data <= ?",
                (hoje.isoformat(),),
            ).fetchall()
        inicios = MotorPrevisoes.identificarIniciosCiclo(
            date.fromisoformat(linha["data"]) for linha in linhas
        )
        return self._obterEntre(max([limite, *inicios]), hoje)

    def eliminarRegisto(self, data: date) -> bool:
        with self._contexto.transacao() as con:
            cursor = con.execute(
                "DELETE FROM registo_diario WHERE data = ?", (data.isoformat(),)
            )
            return cursor.rowcount > 0

    def atualizarLembrete(self, lembrete: Lembrete) -> bool:
        """`criado_em` fica deliberadamente fora da atualização."""
        with self._contexto.transacao() as con:
            cursor = con.execute(
                "UPDATE lembrete SET tipo = ?, horario = ?, frequencia = ?, "
                "mensagem = ?, ativo = ?, editado_em = ? WHERE id = ?",
                (
                    lembrete.tipo,
                    lembrete.horario.isoformat(),
                    lembrete.frequencia,
                    lembrete.mensagem,
                    lembrete.ativo,
                    _deInstante(lembrete.editadoEm),
                    lembrete.id,
                ),
            )
            return cursor.rowcount > 0

    def _obterEntre(self, inicio: date, fim: date) -> list[RegistoDiario]:
        """Carrega o intervalo com um número fixo de consultas (R11)."""
        limites = (inicio.isoformat(), fim.isoformat())
        with self._contexto.transacao() as con:
            registos = {
                linha["data"]: RegistoDiario(
                    date.fromisoformat(linha["data"]), bool(linha["em_fase_menstrual"])
                )
                for linha in con.execute(
                    "SELECT * FROM registo_diario WHERE data BETWEEN ? AND ? "
                    "ORDER BY data",
                    limites,
                )
            }
            for linha in con.execute(
                "SELECT * FROM registo_sintoma rs "
                "JOIN sintoma_base sb ON sb.codigo = rs.codigo_sintoma "
                "WHERE rs.data BETWEEN ? AND ? ORDER BY rs.rowid",
                limites,
            ):
                registos[linha["data"]].sintomas.append(
                    RegistoSintoma(
                        _paraSintoma(linha),
                        linha["intensidade"],
                        bool(linha["fora_da_norma"]),
                    )
                )
            for linha in con.execute(
                "SELECT * FROM nota_clinica WHERE data BETWEEN ? AND ?", limites
            ):
                registos[linha["data"]].nota = NotaClinica(
                    linha["texto_livre"], linha["medicacao"]
                )
            for linha in con.execute(
                "SELECT * FROM lembrete WHERE data_nota BETWEEN ? AND ? ORDER BY id",
                limites,
            ):
                registos[linha["data_nota"]].nota.lembretes.append(
                    Lembrete(
                        linha["tipo"],
                        time.fromisoformat(linha["horario"]),
                        linha["frequencia"],
                        linha["mensagem"],
                        bool(linha["ativo"]),
                        linha["id"],
                        _paraInstante(linha["criado_em"]),
                        _paraInstante(linha["editado_em"]),
                    )
                )
        return list(registos.values())


class RepositorioPerfilSQLite(IRepositorioPerfil):
    def __init__(self, contexto: ContextoBaseDadosLocal) -> None:
        self._contexto = contexto

    def guardarPerfil(self, utilizadora: Utilizadora) -> bool:
        """Cria ou substitui o perfil único do dispositivo."""
        referencia = utilizadora.dataReferenciaCiclo
        try:
            with self._contexto.transacao() as con:
                con.execute(
                    "INSERT OR REPLACE INTO utilizadora "
                    "VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        str(utilizadora.id),
                        utilizadora.primeiroNome,
                        utilizadora.dataNascimento.isoformat(),
                        referencia.isoformat() if referencia else None,
                        utilizadora.objetivoSaude,
                        utilizadora.regiao,
                        utilizadora.modoArmazenamento,
                        utilizadora.permissaoVoz,
                        utilizadora.canalDefault,
                    ),
                )
            return True
        except sqlite3.Error:
            _log.exception("Falha ao guardar o perfil")
            return False

    def obterPerfil(self) -> Optional[Utilizadora]:
        with self._contexto.transacao() as con:
            linha = con.execute("SELECT * FROM utilizadora").fetchone()
        if linha is None:
            return None
        referencia = linha["data_referencia_ciclo"]
        return Utilizadora(
            primeiroNome=linha["primeiro_nome"],
            dataNascimento=date.fromisoformat(linha["data_nascimento"]),
            dataReferenciaCiclo=date.fromisoformat(referencia) if referencia else None,
            objetivoSaude=linha["objetivo_saude"],
            regiao=linha["regiao"],
            modoArmazenamento=linha["modo_armazenamento"],
            permissaoVoz=bool(linha["permissao_voz"]),
            canalDefault=linha["canal_default"],
            id=UUID(linha["id"]),
        )


class RepositorioCatalogosSQLite(IRepositorioCatalogos):
    def __init__(self, contexto: ContextoBaseDadosLocal) -> None:
        self._contexto = contexto

    # --- SintomaBase ---

    def guardarSintoma(self, sintoma: SintomaBase) -> None:
        """Cria ou atualiza, preservando os registos que referem o sintoma."""
        with self._contexto.transacao() as con:
            con.execute(
                "INSERT INTO sintoma_base VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (codigo) DO UPDATE SET designacao = excluded.designacao, "
                "categoria = excluded.categoria, "
                "fase_aplicavel = excluded.fase_aplicavel, "
                "limiar_alerta = excluded.limiar_alerta, ativo = excluded.ativo",
                (
                    sintoma.codigo,
                    sintoma.designacao,
                    sintoma.categoria,
                    sintoma.faseAplicavel,
                    sintoma.limiarAlerta,
                    sintoma.ativo,
                ),
            )

    def obterSintoma(self, codigo: str) -> Optional[SintomaBase]:
        with self._contexto.transacao() as con:
            linha = con.execute(
                "SELECT * FROM sintoma_base WHERE codigo = ?", (codigo,)
            ).fetchone()
        return _paraSintoma(linha) if linha else None

    def obterSintomasAtivos(self, faseMenstrual: bool) -> list[SintomaBase]:
        fase = (
            FaseAplicavel.MENSTRUAL if faseMenstrual else FaseAplicavel.INTERMENSTRUAL
        )
        with self._contexto.transacao() as con:
            linhas = con.execute(
                "SELECT * FROM sintoma_base WHERE ativo = 1 AND fase_aplicavel = ? "
                "ORDER BY rowid",
                (fase,),
            ).fetchall()
        return [_paraSintoma(linha) for linha in linhas]

    def eliminarSintoma(self, codigo: str) -> bool:
        """Só elimina sintomas nunca usados; os restantes devem ser desativados."""
        try:
            with self._contexto.transacao() as con:
                cursor = con.execute(
                    "DELETE FROM sintoma_base WHERE codigo = ?", (codigo,)
                )
                return cursor.rowcount > 0
        except sqlite3.IntegrityError as erro:
            raise ValueError(
                f"O sintoma {codigo!r} tem registos associados; desative-o."
            ) from erro

    # --- ProfissionalSaude ---

    def guardarProfissional(self, profissional: ProfissionalSaude) -> None:
        with self._contexto.transacao() as con:
            con.execute(
                "INSERT OR REPLACE INTO profissional_saude VALUES (?, ?, ?, ?, ?, ?)",
                (
                    profissional.numCedula,
                    profissional.nome,
                    profissional.especialidade,
                    profissional.clinica,
                    profissional.contacto,
                    profissional.regiao,
                ),
            )

    def obterProfissionais(self) -> list[ProfissionalSaude]:
        """Lista completa; o filtro por região/especialidade é regra de domínio."""
        with self._contexto.transacao() as con:
            linhas = con.execute(
                "SELECT * FROM profissional_saude ORDER BY num_cedula"
            ).fetchall()
        return [ProfissionalSaude(*linha) for linha in linhas]

    def eliminarProfissional(self, numCedula: str) -> bool:
        with self._contexto.transacao() as con:
            cursor = con.execute(
                "DELETE FROM profissional_saude WHERE num_cedula = ?", (numCedula,)
            )
            return cursor.rowcount > 0
