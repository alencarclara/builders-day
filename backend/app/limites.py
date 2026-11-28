"""Limites de custo (PLANO 0.2): execuções do agente por hora, no total e por endereço IP.

Valem para toda rota que chama o modelo ou envia aviso. Contagem em memória: a aplicação
roda numa instância só (PLANO 2.1); um reinício zera a janela.
"""
from __future__ import annotations

import os
import threading
import time
from collections import deque

from fastapi import HTTPException, Request

JANELA_S = 3600


class Limitador:
    def __init__(self, total_por_hora: int, por_ip_por_hora: int, relogio=time.monotonic):
        self.total_por_hora, self.por_ip_por_hora = total_por_hora, por_ip_por_hora
        self._relogio = relogio
        self._trava = threading.Lock()
        self._todas: deque[float] = deque()
        self._por_ip: dict[str, deque[float]] = {}

    def _limpar(self, fila: deque[float], agora: float) -> None:
        while fila and fila[0] <= agora - JANELA_S:
            fila.popleft()

    def registrar(self, ip: str) -> None:
        """Conta uma execução; levanta 429 se passar do limite (e aí não conta)."""
        with self._trava:
            agora = self._relogio()
            self._limpar(self._todas, agora)
            fila = self._por_ip.setdefault(ip, deque())
            self._limpar(fila, agora)
            if len(self._todas) >= self.total_por_hora:
                raise HTTPException(429, f"Limite de {self.total_por_hora} execuções do agente por hora atingido. "
                                         "Tente de novo em alguns minutos.")
            if len(fila) >= self.por_ip_por_hora:
                raise HTTPException(429, f"Limite de {self.por_ip_por_hora} execuções por hora para este endereço. "
                                         "Tente de novo em alguns minutos.")
            self._todas.append(agora)
            fila.append(agora)


limitador = Limitador(int(os.environ.get("LIMITE_EXECUCOES_HORA", "40")),
                      int(os.environ.get("LIMITE_EXECUCOES_IP_HORA", "10")))
# Envio real de avisos por e-mail: pedidos por hora, no total e por endereço IP.
limitador_de_envio = Limitador(int(os.environ.get("LIMITE_ENVIOS_HORA", "30")),
                               int(os.environ.get("LIMITE_ENVIOS_IP_HORA", "5")))


def ip_de(request: Request) -> str:
    """IP de quem chamou. Atrás do proxy do Railway, vem no X-Forwarded-For."""
    encaminhado = request.headers.get("x-forwarded-for", "")
    if encaminhado:
        return encaminhado.split(",")[0].strip()
    return request.client.host if request.client else "desconhecido"


def contar_execucao(request: Request) -> None:
    limitador.registrar(ip_de(request))
