"""Servidor web: widget de chat para sites, API em streaming e painel da equipe."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import re
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Literal
from uuid import UUID

from . import config  # carrega o .env antes de tudo

import anthropic  # noqa: E402
from fastapi import Depends, FastAPI, HTTPException, Request, Response  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from . import auth, conversas, db, lgpd, limites, tickets, visitantes  # noqa: E402
from .agent import mensagem_identificacao, responder  # noqa: E402
from .knowledge import BaseConhecimento  # noqa: E402
from .seguranca import cabecalhos_seguranca  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
ESTATICOS = Path(__file__).resolve().parent / "static"

MAX_IMAGENS = 3
MAX_BYTES_IMAGEM = 5 * 1024 * 1024
ASSINATURAS = {
    "image/png": lambda b: b.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/jpeg": lambda b: b.startswith(b"\xff\xd8\xff"),
    "image/gif": lambda b: b[:6] in (b"GIF87a", b"GIF89a"),
    "image/webp": lambda b: b[:4] == b"RIFF" and b[8:12] == b"WEBP",
}
RE_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")

kb = BaseConhecimento(RAIZ / "conhecimento")


async def _retencao_periodica():
    while True:
        with suppress(Exception):
            await asyncio.to_thread(lgpd.aplicar_retencao)
        await asyncio.sleep(6 * 3600)


@asynccontextmanager
async def ciclo_de_vida(_app: FastAPI):
    await asyncio.to_thread(db.abrir)
    tarefa = asyncio.create_task(_retencao_periodica()) if config.RETENCAO_AUTOMATICA else None
    yield
    if tarefa:
        tarefa.cancel()
    await asyncio.to_thread(db.fechar)


app = FastAPI(title="Chatbot de Suporte Técnico", lifespan=ciclo_de_vida,
              docs_url=None if config.PRODUCAO else "/docs", redoc_url=None)
app.middleware("http")(cabecalhos_seguranca)


def _ip(request: Request) -> str:
    if config.CONFIAR_PROXY and (xff := request.headers.get("x-forwarded-for")):
        return xff.split(",")[-1].strip()  # endereço acrescentado pelo proxy confiável
    return request.client.host if request.client else "?"


def _limitar(chave: str, limite: int, janela_s: int, mensagem: str) -> None:
    ok, espera = limites.permitir(chave, limite, janela_s)
    if not ok:
        raise HTTPException(429, f"{mensagem} Tente de novo em {-(-espera // 60)} min.")


# --- Páginas ------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def inicio():
    return RedirectResponse("/demo")


@app.get("/demo", include_in_schema=False)
def demo():
    return FileResponse(ESTATICOS / "demo.html")


@app.get("/chat", include_in_schema=False)
def pagina_chat():
    return FileResponse(ESTATICOS / "chat.html")


@app.get("/widget.js", include_in_schema=False)
def widget():
    return FileResponse(ESTATICOS / "widget.js", media_type="text/javascript")


@app.get("/privacidade", include_in_schema=False)
def privacidade():
    return HTMLResponse(lgpd.politica_html())


@app.get("/painel", include_in_schema=False)
def painel(request: Request):
    if auth.usuario_do_token(request.cookies.get(auth.COOKIE)) is None:
        return RedirectResponse("/painel/login")
    return FileResponse(ESTATICOS / "painel.html")


@app.get("/painel/login", include_in_schema=False)
def pagina_login():
    return FileResponse(ESTATICOS / "login.html")


# --- Visitante: identificação e consentimento -------------------------------------

@app.get("/api/config")
def configuracao_publica():
    return {"empresa": config.EMPRESA_NOME, "politica_versao": config.POLITICA_VERSAO,
            "max_imagens": MAX_IMAGENS, "retencao_dias": config.RETENCAO_CONVERSAS_DIAS,
            "ia_simulada": config.IA_SIMULADA}


class NovoVisitante(BaseModel):
    nome: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=254)
    aceite_politica: bool
    politica_versao: str = Field(max_length=40)
    origem: str | None = Field(default=None, max_length=300)
    website: str = Field(default="", max_length=200)  # armadilha para robôs: deve vir vazio


@app.post("/api/visitantes")
def criar_visitante(dados: NovoVisitante, request: Request):
    if dados.website:
        raise HTTPException(400, "Não foi possível iniciar o atendimento.")
    if not dados.aceite_politica:
        raise HTTPException(400, "É preciso aceitar a política de privacidade para continuar.")
    if dados.politica_versao != config.POLITICA_VERSAO:
        raise HTTPException(409, "A política de privacidade foi atualizada. Recarregue a página.")
    nome = " ".join(dados.nome.split())
    if not RE_EMAIL.match(dados.email.strip()):
        raise HTTPException(400, "E-mail inválido.")
    ip_hash = lgpd.hash_ip(_ip(request))
    _limitar(f"visitante-ip:{ip_hash}", config.VISITANTES_POR_HORA_IP, 3600,
             "Muitos atendimentos iniciados a partir desta rede.")
    origem = dados.origem if dados.origem in config.SITES_PERMITIDOS else None
    vid, token = visitantes.criar(nome, dados.email, origem, ip_hash)
    return {"token": token, "nome": nome}


@app.post("/api/visitantes/reconsentir")
def reconsentir(request: Request):
    """Aceite de uma nova versão da política, sem perder o histórico."""
    cabecalho = request.headers.get("authorization", "")
    v = visitantes.do_token(cabecalho[7:] if cabecalho.lower().startswith("bearer ") else None)
    if v is None:
        raise HTTPException(401, "Sessão expirada.")
    with db.conexao() as con:
        con.execute("UPDATE visitantes SET consentimento_versao = %s, consentimento_em = now()"
                    " WHERE id = %s", (config.POLITICA_VERSAO, v["id"]))
    return {"ok": True}


@app.get("/api/eu")
def eu(v: dict = Depends(visitantes.visitante_atual)):
    return {"nome": v["nome"], "email": v["email"]}


@app.get("/api/meus-dados")
def meus_dados(v: dict = Depends(visitantes.visitante_atual)):
    """Direito de acesso e portabilidade (LGPD art. 18, II e V)."""
    lgpd.auditar(None, "titular_exportou_dados", str(v["id"]))
    dados = visitantes.exportar(v["id"])
    return Response(json.dumps(dados, ensure_ascii=False, indent=2, default=str),
                    media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="meus-dados.json"'})


@app.delete("/api/meus-dados")
def apagar_meus_dados(v: dict = Depends(visitantes.visitante_atual)):
    """Direito de eliminação (LGPD art. 18, VI)."""
    visitantes.apagar(v["id"])
    lgpd.auditar(None, "titular_apagou_dados", str(v["id"]))
    return {"ok": True}


# --- Chat -------------------------------------------------------------------------

class Imagem(BaseModel):
    media_type: Literal["image/png", "image/jpeg", "image/gif", "image/webp"]
    dados: str = Field(max_length=MAX_BYTES_IMAGEM * 4 // 3 + 16)  # base64


class Pergunta(BaseModel):
    conversa_id: UUID | None = None
    mensagem: str = Field(default="", max_length=8000)
    imagens: list[Imagem] = Field(default_factory=list, max_length=MAX_IMAGENS)


def _montar_conteudo(p: Pergunta) -> tuple[str | list, list[str]]:
    texto, achados = lgpd.mascarar(p.mensagem.strip())
    if not texto and not p.imagens:
        raise HTTPException(400, "Mensagem vazia.")
    if not p.imagens:
        return texto, achados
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
    blocos.append({"type": "text", "text": texto or "(o usuário enviou só a imagem)"})
    return blocos, achados


def _preparar_chat(p: Pergunta, v: dict, ip_hash: str) -> tuple[dict, str | list, list[str]]:
    conteudo, achados = _montar_conteudo(p)
    _limitar(f"chat-10min:{v['id']}", config.MSGS_POR_10MIN, 600, "Limite de mensagens atingido.")
    _limitar(f"chat-dia:{v['id']}", config.MSGS_POR_DIA, 86400, "Limite diário de mensagens atingido.")
    _limitar(f"chat-ip:{ip_hash}", config.MSGS_POR_10MIN_IP, 600, "Muitas mensagens desta rede.")
    if p.conversa_id:
        conversa = conversas.obter(p.conversa_id, v["id"])
        if conversa is None:
            raise HTTPException(404, "Conversa não encontrada. Inicie uma nova.")
    else:
        conversa = conversas.obter(conversas.criar(v["id"]))
    if conversa["qtd_mensagens"] >= config.MSGS_POR_CONVERSA:
        raise HTTPException(429, "Esta conversa ficou muito longa. Inicie uma nova conversa "
                            "ou peça para abrir um chamado.")
    if not conversas.reservar(conversa["id"]):
        raise HTTPException(409, "Aguarde a resposta anterior terminar.")
    return conversa, conteudo, achados


def _sse(dados: dict) -> str:
    return f"data: {json.dumps(dados, ensure_ascii=False)}\n\n"


@app.post("/api/chat")
async def chat(p: Pergunta, request: Request, v: dict = Depends(visitantes.visitante_atual)):
    conversa, conteudo, achados = await asyncio.to_thread(
        _preparar_chat, p, v, lgpd.hash_ip(_ip(request)))
    cid = conversa["id"]

    async def gerar():
        salvo = False
        try:
            yield _sse({"tipo": "conversa", "id": str(cid)})
            if achados:
                yield _sse({"tipo": "aviso", "texto": "Para sua segurança, removemos da mensagem: "
                            f"{', '.join(achados)}. Não é preciso enviar esses dados."})
            anterior = conversa["mensagens"]
            historico = list(anterior) + [{"role": "user", "content": conteudo}]
            if not anterior:
                historico.append(mensagem_identificacao(v))
            async for evento in responder(historico, kb, v["id"], cid):
                yield _sse(evento)
            if historico[-1]["role"] == "assistant":  # volta completa: salva
                await asyncio.to_thread(conversas.salvar, cid, historico)
                salvo = True
        except anthropic.AuthenticationError:
            yield _sse({"tipo": "erro", "texto": "Serviço de IA sem credencial válida. "
                        "Avise o administrador do site."})
        except anthropic.RateLimitError:
            yield _sse({"tipo": "erro", "texto": "Muitos atendimentos agora. Aguarde alguns "
                        "segundos e tente de novo."})
        except anthropic.APIConnectionError:
            yield _sse({"tipo": "erro", "texto": "Sem conexão com o serviço de IA."})
        except anthropic.APIStatusError as e:
            yield _sse({"tipo": "erro", "texto": f"Erro no serviço de IA ({e.status_code})."})
        finally:
            if not salvo:
                await asyncio.to_thread(conversas.liberar, cid)
        yield _sse({"tipo": "fim"})

    return StreamingResponse(gerar(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/api/conversas/{conversa_id}")
def ver_conversa(conversa_id: UUID, v: dict = Depends(visitantes.visitante_atual)):
    conversa = conversas.obter(conversa_id, v["id"])
    if conversa is None:
        raise HTTPException(404, "Conversa não encontrada.")
    return {"id": conversa["id"], "mensagens": conversas.transcricao(conversa["mensagens"])}


# --- Equipe de suporte ---------------------------------------------------------------

class DadosLogin(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    senha: str = Field(min_length=1, max_length=200)


@app.post("/api/equipe/login")
def login_equipe(dados: DadosLogin, request: Request, response: Response):
    email = dados.email.strip().lower()
    for chave in (f"login-ip:{lgpd.hash_ip(_ip(request))}", f"login-email:{email}"):
        _limitar(chave, config.LOGINS_POR_15MIN, 900, "Muitas tentativas de login.")
    usuario = auth.autenticar(email, dados.senha)
    if usuario is None:
        raise HTTPException(401, "E-mail ou senha incorretos.")
    limites.limpar(f"login-email:{email}")
    token = auth.criar_login(usuario["id"])
    lgpd.auditar(usuario["id"], "login")
    response.set_cookie(auth.COOKIE, token, httponly=True, samesite="strict", secure=config.PRODUCAO,
                        max_age=int(auth.DURACAO_LOGIN.total_seconds()))
    return {"nome": usuario["nome"], "papel": usuario["papel"]}


@app.post("/api/equipe/logout")
def logout_equipe(request: Request, response: Response):
    if token := request.cookies.get(auth.COOKIE):
        auth.encerrar_login(token)
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/equipe/eu")
def equipe_eu(u: dict = Depends(auth.equipe_atual)):
    return u


@app.get("/api/equipe/chamados")
def listar_chamados(status: str | None = None, _: dict = Depends(auth.equipe_atual)):
    if status and status not in tickets.STATUS:
        raise HTTPException(400, "Status inválido.")
    return tickets.listar(status)


class NovoStatus(BaseModel):
    status: Literal["aberto", "em_andamento", "resolvido", "cancelado"]


@app.patch("/api/equipe/chamados/{chamado_id}")
def mudar_status(chamado_id: int, dados: NovoStatus, u: dict = Depends(auth.equipe_atual)):
    if not tickets.mudar_status(chamado_id, dados.status):
        raise HTTPException(404, "Chamado não encontrado.")
    lgpd.auditar(u["id"], "chamado_status", str(chamado_id), {"status": dados.status})
    return {"ok": True}


@app.get("/api/equipe/conversas/{conversa_id}")
def equipe_ver_conversa(conversa_id: UUID, u: dict = Depends(auth.equipe_atual)):
    conversa = conversas.obter(conversa_id)
    if conversa is None:
        raise HTTPException(404, "Conversa não encontrada (pode ter sido apagada).")
    lgpd.auditar(u["id"], "viu_conversa", str(conversa_id))
    return {"id": conversa["id"], "criada_em": conversa["criada_em"],
            "mensagens": conversas.transcricao(conversa["mensagens"])}


@app.get("/api/equipe/titulares")
def buscar_titular(email: str, u: dict = Depends(auth.equipe_atual)):
    if not RE_EMAIL.match(email.strip()):
        raise HTTPException(400, "E-mail inválido.")
    lgpd.auditar(u["id"], "buscou_titular", email.strip().lower())
    return visitantes.buscar_por_email(email)


@app.get("/api/equipe/titulares/{visitante_id}/dados")
def exportar_titular(visitante_id: UUID, u: dict = Depends(auth.equipe_atual)):
    dados = visitantes.exportar(visitante_id)
    if dados is None:
        raise HTTPException(404, "Titular não encontrado.")
    lgpd.auditar(u["id"], "exportou_titular", str(visitante_id))
    return Response(json.dumps(dados, ensure_ascii=False, indent=2, default=str),
                    media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="titular-{visitante_id}.json"'})


@app.delete("/api/equipe/titulares/{visitante_id}")
def apagar_titular(visitante_id: UUID, u: dict = Depends(auth.equipe_atual)):
    if not visitantes.apagar(visitante_id):
        raise HTTPException(404, "Titular não encontrado.")
    lgpd.auditar(u["id"], "apagou_titular", str(visitante_id))
    return {"ok": True}


@app.post("/api/equipe/base/recarregar")
def recarregar_base(u: dict = Depends(auth.equipe_atual)):
    n = kb.carregar()
    lgpd.auditar(u["id"], "recarregou_base", detalhes={"trechos": n})
    return {"trechos_indexados": n}


@app.get("/api/equipe/auditoria")
def auditoria(_: dict = Depends(auth.exigir_admin)):
    return lgpd.listar_auditoria()


app.mount("/static", StaticFiles(directory=ESTATICOS), name="static")
