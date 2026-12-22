"""Login da equipe de suporte (painel) e hash de senhas.

Papéis: `suporte` (chamados, conversas, pedidos LGPD) e `admin` (tudo isso e o
registro de auditoria).

Gerenciar a equipe pelo terminal:
    python -m app.auth criar --email ti@empresa.com --nome "Equipe TI" --papel suporte
    python -m app.auth listar
    python -m app.auth senha --email ti@empresa.com
    python -m app.auth desativar --email ti@empresa.com
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta

from fastapi import HTTPException, Request

from . import config
from .db import conexao

COOKIE = "painel_login"
DURACAO_LOGIN = timedelta(hours=config.HORAS_LOGIN_EQUIPE)
PAPEIS = ("suporte", "admin")
SENHA_MINIMA = 12

_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}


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


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def validar_senha(senha: str) -> None:
    if len(senha) < SENHA_MINIMA:
        raise ValueError(f"a senha precisa ter pelo menos {SENHA_MINIMA} caracteres")
    if senha.isalpha() or senha.isdigit():
        raise ValueError("a senha precisa misturar letras e números ou símbolos")


def criar_usuario(email: str, nome: str, senha: str, papel: str = "suporte") -> int:
    if papel not in PAPEIS:
        raise ValueError(f"papel inválido: {papel}")
    validar_senha(senha)
    with conexao() as con:
        return con.execute(
            "INSERT INTO equipe (email, nome, senha_hash, papel) VALUES (%s, %s, %s, %s) RETURNING id",
            (email.strip().lower(), nome.strip(), hash_senha(senha), papel),
        ).fetchone()["id"]


def autenticar(email: str, senha: str) -> dict | None:
    with conexao() as con:
        u = con.execute("SELECT * FROM equipe WHERE email = %s AND ativo",
                        (email.strip().lower(),)).fetchone()
    if u is None:
        conferir_senha(senha, _HASH_FALSO)
        return None
    return u if conferir_senha(senha, u["senha_hash"]) else None


def criar_login(usuario_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with conexao() as con:
        con.execute("DELETE FROM logins_equipe WHERE expira_em < now()")
        con.execute("INSERT INTO logins_equipe (token_hash, usuario_id, expira_em)"
                    " VALUES (%s, %s, now() + %s)", (hash_token(token), usuario_id, DURACAO_LOGIN))
    return token


def encerrar_login(token: str) -> None:
    with conexao() as con:
        con.execute("DELETE FROM logins_equipe WHERE token_hash = %s", (hash_token(token),))


def usuario_do_token(token: str | None) -> dict | None:
    if not token:
        return None
    with conexao() as con:
        return con.execute(
            "SELECT u.id, u.email, u.nome, u.papel FROM logins_equipe l"
            " JOIN equipe u ON u.id = l.usuario_id"
            " WHERE l.token_hash = %s AND l.expira_em > now() AND u.ativo",
            (hash_token(token),),
        ).fetchone()


# --- Dependências do FastAPI (rotas síncronas: rodam em thread) -------------

def equipe_atual(request: Request) -> dict:
    u = usuario_do_token(request.cookies.get(COOKIE))
    if u is None:
        raise HTTPException(401, "Faça login para continuar.")
    return u


def exigir_admin(request: Request) -> dict:
    u = equipe_atual(request)
    if u["papel"] != "admin":
        raise HTTPException(403, "Acesso restrito a administradores.")
    return u


# --- Linha de comando --------------------------------------------------------

def _cli() -> None:
    import argparse
    import getpass

    p = argparse.ArgumentParser(prog="python -m app.auth", description="Gerencia a equipe de suporte")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("criar")
    c.add_argument("--email", required=True)
    c.add_argument("--nome", required=True)
    c.add_argument("--papel", choices=PAPEIS, default="suporte")
    sub.add_parser("listar")
    for nome in ("desativar", "senha"):
        sub.add_parser(nome).add_argument("--email", required=True)
    a = p.parse_args()

    def pedir_senha() -> str:
        senha = getpass.getpass("Senha: ")
        if senha != getpass.getpass("Repita a senha: "):
            raise SystemExit("As senhas não conferem.")
        try:
            validar_senha(senha)
        except ValueError as e:
            raise SystemExit(f"Senha fraca: {e}.")
        return senha

    email = getattr(a, "email", "").lower()
    if a.cmd == "criar":
        try:
            uid = criar_usuario(email, a.nome, pedir_senha(), a.papel)
        except Exception as e:  # e-mail repetido etc.
            raise SystemExit(f"Erro: {e}")
        print(f"Usuário {uid} criado ({a.papel}).")
    elif a.cmd == "listar":
        with conexao() as con:
            for u in con.execute("SELECT id, email, nome, papel, ativo FROM equipe ORDER BY id"):
                print(f"{u['id']:>4}  {u['email']:<35} {u['nome']:<25} {u['papel']:<8}"
                      f" {'ativo' if u['ativo'] else 'INATIVO'}")
    elif a.cmd == "desativar":
        with conexao() as con:
            n = con.execute("UPDATE equipe SET ativo = FALSE WHERE email = %s", (email,)).rowcount
            con.execute("DELETE FROM logins_equipe WHERE usuario_id IN"
                        " (SELECT id FROM equipe WHERE email = %s)", (email,))
        print("Desativado." if n else "E-mail não encontrado.")
    elif a.cmd == "senha":
        nova = pedir_senha()
        with conexao() as con:
            n = con.execute("UPDATE equipe SET senha_hash = %s WHERE email = %s",
                            (hash_senha(nova), email)).rowcount
            con.execute("DELETE FROM logins_equipe WHERE usuario_id IN"
                        " (SELECT id FROM equipe WHERE email = %s)", (email,))
        print("Senha alterada." if n else "E-mail não encontrado.")


if __name__ == "__main__":
    _cli()
