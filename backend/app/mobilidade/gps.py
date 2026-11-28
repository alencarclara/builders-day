"""Reading the challenge GPS files (.jsonl, .jsonl.gz, .jsonl.xz) and the availability rule."""

from __future__ import annotations

import datetime as dt
import gzip
import json
import lzma
from collections import defaultdict
from typing import NamedTuple


class GpsRecord(NamedTuple):
    t: float  # vehicle timestamp (datetime), epoch seconds
    lat: float
    lon: float
    shape_id: str
    servico: str
    received_minute: float  # minuto_utc, epoch seconds


def epoch(value: str | float) -> float:
    try:
        x = float(value)
        return x / 1000 if x > 1e11 else x
    except (TypeError, ValueError):
        d = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.UTC)
        return d.timestamp()


def iso(t: float) -> str:
    return dt.datetime.fromtimestamp(round(t), dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def open_text(path: str):
    if path.endswith(".xz"):
        return lzma.open(path, "rt", encoding="utf-8")
    if path.endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8")
    return open(path, encoding="utf-8")


def is_sane(t: float, minute: float) -> bool:
    """Drops wrong clocks (~3 h off) and old re-sent records, like the reference scripts."""
    return minute - 600 <= t <= minute + 120


def read_gps(paths: list[str], vehicles: set[str] | None = None) -> dict[str, list[GpsRecord]]:
    """Vehicle -> sorted, de-duplicated records. Records failing `is_sane` are dropped."""
    out: dict[str, list[GpsRecord]] = defaultdict(list)
    for path in paths:
        with open_text(path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                m = epoch(obj["minuto_utc"])
                for r in obj["registros"]:
                    vid = r.get("id_veiculo")
                    if vehicles is not None and vid not in vehicles:
                        continue
                    if r.get("latitude") is None or not r.get("datetime"):
                        continue
                    t = epoch(r["datetime"])
                    if not is_sane(t, m):
                        continue
                    out[vid].append(
                        GpsRecord(
                            t,
                            float(r["latitude"]),
                            float(r["longitude"]),
                            r.get("shape_id") or "",
                            r.get("servico") or "",
                            m,
                        )
                    )
    for vid, recs in out.items():
        recs.sort()
        dedup: list[GpsRecord] = []
        for r in recs:
            if dedup and dedup[-1].t == r.t:
                continue  # same vehicle and timestamp: keep one
            dedup.append(r)
        out[vid] = dedup
    return dict(out)


def available(records: list[GpsRecord], at: float) -> list[GpsRecord]:
    """Records usable at instant `at`: observed before it and received in an earlier minute."""
    minute = (at // 60) * 60
    return [r for r in records if r.t < at and r.received_minute < minute]
