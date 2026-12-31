"""Ride Along: tracker, audio routing, the HUD, and the controller wiring (headless)."""

import json
import os
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from timetable import yamanote as y  # noqa: E402
from timetable.settings import Settings  # noqa: E402

T0 = datetime(2026, 12, 31, 14, 3, 10, tzinfo=y.JST).timestamp()


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    return tmp_path


class FakeBackend:
    def __init__(self):
        self.played = []

    def play(self, path, volume):
        self.played.append((Path(path), volume))


def test_tracker_boards_clears_and_hands_out_events_once():
    from timetable.ride import RideTracker

    now = [T0]
    s = Settings(ride_station="JY17")
    r = RideTracker(s, y.ModelSchedule(), clock=lambda: now[0])
    assert r.view() is None
    r.board(25 * 60, key="k")
    assert r.view().cur == 16 and r.key == "k"
    heard = []
    for second in range(1, 400):  # the app polls a few times a second, so events arrive one at a time
        now[0] = T0 + second
        heard += r.due()
    assert heard and [e.at for e in heard] == sorted(e.at for e in heard)
    assert len({(e.at, e.kind) for e in heard}) == len(heard)  # nothing handed out twice
    r.clear()
    assert r.view() is None and r.due() == []


def test_stale_events_after_a_sleep_are_skipped():
    from timetable.ride import RideTracker

    now = [T0]
    r = RideTracker(Settings(), y.ModelSchedule(), clock=lambda: now[0])
    r.board(25 * 60)
    now[0] = T0 + 1200  # the computer slept for 20 minutes
    assert all(now[0] - e.at <= 4 for e in r.due())


def test_pack_lookup_prefers_direction_then_station(tmp_path):
    from timetable.ride_audio import Pack

    (tmp_path / "melody").mkdir()
    (tmp_path / "melody" / "JY17.mp3").write_bytes(b"x")
    (tmp_path / "melody" / "JY17-inner.wav").write_bytes(b"x")
    (tmp_path / "door-open.mp3").write_bytes(b"x")
    pack = Pack(tmp_path)
    assert pack.find("melody", "JY17", "inner").name == "JY17-inner.wav"
    assert pack.find("melody", "JY17", "outer").name == "JY17.mp3"
    assert pack.find("melody", "JY18", "outer") is None
    assert pack.find("door-open", "JY01", "outer").name == "door-open.mp3"
    assert "1 of 90" in pack.summary()


def test_audio_uses_pack_file_then_falls_back_to_builtin(tmp_path):
    from timetable.ride_audio import Pack, RideAudio

    (tmp_path / "next").mkdir()
    (tmp_path / "next" / "JY17.mp3").write_bytes(b"x")
    backend, spoken = FakeBackend(), []
    audio = RideAudio(Settings(ride_voice="off"), Pack(tmp_path), backend)
    audio.speak = lambda *a: spoken.append(a)
    audio.play_event(y.Event(0, "next", 16, "outer"))        # recording exists
    audio.play_event(y.Event(0, "melody", 16, "outer"))      # none: original melody
    audio.play_event(y.Event(0, "arrive", 16, "outer"))      # none, voice off: chime only
    names = [p.name for p, _ in backend.played]
    assert names[0] == "JY17.mp3" and names[1].startswith("melody") and names[2].startswith("chime")
    assert spoken == []


def test_spoken_announcements_only_when_no_recording(tmp_path):
    from timetable.ride_audio import Pack, RideAudio

    backend, spoken = FakeBackend(), []
    audio = RideAudio(Settings(ride_voice="en"), Pack(tmp_path), backend)
    audio.speak = lambda text, lang, vol: spoken.append((text, lang))
    audio.play_event(y.Event(0, "next", 17, "outer"))
    audio.play_event(y.Event(0, "arrive", 17, "outer"))
    assert spoken == [("The next station is Yoyogi.", "en"), ("This is Yoyogi.", "en")]
    audio = RideAudio(Settings(ride_voice="ja"), Pack(tmp_path), backend)
    audio.speak = lambda text, lang, vol: spoken.append((text, lang))
    audio.play_event(y.Event(0, "next", 17, "outer"))
    assert spoken[-1] == ("次は、代々木、代々木。", "ja")


def test_sound_off_plays_nothing(tmp_path):
    from timetable.ride_audio import Pack, RideAudio

    backend = FakeBackend()
    RideAudio(Settings(ride_sound=False), Pack(tmp_path), backend).play_event(y.Event(0, "melody", 0, "outer"))
    assert backend.played == []


