"""Proteção de dados pessoais (LGPD - Lei 13.709/2018).

- Minimização: CPF, número de cartão e senhas digitados no chat são mascarados antes de
  serem guardados ou enviados à IA.
- IP: nunca é guardado; só um hash com segredo, para prevenção de abuso.
- Retenção: conversas e visitantes inativos são apagados após o prazo configurado;
  chamados antigos já encerrados são anonimizados.
- Auditoria: acessos e alterações da equipe a dados pessoais ficam registrados.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import re
from pathlib import Path

from . import config
from .db import Jsonb, conexao

# --- Mascaramento de dados sensíveis ------------------------------------------

_RE_CPF = re.compile(r"(?<!\d)(\d{3})\.?(\d{3})\.?(\d{3})-?(\d{2})(?!\d)")
_RE_CARTAO = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_RE_SENHA = re.compile(
    r"(?i)\b((?:senha|password|pwd|pin)\s*[:=]\s*|minha\s+senha\s+(?:é|e)\s+)(\S+)")


def _cpf_valido(digitos: str) -> bool:
    if len(digitos) != 11 or digitos == digitos[0] * 11:
        return False
    for n in (9, 10):
        soma = sum(int(d) * (n + 1 - i) for i, d in enumerate(digitos[:n]))
        if (soma * 10 % 11) % 10 != int(digitos[n]):
            return False
    return True


def _luhn(digitos: str) -> bool:
    total = 0
    for i, d in enumerate(reversed(digitos)):
        n = int(d)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def mascarar(texto: str) -> tuple[str, list[str]]:
    """Retorna o texto com dados sensíveis trocados por marcadores e a lista do que achou."""
    achados: list[str] = []

    def cpf(m: re.Match) -> str:
        if _cpf_valido("".join(m.groups())):
            achados.append("CPF")
            return "[CPF removido]"
        return m.group(0)

    def cartao(m: re.Match) -> str:
        digitos = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digitos) <= 19 and _luhn(digitos):
            achados.append("cartão")
            return "[cartão removido]"
        return m.group(0)

    def senha(m: re.Match) -> str:
        achados.append("senha")
        return m.group(1) + "[senha removida]"

    texto = _RE_CARTAO.sub(cartao, texto)
    texto = _RE_CPF.sub(cpf, texto)
    texto = _RE_SENHA.sub(senha, texto)
    return texto, sorted(set(achados))


# --- IP anonimizado -----------------------------------------------------------

def hash_ip(ip: str) -> str:
    return hmac.new(config.SEGREDO_APP.encode(), ip.encode(), hashlib.sha256).hexdigest()[:32]


# --- Auditoria ----------------------------------------------------------------

def auditar(usuario_id: int | None, acao: str, alvo: str | None = None,
            detalhes: dict | None = None) -> None:
    with conexao() as con:
        con.execute("INSERT INTO auditoria (usuario_id, acao, alvo, detalhes) VALUES (%s, %s, %s, %s)",
                    (usuario_id, acao, alvo, Jsonb(detalhes) if detalhes else None))


def listar_auditoria(limite: int = 300) -> list[dict]:
    with conexao() as con:
        return con.execute(
            "SELECT a.em, a.acao, a.alvo, a.detalhes, e.nome AS usuario FROM auditoria a"
            " LEFT JOIN equipe e ON e.id = a.usuario_id ORDER BY a.id DESC LIMIT %s",
            (limite,)).fetchall()


# --- Retenção -----------------------------------------------------------------

def aplicar_retencao() -> dict:
    """Apaga o que passou do prazo. Roda ao iniciar o servidor e a cada 6 horas."""
    dias_conv = f"{config.RETENCAO_CONVERSAS_DIAS} days"
    dias_cham = f"{config.RETENCAO_CHAMADOS_DIAS} days"
    with conexao() as con:
        conversas = con.execute("DELETE FROM conversas WHERE atualizada_em < now() - %s::interval",
                                (dias_conv,)).rowcount
        chamados = con.execute(
            "UPDATE chamados SET descricao = '[anonimizado por prazo de retenção]',"
            " passos_tentados = '[anonimizado]', contato = '[anonimizado]', anonimizado = TRUE,"
            " visitante_id = NULL WHERE NOT anonimizado AND status IN ('resolvido', 'cancelado')"
            " AND atualizado_em < now() - %s::interval", (dias_cham,)).rowcount
        visitantes = con.execute(
            "DELETE FROM visitantes v WHERE v.ultimo_acesso < now() - %s::interval"
            " AND NOT EXISTS (SELECT 1 FROM chamados c WHERE c.visitante_id = v.id"
            " AND c.status IN ('aberto', 'em_andamento'))", (dias_conv,)).rowcount
        con.execute("DELETE FROM eventos_uso WHERE em < now() - interval '2 days'")
        con.execute("DELETE FROM logins_equipe WHERE expira_em < now()")
    resultado = {"conversas_apagadas": conversas, "chamados_anonimizados": chamados,
                 "visitantes_apagados": visitantes}
    if any(resultado.values()):
        auditar(None, "retencao_automatica", detalhes=resultado)
    return resultado


# --- Política de privacidade --------------------------------------------------

_MODELO_POLITICA = (Path(__file__).resolve().parent / "static" / "privacidade.html").read_text(
    encoding="utf-8")


def politica_html() -> str:
    valores = {
        "EMPRESA": config.EMPRESA_NOME,
        "ENCARREGADO_EMAIL": config.ENCARREGADO_EMAIL,
        "VERSAO": config.POLITICA_VERSAO,
        "RETENCAO_CONVERSAS": str(config.RETENCAO_CONVERSAS_DIAS),
        "RETENCAO_CHAMADOS": str(config.RETENCAO_CHAMADOS_DIAS),
    }
    texto = _MODELO_POLITICA
    for chave, valor in valores.items():
        texto = texto.replace("{{" + chave + "}}", html.escape(valor))
    return texto
