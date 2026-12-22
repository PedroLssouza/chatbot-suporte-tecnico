"""Visitantes do site (quem conversa pelo widget) e seus direitos na LGPD:
acesso/portabilidade (exportar) e eliminação (apagar)."""

from __future__ import annotations

import secrets
from uuid import UUID

from fastapi import HTTPException, Request

from . import config
from .auth import hash_token
from .conversas import transcricao
from .db import conexao


def criar(nome: str, email: str, origem: str | None, ip_hash: str) -> tuple[UUID, str]:
    token = secrets.token_urlsafe(32)
    with conexao() as con:
        vid = con.execute(
            "INSERT INTO visitantes (token_hash, nome, email, consentimento_versao,"
            " consentimento_em, ip_hash, origem) VALUES (%s, %s, %s, %s, now(), %s, %s) RETURNING id",
            (hash_token(token), nome.strip(), email.strip().lower(), config.POLITICA_VERSAO,
             ip_hash, origem),
        ).fetchone()["id"]
    return vid, token


def do_token(token: str | None) -> dict | None:
    if not token:
        return None
    with conexao() as con:
        return con.execute(
            "UPDATE visitantes SET ultimo_acesso = now() WHERE token_hash = %s"
            " RETURNING id, nome, email, consentimento_versao",
            (hash_token(token),),
        ).fetchone()


def visitante_atual(request: Request) -> dict:
    """Dependência do FastAPI: lê o token `Authorization: Bearer ...` do widget."""
    cabecalho = request.headers.get("authorization", "")
    token = cabecalho[7:] if cabecalho.lower().startswith("bearer ") else None
    v = do_token(token)
    if v is None:
        raise HTTPException(401, "Sessão expirada. Preencha seus dados para começar.")
    if v["consentimento_versao"] != config.POLITICA_VERSAO:
        # A política mudou: é preciso aceitar a nova versão.
        raise HTTPException(428, "Nossa política de privacidade foi atualizada.")
    return v


def exportar(visitante_id: UUID) -> dict | None:
    """Todos os dados do titular, em formato legível (LGPD art. 18, II e V)."""
    with conexao() as con:
        v = con.execute(
            "SELECT id, nome, email, consentimento_versao, consentimento_em, origem, criado_em,"
            " ultimo_acesso FROM visitantes WHERE id = %s", (visitante_id,)).fetchone()
        if v is None:
            return None
        conversas = con.execute(
            "SELECT id, criada_em, atualizada_em, mensagens FROM conversas"
            " WHERE visitante_id = %s ORDER BY criada_em", (visitante_id,)).fetchall()
        chamados = con.execute(
            "SELECT id, criado_em, titulo, descricao, passos_tentados, prioridade, contato, status"
            " FROM chamados WHERE visitante_id = %s ORDER BY id", (visitante_id,)).fetchall()
    return {
        "titular": v,
        "conversas": [{"id": c["id"], "criada_em": c["criada_em"], "atualizada_em": c["atualizada_em"],
                       "mensagens": transcricao(c["mensagens"])} for c in conversas],
        "chamados": chamados,
        "observacao": "Endereço IP não é guardado; mantemos apenas um código irreversível (hash) "
                      "para prevenção de abuso.",
    }


def apagar(visitante_id: UUID) -> bool:
    """Elimina o titular e suas conversas; chamados ficam anonimizados para a equipe
    saber que existiram (LGPD art. 18, VI)."""
    with conexao() as con:
        con.execute(
            "UPDATE chamados SET descricao = '[removido a pedido do titular]',"
            " passos_tentados = '[removido]', contato = '[removido]', anonimizado = TRUE,"
            " atualizado_em = now() WHERE visitante_id = %s", (visitante_id,))
        return con.execute("DELETE FROM visitantes WHERE id = %s", (visitante_id,)).rowcount > 0


def buscar_por_email(email: str) -> list[dict]:
    with conexao() as con:
        return con.execute(
            "SELECT v.id, v.nome, v.email, v.criado_em, v.ultimo_acesso,"
            " (SELECT count(*) FROM conversas c WHERE c.visitante_id = v.id) AS conversas,"
            " (SELECT count(*) FROM chamados h WHERE h.visitante_id = v.id) AS chamados"
            " FROM visitantes v WHERE lower(v.email) = lower(%s) ORDER BY v.criado_em DESC",
            (email.strip(),)).fetchall()
