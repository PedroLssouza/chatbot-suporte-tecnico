"""Banco SQLite compartilhado (usuários, sessões de login e chamados)."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

DB = Path(os.getenv("BANCO_DADOS", Path(__file__).resolve().parent.parent / "dados" / "suporte.db"))

ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    nome TEXT NOT NULL,
    senha_hash TEXT NOT NULL,
    papel TEXT NOT NULL CHECK (papel IN ('usuario', 'suporte', 'admin')),
    ativo INTEGER NOT NULL DEFAULT 1,
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS logins (
    token_hash TEXT PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    expira_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chamados (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    criado_em TEXT NOT NULL,
    usuario_id INTEGER REFERENCES usuarios(id),
    sessao TEXT NOT NULL,
    titulo TEXT NOT NULL,
    descricao TEXT NOT NULL,
    passos_tentados TEXT NOT NULL,
    prioridade TEXT NOT NULL,
    contato TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'aberto'
);
"""

_iniciado = False


def conectar() -> sqlite3.Connection:
    global _iniciado
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    if not _iniciado:
        con.executescript(ESQUEMA)
        _iniciado = True
    return con
