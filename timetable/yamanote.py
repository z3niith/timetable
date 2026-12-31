"""The Yamanote Line as data: stations, a timetable model, and ride planning. No GUI code here.

Timing comes from a *model* of the line (about 60 minutes per loop, with headways that change through
the day, matched to the Japan clock). It is approximate. Exact JR East times can be dropped in as a
schedule.json built by tools/build_ride_schedule.py, and JsonSchedule uses them automatically.
"""

from __future__ import annotations

import bisect
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Protocol

JST = timezone(timedelta(hours=9))  # Japan has no daylight saving, so a fixed offset is exact

OUTER, INNER = "outer", "inner"  # 外回り (clockwise, rising numbers) and 内回り (counter-clockwise)
LINE_GREEN = "#80c241"


@dataclass(frozen=True)
class Station:
    idx: int
    code: str
    jp: str
    en: str
    km_next: float  # distance to the next station on the outer loop (approximate)


# idx 0 = Tokyo. Outer loop visits rising numbers; the inner loop runs the other way.
STATIONS: tuple[Station, ...] = tuple(
    Station(i, f"JY{i + 1:02d}", jp, en, km)
    for i, (jp, en, km) in enumerate([
        ("東京", "Tōkyō", 1.3), ("神田", "Kanda", 0.7), ("秋葉原", "Akihabara", 0.6),
        ("御徒町", "Okachimachi", 0.6), ("上野", "Ueno", 1.1), ("鶯谷", "Uguisudani", 1.1),
        ("日暮里", "Nippori", 0.5), ("西日暮里", "Nishi-Nippori", 0.8), ("田端", "Tabata", 2.1),
        ("駒込", "Komagome", 0.7), ("巣鴨", "Sugamo", 1.1), ("大塚", "Ōtsuka", 1.8),
        ("池袋", "Ikebukuro", 1.2), ("目白", "Mejiro", 0.9), ("高田馬場", "Takadanobaba", 1.3),
        ("新大久保", "Shin-Ōkubo", 1.2), ("新宿", "Shinjuku", 0.7), ("代々木", "Yoyogi", 1.5),
        ("原宿", "Harajuku", 1.2), ("渋谷", "Shibuya", 1.6), ("恵比寿", "Ebisu", 1.5),
        ("目黒", "Meguro", 1.2), ("五反田", "Gotanda", 0.9), ("大崎", "Ōsaki", 2.0),
        ("品川", "Shinagawa", 0.9), ("高輪ゲートウェイ", "Takanawa Gateway", 1.3),
        ("田町", "Tamachi", 1.5), ("浜松町", "Hamamatsuchō", 1.2), ("新橋", "Shimbashi", 1.1),
        ("有楽町", "Yūrakuchō", 0.8),
    ])
)
N = len(STATIONS)
LOOP_KM = 34.5
DWELL = 25.0  # seconds a train stands at a station (model)


def station_by_code(code: str) -> Station | None:
    return next((s for s in STATIONS if s.code == code.upper()), None)


def order(direction: str) -> list[int]:
    """Station indices in the order a train visits them, starting from Tokyo."""
    return list(range(N)) if direction == OUTER else [0] + list(range(N - 1, 0, -1))


def _segment_km(direction: str) -> list[float]:
    scale = LOOP_KM / sum(s.km_next for s in STATIONS)  # make the loop add up to 34.5 km
    seq = order(direction)
    out = []
    for a, b in zip(seq, seq[1:] + seq[:1]):
        # outer segment i is i -> i+1; the inner loop uses the same track backwards
        out.append(STATIONS[a if direction == OUTER else b].km_next * scale)
    return out


def _run_seconds(km: float) -> float:
    return 40 + 47.8 * km  # acceleration/braking overhead + cruising


def _offsets(direction: str) -> list[float]:
    """Arrival time of the n-th stop (n = 0 is Tokyo), for one loop, in seconds."""
    t, out = 0.0, []
    for km in _segment_km(direction):
        out.append(t)
        t += DWELL + _run_seconds(km)
    out.append(t)  # == loop time; the arrival back at Tokyo
    return out


_OFF = {OUTER: _offsets(OUTER), INNER: _offsets(INNER)}
LOOP_SECONDS = {d: _OFF[d][-1] for d in (OUTER, INNER)}


def position(direction: str, idx: int) -> int:
    """How many stops after Tokyo a station is on this direction."""
    return order(direction).index(idx)


# -- timetable model ------------------------------------------------------------------------
@dataclass(frozen=True)
class Stop:
    idx: int
    arr: float  # unix seconds
    dep: float


