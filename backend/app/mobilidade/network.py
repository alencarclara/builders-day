"""GTFS network: shape geometry, stops placed along each shape, projection of GPS points.

Mirrors the challenge's `chegadas_observadas.py` (same planar approximation, same 60 m
off-route threshold and the same windowed projection), so the "distance along the shape"
computed here matches the one used to build the requests and the observed arrivals.
Pure stdlib.
"""

from __future__ import annotations

import bisect
import csv
import io
import math
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field

LAT0 = -22.9
KX = 111320 * math.cos(math.radians(LAT0))
KY = 110540
OFF_ROUTE_M = 60.0


def xy(lat: float, lon: float) -> tuple[float, float]:
    return (lon + 43.2) * KX, (lat - LAT0) * KY


@dataclass
class Shape:
    """Polyline in local metres with cumulative distance `d` at each vertex."""

    x: list[float]
    y: list[float]
    d: list[float]

    @classmethod
    def from_latlon(cls, pts: list[tuple[float, float]]) -> Shape:
        xs, ys, ds = [], [], []
        acc = 0.0
        for i, (la, lo) in enumerate(pts):
            px, py = xy(la, lo)
            if i:
                acc += math.hypot(px - xs[-1], py - ys[-1])
            xs.append(px)
            ys.append(py)
            ds.append(acc)
        return cls(xs, ys, ds)

    @property
    def length(self) -> float:
        return self.d[-1] if self.d else 0.0

    def _best(self, px: float, py: float, lo: int, hi: int) -> tuple[float, float]:
        x, y, d = self.x, self.y, self.d
        best_off, best_along = math.inf, 0.0
        for i in range(lo, hi):
            ax, ay = x[i], y[i]
            vx, vy = x[i + 1] - ax, y[i + 1] - ay
            l2 = vx * vx + vy * vy
            if l2 == 0:
                l2 = 1e-9
            t = ((px - ax) * vx + (py - ay) * vy) / l2
            t = 0.0 if t < 0 else 1.0 if t > 1 else t
            off = math.hypot(px - (ax + t * vx), py - (ay + t * vy))
            if off < best_off:
                best_off, best_along = off, d[i] + t * math.sqrt(l2)
        return best_along, best_off

    def project(
        self,
        px: float,
        py: float,
        prev: float | None = None,
        window: tuple[float, float] = (-150.0, 2500.0),
    ) -> tuple[float, float]:
        """Distance along the shape of the closest point and the offset, in metres.

        With `prev`, the search is first restricted to the stretch [prev+w0, prev+w1]
        (keeps loops and back-and-forth shapes consistent), like the reference script.
        """
        n = len(self.d) - 1
        if n < 1:
            return 0.0, math.inf
        if prev is not None:
            lo = max(0, bisect.bisect_left(self.d, prev + window[0]) - 1)
            hi = min(n, bisect.bisect_right(self.d, prev + window[1]))
            if hi > lo:
                along, off = self._best(px, py, lo, hi)
                if off <= OFF_ROUTE_M:
                    return along, off
        return self._best(px, py, 0, n)


@dataclass
class StopOnShape:
    seq: int
    stop_id: str
    name: str
    dist: float


@dataclass
class Network:
    shapes: dict[str, Shape] = field(default_factory=dict)
    stops_on_shape: dict[str, list[StopOnShape]] = field(default_factory=dict)
    stop_coords: dict[str, tuple[float, float]] = field(default_factory=dict)
    shape_service: dict[str, str] = field(default_factory=dict)

    def stop_index(self, shape_id: str) -> dict[int, int]:
        """stop_sequence -> position in the shape's stop list."""
        return {s.seq: i for i, s in enumerate(self.stops_on_shape.get(shape_id, []))}


def place_stops(
    seq: list[tuple[int, str]],
    stops: dict[str, tuple[str, float, float]],
    shape: Shape,
) -> list[StopOnShape]:
    """Same rule as `pontos_no_shape`: monotonic distance, stops > 80 m off dropped."""
    out: list[StopOnShape] = []
    prev = None
    for n, sid in sorted(seq):
        if sid not in stops:
            continue
        name, la, lo = stops[sid]
        px, py = xy(la, lo)
        dist, off = shape.project(px, py, prev, window=(-50.0, 6000.0))
        if off > 80:
            continue
        if prev is not None and dist <= prev:
            continue
        out.append(StopOnShape(n, sid, name, dist))
        prev = dist
    return out


def _reader(z: zipfile.ZipFile, name: str):
    return csv.DictReader(io.TextIOWrapper(z.open(name), "utf-8-sig"))


def load_network(gtfs_zip: str, shape_ids: set[str] | None = None) -> Network:
    """Load shapes and their ordered stops. `shape_ids` limits the work to those shapes."""
    with zipfile.ZipFile(gtfs_zip) as z:
        stops = {
            r["stop_id"]: (r["stop_name"], float(r["stop_lat"]), float(r["stop_lon"]))
            for r in _reader(z, "stops.txt")
        }
        trip_by_shape: dict[str, str] = {}
        service: dict[str, str] = {}
        for r in _reader(z, "trips.txt"):
            s = r["shape_id"]
            if shape_ids is not None and s not in shape_ids:
                continue
            trip_by_shape.setdefault(s, r["trip_id"])
            service.setdefault(s, r["trip_short_name"])
        wanted = {t: s for s, t in trip_by_shape.items()}
        seq: dict[str, list[tuple[int, str]]] = defaultdict(list)
        with z.open("stop_times.txt") as f:
            text = io.TextIOWrapper(f, "utf-8-sig")
            header = next(csv.reader([text.readline()]))
            i_trip, i_seq, i_stop = (
                header.index("trip_id"),
                header.index("stop_sequence"),
                header.index("stop_id"),
            )
            for line in text:
                # cheap pre-filter before the csv parse: trip_id is a plain token
                cells = line.rstrip("\r\n").split(",")
                if len(cells) == len(header) and '"' not in line:
                    row = cells
                else:
                    row = next(csv.reader([line]))
                s = wanted.get(row[i_trip])
                if s:
                    seq[s].append((int(row[i_seq]), row[i_stop]))
        pts: dict[str, list[tuple[int, float, float]]] = defaultdict(list)
        for r in _reader(z, "shapes.txt"):
            s = r["shape_id"]
            if s in trip_by_shape:
                pts[s].append(
                    (
                        int(r["shape_pt_sequence"]),
                        float(r["shape_pt_lat"]),
                        float(r["shape_pt_lon"]),
                    )
                )
    net = Network(stop_coords={k: (v[1], v[2]) for k, v in stops.items()})
    for s, p in pts.items():
        p.sort()
        shp = Shape.from_latlon([(q[1], q[2]) for q in p])
        net.shapes[s] = shp
        if s in seq:
            net.stops_on_shape[s] = place_stops(seq[s], stops, shp)
        net.shape_service[s] = service.get(s, "")
    return net
