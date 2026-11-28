"""Horários livres FICTÍCIOS para a remarcação (origem: sintetico).

Não há integração com a agenda real das unidades. Os horários são gerados de forma determinística
a partir do id da unidade e da data: a mesma unidade tem sempre os mesmos horários no mesmo dia.
"""
from __future__ import annotations

import zlib
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.contratos import Horario

FUSO = ZoneInfo("America/Sao_Paulo")
DIAS_UTEIS = 5
_GRADE = ((8, 0), (9, 30), (11, 0), (14, 0), (15, 30))


def gerar_horarios(unidade_id: str, desde: datetime) -> list[Horario]:
    """Horários dos próximos dias úteis depois de `desde`. Cerca de um terço já nasce ocupado."""
    dia = desde.astimezone(FUSO).date()
    horarios: list[Horario] = []
    uteis = 0
    while uteis < DIAS_UTEIS:
        dia += timedelta(days=1)
        if dia.weekday() >= 5:
            continue
        uteis += 1
        for h, m in _GRADE:
            hid = f"{unidade_id}-{dia:%Y%m%d}-{h:02d}{m:02d}"
            if zlib.crc32(hid.encode()) % 3 == 0:
                continue  # já ocupado por outro paciente (fictício)
            inicio = datetime(dia.year, dia.month, dia.day, h, m, tzinfo=FUSO).astimezone(timezone.utc)
            horarios.append(Horario(hid, unidade_id, inicio))
    return horarios