@dataclass(frozen=True)
class Trip:
    direction: str
    stops: tuple[Stop, ...]


class Schedule(Protocol):
    def next_stop(self, idx: int, direction: str, after: float) -> tuple[Trip, int] | None: ...
    def virtual_trip(self, idx: int, direction: str, arrive: float) -> Trip: ...


def jst(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, JST)


def midnight(ts: float) -> float:
    d = jst(ts)
    return d.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def headway(second_of_day: float) -> float:
    """Seconds between trains at a given time of day (approximate)."""
    h = second_of_day / 3600
    for end, gap in ((5.5, 480), (6.5, 300), (7.0, 240), (9.5, 150), (16.0, 240),
                     (17.0, 210), (20.5, 170), (22.5, 240), (24.5, 300), (99, 420)):
        if h < end:
            return gap
    return 420


FIRST_TRAIN = {OUTER: 4 * 3600 + 40 * 60, INNER: 4 * 3600 + 44 * 60}
LAST_TRAIN = 24 * 3600 + 55 * 60  # last departure from Tokyo, after midnight
SERVICE_END = 25 * 3600 + 30 * 60  # nothing runs after about 01:30


@lru_cache(maxsize=16)
def _departures(day_start: float, direction: str) -> tuple[float, ...]:
    out, t = [], float(FIRST_TRAIN[direction])
    while t <= LAST_TRAIN:
        out.append(day_start + t)
        t += headway(t)
    return tuple(out)


