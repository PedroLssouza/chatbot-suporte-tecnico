"""Modo simulado (IA_SIMULADA=1): um robô simples, sem IA, para rodar o projeto
localmente sem chave da API e sem custo.

Ele busca a mensagem do visitante na base de conhecimento e responde com o trecho mais
relevante. Se a mensagem pedir um chamado ("chamado", "atendente", "humano" etc.), abre um
chamado de verdade. Serve para testar o widget, o painel, a LGPD e os chamados; não
entende o problema como a IA real.
"""

from __future__ import annotations

import asyncio
import re
from typing import AsyncIterator

from . import tickets
from .db import conexao
from .knowledge import BaseConhecimento

PEDIDO_CHAMADO = re.compile(r"(?i)\b(chamado|atendente|humano|pessoa|t[eé]cnico|ticket)\b")


def _texto_do_usuario(historico: list) -> tuple[str, int]:
    conteudo = next(m["content"] for m in reversed(historico) if m["role"] == "user")
    if isinstance(conteudo, str):
        return conteudo, 0
    texto = " ".join(b.get("text", "") for b in conteudo if b.get("type") == "text")
    return texto, sum(b.get("type") == "image" for b in conteudo)


def _resumo_da_conversa(historico: list) -> str:
    falas = []
    for m in historico:
        if m["role"] == "user" and isinstance(m["content"], str):
            falas.append(m["content"])
        elif m["role"] == "user":
            falas += [b.get("text", "") for b in m["content"] if b.get("type") == "text"]
    return "\n".join(f"- {f}" for f in falas if f)[:2000] or "(sem descrição)"


def _email_do_visitante(visitante_id) -> str:
    with conexao() as con:
        v = con.execute("SELECT email FROM visitantes WHERE id = %s", (visitante_id,)).fetchone()
    return v["email"] if v else "não informado"


async def _digitar(texto: str) -> AsyncIterator[dict]:
    """Envia o texto aos pedaços, como a IA real faz em streaming."""
    for pedaco in re.findall(r"\S+\s*", texto):
        yield {"tipo": "texto", "texto": pedaco}
        await asyncio.sleep(0.02)


async def responder(historico: list, kb: BaseConhecimento, visitante_id,
                    conversa_id) -> AsyncIterator[dict]:
    texto, imagens = _texto_do_usuario(historico)

    if PEDIDO_CHAMADO.search(texto):
        yield {"tipo": "ferramenta", "nome": "abrir_chamado"}
        primeira = _texto_do_usuario(historico[:1])[0] if historico else texto
        numero = await asyncio.to_thread(
            tickets.criar, visitante_id=visitante_id, conversa_id=conversa_id,
            titulo=(primeira or "Atendimento pelo chat")[:80],
            descricao=_resumo_da_conversa(historico),
            passos_tentados="Atendimento no modo simulado (sem IA).",
            prioridade="media",
            contato=await asyncio.to_thread(_email_do_visitante, visitante_id))
        yield {"tipo": "chamado", "numero": numero}
        resposta = (f"Pronto! Abri o chamado **#{numero}** para a nossa equipe, que vai entrar em "
                    "contato pelo e-mail que você informou.")
    else:
        yield {"tipo": "ferramenta", "nome": "buscar_base_conhecimento"}
        resultados = await asyncio.to_thread(kb.buscar, texto, 1)
        if resultados:
            r = resultados[0]
            resposta = (f"Encontrei isto na nossa documentação (**{r['fonte']}**):\n\n"
                        f"{r['trecho']}\n\nIsso resolveu? Se não, escreva **abrir chamado** que eu "
                        "encaminho para a equipe.")
        else:
            resposta = ("Não encontrei nada sobre isso na nossa documentação. Tente descrever com "
                        "outras palavras ou escreva **abrir chamado** para falar com a equipe.")
        if imagens:
            resposta = ("Recebi sua imagem, mas no modo simulado não consigo lê-la.\n\n" + resposta)

    resposta = "🧪 Modo simulado (resposta automática, sem IA)\n\n" + resposta
    async for evento in _digitar(resposta):
        yield evento
    historico.append({"role": "assistant", "content": [{"type": "text", "text": resposta}]})
