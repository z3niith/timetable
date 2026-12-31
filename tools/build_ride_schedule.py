"""Turn JR East's static GTFS feed into the exact Yamanote timetable Ride Along can use.

1. Register (free) at https://developer.odpt.org/ and download the JR East GTFS zip.
2. python tools/build_ride_schedule.py JR-East-Train-GTFS.zip
3. Copy the schedule.json it writes into %APPDATA%\\Timetable\\ride\\

Ride Along uses schedule.json automatically when it is there, and falls back to its built-in model otherwise.
This reads standard GTFS (routes, trips, stops, stop_times, calendar), so it should work on any feed that
names the Yamanote Line in a route name.
"""

from __future__ import annotations

import csv
import io
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from timetable.yamanote import INNER, OUTER, STATIONS  # noqa: E402

WEEKDAY_COLUMNS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def _rows(z: zipfile.ZipFile, name: str) -> list[dict]:
    if name not in z.namelist():
        return []
    with z.open(name) as f:
        return list(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")))


def _seconds(text: str) -> int:
    h, m, s = (int(x) for x in text.strip().split(":"))
    return h * 3600 + m * 60 + s  # GTFS allows 24:30:00 for after-midnight times


def _station_index(name: str) -> int | None:
    name = name.strip().replace("駅", "")
    for st in STATIONS:
        if name in (st.jp, st.en, st.en.replace("ō", "o").replace("ū", "u").replace("Ō", "O")):
            return st.idx
    return None


def build(zip_path: Path) -> dict:
    with zipfile.ZipFile(zip_path) as z:
        routes = [r["route_id"] for r in _rows(z, "routes.txt")
                  if any(k in " ".join(r.get(c, "") for c in ("route_short_name", "route_long_name", "route_desc"))
                         for k in ("山手", "Yamanote"))]
        stops = {s["stop_id"]: _station_index(s["stop_name"]) for s in _rows(z, "stops.txt")}
        trips = {t["trip_id"]: t for t in _rows(z, "trips.txt") if t["route_id"] in routes}
        days = {c["service_id"]: {i for i, col in enumerate(WEEKDAY_COLUMNS) if c.get(col) == "1"}
                for c in _rows(z, "calendar.txt")}
        times: dict[str, list[tuple[int, int, int, int]]] = {}
        for r in _rows(z, "stop_times.txt"):
            idx = stops.get(r["stop_id"])
            if r["trip_id"] in trips and idx is not None and r["arrival_time"] and r["departure_time"]:
                times.setdefault(r["trip_id"], []).append(
                    (int(r["stop_sequence"]), idx, _seconds(r["arrival_time"]), _seconds(r["departure_time"])))
    out = []
    for trip_id, rows in times.items():
        rows.sort()
        seq = [idx for _, idx, _, _ in rows]
        if len(seq) < 2:
            continue
        step = (seq[1] - seq[0]) % len(STATIONS)
        if step == 0:
            continue
        direction = OUTER if step < len(STATIONS) / 2 else INNER  # rising numbers = outer loop
        entry = {"direction": direction, "stops": [[idx, arr, dep] for _, idx, arr, dep in rows]}
        service = days.get(trips[trip_id].get("service_id", ""))
        if service:
            entry["weekdays"] = sorted(service)
        out.append(entry)
    return {"version": 1, "source": zip_path.name, "trips": out}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    data = build(Path(argv[1]))
    if not data["trips"]:
        print("No Yamanote Line trips found in that file.")
        return 1
    Path("schedule.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote schedule.json with {len(data['trips'])} trips.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
