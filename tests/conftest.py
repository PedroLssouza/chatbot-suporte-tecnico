"""Configuração dos testes.

Os testes usam um banco PostgreSQL SEPARADO, cujo nome precisa terminar em "_teste"
(todas as tabelas dele são apagadas). Por padrão é o mesmo servidor do DATABASE_URL do
.env com o banco "chatbot_teste"; para outro, defina TEST_DATABASE_URL.

    python -m pytest
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from dotenv import dotenv_values

_env = dotenv_values(Path(__file__).resolve().parent.parent / ".env")
URL = os.getenv("TEST_DATABASE_URL") or (_env.get("DATABASE_URL") or "").rsplit("/", 1)[0] + "/chatbot_teste"
if not URL.split("?")[0].endswith("_teste"):
    raise RuntimeError("Por segurança, o banco de testes precisa ter um nome terminado em '_teste'.")

# Precisa vir antes de importar o app (variáveis de ambiente têm prioridade sobre o .env).
os.environ.update({
    "DATABASE_URL": URL,
    "ANTHROPIC_API_KEY": "sk-teste",
    "SEGREDO_APP": "segredo-de-teste",
    "POLITICA_VERSAO": "2026-12-21",
    "MSGS_POR_10MIN": "6",
    "MSGS_POR_CONVERSA": "4",
    "PRODUCAO": "0",
    "RETENCAO_AUTOMATICA": "0",  # os testes chamam a retenção diretamente
    "IA_SIMULADA": "0",          # cada teste escolhe; não depende do .env de quem roda
    "SITES_PERMITIDOS": "http://localhost:8000",
})

from anthropic.types.beta import (  # noqa: E402
    BetaMessage, BetaTextBlock, BetaThinkingBlock, BetaToolUseBlock, BetaUsage,
)
from fastapi.testclient import TestClient  # noqa: E402

from app import agent, db, main  # noqa: E402

TABELAS = "auditoria, eventos_uso, chamados, conversas, visitantes, logins_equipe, equipe"


@pytest.fixture(scope="session")
def cliente():
    with db.conexao() as con:
        con.execute(f"DROP TABLE IF EXISTS {TABELAS} CASCADE")
    db.fechar()
    with TestClient(main.app) as c:  # abre o banco e cria as tabelas
        yield c


@pytest.fixture(autouse=True)
def banco_limpo(cliente):
    with db.conexao() as con:
        con.execute(f"TRUNCATE {TABELAS} RESTART IDENTITY CASCADE")
    cliente.cookies.clear()
    yield


# --- IA simulada ------------------------------------------------------------------

def texto(t: str):
    return BetaTextBlock.construct(type="text", text=t, citations=None)


def pensamento():
    return BetaThinkingBlock.construct(type="thinking", thinking="", signature="assinatura-xyz")


def ferramenta(nome: str, entrada: dict, id_: str = "toolu_1"):
    return BetaToolUseBlock.construct(type="tool_use", id=id_, name=nome, input=entrada)


def mensagem(blocos: list, parada: str = "end_turn"):
    return BetaMessage.construct(
        id="msg_teste", type="message", role="assistant", model=agent.MODELO, content=blocos,
        stop_reason=parada, stop_sequence=None,
        usage=BetaUsage.construct(input_tokens=10, output_tokens=10))


class _Stream:
    def __init__(self, msg):
        self.msg = msg

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    def __aiter__(self):
        async def eventos():
            for b in self.msg.content:
                if b.type == "text":
                    yield SimpleNamespace(type="text", text=b.text)
        return eventos()

    async def get_final_message(self):
        return self.msg


class ClaudeFalso:
    """Substitui o cliente da Anthropic: devolve respostas pré-definidas, em ordem,
    e guarda o que foi enviado em cada chamada."""

    def __init__(self):
        self.respostas: list = []
        self.chamadas: list[dict] = []
        self.beta = self
        self.messages = self

    def stream(self, **kwargs):
        import copy
        self.chamadas.append(copy.deepcopy(kwargs))
        if not self.respostas:
            return _Stream(mensagem([texto("ok")]))
        return _Stream(self.respostas.pop(0))


@pytest.fixture
def claude(monkeypatch):
    falso = ClaudeFalso()
    monkeypatch.setattr(agent, "client", falso)
    return falso
