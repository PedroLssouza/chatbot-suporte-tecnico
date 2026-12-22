"""Conexão com o PostgreSQL (pool de conexões síncronas).

As funções que acessam o banco são síncronas; nas rotas assíncronas elas rodam em
threads (`asyncio.to_thread`). Isso evita problemas do driver assíncrono no Windows.
"""

from __future__ import annotations

from pathlib import Path

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb  # noqa: F401  (reexportado para os outros módulos)
from psycopg_pool import ConnectionPool

from . import config

ESQUEMA = (Path(__file__).resolve().parent / "schema.sql").read_text(encoding="utf-8")

_pool: ConnectionPool | None = None


def abrir(url: str | None = None) -> None:
    global _pool
    if _pool is not None:
        return
    _pool = ConnectionPool(url or config.DATABASE_URL, min_size=1, max_size=10,
                           kwargs={"row_factory": dict_row}, open=True)
    with _pool.connection() as con:
        con.execute(ESQUEMA)


def fechar() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def conexao():
    """Uso: `with conexao() as con: con.execute(...)`. Faz commit ao sair sem erro."""
    if _pool is None:
        abrir()
    return _pool.connection()
