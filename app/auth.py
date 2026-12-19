"""Usuários, senhas e login por cookie.

Papéis:
- usuario: conversa com o bot.
- suporte: também vê os chamados e gerencia a base de conhecimento.
- admin:   igual a suporte (reservado para gestão futura).

Gerenciar usuários pelo terminal:
    python -m app.auth criar --email ana@empresa.com --nome "Ana" --papel usuario
    python -m app.auth listar
    python -m app.auth desativar --email ana@empresa.com
    python -m app.auth senha --email ana@empresa.com
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request

from .db import conectar

COOKIE = "suporte_login"
DURACAO_LOGIN = timedelta(hours=int(os.getenv("HORAS_LOGIN", "12")))
PAPEIS = ("usuario", "suporte", "admin")
PAPEIS_SUPORTE = ("suporte", "admin")
SENHA_MINIMA = 10

_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def hash_senha(senha: str) -> str:
    sal = secrets.token_bytes(16)
    h = hashlib.scrypt(senha.encode(), salt=sal, **_SCRYPT)
    return f"scrypt${sal.hex()}${h.hex()}"


def conferir_senha(senha: str, guardado: str) -> bool:
    try:
        _, sal, h = guardado.split("$")
        calculado = hashlib.scrypt(senha.encode(), salt=bytes.fromhex(sal), **_SCRYPT)
    except ValueError:
        return False
    return hmac.compare_digest(calculado.hex(), h)


_HASH_FALSO = hash_senha(secrets.token_hex(8))  # iguala o tempo quando o e-mail não existe


def criar_usuario(email: str, nome: str, senha: str, papel: str = "usuario") -> int:
    if papel not in PAPEIS:
        raise ValueError(f"papel inválido: {papel}")
    if len(senha) < SENHA_MINIMA:
        raise ValueError(f"a senha precisa ter pelo menos {SENHA_MINIMA} caracteres")
    with conectar() as con:
        cur = con.execute(
            "INSERT INTO usuarios (email, nome, senha_hash, papel, criado_em) VALUES (?, ?, ?, ?, ?)",
            (email.strip().lower(), nome.strip(), hash_senha(senha), papel,
             _agora().isoformat(timespec="seconds")),
        )
        return cur.lastrowid


def autenticar(email: str, senha: str) -> dict | None:
    with conectar() as con:
        u = con.execute("SELECT * FROM usuarios WHERE email = ? AND ativo = 1",
                        (email.strip().lower(),)).fetchone()
    if u is None:
        conferir_senha(senha, _HASH_FALSO)
        return None
    return dict(u) if conferir_senha(senha, u["senha_hash"]) else None


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def criar_login(usuario_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with conectar() as con:
        con.execute("DELETE FROM logins WHERE expira_em < ?", (_agora().isoformat(),))
        con.execute("INSERT INTO logins (token_hash, usuario_id, expira_em) VALUES (?, ?, ?)",
                    (_hash_token(token), usuario_id, (_agora() + DURACAO_LOGIN).isoformat()))
    return token


def encerrar_login(token: str) -> None:
    with conectar() as con:
        con.execute("DELETE FROM logins WHERE token_hash = ?", (_hash_token(token),))


def usuario_do_token(token: str | None) -> dict | None:
    if not token:
        return None
    with conectar() as con:
        u = con.execute(
            "SELECT u.id, u.email, u.nome, u.papel FROM logins l JOIN usuarios u ON u.id = l.usuario_id"
            " WHERE l.token_hash = ? AND l.expira_em > ? AND u.ativo = 1",
            (_hash_token(token), _agora().isoformat()),
        ).fetchone()
    return dict(u) if u else None


# --- Dependências do FastAPI -------------------------------------------------

def usuario_atual(request: Request) -> dict:
    u = usuario_do_token(request.cookies.get(COOKIE))
    if u is None:
        raise HTTPException(401, "Faça login para continuar.")
    return u


def exigir_suporte(request: Request) -> dict:
    u = usuario_atual(request)
    if u["papel"] not in PAPEIS_SUPORTE:
        raise HTTPException(403, "Acesso restrito à equipe de suporte.")
    return u


# --- Linha de comando --------------------------------------------------------

def _cli() -> None:
    import argparse
    import getpass

    p = argparse.ArgumentParser(prog="python -m app.auth", description="Gerencia usuários")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("criar")
    c.add_argument("--email", required=True)
    c.add_argument("--nome", required=True)
    c.add_argument("--papel", choices=PAPEIS, default="usuario")
    sub.add_parser("listar")
    d = sub.add_parser("desativar")
    d.add_argument("--email", required=True)
    s = sub.add_parser("senha")
    s.add_argument("--email", required=True)
    a = p.parse_args()

    def pedir_senha() -> str:
        senha = getpass.getpass("Senha: ")
        if senha != getpass.getpass("Repita a senha: "):
            raise SystemExit("As senhas não conferem.")
        if len(senha) < SENHA_MINIMA:
            raise SystemExit(f"A senha precisa ter pelo menos {SENHA_MINIMA} caracteres.")
        return senha

    if a.cmd == "criar":
        try:
            uid = criar_usuario(a.email, a.nome, pedir_senha(), a.papel)
        except Exception as e:  # e-mail repetido, senha curta
            raise SystemExit(f"Erro: {e}")
        print(f"Usuário {uid} criado ({a.papel}).")
    elif a.cmd == "listar":
        with conectar() as con:
            for u in con.execute("SELECT id, email, nome, papel, ativo FROM usuarios ORDER BY id"):
                print(f"{u['id']:>4}  {u['email']:<35} {u['nome']:<25} {u['papel']:<8}"
                      f" {'ativo' if u['ativo'] else 'INATIVO'}")
    elif a.cmd == "desativar":
        with conectar() as con:
            n = con.execute("UPDATE usuarios SET ativo = 0 WHERE email = ?", (a.email.lower(),)).rowcount
            con.execute("DELETE FROM logins WHERE usuario_id IN (SELECT id FROM usuarios WHERE email = ?)",
                        (a.email.lower(),))
        print("Desativado." if n else "E-mail não encontrado.")
    elif a.cmd == "senha":
        nova = pedir_senha()
        with conectar() as con:
            n = con.execute("UPDATE usuarios SET senha_hash = ? WHERE email = ?",
                            (hash_senha(nova), a.email.lower())).rowcount
            con.execute("DELETE FROM logins WHERE usuario_id IN (SELECT id FROM usuarios WHERE email = ?)",
                        (a.email.lower(),))
        print("Senha alterada." if n else "E-mail não encontrado.")


if __name__ == "__main__":
    _cli()
