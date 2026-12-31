from datetime import datetime

from timetable import yamanote as y

AFTERNOON = datetime(2026, 12, 31, 14, 0, tzinfo=y.JST).timestamp()


def test_thirty_stations_in_order_with_codes():
    assert y.N == 30
    assert [s.code for s in y.STATIONS] == [f"JY{i:02d}" for i in range(1, 31)]
    assert y.STATIONS[0].en == "Tōkyō" and y.STATIONS[25].en == "Takanawa Gateway"
    assert abs(sum(s.km_next for s in y.STATIONS) - y.LOOP_KM) < 0.5


def test_loop_takes_about_an_hour_in_both_directions():
    for d in (y.OUTER, y.INNER):
        assert 57 * 60 < y.LOOP_SECONDS[d] < 63 * 60
    assert y.order(y.INNER)[:3] == [0, 29, 28]  # the inner loop goes Tokyo -> Yurakucho -> Shimbashi


def test_headway_is_shorter_at_rush_hour():
    assert y.headway(8 * 3600) < y.headway(13 * 3600) < y.headway(5 * 3600)


def test_journey_boards_soon_and_stops_are_in_time_order():
    j = y.plan_journey(y.ModelSchedule(), 16, y.OUTER, AFTERNOON, 25 * 60)
    assert j.stops[0].idx == 16 and not j.simulated
    assert 0 <= j.stops[0].dep - AFTERNOON <= 8 * 60
    times = [t for s in j.stops for t in (s.arr, s.dep)]
    assert times == sorted(times)
    assert [s.idx for s in j.stops[:3]] == [16, 17, 18]  # Shinjuku, Yoyogi, Harajuku


def test_destination_is_near_the_end_of_the_interval():
    j = y.plan_journey(y.ModelSchedule(), 0, y.INNER, AFTERNOON, 25 * 60)
    dest = next(s for s in j.stops if s.idx == j.dest_idx and s.arr > AFTERNOON)
    assert abs(dest.arr - j.end) < 150
    assert j.stops[1].idx == 29  # inner loop: Tokyo then Yurakucho


def test_long_rides_go_round_the_loop_more_than_once():
    j = y.plan_journey(y.ModelSchedule(), 0, y.OUTER, AFTERNOON, 75 * 60)
    assert len(j.stops) > 30 and j.stops[30].idx == 0


def test_line_closed_at_night_gives_a_simulated_ride():
    night = datetime(2026, 12, 31, 3, 0, tzinfo=y.JST).timestamp()
    j = y.plan_journey(y.ModelSchedule(), 16, y.OUTER, night, 25 * 60)
    assert j.simulated and j.stops[0].arr - night < 60


def test_view_phases():
    j = y.plan_journey(y.ModelSchedule(), 16, y.OUTER, AFTERNOON, 25 * 60)
    s0, s1 = j.stops[0], j.stops[1]
    assert y.view_at(j, AFTERNOON).phase in ("platform", "stopped")
    v = y.view_at(j, (s0.dep + s1.arr) / 2)
    assert v.phase == "running" and v.cur == 16 and v.nxt == 17 and 0.4 < v.frac < 0.6
    assert y.view_at(j, s1.arr + 1).phase == "stopped"
    assert y.view_at(j, j.stops[-1].dep + 5).phase == "ended"


def test_loop_position_wraps_for_the_ring():
    v = y.RideView("running", 29, 0, 0.5, 30, 5, y.OUTER, False)
    assert v.loop_position == 29.5
    inner = y.RideView("running", 0, 29, 0.5, 30, 5, y.INNER, False)
    assert inner.loop_position == 29.5


def test_events_are_ordered_and_cover_each_kind():
    j = y.plan_journey(y.ModelSchedule(), 16, y.OUTER, AFTERNOON, 10 * 60)
    assert [e.at for e in j.events] == sorted(e.at for e in j.events)
    assert {e.kind for e in j.events} == {"melody", "door-close", "next", "arrive", "door-open"}
    assert all(e.at <= j.end + 120 for e in j.events)


def test_json_schedule_is_used_when_present(tmp_path):
    day = y.midnight(AFTERNOON)
    trip = {"direction": "outer", "stops": [[16, 14 * 3600 + 120, 14 * 3600 + 150], [17, 14 * 3600 + 260, 14 * 3600 + 280]]}
    path = tmp_path / "schedule.json"
    path.write_text('{"trips": [%s]}' % __import__("json").dumps(trip))
    sched = y.load_schedule(path)
    assert isinstance(sched, y.JsonSchedule)
    found = sched.next_stop(16, y.OUTER, AFTERNOON)
    assert found and found[0].stops[0].arr == day + 14 * 3600 + 120
    assert isinstance(y.load_schedule(tmp_path / "missing.json"), y.ModelSchedule)


def test_follow_mode_ends_exactly_when_the_train_reaches_the_destination():
    sched = y.ModelSchedule()
    for typed in (300.0, 1500.0, 2700.0):
        j = y.plan_journey(sched, 16, y.OUTER, AFTERNOON, typed, follow=True)
        assert j.end in [s.arr for s in j.stops if s.idx == j.dest_idx]
        assert abs(j.end - (AFTERNOON + typed)) < 400  # near what was typed, but the train decides
