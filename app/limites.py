"""Limite de uso por janela de tempo, guardado no PostgreSQL (vale para vários servidores)."""

from __future__ import annotations

import math

from .db import conexao


def permitir(chave: str, limite: int, janela_s: int) -> tuple[bool, int]:
    """Registra uma tentativa. Retorna (permitido, segundos até liberar)."""
    with conexao() as con:
        # Serializa tentativas da mesma chave para a contagem não "furar" em paralelo.
        con.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (chave,))
        r = con.execute(
            "SELECT count(*) AS n, min(em) AS primeiro,"
            " EXTRACT(EPOCH FROM (min(em) + make_interval(secs => %s) - now())) AS espera"
            " FROM eventos_uso WHERE chave = %s AND em > now() - make_interval(secs => %s)",
            (janela_s, chave, janela_s)).fetchone()
        if r["n"] >= limite:
            return False, max(1, math.ceil(float(r["espera"] or 1)))
        con.execute("INSERT INTO eventos_uso (chave) VALUES (%s)", (chave,))
        return True, 0


def limpar(chave: str) -> None:
    with conexao() as con:
        con.execute("DELETE FROM eventos_uso WHERE chave = %s", (chave,))
