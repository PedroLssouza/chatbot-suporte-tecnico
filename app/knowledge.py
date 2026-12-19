"""Base de conhecimento (RAG simples): lê documentos da pasta `conhecimento/`,
divide em trechos e busca os mais relevantes com BM25.

Sem dependências pesadas: funciona bem para dezenas/centenas de documentos.
Quando a base crescer, troque por embeddings + banco vetorial.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

EXTENSOES = {".md", ".txt", ".pdf"}
TAMANHO_TRECHO = 900  # caracteres por trecho (aprox.)

STOPWORDS = set(
    "a o e de da do das dos em no na nos nas um uma uns umas para por com sem que "
    "se ao aos as os ou mas meu minha seu sua isso este esta esse essa eu voce nao "
    "sim como qual quando onde ja tem ter esta estao foi ser sao the and of to in".split()
)


def _normalizar(texto: str) -> list[str]:
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return [t for t in re.findall(r"[a-z0-9]+", texto) if len(t) > 1 and t not in STOPWORDS]


def _ler_arquivo(caminho: Path) -> str:
    if caminho.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        return "\n\n".join(pagina.extract_text() or "" for pagina in PdfReader(caminho).pages)
    return caminho.read_text(encoding="utf-8", errors="ignore")


def _dividir(texto: str) -> list[str]:
    """Agrupa parágrafos em trechos de ~TAMANHO_TRECHO caracteres."""
    paragrafos = [p.strip() for p in re.split(r"\n\s*\n", texto) if p.strip()]
    trechos, atual = [], ""
    for p in paragrafos:
        if atual and len(atual) + len(p) > TAMANHO_TRECHO:
            trechos.append(atual)
            atual = p
        else:
            atual = f"{atual}\n\n{p}" if atual else p
    if atual:
        trechos.append(atual)
    return trechos


@dataclass
class Trecho:
    fonte: str
    texto: str
    tokens: Counter
    tamanho: int


class BaseConhecimento:
    def __init__(self, pasta: Path, k1: float = 1.5, b: float = 0.75):
        self.pasta = pasta
        self.k1, self.b = k1, b
        self.carregar()

    def carregar(self) -> int:
        self.trechos: list[Trecho] = []
        if self.pasta.exists():
            for caminho in sorted(self.pasta.rglob("*")):
                if caminho.suffix.lower() not in EXTENSOES or not caminho.is_file():
                    continue
                fonte = str(caminho.relative_to(self.pasta)).replace("\\", "/")
                for texto in _dividir(_ler_arquivo(caminho)):
                    tokens = _normalizar(f"{fonte} {texto}")
                    self.trechos.append(Trecho(fonte, texto, Counter(tokens), len(tokens)))

        n = len(self.trechos)
        self.media_tamanho = sum(t.tamanho for t in self.trechos) / n if n else 0
        df = Counter(tok for t in self.trechos for tok in t.tokens)
        self.idf = {tok: math.log(1 + (n - f + 0.5) / (f + 0.5)) for tok, f in df.items()}
        return n

    def buscar(self, consulta: str, k: int = 4) -> list[dict]:
        termos = _normalizar(consulta)
        if not termos or not self.trechos:
            return []
        pontuados = []
        for t in self.trechos:
            score = 0.0
            for termo in termos:
                f = t.tokens.get(termo, 0)
                if f:
                    norm = 1 - self.b + self.b * t.tamanho / self.media_tamanho
                    score += self.idf[termo] * f * (self.k1 + 1) / (f + self.k1 * norm)
            if score > 0:
                pontuados.append((score, t))
        pontuados.sort(key=lambda x: x[0], reverse=True)
        return [{"fonte": t.fonte, "trecho": t.texto} for _, t in pontuados[:k]]
