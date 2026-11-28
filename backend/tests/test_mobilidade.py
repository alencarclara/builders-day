"""Level 1 predictor on a tiny synthetic line (no challenge files needed)."""

import csv
import gzip

from app.mobilidade.gps import GpsRecord, available, epoch
from app.mobilidade.network import Network, Shape, StopOnShape
from app.mobilidade.nowcast import Nowcast, Sample
from app.mobilidade.predictor import ArrivalModel, predict_arrival, vehicle_state

LAT = -22.9
# a straight east-west shape of ~4.1 km; 0.01 degree of longitude ~ 1025 m at this latitude
LONS = [-43.30, -43.29, -43.28, -43.27, -43.26]
T0 = epoch("2026-11-21T13:00:00Z")


def _network() -> Network:
    shape = Shape.from_latlon([(LAT, lo) for lo in LONS])
    seg = shape.d[1]
    stops = [StopOnShape(i + 1, f"S{i}", f"Stop {i}", i * seg) for i in range(5)]
    return Network(
        shapes={"shp": shape},
        stops_on_shape={"shp": stops},
        stop_coords={s.stop_id: (LAT, LONS[i]) for i, s in enumerate(stops)},
        shape_service={"shp": "999"},
    )


def _history(tmp_path) -> str:
    """Two past trips: every stretch takes 120 s, except S2->S3 which takes 300 s."""
    path = tmp_path / "chegadas.csv.gz"
    with gzip.open(path, "wt", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id_veiculo", "shape_id", "stop_sequence", "stop_id", "chegada_observada"])
        for v, start in (("A", 0), ("B", 3600)):
            t = T0 - 86400 + start
            for i in range(5):
                w.writerow([v, "shp", i + 1, f"S{i}", f"{t:.0f}"])
                t += 300 if i == 2 else 120
    return str(path)


def _records(t_start: float, n: int, step: float = 10.0) -> list[GpsRecord]:
    """A vehicle moving east at ~8.5 m/s from the first stop, one record every `step` s."""
    out = []
    for k in range(n):
        t = t_start + k * step
        lon = LONS[0] + (k * step * 8.54) / 102500
        out.append(GpsRecord(t, LAT, lon, "shp", "999", t - t % 60))
    return out


def test_learns_stretch_times(tmp_path):
    model = ArrivalModel.train(_network(), [_history(tmp_path)])
    assert model.stretch_time[("shp", 0)] == 120
    assert model.stretch_time[("shp", 2)] == 300


def test_prediction_sums_remaining_stretches(tmp_path):
    model = ArrivalModel.train(_network(), [_history(tmp_path)])
    seg = model.net.shapes["shp"].d[1]
    # half-way between S0 and S1 after ~60 s
    recs = _records(T0, 7)
    at = T0 + 180  # all records received in earlier minutes
    st = vehicle_state(model, recs, at)
    assert st.shape_id == "shp" and st.position is not None
    assert abs(st.position - 0.5 * seg) < 60
    eta = predict_arrival(model, st, "S3")
    # remaining: ~half of 120 s + 120 s + 300 s, from the last record; pace barely bends it
    expected = st.last_time + (seg - st.position) / seg * 120 + 120 + 300
    assert abs(eta - expected) < 40
    assert eta >= at


def test_availability_rule_hides_late_records():
    recs = [GpsRecord(T0 + 50, LAT, LONS[0], "shp", "999", T0 + 120)]  # received 2 min later
    assert available(recs, T0 + 60) == []
    assert available(recs, T0 + 180) == recs


def test_nowcast_pulls_towards_today(tmp_path):
    model = ArrivalModel.train(_network(), [_history(tmp_path)])
    # today another bus took 600 s on every stretch: estimate moves towards it
    nc = Nowcast()
    nc.by_stretch = {("shp", 2): [Sample(T0 + 100, 600, T0)] * 3}
    nc.ends = {("shp", 2): [T0 + 100] * 3}
    slow = model.stretch_seconds("shp", 2, nc, T0 + 300)
    assert 300 < slow < 600


def test_unknown_vehicle_falls_back_to_rule_of_thumb(tmp_path):
    model = ArrivalModel.train(_network(), [_history(tmp_path)])
    st = vehicle_state(model, [], T0)
    assert predict_arrival(model, st, "S2", stops_ahead=2) == T0 + 2 * 78
