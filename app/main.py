"""Servidor web: login, página de chat e API em streaming (Server-Sent Events)."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

load_dotenv()  # antes de importar o agente, que lê variáveis de ambiente

import anthropic  # noqa: E402
from fastapi import Depends, FastAPI, HTTPException, Request, Response  # noqa: E402
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from . import auth, tickets  # noqa: E402
from .agent import mensagem_identificacao, responder  # noqa: E402
from .knowledge import BaseConhecimento  # noqa: E402
from .limites import Limitador  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
ESTATICOS = Path(__file__).resolve().parent / "static"


def _env_int(nome: str, padrao: int) -> int:
    return int(os.getenv(nome, str(padrao)))


# Limites de uso (ajuste no .env)
MSGS_POR_10MIN = _env_int("MSGS_POR_10MIN", 20)
MSGS_POR_DIA = _env_int("MSGS_POR_DIA", 200)
MSGS_POR_CONVERSA = _env_int("MSGS_POR_CONVERSA", 40)
LOGINS_POR_15MIN = _env_int("LOGINS_POR_15MIN", 10)
COOKIE_SEGURO = os.getenv("COOKIE_SEGURO", "0") == "1"  # use 1 em produção (HTTPS)

# Imagens
MAX_IMAGENS = 3
MAX_BYTES_IMAGEM = 5 * 1024 * 1024
ASSINATURAS = {
    "image/png": lambda b: b.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/jpeg": lambda b: b.startswith(b"\xff\xd8\xff"),
    "image/gif": lambda b: b[:6] in (b"GIF87a", b"GIF89a"),
    "image/webp": lambda b: b[:4] == b"RIFF" and b[8:12] == b"WEBP",
}

app = FastAPI(title="Chatbot de Suporte Técnico")
kb = BaseConhecimento(RAIZ / "conhecimento")
limitador = Limitador()

# Conversas em memória (somem ao reiniciar), separadas por usuário.
Chave = tuple[int, str]
sessoes: dict[Chave, list] = {}
contagem_msgs: defaultdict[Chave, int] = defaultdict(int)
travas: defaultdict[Chave, asyncio.Lock] = defaultdict(asyncio.Lock)


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


# --- Login --------------------------------------------------------------------

class DadosLogin(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    senha: str = Field(min_length=1, max_length=200)


@app.post("/api/login")
async def login(dados: DadosLogin, request: Request, response: Response):
    for chave in (f"login-ip:{_ip(request)}", f"login-email:{dados.email.lower()}"):
        ok, espera = limitador.permitir(chave, LOGINS_POR_15MIN, 15 * 60)
        if not ok:
            raise HTTPException(429, f"Muitas tentativas. Tente de novo em {-(-espera // 60)} min.")
    usuario = await asyncio.to_thread(auth.autenticar, dados.email, dados.senha)
    if usuario is None:
        raise HTTPException(401, "E-mail ou senha incorretos.")
    limitador.limpar(f"login-email:{dados.email.lower()}")
    token = auth.criar_login(usuario["id"])
    response.set_cookie(auth.COOKIE, token, httponly=True, samesite="strict",
                        secure=COOKIE_SEGURO, max_age=int(auth.DURACAO_LOGIN.total_seconds()))
    return {"nome": usuario["nome"], "papel": usuario["papel"]}


@app.post("/api/logout")
async def logout(request: Request, response: Response):
    token = request.cookies.get(auth.COOKIE)
    if token:
        auth.encerrar_login(token)
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/eu")
async def eu(usuario: dict = Depends(auth.usuario_atual)):
    return usuario


# --- Chat ---------------------------------------------------------------------

class Imagem(BaseModel):
    media_type: Literal["image/png", "image/jpeg", "image/gif", "image/webp"]
    dados: str = Field(max_length=MAX_BYTES_IMAGEM * 4 // 3 + 16)  # base64


class Pergunta(BaseModel):
    sessao: str = Field(min_length=8, max_length=64)
    mensagem: str = Field(default="", max_length=8000)
    imagens: list[Imagem] = Field(default_factory=list, max_length=MAX_IMAGENS)


def _montar_conteudo(p: Pergunta) -> str | list:
    if not p.mensagem.strip() and not p.imagens:
        raise HTTPException(400, "Mensagem vazia.")
    if not p.imagens:
        return p.mensagem
    blocos = []
    for img in p.imagens:
        try:
            bruto = base64.b64decode(img.dados, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(400, "Imagem corrompida.")
        if len(bruto) > MAX_BYTES_IMAGEM:
            raise HTTPException(413, "Imagem muito grande (máximo 5 MB).")
        if not ASSINATURAS[img.media_type](bruto):
            raise HTTPException(400, "Arquivo não é uma imagem válida.")
        blocos.append({"type": "image", "source": {
            "type": "base64", "media_type": img.media_type, "data": img.dados}})
    blocos.append({"type": "text", "text": p.mensagem.strip() or "(o usuário enviou só a imagem)"})
    return blocos


def _sse(dados: dict) -> str:
    return f"data: {json.dumps(dados, ensure_ascii=False)}\n\n"


@app.post("/api/chat")
async def chat(p: Pergunta, usuario: dict = Depends(auth.usuario_atual)):
    chave: Chave = (usuario["id"], p.sessao)
    conteudo = _montar_conteudo(p)

    if travas[chave].locked():
        raise HTTPException(409, "Aguarde a resposta anterior terminar.")
    if contagem_msgs[chave] >= MSGS_POR_CONVERSA:
        raise HTTPException(429, "Esta conversa ficou muito longa. Clique em \"Nova conversa\" "
                            "ou peça para abrir um chamado.")
    for nome, limite, janela in (("10min", MSGS_POR_10MIN, 600), ("dia", MSGS_POR_DIA, 86400)):
        ok, espera = limitador.permitir(f"chat-{nome}:{usuario['id']}", limite, janela)
        if not ok:
            raise HTTPException(429, f"Limite de mensagens atingido. Tente de novo em "
                                f"{-(-espera // 60)} min.")

    async def gerar():
        async with travas[chave]:
            # Trabalha numa cópia: se algo falhar, a conversa salva não fica corrompida.
            anterior = sessoes.get(chave, [])
            historico = list(anterior)
            historico.append({"role": "user", "content": conteudo})
            if not anterior:
                historico.append(mensagem_identificacao(usuario))
            try:
                async for evento in responder(historico, kb, usuario["id"], p.sessao):
                    yield _sse(evento)
                if historico[-1]["role"] == "assistant":  # volta completa: salva
                    sessoes[chave] = historico
                    contagem_msgs[chave] += 1
            except anthropic.AuthenticationError:
                yield _sse({"tipo": "erro", "texto": "Credencial da API inválida ou ausente. "
                            "Configure ANTHROPIC_API_KEY no arquivo .env."})
            except anthropic.RateLimitError:
                yield _sse({"tipo": "erro", "texto": "Muitas requisições agora. "
                            "Aguarde alguns segundos e tente de novo."})
            except anthropic.APIConnectionError:
                yield _sse({"tipo": "erro", "texto": "Sem conexão com o serviço de IA."})
            except anthropic.APIStatusError as e:
                yield _sse({"tipo": "erro", "texto": f"Erro no serviço de IA ({e.status_code})."})
            yield _sse({"tipo": "fim"})

    return StreamingResponse(gerar(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})


@app.post("/api/nova-conversa/{sessao}")
async def nova_conversa(sessao: str, usuario: dict = Depends(auth.usuario_atual)):
    chave = (usuario["id"], sessao)
    sessoes.pop(chave, None)
    contagem_msgs.pop(chave, None)
    return {"ok": True}


# --- Equipe de suporte ----------------------------------------------------------

@app.get("/api/chamados")
async def listar_chamados(_: dict = Depends(auth.exigir_suporte)):
    return tickets.listar()


@app.post("/api/recarregar-base")
async def recarregar_base(_: dict = Depends(auth.exigir_suporte)):
    """Relê a pasta conhecimento/ depois de adicionar ou editar documentos."""
    return {"trechos_indexados": kb.carregar()}


@app.get("/api/busca")
async def testar_busca(q: str, _: dict = Depends(auth.exigir_suporte)):
    if not q.strip():
        raise HTTPException(400, "consulta vazia")
    return kb.buscar(q)


# --- Páginas --------------------------------------------------------------------

@app.get("/")
async def index(request: Request):
    if auth.usuario_do_token(request.cookies.get(auth.COOKIE)) is None:
        return RedirectResponse("/login")
    return FileResponse(ESTATICOS / "index.html")


@app.get("/login")
async def pagina_login():
    return FileResponse(ESTATICOS / "login.html")


app.mount("/static", StaticFiles(directory=ESTATICOS), name="static")
