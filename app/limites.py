"""Limite de uso por janela de tempo (em memória; vale para um processo só).
Com vários servidores, troque por Redis."""

from __future__ import annotations

import math
import time
from collections import defaultdict, deque


class Limitador:
    def __init__(self) -> None:
        self._eventos: defaultdict[str, deque[float]] = defaultdict(deque)

    def permitir(self, chave: str, limite: int, janela_s: float) -> tuple[bool, int]:
        """Registra uma tentativa. Retorna (permitido, segundos até liberar)."""
        agora = time.monotonic()
        fila = self._eventos[chave]
        while fila and fila[0] <= agora - janela_s:
            fila.popleft()
        if len(fila) >= limite:
            return False, math.ceil(fila[0] + janela_s - agora)
        fila.append(agora)
        return True, 0

    def limpar(self, chave: str) -> None:
        self._eventos.pop(chave, None)