def _model_trip(direction: str, tokyo_arrival: float, cutoff: float | None = None, loops: int = 4) -> Trip:
    off, seq = _OFF[direction], order(direction)
    stops = []
    for n in range(N * loops):
        arr = tokyo_arrival + off[n % N] + (n // N) * off[N]
        if cutoff is not None and arr > cutoff:
            break
        stops.append(Stop(seq[n % N], arr, arr + DWELL))
    return Trip(direction, tuple(stops))


class ModelSchedule:
    """Trains at modelled headways. Good for the feel of the line; not exact times."""

    def next_stop(self, idx: int, direction: str, after: float) -> tuple[Trip, int] | None:
        off, pos = _OFF[direction], position(direction, idx)
        best: tuple[float, float, int, float] | None = None  # (arrival, tokyo_arrival, stop number, day)
        base = midnight(after)
        for day in (base - 86400, base):
            deps = _departures(day, direction)
            for loop in range(2):
                n = pos + N * loop
                lead = off[n % N] + loop * off[N]
                # earliest train whose stop n has not finished dwelling by `after`
                k = bisect.bisect_left(deps, after - lead - DWELL)
                if k < len(deps):
                    arr = deps[k] + lead
                    if arr <= day + SERVICE_END and (best is None or arr < best[0]):
                        best = (arr, deps[k], n, day)
        if best is None:
            return None
        return _model_trip(direction, best[1], best[3] + SERVICE_END), best[2]

    def virtual_trip(self, idx: int, direction: str, arrive: float) -> Trip:
        """A made-up train, used when the line is closed so the ride still works."""
        n = position(direction, idx)
        return _model_trip(direction, arrive - _OFF[direction][n])


class JsonSchedule:
    """Exact times from a schedule.json written by tools/build_ride_schedule.py."""

    def __init__(self, data: dict):
        self.trips = [
            (t["direction"], [tuple(s) for s in t["stops"]], set(t.get("weekdays", range(7))))
            for t in data["trips"]
        ]
        self.fallback = ModelSchedule()

    @classmethod
    def load(cls, path: Path) -> "JsonSchedule | None":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(data) if data.get("trips") else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _absolute(self, day: float, trip) -> Trip:
        direction, stops, _ = trip
        return Trip(direction, tuple(Stop(int(i), day + a, day + d) for i, a, d in stops))

    def next_stop(self, idx: int, direction: str, after: float) -> tuple[Trip, int] | None:
        base = midnight(after)
        best: tuple[float, Trip, int] | None = None
        for day in (base - 86400, base):
            weekday = jst(day + 43200).weekday()
            for tr in self.trips:
                if tr[0] != direction or weekday not in tr[2]:
                    continue
                for n, (i, arr, dep) in enumerate(tr[1]):
                    if i == idx and day + dep >= after and (best is None or day + arr < best[0]):
                        best = (day + arr, self._absolute(day, tr), n)
                        break
        return (best[1], best[2]) if best else None

    def virtual_trip(self, idx: int, direction: str, arrive: float) -> Trip:
        return self.fallback.virtual_trip(idx, direction, arrive)


def load_schedule(path: Path | None) -> Schedule:
    return (JsonSchedule.load(path) if path else None) or ModelSchedule()


# -- planning a ride ------------------------------------------------------------------------
@dataclass
class Journey:
    direction: str
    start: float
    end: float
    stops: list[Stop]  # every stop the rider sees, in order
    dest_idx: int
    simulated: bool = False
    events: list["Event"] = field(default_factory=list)
    live: str = ""  # train number when the boarding train came from the live feed


@dataclass(frozen=True)
class Event:
    at: float
    kind: str  # melody | door-close | next | arrive | door-open
    idx: int  # the station the sound is about
    direction: str


MAX_WAIT = 20 * 60  # a longer wait means the line is closed, so ride a simulated train


def plan_journey(schedule: Schedule, board_idx: int, direction: str, start: float, duration: float, follow: bool = False) -> Journey:
    """follow=True ends the journey exactly when the train reaches the destination, so the ride's
    real length replaces `duration`."""
    end = start + duration
    found = schedule.next_stop(board_idx, direction, start + 5)
    simulated = found is None or found[0].stops[found[1]].arr - start > MAX_WAIT
    if simulated:
        trip, n = schedule.virtual_trip(board_idx, direction, start + 20), position(direction, board_idx)
    else:
        trip, n = found
    stops: list[Stop] = []
    while True:
        for stop in trip.stops[n:]:
            stops.append(stop)
            if stop.arr > end + 400:
                break
        else:
            nxt = None if simulated else schedule.next_stop(stops[-1].idx, direction, stops[-1].dep + 20)
            if nxt is not None and nxt[0] != trip:
                trip, n = nxt[0], nxt[1] + 1  # change trains at the terminus
                continue
        break
    stops[0] = Stop(stops[0].idx, max(stops[0].arr, start), stops[0].dep)
    dest = min((s for s in stops[1:] if s.arr <= end + 90), key=lambda s: abs(s.arr - end), default=stops[-1])
    if follow:
        end = max(dest.arr, start + 30)
    j = Journey(direction, start, end, stops, dest.idx, simulated, live=getattr(schedule, "last_live", "") if not simulated else "")
    j.events = _events(j)
    return j


def _events(j: Journey) -> list[Event]:
    ev: list[Event] = []
    for k, s in enumerate(j.stops):
        if k > 0 or s.arr > j.start + 2:
            ev.append(Event(s.arr - 4, "arrive", s.idx, j.direction))
            ev.append(Event(s.arr + 1, "door-open", s.idx, j.direction))
        ev.append(Event(s.dep - 9, "melody", s.idx, j.direction))
        ev.append(Event(s.dep - 3, "door-close", s.idx, j.direction))
        if k + 1 < len(j.stops) and j.stops[k + 1].arr - s.dep >= 45:
            ev.append(Event(s.dep + 12, "next", j.stops[k + 1].idx, j.direction))
    return sorted((e for e in ev if e.at <= j.end + 120), key=lambda e: e.at)


@dataclass(frozen=True)
class RideView:
    phase: str  # platform | stopped | running | ended
    cur: int  # station the train is at, or has just left
    nxt: int  # the next station to stop at
    frac: float  # 0..1 progress from cur to nxt while running
    eta: float  # seconds until the train leaves (platform/stopped) or arrives (running)
    dest: int
    direction: str
    simulated: bool
    live: str = ""

    @property
    def loop_position(self) -> float:
        """Place on the ring in station units (0 = Tokyo, outer loop = rising), for drawing the clock."""
        move = self.frac if self.phase == "running" else 0.0
        return (self.cur + (move if self.direction == OUTER else -move)) % N


def view_at(j: Journey, now: float) -> RideView:
    stops = j.stops
    base = dict(dest=j.dest_idx, direction=j.direction, simulated=j.simulated, live=j.live)
    if now < stops[0].arr:
        return RideView("platform", stops[0].idx, stops[0].idx, 0.0, stops[0].dep - now, **base)
    for k, s in enumerate(stops):
        nxt = stops[k + 1] if k + 1 < len(stops) else None
        if now < s.dep:
            return RideView("stopped", s.idx, nxt.idx if nxt else s.idx, 0.0, s.dep - now, **base)
        if nxt is None:
            break
        if now < nxt.arr:
            frac = (now - s.dep) / max(1.0, nxt.arr - s.dep)
            return RideView("running", s.idx, nxt.idx, frac, nxt.arr - now, **base)
    last = stops[-1]
    return RideView("ended", last.idx, last.idx, 0.0, 0.0, **base)
