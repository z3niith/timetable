"""Ride Along state: which ride is under way, what the HUD shows, and which sounds are due."""

from __future__ import annotations

import time
from typing import Callable

from .settings import Settings, config_dir
from .live import LiveFeed, LiveSchedule
from .yamanote import Event, Journey, RideView, Schedule, load_schedule, plan_journey, station_by_code, view_at

STALE = 4.0  # seconds; a sound later than this (after a sleep, say) is skipped rather than played late


class RideTracker:
    def __init__(self, settings: Settings, schedule: Schedule | None = None, clock: Callable[[], float] = time.time, live: LiveFeed | None = None):
        self.s = settings
        self.live = live
        self.schedule = schedule or load_schedule(config_dir() / "ride" / "schedule.json")
        self._clock = clock
        self.journey: Journey | None = None
        self.key: object = None
        self._fired = 0

    def board(self, duration: float, key: object = None) -> Journey:
        """Get on the next train at your boarding station for an interval of `duration` seconds."""
        station = station_by_code(self.s.ride_station) or station_by_code("JY01")
        direction = "inner" if self.s.ride_direction == "inner" else "outer"
        schedule = LiveSchedule(self.schedule, self.live) if (self.live is not None and self.s.ride_online) else self.schedule
        self.journey = plan_journey(schedule, station.idx, direction, self._clock(), max(30.0, duration), bool(self.s.ride_follow))
        self.key, self._fired = key, 0
        return self.journey

    def clear(self) -> None:
        self.journey, self.key, self._fired = None, None, 0

    def view(self) -> RideView | None:
        return view_at(self.journey, self._clock()) if self.journey else None

    def due(self) -> list[Event]:
        """Sounds whose time has come, oldest first. Each is handed out once."""
        if not self.journey:
            return []
        now, out = self._clock(), []
        events = self.journey.events
        while self._fired < len(events) and events[self._fired].at <= now:
            ev = events[self._fired]
            self._fired += 1
            if now - ev.at <= STALE:
                out.append(ev)
        return out