def test_speech_text_travels_in_the_environment_not_the_script():
    from timetable.ride_audio import speak_command

    cmd, env = speak_command('"; Format-Volume C; "', "en")
    assert "Format-Volume" not in " ".join(cmd) and "Format-Volume" in env["TT_SAY"]


def test_hud_draws_the_ride_in_full_and_compact_mode():
    from PySide6.QtWidgets import QApplication

    from timetable.app import Controller

    app = QApplication.instance() or QApplication([])
    c = Controller(app)
    c.ride_audio.backend = None
    now = [T0]
    c.ride._clock = lambda: now[0]
    c.s.ride_enabled, c.s.ride_station = True, "JY17"
    c.do("toggle")
    assert c.ride.view() is not None
    for compact in (False, True):
        c.s.compact = compact
        c.hud.apply_window_state()
        c.hud.resize(1400, c.hud.height())
        assert not c.hud.grab().isNull()
    c.hud.close()


def test_controller_boards_on_start_and_gets_off_on_pause_or_break(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from timetable.app import Controller

    app = QApplication.instance() or QApplication([])
    c = Controller(app)
    played = []
    c.ride_audio.play_event = played.append
    c.s.ride_enabled = True
    assert c.ride.view() is None
    c.do("toggle")
    assert c.ride.view() is not None                      # a focus interval is a ride
    c.do("toggle")
    assert c.ride.view() is None                          # paused: you get off
    c.do("toggle")
    assert c.ride.view() is not None                      # resumed: you board again
    c.do("skip")                                          # next interval is a break
    assert c.engine.current.is_break and c.ride.view() is None
    c.do("ride")
    assert c.s.ride_enabled is False
    c.hud.close()


def test_ride_settings_round_trip():
    s = Settings(ride_enabled=True, ride_station="JY20", ride_direction="inner")
    s.save()
    again = Settings.load()
    assert (again.ride_enabled, again.ride_station, again.ride_direction) == (True, "JY20", "inner")


def _gtfs(tmp_path) -> Path:
    def csv(rows):
        return "\n".join(",".join(r) for r in rows)

    files = {
        "routes.txt": csv([["route_id", "route_long_name"], ["1", "山手線"], ["2", "Chuo Line"]]),
        "stops.txt": csv([["stop_id", "stop_name"], ["a", "新宿"], ["b", "代々木"], ["c", "渋谷"], ["x", "中野"]]),
        "trips.txt": csv([["trip_id", "route_id", "service_id"], ["t1", "1", "wk"], ["t2", "1", "wk"], ["t3", "2", "wk"]]),
        "calendar.txt": csv([["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"],
                             ["wk", "1", "1", "1", "1", "1", "0", "0"]]),
        "stop_times.txt": csv([
            ["trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time"],
            ["t1", "a", "1", "08:00:00", "08:00:30"], ["t1", "b", "2", "08:02:00", "08:02:20"], ["t1", "c", "3", "08:04:00", "08:04:20"],
            ["t2", "c", "1", "08:10:00", "08:10:20"], ["t2", "b", "2", "08:12:00", "08:12:20"], ["t2", "a", "3", "24:30:00", "24:30:20"],
            ["t3", "a", "1", "09:00:00", "09:00:00"], ["t3", "x", "2", "09:05:00", "09:05:00"],
        ]),
    }
    path = tmp_path / "gtfs.zip"
    with zipfile.ZipFile(path, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return path


def test_gtfs_builder_finds_yamanote_trips_and_direction(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("builder", Path(__file__).parent.parent / "tools" / "build_ride_schedule.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    data = mod.build(_gtfs(tmp_path))
    dirs = {t["direction"]: t for t in data["trips"]}
    assert len(data["trips"]) == 2                          # the Chuo Line trip is ignored
    assert dirs["outer"]["stops"][0] == [16, 8 * 3600, 8 * 3600 + 30]
    assert dirs["inner"]["stops"][-1][1] == 24 * 3600 + 30 * 60  # after-midnight times survive
    assert dirs["outer"]["weekdays"] == [0, 1, 2, 3, 4]
    # and the app can read what the tool wrote
    path = tmp_path / "schedule.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert isinstance(y.load_schedule(path), y.JsonSchedule)


def test_follow_mode_resets_the_interval_to_the_real_ride_length():
    from PySide6.QtWidgets import QApplication

    from timetable.app import Controller

    app = QApplication.instance() or QApplication([])
    c = Controller(app)
    c.ride_audio.backend = None
    c.ride._clock = lambda: T0
    c.s.ride_enabled, c.s.ride_follow, c.s.ride_station = True, True, "JY17"
    c.do("toggle")
    j = c.ride.journey
    assert j is not None
    assert abs(c.engine.remaining - (j.end - j.start)) < 2
    c.hud.close()
