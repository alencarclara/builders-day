"""Level 1: arrival time of a vehicle at a stop.

Method (code, no LLM):
1. Learn the typical time of each stretch between consecutive stops of a shape
   (shape_id + stop pair) from the observed arrivals of past Saturdays.
2. Project the vehicle's last available GPS records on its shape to get its position.
3. Prediction = time of the last usable record + remaining time to the stop, i.e. the
   unfinished part of the current stretch plus the full stretches up to the stop.

Fallback cascade for a stretch with no history: same stop pair seen on another shape,
then the shape's typical speed, then the line's, then the network's. If the vehicle cannot
be placed on its shape at all: 1.3 min per stop ahead, or straight-line distance.

Public entry points: `ArrivalModel.train(...)`, `vehicle_state(...)`, `predict_arrival(...)`.
"""

from __future__ import annotations

import csv
import gzip
import lzma
import math
import pickle
import statistics
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.mobilidade.gps import GpsRecord, available, epoch
from app.mobilidade.network import OFF_ROUTE_M, Network, xy
from app.mobilidade.nowcast import Nowcast, blend

MAX_STRETCH_S = 1200.0  # a single stop-to-stop stretch slower than this is not "typical"
DEFAULT_SPEED = 4.0  # m/s (~14 km/h), used only when nothing better is known
SECONDS_PER_STOP = 78.0  # the challenge's rule of thumb: 1.3 min per stop ahead
# Tuned on two historical holdout days (21/11 and 14/11, each predicted with a model
# trained on the other two Saturdays). See scripts/gerar_previsoes.py holdout.
NOWCAST_K = 3.0  # same-day samples needed to weigh as much as the historical estimate
PACE_ALPHA = 0.1  # how much the vehicle's own recent pace bends the estimate
PACE_CLIP = (0.5, 2.5)
CALIB_START_S = 720.0  # beyond 12 min ahead the estimate is shrunk slightly...
CALIB_GAMMA = 0.09  # ...because only arrivals within 20 min are ever scored


def _open_csv(path: str):
    if path.endswith(".xz"):
        return lzma.open(path, "rt", newline="", encoding="utf-8-sig")
    if path.endswith(".gz"):
        return gzip.open(path, "rt", newline="", encoding="utf-8-sig")
    return open(path, newline="", encoding="utf-8-sig")


def _robust_center(values: list[float]) -> float:
    """Median (a 10% trimmed mean was tried and scored lower on the holdout)."""
    return statistics.median(values)


