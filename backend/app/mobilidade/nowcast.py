"""Same-day stretch times ("nowcast") measured from the GPS of the day being predicted.

The arrivals are rebuilt from the GPS with the same rule as the challenge's
`chegadas_observadas.py` (projection on the shape, interpolation between consecutive
records up to 90 s / 1500 m apart, a new lap after going back more than 400 m). Each
stop-to-stop stretch then gives a sample `(end time, duration, available from)`, where
"available from" is the receive minute of the newest GPS record used: a prediction at
`at` only sees samples with available_from < minute(at) and end time < at.
"""

from __future__ import annotations

import bisect
import statistics
from collections import defaultdict
from dataclasses import dataclass, field

from app.mobilidade.gps import GpsRecord
from app.mobilidade.network import OFF_ROUTE_M, Network, xy


@dataclass
class Sample:
    end: float
    duration: float
    available_from: float


@dataclass
class Nowcast:
    # keys: (shape_id, stop index) and ("pair", from stop_id, to stop_id)
    by_stretch: dict[tuple, list[Sample]] = field(default_factory=dict)
    ends: dict[tuple, list[float]] = field(default_factory=dict)
    window_s: float = 3600.0  # 20 min scored lower on the holdout than 40-80 min

    @classmethod
    def from_gps(cls, net: Network, gps: dict[str, list[GpsRecord]]) -> Nowcast:
        out: dict[tuple[str, int], list[Sample]] = defaultdict(list)
        for recs in gps.values():
            i = 0
            while i < len(recs):
                j = i
                s = recs[i].shape_id
                while j < len(recs) and recs[j].shape_id == s:
                    j += 1
                run = recs[i:j]
                i = j
                shape = net.shapes.get(s)
                stops = net.stops_on_shape.get(s)
                if shape is None or not stops or len(stops) < 2 or len(run) < 2:
                    continue
                sd = [p.dist for p in stops]
                _arrivals_on_run(s, shape, sd, run, out)
        for (s, i), v in list(out.items()):
            stops = net.stops_on_shape[s]
            out[("pair", stops[i].stop_id, stops[i + 1].stop_id)].extend(v)
        nc = cls()
        nc.by_stretch = {k: sorted(v, key=lambda x: x.end) for k, v in out.items()}
        nc.ends = {k: [x.end for x in v] for k, v in nc.by_stretch.items()}
        return nc

    def samples(self, key: tuple, at: float) -> list[float]:
        """Same-day durations of a stretch, usable at `at` (see module docstring)."""
        v = self.by_stretch.get(key)
        if not v:
            return []
        minute = (at // 60) * 60
        lo = bisect.bisect_left(self.ends[key], at - self.window_s)
        return [x.duration for x in v[lo:] if x.end < at and x.available_from < minute]


def _arrivals_on_run(shape_id, shape, sd, run, out) -> None:
    prev = None
    pt = pd_ = pm = None
    seen: set[int] = set()
    last_arr: tuple[int, float, float] | None = None  # (stop index, time, avail)
    for r in run:
        px, py = xy(r.lat, r.lon)
        dist, off = shape.project(px, py, prev)
        if off > OFF_ROUTE_M:
            pt = None
            last_arr = None
            continue
        if prev is not None and dist < prev - 400:
            seen = set()
            pt = None
            last_arr = None
        if pt is not None and 0 < r.t - pt <= 90 and 0 < dist - pd_ <= 1500:
            q = bisect.bisect_right(sd, pd_)
            avail = max(pm, r.received_minute)
            while q < len(sd) and sd[q] <= dist:
                if q not in seen:
                    seen.add(q)
                    f = (sd[q] - pd_) / (dist - pd_)
                    t_arr = pt + f * (r.t - pt)
                    if last_arr is not None and last_arr[0] == q - 1:
                        dur = t_arr - last_arr[1]
                        if dur > 0:
                            out[(shape_id, q - 1)].append(
                                Sample(t_arr, dur, max(avail, last_arr[2]))
                            )
                    last_arr = (q, t_arr, avail)
                q += 1
        prev = dist
        pt, pd_, pm = r.t, dist, r.received_minute


def blend(hist: float, today: list[float], k: float) -> float:
    """Shrink today's median towards history: k is how many same-day samples history is worth."""
    if not today:
        return hist
    n = len(today)
    return (k * hist + n * statistics.median(today)) / (k + n)
