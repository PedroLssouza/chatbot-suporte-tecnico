"""Configurações lidas do arquivo .env / variáveis de ambiente."""

from __future__ import annotations

import os
import secrets
import warnings

from dotenv import load_dotenv

load_dotenv()


def _int(nome: str, padrao: int) -> int:
    return int(os.getenv(nome, str(padrao)))


def _bool(nome: str) -> bool:
    return os.getenv(nome, "0").strip().lower() in ("1", "true", "sim", "yes")


# IA_SIMULADA=1: respostas automáticas sem IA (rodar localmente sem chave e sem custo)
IA_SIMULADA = _bool("IA_SIMULADA")

# Banco de dados
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://chatbot:chatbot@localhost:5432/chatbot")

# Empresa e LGPD
EMPRESA_NOME = os.getenv("EMPRESA_NOME", "Empresa Exemplo")
ENCARREGADO_EMAIL = os.getenv("ENCARREGADO_EMAIL", "privacidade@empresa-exemplo.com.br")
POLITICA_VERSAO = os.getenv("POLITICA_VERSAO", "2026-12-21")
RETENCAO_CONVERSAS_DIAS = _int("RETENCAO_CONVERSAS_DIAS", 90)
RETENCAO_CHAMADOS_DIAS = _int("RETENCAO_CHAMADOS_DIAS", 365)
# Limpeza automática a cada 6 horas (desligada só nos testes)
RETENCAO_AUTOMATICA = os.getenv("RETENCAO_AUTOMATICA", "1") != "0"

# Sites onde o widget pode ser incorporado (separados por espaço)
SITES_PERMITIDOS = os.getenv("SITES_PERMITIDOS", "http://localhost:8000").split()

# Produção: cookies só por HTTPS e HSTS. Atrás de proxy (Cloud Run etc.), CONFIAR_PROXY=1.
PRODUCAO = _bool("PRODUCAO")
CONFIAR_PROXY = _bool("CONFIAR_PROXY")

# Segredo usado para anonimizar IPs (hash). Obrigatório em produção.
SEGREDO_APP = os.getenv("SEGREDO_APP", "")
if not SEGREDO_APP:
    if PRODUCAO:
        raise RuntimeError("Defina SEGREDO_APP no .env (ex.: python -c \"import secrets; print(secrets.token_hex(32))\")")
    warnings.warn("SEGREDO_APP não definido; usando um valor temporário (só para desenvolvimento).")
    SEGREDO_APP = secrets.token_hex(32)

# Login da equipe
HORAS_LOGIN_EQUIPE = _int("HORAS_LOGIN_EQUIPE", 12)
LOGINS_POR_15MIN = _int("LOGINS_POR_15MIN", 10)

# Limites de uso do chat
MSGS_POR_10MIN = _int("MSGS_POR_10MIN", 20)       # por visitante
MSGS_POR_DIA = _int("MSGS_POR_DIA", 200)          # por visitante
MSGS_POR_CONVERSA = _int("MSGS_POR_CONVERSA", 40)
MSGS_POR_10MIN_IP = _int("MSGS_POR_10MIN_IP", 60)  # por IP (vários visitantes no mesmo IP)
VISITANTES_POR_HORA_IP = _int("VISITANTES_POR_HORA_IP", 10)
