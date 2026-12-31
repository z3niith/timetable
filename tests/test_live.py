import io
import json
import urllib.error
from datetime import datetime, timezone

import pytest

pytest.importorskip("PySide6")

from timetable import live as lv  # noqa: E402
from timetable import yamanote as y  # noqa: E402
from timetable.settings import Settings  # noqa: E402

NOW = 1_800_000_000.0


def row(number, frm, to, direction="odpt.RailDirection:OuterLoop", delay=0):
    sid = lambda n: None if n is None else "odpt.Station:JR-East.Yamanote." + n  # noqa: E731
    return {"odpt:trainNumber": number, "odpt:railDirection": direction, "odpt:fromStation": sid(frm),
            "odpt:toStation": sid(to), "odpt:delay": delay, "dc:date": datetime.fromtimestamp(NOW, timezone.utc).isoformat()}


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener_for(rows):
    return lambda req, timeout=10: FakeResponse(json.dumps(rows).encode())


def test_every_station_name_is_recognised():
    for st in y.STATIONS:
        assert lv.station_idx("odpt.Station:JR-East.Yamanote." + st.en.replace(" ", "-")) == st.idx
    assert lv.station_idx("odpt.Station:JR-East.Yamanote.Nope") is None
    assert lv.station_idx(None) is None


def test_parse_trains_handles_directions_and_junk():
    data = [row("1G", "Tokyo", "Kanda"), row("2G", "Ueno", None, "odpt.RailDirection:InnerLoop", 90),
            row("3G", "Nope", "Nowhere"), "junk", {"odpt:trainNumber": "x"}]
    trains = lv.parse_trains(data, NOW)
    assert [(t.number, t.direction, t.from_idx, t.to_idx) for t in trains] == [("1G", "outer", 0, 1), ("2G", "inner", 4, None)]
    assert trains[1].delay == 90
    assert lv.parse_trains({"not": "a list"}, NOW) == []


def test_poll_success_and_errors():
    feed = lv.LiveFeed(lambda: "KEY", opener_for([row("1G", "Tokyo", "Kanda")]), clock=lambda: NOW)
    assert "1 trains" in feed.poll() and feed.fresh()

    def refuse(req, timeout=10):
        raise urllib.error.HTTPError("u", 403, "no", {}, None)

    assert "refused the key" in lv.LiveFeed(lambda: "KEY", refuse).poll()
    assert lv.LiveFeed(lambda: " ", opener_for([])).poll() == "No key entered"

    def down(req, timeout=10):
        raise OSError("offline")

    assert "Could not reach" in lv.LiveFeed(lambda: "KEY", down).poll()


def test_key_is_quoted_into_the_url():
    seen = []

    def spy(req, timeout=10):
        seen.append(req.full_url)
        return FakeResponse(b"[]")

    lv.LiveFeed(lambda: "a b&c", spy).poll()
    assert "acl:consumerKey=a%20b%26c" in seen[0] and "JR-East.Yamanote" in seen[0]


def test_the_live_train_closest_to_the_platform_is_boarded():
    now = [NOW]
    feed = lv.LiveFeed(lambda: "K", opener_for([row("far", "Ueno", "Uguisudani"), row("near", "Ikebukuro", "Mejiro"),
                                              row("wrongway", "Kanda", "Tokyo", "odpt.RailDirection:InnerLoop")]),
                       clock=lambda: now[0])
    feed.poll()
    sched = lv.LiveSchedule(y.ModelSchedule(), feed)
    shinjuku = 16
    trip, n = sched.next_stop(shinjuku, y.OUTER, NOW)
    assert sched.last_live in ("far", "near")
    arr = trip.stops[n].arr
    assert trip.stops[n].idx == shinjuku and NOW < arr < NOW + 40 * 60
    # the chosen train is the soonest of the two outer-loop trains
    est = {t.number: lv.arrival_estimate(t, shinjuku, None) for t in feed.trains if t.direction == "outer"}
    assert sched.last_live == min(est, key=est.get)


def test_stale_or_empty_feed_falls_back_to_the_timetable():
    t = [NOW]
    feed = lv.LiveFeed(lambda: "K", opener_for([row("1G", "Tokyo", "Kanda")]), clock=lambda: t[0])
    sched = lv.LiveSchedule(y.ModelSchedule(), feed)
    sched.next_stop(16, y.OUTER, NOW)          # nothing polled yet
    assert sched.last_live == ""
    feed.poll()
    t[0] += lv.MAX_AGE + 5                      # data has gone stale
    sched.next_stop(16, y.OUTER, t[0])
    assert sched.last_live == ""


def test_section_entry_time_is_learnt_between_polls():
    t = [NOW]
    rows = [row("1G", "Tokyo", "Kanda")]
    feed = lv.LiveFeed(lambda: "K", lambda req, timeout=10: FakeResponse(json.dumps(rows).encode()), clock=lambda: t[0])
    feed.poll()
    assert feed.entered(feed.trains[0]) is None  # first sight: unknown
    t[0] += 20
    rows[0] = row("1G", "Kanda", "Akihabara")
    feed.poll()
    assert feed.entered(feed.trains[0]) == NOW + 10  # changed between the two polls


def test_tracker_boards_the_live_train_and_marks_the_journey():
    from timetable.ride import RideTracker

    feed = lv.LiveFeed(lambda: "K", opener_for([row("5G", "Shin-Okubo", "Shinjuku")]), clock=lambda: NOW)
    feed.poll()
    s = Settings(ride_station="JY17", ride_online=True)
    j = RideTracker(s, y.ModelSchedule(), clock=lambda: NOW, live=feed).board(1500)
    assert j.live == "5G" and not j.simulated
    s.ride_online = False
    assert RideTracker(s, y.ModelSchedule(), clock=lambda: NOW, live=feed).board(1500).live == ""
