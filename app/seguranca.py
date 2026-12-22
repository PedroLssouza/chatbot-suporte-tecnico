"""Cabeçalhos de segurança HTTP aplicados a todas as respostas."""

from __future__ import annotations

from fastapi import Request

from . import config

_CSP_BASE = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
             "script-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; "
             "object-src 'none'")

# Páginas que podem aparecer dentro de outro site (o chat do widget)
PAGINAS_INCORPORAVEIS = ("/chat",)


async def cabecalhos_seguranca(request: Request, call_next):
    resposta = await call_next(request)
    h = resposta.headers
    h["X-Content-Type-Options"] = "nosniff"
    h["Referrer-Policy"] = "strict-origin-when-cross-origin"
    h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
    caminho = request.url.path
    if caminho == "/widget.js":
        # O script do widget é carregado por outros sites.
        h["Cross-Origin-Resource-Policy"] = "cross-origin"
        h["Cache-Control"] = "public, max-age=300"
    elif caminho in PAGINAS_INCORPORAVEIS:
        sites = " ".join(config.SITES_PERMITIDOS)
        h["Content-Security-Policy"] = f"{_CSP_BASE}; frame-ancestors 'self' {sites}"
    else:
        h["Content-Security-Policy"] = f"{_CSP_BASE}; frame-ancestors 'none'"
        h["X-Frame-Options"] = "DENY"
    if caminho.startswith("/api/"):
        h["Cache-Control"] = "no-store"
    if config.PRODUCAO:
        h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return resposta
