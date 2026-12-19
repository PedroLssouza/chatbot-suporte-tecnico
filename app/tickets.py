"""Chamados (tickets) de suporte."""

from __future__ import annotations

from datetime import datetime, timezone

from .db import conectar

PRIORIDADES = ("baixa", "media", "alta", "critica")


def criar(usuario_id: int, sessao: str, titulo: str, descricao: str, passos_tentados: str,
          prioridade: str, contato: str) -> int:
    with conectar() as con:
        cur = con.execute(
            "INSERT INTO chamados (criado_em, usuario_id, sessao, titulo, descricao,"
            " passos_tentados, prioridade, contato) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"), usuario_id, sessao,
             titulo, descricao, passos_tentados, prioridade, contato),
        )
        return cur.lastrowid


def listar() -> list[dict]:
    with conectar() as con:
        return [dict(r) for r in con.execute(
            "SELECT c.*, u.nome AS usuario_nome, u.email AS usuario_email FROM chamados c"
            " LEFT JOIN usuarios u ON u.id = c.usuario_id ORDER BY c.id DESC")]
