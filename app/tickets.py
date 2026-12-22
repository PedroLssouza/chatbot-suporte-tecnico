"""Chamados (tickets) de suporte."""

from __future__ import annotations

from uuid import UUID

from .db import conexao

PRIORIDADES = ("baixa", "media", "alta", "critica")
STATUS = ("aberto", "em_andamento", "resolvido", "cancelado")


def criar(visitante_id: UUID, conversa_id: UUID, titulo: str, descricao: str,
          passos_tentados: str, prioridade: str, contato: str) -> int:
    with conexao() as con:
        return con.execute(
            "INSERT INTO chamados (visitante_id, conversa_id, titulo, descricao, passos_tentados,"
            " prioridade, contato) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (visitante_id, conversa_id, titulo, descricao, passos_tentados, prioridade, contato),
        ).fetchone()["id"]


def listar(status: str | None = None, limite: int = 200) -> list[dict]:
    sql = ("SELECT c.*, v.nome AS visitante_nome, v.email AS visitante_email FROM chamados c"
           " LEFT JOIN visitantes v ON v.id = c.visitante_id")
    args: tuple = ()
    if status:
        sql += " WHERE c.status = %s"
        args = (status,)
    sql += " ORDER BY CASE c.prioridade WHEN 'critica' THEN 0 WHEN 'alta' THEN 1"
    sql += " WHEN 'media' THEN 2 ELSE 3 END, c.id DESC LIMIT %s"
    with conexao() as con:
        return con.execute(sql, args + (limite,)).fetchall()


def obter(chamado_id: int) -> dict | None:
    with conexao() as con:
        return con.execute("SELECT * FROM chamados WHERE id = %s", (chamado_id,)).fetchone()


def mudar_status(chamado_id: int, status: str) -> bool:
    with conexao() as con:
        return con.execute("UPDATE chamados SET status = %s, atualizado_em = now() WHERE id = %s",
                           (status, chamado_id)).rowcount > 0