@dataclass
class ArrivalModel:
    net: Network
    stretch_time: dict[tuple[str, int], float] = field(default_factory=dict)
    pair_time: dict[tuple[str, str], float] = field(default_factory=dict)
    shape_speed: dict[str, float] = field(default_factory=dict)
    service_speed: dict[str, float] = field(default_factory=dict)
    global_speed: float = DEFAULT_SPEED

    # ---------------------------------------------------------------- training
    @classmethod
    def train(cls, net: Network, arrival_files: Iterable[str]) -> ArrivalModel:
        """Learn stretch times from `chegadas-observadas*.csv[.gz]` files."""
        by_run: dict[tuple[str, str, str], list[tuple[float, int]]] = defaultdict(list)
        for path in arrival_files:
            with _open_csv(path) as f:
                for r in csv.DictReader(f):
                    t = epoch(r["chegada_observada"])
                    # the file name (day) is part of the key: never chain two days
                    by_run[(path, r["id_veiculo"], r["shape_id"])].append(
                        (t, int(r["stop_sequence"]))
                    )
        samples: dict[tuple[str, int], list[float]] = defaultdict(list)
        index_cache: dict[str, dict[int, int]] = {}
        for (_, _, shape_id), arr in by_run.items():
            if shape_id not in net.stops_on_shape:
                continue
            idx = index_cache.setdefault(shape_id, net.stop_index(shape_id))
            arr.sort()
            for (t0, s0), (t1, s1) in zip(arr, arr[1:], strict=False):
                i0, i1 = idx.get(s0), idx.get(s1)
                if i0 is None or i1 is None or i1 != i0 + 1:
                    continue
                dt_ = t1 - t0
                if 0 < dt_ <= MAX_STRETCH_S:
                    samples[(shape_id, i0)].append(dt_)
        model = cls(net)
        pair_samples: dict[tuple[str, str], list[float]] = defaultdict(list)
        shape_tot: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        for (shape_id, i), vals in samples.items():
            center = _robust_center(vals)
            model.stretch_time[(shape_id, i)] = center
            stops = net.stops_on_shape[shape_id]
            a, b = stops[i], stops[i + 1]
            pair_samples[(a.stop_id, b.stop_id)].extend(vals)
            acc = shape_tot[shape_id]
            acc[0] += (b.dist - a.dist) * len(vals)
            acc[1] += center * len(vals)
        model.pair_time = {k: _robust_center(v) for k, v in pair_samples.items()}
        svc_tot: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        g = [0.0, 0.0]
        for shape_id, (dist, secs) in shape_tot.items():
            if secs > 0:
                model.shape_speed[shape_id] = dist / secs
                svc = net.shape_service.get(shape_id, "")
                svc_tot[svc][0] += dist
                svc_tot[svc][1] += secs
                g[0] += dist
                g[1] += secs
        model.service_speed = {k: d / s for k, (d, s) in svc_tot.items() if s > 0 and k}
        if g[1] > 0:
            model.global_speed = g[0] / g[1]
        return model

    def save(self, path: str) -> None:
        with open(path, "wb") as f:
            pickle.dump(self, f, protocol=pickle.HIGHEST_PROTOCOL)

    @staticmethod
    def load(path: str) -> ArrivalModel:
        with open(path, "rb") as f:
            return pickle.load(f)

    # ---------------------------------------------------------------- travel time
    def _speed(self, shape_id: str) -> float:
        if shape_id in self.shape_speed:
            return self.shape_speed[shape_id]
        svc = self.net.shape_service.get(shape_id, "")
        return self.service_speed.get(svc, self.global_speed)

    def stretch_seconds(
        self, shape_id: str, i: int, nowcast: Nowcast | None = None, at: float | None = None
    ) -> float:
        """Typical time from stop i to stop i+1 of the shape (with the fallback cascade),
        pulled towards today's measured times when a `nowcast` is given."""
        stops = self.net.stops_on_shape[shape_id]
        a, b = stops[i], stops[i + 1]
        t = self.stretch_time.get((shape_id, i))
        if t is None:
            t = self.pair_time.get((a.stop_id, b.stop_id))
            if t is None:
                t = (b.dist - a.dist) / self._speed(shape_id)
        if nowcast is not None and at is not None:
            today = nowcast.samples((shape_id, i), at)
            if not today:  # same stop pair served by another line today
                today = nowcast.samples(("pair", a.stop_id, b.stop_id), at)
            t = blend(t, today, NOWCAST_K)
        return t

    def travel_seconds(
        self,
        shape_id: str,
        start: float,
        end: float,
        nowcast: Nowcast | None = None,
        at: float | None = None,
    ) -> float:
        """Typical time to go from distance `start` to `end` along the shape."""
        if end <= start:
            return 0.0
        stops = self.net.stops_on_shape.get(shape_id) or []
        if len(stops) < 2:
            return (end - start) / self._speed(shape_id)
        total = 0.0
        first, last = stops[0].dist, stops[-1].dist
        if start < first:  # before the first stop: speed only
            total += (min(end, first) - start) / self._speed(shape_id)
            start = first
        if end > last:
            total += (end - max(start, last)) / self._speed(shape_id)
            end = last
        for i in range(len(stops) - 1):
            a, b = stops[i].dist, stops[i + 1].dist
            if b <= start or a >= end:
                continue
            lo, hi = max(a, start), min(b, end)
            if hi > lo and b > a:
                total += (hi - lo) / (b - a) * self.stretch_seconds(shape_id, i, nowcast, at)
        return total


