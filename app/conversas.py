"""Conversas guardadas no banco. `mensagens` é o histórico exatamente como enviado ao
modelo (inclui blocos de raciocínio e de ferramentas, que precisam voltar intactos)."""

from __future__ import annotations

from uuid import UUID

from .db import Jsonb, conexao

TEMPO_RESERVA = "3 minutes"  # trava uma conversa enquanto a IA responde


def criar(visitante_id: UUID) -> UUID:
    with conexao() as con:
        return con.execute("INSERT INTO conversas (visitante_id) VALUES (%s) RETURNING id",
                           (visitante_id,)).fetchone()["id"]


def obter(conversa_id: UUID, visitante_id: UUID | None = None) -> dict | None:
    sql = "SELECT * FROM conversas WHERE id = %s"
    args: tuple = (conversa_id,)
    if visitante_id is not None:  # o visitante só acessa as próprias conversas
        sql += " AND visitante_id = %s"
        args += (visitante_id,)
    with conexao() as con:
        return con.execute(sql, args).fetchone()


def reservar(conversa_id: UUID) -> bool:
    """Marca a conversa como ocupada. Falha se outra resposta estiver em andamento
    (funciona mesmo com vários servidores)."""
    with conexao() as con:
        return con.execute(
            "UPDATE conversas SET ocupada_ate = now() + %s::interval WHERE id = %s"
            " AND (ocupada_ate IS NULL OR ocupada_ate < now()) RETURNING id",
            (TEMPO_RESERVA, conversa_id)).fetchone() is not None


def liberar(conversa_id: UUID) -> None:
    with conexao() as con:
        con.execute("UPDATE conversas SET ocupada_ate = NULL WHERE id = %s", (conversa_id,))


def salvar(conversa_id: UUID, mensagens: list) -> None:
    with conexao() as con:
        con.execute(
            "UPDATE conversas SET mensagens = %s, qtd_mensagens = qtd_mensagens + 1,"
            " atualizada_em = now(), ocupada_ate = NULL WHERE id = %s",
            (Jsonb(mensagens), conversa_id))


def transcricao(mensagens: list) -> list[dict]:
    """Versão legível da conversa: só o que o usuário escreveu e o que o bot respondeu."""
    saida = []
    for m in mensagens:
        if m["role"] not in ("user", "assistant"):
            continue
        conteudo = m["content"]
        if isinstance(conteudo, str):
            texto, imagens = conteudo, 0
        else:
            partes = [b.get("text", "") for b in conteudo if b.get("type") == "text"]
            texto = "\n\n".join(p for p in partes if p)
            imagens = sum(b.get("type") == "image" for b in conteudo)
        if texto or imagens:
            papel = "visitante" if m["role"] == "user" else "assistente"
            if saida and saida[-1]["papel"] == papel == "assistente":
                saida[-1]["texto"] += "\n\n" + texto  # texto antes e depois de uma ferramenta
            else:
                saida.append({"papel": papel, "texto": texto, "imagens": imagens})
    return saida
