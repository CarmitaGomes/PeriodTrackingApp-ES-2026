"""Ligação, esquema e seed da base de dados SQLite local."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from threading import RLock

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS sintoma_base (
    codigo         TEXT PRIMARY KEY,
    designacao     TEXT NOT NULL,
    categoria      TEXT NOT NULL,
    fase_aplicavel TEXT NOT NULL CHECK (fase_aplicavel IN ('Menstrual', 'Intermenstrual')),
    limiar_alerta  TEXT NOT NULL CHECK (limiar_alerta IN ('Ligeiro', 'Moderado', 'Severo')),
    ativo          INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1))
);
CREATE TABLE IF NOT EXISTS profissional_saude (
    num_cedula    TEXT PRIMARY KEY,
    nome          TEXT NOT NULL,
    especialidade TEXT NOT NULL,
    clinica       TEXT NOT NULL,
    contacto      TEXT NOT NULL,
    regiao        TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS utilizadora (
    unica                 INTEGER PRIMARY KEY CHECK (unica = 1),
    id                    TEXT NOT NULL,
    primeiro_nome         TEXT NOT NULL,
    data_nascimento       TEXT NOT NULL,
    data_referencia_ciclo TEXT,
    objetivo_saude        TEXT NOT NULL,
    regiao                TEXT,
    modo_armazenamento    TEXT NOT NULL,
    permissao_voz         INTEGER NOT NULL CHECK (permissao_voz IN (0, 1)),
    canal_default         TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS registo_diario (
    data              TEXT PRIMARY KEY,
    em_fase_menstrual INTEGER NOT NULL CHECK (em_fase_menstrual IN (0, 1))
);
CREATE TABLE IF NOT EXISTS registo_sintoma (
    data           TEXT NOT NULL REFERENCES registo_diario(data) ON DELETE CASCADE,
    codigo_sintoma TEXT NOT NULL REFERENCES sintoma_base(codigo),
    intensidade    TEXT NOT NULL
                   CHECK (intensidade IN ('Ausente', 'Ligeiro', 'Moderado', 'Severo')),
    fora_da_norma  INTEGER NOT NULL CHECK (fora_da_norma IN (0, 1)),
    PRIMARY KEY (data, codigo_sintoma)
);
CREATE TABLE IF NOT EXISTS nota_clinica (
    data        TEXT PRIMARY KEY REFERENCES registo_diario(data) ON DELETE CASCADE,
    texto_livre TEXT NOT NULL,
    medicacao   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lembrete (
    id         INTEGER PRIMARY KEY,
    data_nota  TEXT NOT NULL REFERENCES nota_clinica(data) ON DELETE CASCADE,
    tipo       TEXT NOT NULL,
    horario    TEXT NOT NULL,
    frequencia TEXT NOT NULL,
    mensagem   TEXT NOT NULL,
    ativo      INTEGER NOT NULL CHECK (ativo IN (0, 1)),
    criado_em  TEXT,
    editado_em TEXT
);
"""

# Os limiares marcam um sintoma como fora da norma no relatório (R9.1). São valores
# de demonstração e carecem de validação clínica.
SEED_SINTOMAS = (
    ("FLUXO", "Fluxo menstrual", "Fluxo", "Menstrual", "Severo"),
    ("COLICAS", "Cólicas", "Dor", "Menstrual", "Severo"),
    ("CORRIMENTO", "Corrimento", "Corrimento", "Intermenstrual", "Moderado"),
    ("ENERGIA", "Falta de energia", "Energia", "Intermenstrual", "Severo"),
    ("DIGESTAO", "Desconforto digestivo", "Digestão", "Intermenstrual", "Severo"),
    ("HUMOR", "Alterações de humor", "Humor", "Intermenstrual", "Severo"),
)

# Profissionais fictícios: cédulas DEMO e domínio reservado example.com.
SEED_PROFISSIONAIS = (
    ("DEMO-001", "Dra. Exemplo Norte", "Ginecologia", "Clínica Demo Porto",
     "norte@example.com", "Norte"),
    ("DEMO-002", "Dr. Exemplo Centro", "Ginecologia", "Clínica Demo Coimbra",
     "centro@example.com", "Centro"),
    ("DEMO-003", "Dra. Exemplo Lisboa", "Ginecologia", "Clínica Demo Lisboa",
     "lisboa@example.com", "Lisboa"),
    ("DEMO-004", "Dr. Exemplo Alentejo", "Ginecologia", "Clínica Demo Évora",
     "alentejo@example.com", "Alentejo"),
    ("DEMO-005", "Dra. Exemplo Algarve", "Ginecologia", "Clínica Demo Faro",
     "algarve@example.com", "Algarve"),
)


class ContextoBaseDadosLocal:
    """Ligação única partilhada entre threads (Flask e Timer), protegida por lock."""

    def __init__(self, caminho: str = "dados_locais.sqlite") -> None:
        self._lock = RLock()
        self._conexao = sqlite3.connect(caminho, check_same_thread=False)
        self._conexao.row_factory = sqlite3.Row
        self._conexao.execute("PRAGMA foreign_keys = ON")
        self._conexao.executescript(_ESQUEMA)
        self._migrar()
        self._semear()

    def _migrar(self) -> None:
        """Acrescenta as colunas em falta em bases de dados de versões anteriores."""
        with self.transacao() as con:
            colunas = {c["name"] for c in con.execute("PRAGMA table_info(lembrete)")}
            if "criado_em" not in colunas:
                con.execute("ALTER TABLE lembrete ADD COLUMN criado_em TEXT")
                # A data real não foi guardada: usa-se a do registo associado.
                con.execute("UPDATE lembrete SET criado_em = data_nota || 'T00:00:00'")
            if "editado_em" not in colunas:
                con.execute("ALTER TABLE lembrete ADD COLUMN editado_em TEXT")

    def _semear(self) -> None:
        """Só semeia tabelas vazias, para não repor dados alterados ou apagados."""
        with self.transacao() as con:
            if not con.execute("SELECT 1 FROM sintoma_base LIMIT 1").fetchone():
                con.executemany(
                    "INSERT INTO sintoma_base VALUES (?, ?, ?, ?, ?, 1)", SEED_SINTOMAS
                )
            if not con.execute("SELECT 1 FROM profissional_saude LIMIT 1").fetchone():
                con.executemany(
                    "INSERT INTO profissional_saude VALUES (?, ?, ?, ?, ?, ?)",
                    SEED_PROFISSIONAIS,
                )

    @contextmanager
    def transacao(self) -> Iterator[sqlite3.Connection]:
        """Acesso exclusivo: commit no fim, rollback em caso de exceção."""
        with self._lock, self._conexao:
            yield self._conexao

    def fechar(self) -> None:
        with self._lock:
            self._conexao.close()
