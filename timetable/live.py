"""Live Yamanote Line train positions from the ODPT open-data service (optional, needs your own free key).

JR East publishes where each train is as "between station A and station B" (not GPS), plus how late
it is. Timetable uses that to find the train that is really next to reach your boarding station and
when it will arrive. The times after boarding still come from the timetable model, so the ride is
"live at the platform, modelled on the way". If the feed is off, late or wrong, the ride falls back
to the plain timetable, so nothing here can break the timer.

Nothing is sent except the request below (your key and the line name) to the ODPT servers.
"""

from __future__ import annotations

import json
import os
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .yamanote import DWELL, INNER, LOOP_SECONDS, N, OUTER, STATIONS, _OFF, Schedule, Trip, position

BASE = os.environ.get("TIMETABLE_ODPT_BASE", "https://api-challenge.odpt.org/api/v4")
RAILWAY = "odpt.Railway:JR-East.Yamanote"
MAX_AGE = 90.0  # seconds; older data is ignored


def odpt_key(settings) -> str:
    return (settings.ride_odpt_key or os.environ.get("ODPT_CONSUMER_KEY", "")).strip()


def _norm(name: str) -> str:
    """'Yūrakuchō', 'Yurakucho' and 'Nishi-Nippori' all compare equal to their plain letters."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return "".join(c for c in plain.lower() if c.isalpha())


_BY_NAME = {_norm(s.en): s.idx for s in STATIONS}


def station_idx(odpt_id: str | None) -> int | None:
    """'odpt.Station:JR-East.Yamanote.Nishi-Nippori' -> 24 (None if unknown)."""
    if not odpt_id:
        return None
    return _BY_NAME.get(_norm(str(odpt_id).split(".")[-1]))


@dataclass(frozen=True)
class LiveTrain:
    number: str
    direction: str            # outer | inner
    from_idx: int             # the station it is at, or has just left
    to_idx: int | None        # the next station; None while standing at from_idx
    delay: float              # seconds late (information only)
    observed: float           # when JR East recorded this position (unix time)


def _direction(value: str | None) -> str | None:
    v = (value or "").lower()
    if "counter" in v or "inner" in v:
        return INNER
    if "outer" in v or "clockwise" in v:
        return OUTER
    return None


def _when(text: str | None, fallback: float) -> float:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return fallback


def parse_trains(data: object, now: float) -> list[LiveTrain]:
    out: list[LiveTrain] = []
    if not isinstance(data, list):
        return out
    for row in data:
        if not isinstance(row, dict):
            continue
        direction = _direction(row.get("odpt:railDirection") or row.get("odpt:direction"))
        a, b = station_idx(row.get("odpt:fromStation")), station_idx(row.get("odpt:toStation"))
        if direction is None or (a is None and b is None):
            continue
        if a is None:       # only a "to" station given: treat it as standing there
            a, b = b, None
        if b == a:
            b = None
        out.append(LiveTrain(str(row.get("odpt:trainNumber") or row.get("owl:sameAs") or "?"), direction,
                             a, b, float(row.get("odpt:delay") or 0), _when(row.get("dc:date"), now)))
    return out


def arrival_estimate(train: LiveTrain, board_idx: int, entered: float | None) -> float:
    """When this train reaches `board_idx`, using the model's run times from where it is now.
    `entered` is when it was seen to reach its station, or to leave it for the next (None: guess the middle)."""
    d, off = train.direction, _OFF[train.direction]
    p, b = position(d, train.from_idx), position(d, board_idx)
    span = (off[b] - off[p]) % LOOP_SECONDS[d] if b != p else 0.0
    run = off[p + 1] - off[p] - DWELL  # the run to the next station, without the stop
    if train.to_idx is None:
        arrived = entered if entered is not None else train.observed - DWELL / 2
    else:  # `entered` is when it left station p
        arrived = (entered if entered is not None else train.observed - run / 2) - DWELL
    return arrived + span


class LiveFeed:
    """Polls the service in a background thread and keeps the latest positions."""

    def __init__(self, key_source: Callable[[], str], opener=None, clock: Callable[[], float] = time.time, interval: float = 20.0):
        self._key, self._open, self._clock, self.interval = key_source, opener or urllib.request.urlopen, clock, interval
        self.trains: list[LiveTrain] = []
        self.updated = 0.0
        self.status = "Not started"
        self._state: dict[str, tuple[tuple, float | None, float]] = {}   # number -> (state, entered, last poll)
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    # -- polling -----------------------------------------------------------------------------
    def poll(self) -> str:
        """One request. Returns a sentence about how it went (shown in Settings)."""
        key = self._key().strip()
        if not key:
            self.status = "No key entered"
            return self.status
        url = f"{BASE}/odpt:Train?odpt:railway={RAILWAY}&acl:consumerKey={urllib.parse.quote(key)}"
        try:
            with self._open(urllib.request.Request(url, headers={"User-Agent": "Timetable"}), timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            if err.code in (401, 403):
                self.status = (f"The service refused the key ({err.code}). JR East live data needs a key from the Open Data "
                               "Challenge, with its licence accepted, at developer.odpt.org.")
            else:
                self.status = f"The service answered with an error ({err.code})."
            return self.status
        except (OSError, ValueError) as err:
            self.status = f"Could not reach the service ({type(err).__name__})."
            return self.status
        now = self._clock()
        trains = parse_trains(data, now)
        self._track(trains, now)
        self.trains, self.updated = trains, now
        self.status = (f"Connected: {len(trains)} trains on the line." if trains
                       else "Connected, but no Yamanote trains were reported (the line may be closed).")
        return self.status

    def _track(self, trains: list[LiveTrain], now: float) -> None:
        seen = {}
        for t in trains:
            state = (t.from_idx, t.to_idx)
            old = self._state.get(t.number)
            if old is None:
                entered = None                                   # first sight: we don't know when it got here
            elif old[0] == state:
                entered = old[1]
            else:
                entered = (old[2] + now) / 2                     # it changed between two polls
            seen[t.number] = (state, entered, now)
        self._state = seen

    def entered(self, train: LiveTrain) -> float | None:
        info = self._state.get(train.number)
        return info[1] if info and info[0] == (train.from_idx, train.to_idx) else None

    def fresh(self) -> bool:
        return bool(self.trains) and self._clock() - self.updated <= MAX_AGE

    # -- thread --------------------------------------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive() and not self._stop.is_set():
            return
        self._stop = threading.Event()  # a fresh flag, so an old thread that is still winding down stays stopped
        self._thread = threading.Thread(target=self._run, args=(self._stop,), name="timetable-live", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                self.poll()
            except Exception as err:  # noqa: BLE001  nothing here may take the app down
                self.status = f"Live data error ({type(err).__name__})."
            stop.wait(self.interval)


class LiveSchedule:
    """The timetable, except the first train you board is the real one that reaches the platform next."""

    def __init__(self, base: Schedule, feed: LiveFeed):
        self.base, self.feed, self.last_live = base, feed, ""

    def next_stop(self, idx: int, direction: str, after: float) -> tuple[Trip, int] | None:
        self.last_live = ""
        if self.feed.fresh():
            best: tuple[float, LiveTrain] | None = None
            for t in self.feed.trains:
                if t.direction != direction:
                    continue
                arr = arrival_estimate(t, idx, self.feed.entered(t))
                if arr + DWELL >= after and arr - after < 20 * 60 and (best is None or arr < best[0]):
                    best = (arr, t)
            if best is not None:
                self.last_live = best[1].number
                return self.base.virtual_trip(idx, direction, max(best[0], after - DWELL + 1)), position(direction, idx)
        return self.base.next_stop(idx, direction, after)

    def virtual_trip(self, idx: int, direction: str, arrive: float) -> Trip:
        return self.base.virtual_trip(idx, direction, arrive)


__all__ = ["LiveFeed", "LiveSchedule", "LiveTrain", "parse_trains", "station_idx", "N"]