# -------------------------------------------------------------------- vehicle state
@dataclass
class VehicleState:
    """Where a vehicle is on its shape, from the GPS available at `at`."""

    at: float
    last_time: float | None = None
    last_lat: float | None = None
    last_lon: float | None = None
    shape_id: str = ""
    servico: str = ""
    position: float | None = None  # metres along the shape; None if not placed on it
    track: list[tuple[float, float]] = field(default_factory=list)  # (t, dist) on-route


def vehicle_state(
    model: ArrivalModel, records: list[GpsRecord], at: float, max_records: int = 40
) -> VehicleState:
    """Position of the vehicle at `at`, applying the challenge's availability rule.

    `records` are the vehicle's GPS records (any order, may include future ones: they are
    filtered). Wrong clocks and old re-sent records should already be dropped by `read_gps`.
    """
    usable = sorted(available(records, at))
    state = VehicleState(at=at)
    if not usable:
        return state
    last = usable[-1]
    state.last_time, state.last_lat, state.last_lon = last.t, last.lat, last.lon
    state.shape_id, state.servico = last.shape_id, last.servico
    shape = model.net.shapes.get(last.shape_id)
    if shape is None or last.shape_id not in model.net.stops_on_shape:
        return state
    j = len(usable)
    while j > 0 and usable[j - 1].shape_id == last.shape_id:
        j -= 1
    run = usable[j:][-max_records:]
    prev = None
    off = math.inf
    track: list[tuple[float, float]] = []
    for r in run:
        px, py = xy(r.lat, r.lon)
        d, off = shape.project(px, py, prev)
        if off <= OFF_ROUTE_M:
            prev = d
            track.append((r.t, d))
    if prev is not None and off <= OFF_ROUTE_M:
        state.position = prev
        state.track = track
    return state


def recent_pace(model: ArrivalModel, state: VehicleState) -> float:
    """Actual / typical time over the vehicle's last 1-10 minutes on its shape (1 = typical)."""
    if not state.track:
        return 1.0
    t1, d1 = state.track[-1]
    for t0, d0 in state.track:
        if 60 <= t1 - t0 <= 600:
            expected = model.travel_seconds(state.shape_id, d0, d1)
            if expected < 30:
                return 1.0
            return min(max((t1 - t0) / expected, PACE_CLIP[0]), PACE_CLIP[1])
    return 1.0


def _target_index(model: ArrivalModel, state: VehicleState, stop_id: str) -> int | None:
    stops = model.net.stops_on_shape.get(state.shape_id) or []
    pos = state.position if state.position is not None else -math.inf
    for margin in (30.0, -200.0):
        for i, s in enumerate(stops):
            if s.stop_id == stop_id and s.dist > pos + margin:
                return i
    return None


def _haversine(a: float, b: float, c: float, d: float) -> float:
    p1, p2 = math.radians(a), math.radians(c)
    x = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    )
    return 2 * 6371000 * math.asin(math.sqrt(x))


def predict_arrival(
    model: ArrivalModel,
    state: VehicleState,
    stop_id: str,
    stops_ahead: int | None = None,
    nowcast: Nowcast | None = None,
) -> float:
    """Predicted arrival (epoch seconds, UTC) of the vehicle described by `state` at `stop_id`.

    `stops_ahead` (1 = next stop) is only used by the last fallback, when the vehicle
    cannot be placed on its shape. Never returns a time before `state.at`.
    """
    at = state.at
    if state.position is not None:
        i = _target_index(model, state, stop_id)
        if i is not None:
            stop = model.net.stops_on_shape[state.shape_id][i]
            secs = model.travel_seconds(state.shape_id, state.position, stop.dist, nowcast, at)
            secs *= recent_pace(model, state) ** PACE_ALPHA
            secs -= CALIB_GAMMA * max(0.0, secs - CALIB_START_S)
            return max(at, (state.last_time or at) + secs)
    base = state.last_time if state.last_time is not None else at
    coords = model.net.stop_coords.get(stop_id)
    if state.last_lat is not None and coords is not None and stops_ahead is None:
        d = 1.3 * _haversine(state.last_lat, state.last_lon, *coords)
        return max(at, base + d / model.global_speed)
    return max(at, base + SECONDS_PER_STOP * (stops_ahead or 1))
