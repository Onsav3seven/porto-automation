"""Camada de banco de dados (SQLite): histórico, auditoria e deduplicação."""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS documentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hash TEXT UNIQUE NOT NULL,
    arquivo TEXT NOT NULL,
    numero TEXT,
    cnpj TEXT,
    valor REAL,
    status TEXT NOT NULL DEFAULT 'processado',
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS execucoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    modulo TEXT NOT NULL,
    acao TEXT NOT NULL,
    status TEXT NOT NULL,
    detalhe TEXT,
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS configuracoes (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agendamentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rotina TEXT UNIQUE NOT NULL,
    hora INTEGER NOT NULL,
    minuto INTEGER NOT NULL,
    ativo INTEGER NOT NULL DEFAULT 1,
    tipo TEXT NOT NULL DEFAULT 'diario',
    intervalo_min INTEGER,
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fluxos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT UNIQUE NOT NULL,
    etapas TEXT NOT NULL,
    criado_em TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);
"""


class Banco:
    """Acesso simples ao SQLite do aplicativo."""

    def __init__(self, caminho: Path | str | None = None):
        self.caminho = Path(caminho) if caminho else config.BANCO
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        with self.conectar() as conn:
            conn.executescript(SCHEMA)
            self._migrar(conn)

    @staticmethod
    def _migrar(conn: sqlite3.Connection) -> None:
        """Colunas novas em bancos criados por versões anteriores."""
        colunas = {linha[1] for linha in conn.execute(
            "PRAGMA table_info(agendamentos)")}
        if "tipo" not in colunas:
            conn.execute("ALTER TABLE agendamentos ADD COLUMN tipo TEXT "
                         "NOT NULL DEFAULT 'diario'")
        if "intervalo_min" not in colunas:
            conn.execute("ALTER TABLE agendamentos ADD COLUMN intervalo_min INTEGER")

    def conectar(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.caminho)
        conn.row_factory = sqlite3.Row
        return conn

    # ---------- auditoria ----------

    def registrar_execucao(self, modulo: str, acao: str, status: str,
                           detalhe: str = "") -> None:
        with self.conectar() as conn:
            conn.execute(
                "INSERT INTO execucoes (modulo, acao, status, detalhe, criado_em) "
                "VALUES (?, ?, ?, ?, ?)",
                (modulo, acao, status, detalhe, datetime.now().isoformat(timespec="seconds")),
            )

    def listar_execucoes(self, limite: int = 100) -> list[dict]:
        with self.conectar() as conn:
            linhas = conn.execute(
                "SELECT * FROM execucoes ORDER BY id DESC LIMIT ?", (limite,)
            ).fetchall()
        return [dict(linha) for linha in linhas]

    # ---------- configurações (não sensíveis) ----------

    def obter_config(self, chave: str, padrao: str = "") -> str:
        with self.conectar() as conn:
            linha = conn.execute(
                "SELECT valor FROM configuracoes WHERE chave = ?", (chave,)
            ).fetchone()
        return linha["valor"] if linha else padrao

    def definir_config(self, chave: str, valor: str) -> None:
        with self.conectar() as conn:
            conn.execute(
                "INSERT INTO configuracoes (chave, valor, atualizado_em) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor, "
                "atualizado_em = excluded.atualizado_em",
                (chave, valor, datetime.now().isoformat(timespec="seconds")),
            )

    # ---------- agendamentos ----------

    def salvar_agendamento(self, rotina: str, hora: int, minuto: int,
                           ativo: bool = True, tipo: str = "diario",
                           intervalo_min: int | None = None) -> None:
        with self.conectar() as conn:
            conn.execute(
                "INSERT INTO agendamentos "
                "(rotina, hora, minuto, ativo, tipo, intervalo_min, criado_em) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(rotina) DO UPDATE SET hora = excluded.hora, "
                "minuto = excluded.minuto, ativo = excluded.ativo, "
                "tipo = excluded.tipo, "
                "intervalo_min = excluded.intervalo_min",
                (rotina, hora, minuto, int(ativo), tipo, intervalo_min,
                 datetime.now().isoformat(timespec="seconds")),
            )

    def listar_agendamentos(self) -> list[dict]:
        with self.conectar() as conn:
            linhas = conn.execute(
                "SELECT * FROM agendamentos "
                "ORDER BY CASE tipo WHEN 'diario' THEN 0 ELSE 1 END, hora, minuto"
            ).fetchall()
        return [dict(linha) for linha in linhas]

    def remover_agendamento(self, rotina: str) -> None:
        with self.conectar() as conn:
            conn.execute("DELETE FROM agendamentos WHERE rotina = ?", (rotina,))

    # ---------- fluxos personalizados ----------

    def salvar_fluxo(self, nome: str, etapas: list[str]) -> None:
        """Grava (ou substitui) um fluxo. `etapas` = ids do catálogo."""
        import json
        agora = datetime.now().isoformat(timespec="seconds")
        with self.conectar() as conn:
            conn.execute(
                "INSERT INTO fluxos (nome, etapas, criado_em, atualizado_em) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(nome) DO UPDATE SET etapas = excluded.etapas, "
                "atualizado_em = excluded.atualizado_em",
                (nome, json.dumps(etapas, ensure_ascii=False), agora, agora),
            )

    def listar_fluxos(self) -> list[dict]:
        import json
        with self.conectar() as conn:
            linhas = conn.execute(
                "SELECT * FROM fluxos ORDER BY nome"
            ).fetchall()
        saida = []
        for linha in linhas:
            registro = dict(linha)
            try:
                registro["etapas"] = json.loads(registro["etapas"])
            except (TypeError, ValueError):
                registro["etapas"] = []
            saida.append(registro)
        return saida

    def obter_fluxo(self, nome: str) -> dict | None:
        for fluxo in self.listar_fluxos():
            if fluxo["nome"] == nome:
                return fluxo
        return None

    def remover_fluxo(self, nome: str) -> None:
        with self.conectar() as conn:
            conn.execute("DELETE FROM fluxos WHERE nome = ?", (nome,))

    # ---------- documentos (deduplicação) ----------

    @staticmethod
    def calcular_hash(caminho: Path | str) -> str:
        conteudo = Path(caminho).read_bytes()
        return hashlib.sha256(conteudo).hexdigest()

    def ja_processado(self, hash_doc: str) -> bool:
        with self.conectar() as conn:
            linha = conn.execute(
                "SELECT 1 FROM documentos WHERE hash = ?", (hash_doc,)
            ).fetchone()
        return linha is not None

    def liberar_pendentes(self) -> int:
        """Apaga os registros "pendente" para permitir reprocessamento.

        Só pendentes: documentos já lançados (status "processado"/"ok")
        continuam bloqueados pela deduplicação. Uso explícito — nunca é
        chamado automaticamente. Retorna quantos registros foram liberados.
        """
        with self.conectar() as conn:
            cursor = conn.execute(
                "DELETE FROM documentos WHERE status LIKE 'pendente%'"
            )
        return cursor.rowcount

    def registrar_documento(self, hash_doc: str, arquivo: str, numero: str,
                            cnpj: str, valor: float, status: str = "processado") -> bool:
        """Grava o documento. Retorna False se já existir (duplicata)."""
        try:
            with self.conectar() as conn:
                conn.execute(
                    "INSERT INTO documentos "
                    "(hash, arquivo, numero, cnpj, valor, status, criado_em) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (hash_doc, arquivo, numero, cnpj, valor, status,
                     datetime.now().isoformat(timespec="seconds")),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def listar_documentos(self, limite: int = 500) -> list[dict]:
        with self.conectar() as conn:
            linhas = conn.execute(
                "SELECT * FROM documentos ORDER BY id DESC LIMIT ?", (limite,)
            ).fetchall()
        return [dict(linha) for linha in linhas]
