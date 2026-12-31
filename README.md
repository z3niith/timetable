# Timetable

An interval timer that floats over your screen, **always on top and click-through**, so you can see
where you are in a study or work session without it ever getting in the way.

## Install

```powershell
winget install z3niith.Timetable
```

Or download `Timetable-Setup-<version>.exe` from the [Releases page](https://github.com/z3niith/timetable/releases).
It installs for your user only, with no admin prompt.

**Winget (recommended):** Run the winget command:
```powershell
winget install z3niith.Timetable
```

**Installer (recommended):** download `Timetable-Setup-<version>.exe` from the
[Releases page](https://github.com/z3niith/timetable/releases). It installs for your user only, with no admin prompt.
Once the winget package is accepted: `winget install z3niith.Timetable`.



**From source (not recommended):** you need Python 3.10 or newer on Windows.

```powershell
python -m pip install -r requirements.txt
python -m timetable
```

</details>

## Features

**Always visible, never in the way**
- **Click-through HUD** docked to the top or bottom of the screen. Clicks pass straight to the app underneath.
- **Stays on top** of other windows and is hidden from the taskbar. Works over normal and borderless-windowed apps; Windows doesn't allow overlays on exclusive-fullscreen games.
- **Follows your monitors**: plug in or unplug a screen, or change resolution, and the HUD moves and resizes itself. Pick its monitor in Settings.
- **Timeline view** with every interval sized by its length, plus a progress line and playhead.
- **Compact mode**: a thin line with small labels and a countdown on a clear background (opacity is adjustable).

**Sessions and tasks**
- **Sessions**: save named agendas ("Chemistry study", "Deep work"), each with its own colour.
- **To-do list per session**: the HUD shows your current task and a hotkey ticks it off.
- **Live editing**: change the agenda or tasks while the timer runs.

**Stats**
- **Stats window** (`Ctrl+Alt+S`) with Day, Week and Month views: a calendar, time per session, a 24-hour timeline, daily bars, top tasks and your streak.
- Everything stays on your computer.

![Stats window, month view](<img width="900" height="780" alt="image" src="https://github.com/user-attachments/assets/776217a4-d9e0-4da5-bcce-a22bc0f83e98" />
)

**Sound and alerts**
- **Ding** at the end of every interval and a three-note chime when the agenda finishes. Volume and a custom `.wav` are in Settings.
- **Warning pulse**: the countdown flashes amber in the last 30 seconds (configurable).

**Ride Along** (new)
- **Every focus interval is a Yamanote Line ride.** Start a session and you board the next train at your chosen station; the HUD turns into a station strip and a 30-stop loop clock, and melodies, door chimes and announcements play as the train goes round. See [Ride Along](#ride-along-the-yamanote-line).

**Controls**
- **Global hotkeys** so you never need to click it, or switch on Interactive mode for on-screen buttons.

## Sessions, agendas and tasks

A **session** is a name, a colour, an agenda and a to-do list. Open **Sessions...** from the tray (or `Ctrl+Alt+E`) to
choose, create, duplicate, rename or delete one. Switching sessions restarts the timer and asks first if it is
part-way through. Everything you type is saved straight away.

![Sessions window](<img width="594" height="560" alt="image" src="https://github.com/user-attachments/assets/a5efcf95-3058-4e52-941f-fe94eb56ee55" />
)

**Agenda:** one interval per line, a name then a length: `50m`, `1h30m`, `45s`, or a bare number (minutes).
Names starting with Break, Rest, Lunch or Pause are drawn as breaks. Lines starting with `#` are ignored.
See [`examples/study-agenda.txt`](examples/study-agenda.txt).

**Tasks:** one per line. Start a line with `[x]` if it is done. The first unfinished task shows on the HUD, and
`Ctrl+Alt+Enter` ticks it and moves to the next. Time is credited to the task you were on when an interval began, which
feeds the Top tasks chart.

## Ride Along: the Yamanote Line

Turn it on from the tray (**Ride Along**), `Ctrl+Alt+Y`, or Settings. Pick where you board and which way you go
(outer loop 外回り is clockwise, inner loop 内回り is counter-clockwise).

<img src="assets/screenshots/ride.png" alt="Ride Along HUD">

- **A focus interval is a ride.** When it starts you board the next train at your station, which can mean a short wait on
  the platform, as in real life. The HUD shows the next stop and a "Get off" station for where you will be when the timer ends.
- **Breaks are time off the train.** The normal timeline comes back, and the next focus interval boards again.
- **Pausing gets you off the train**, because the real line doesn't stop for you. Resuming boards the next one.
- **Follow the real train** (optional, in Settings). Normally the timer length is what you typed and the "Get off" station is the stop nearest to it. With this on, the interval lasts until the train really reaches that stop, so a 25 minute interval might become 24:10 or 26:40. The timer, the ride and the ding all end together.
- **The loop clock** has 30 ticks like a clock face, with Tokyo at the top. The outer loop runs clockwise.
- When the line is closed (about 01:30 to 04:40 Japan time) you ride a simulated train and the HUD says so.

**How "real time" works.** Trains run on Japan time, with the time between trains changing through the day (closer
together at rush hour). Timetable uses a *model* of the line by default: about an hour per loop, with run times based on
the distance between stations. It is close to the real line, not exact. That is the **offline mode**, and it needs no
account or internet. For exact times, build `schedule.json` from JR East's
timetable data (free sign-up at [developer.odpt.org](https://developer.odpt.org/)):

```powershell
python tools/build_ride_schedule.py JR-East-Train-GTFS.zip
```

Copy the file it writes into `%APPDATA%\Timetable\ride\`. Timetable uses it automatically.

### Online mode (optional)

Turn on **Use live train positions** in Settings and paste your own free key from
[developer.odpt.org](https://developer.odpt.org/). JR East shares where each Yamanote train is (between which two
stations, and how late) through its Open Data Challenge feed, which needs its own key and licence agreement, so
the key has to be yours. Then, when you board, Timetable picks the train that is really next to reach your station
and times your wait from where it is now. After boarding, the stops still follow the timetable model. Use **Test
connection** to check the key. If the feed is down, slow or has no trains, the ride falls back to offline mode and
the HUD says "timetable (no live data)". The key is saved in `settings.json` on your computer; you can also leave
the box empty and set the `ODPT_CONSUMER_KEY` environment variable instead. Live data depends on JR East keeping the
feed open, and it has not been tried against the live service by the author yet, so treat it as experimental.

### Sounds

Timetable does **not** include JR East's recordings. The station melodies and announcements belong to their rights
holders, so you add your own files to `%APPDATA%\Timetable\packs\yamanote\` (Settings has an **Open sound pack folder** button):

| File | Plays |
| --- | --- |
| `melody\JY17.mp3` | Departure melody at Shinjuku. Use `JY17-inner.mp3` or `JY17-outer.mp3` for one direction only |
| `next\JY17.mp3` | "The next station is Shinjuku" announcement, after leaving the station before |
| `arrive\JY17.mp3` | "This is Shinjuku" announcement as the train arrives |
| `door-open.mp3`, `door-close.mp3` | Door chimes at every stop |

Station codes run `JY01` (Tokyo) to `JY30` (Yūrakuchō). Formats: `.wav`, `.mp3`, `.m4a`, `.wma`. Anything you leave out
falls back to a built-in original chime and, optionally, a spoken announcement (English or Japanese, using the voices
installed in Windows; Japanese needs a Japanese voice installed). Only use recordings you have the right to use.

## Controls

Click-through means the HUD can't receive clicks, so use the tray or hotkeys. Turn on **Interactive mode** (tray menu or
`Ctrl+Alt+L`) to get a row of buttons on the HUD, then turn it off to go back to click-through.

| Hotkey | Action |
| --- | --- |
| `Ctrl+Alt+Space` | Start / pause |
| `Ctrl+Alt+Right` | Skip interval |
| `Ctrl+Alt+R` | Restart |
| `Ctrl+Alt+Up` / `Down` | +1 / -1 minute on the current interval |
| `Ctrl+Alt+C` | Compact mode |
| `Ctrl+Alt+L` | Interactive mode (unlock / lock) |
| `Ctrl+Alt+Enter` | Tick the current task |
| `Ctrl+Alt+Backspace` | Undo the last tick |
| `Ctrl+Alt+E` | Sessions window |
| `Ctrl+Alt+S` | Stats window |
| `Ctrl+Alt+Y` | Ride Along on / off |

Tray icon: left-click starts or pauses, double-click toggles interactive mode, right-click opens the menu.
If another program already owns a hotkey, that one is skipped.

## Your data

Everything Timetable saves stays on your computer. It has no account and no analytics. It makes no network connections unless you turn on Ride Along's online mode, which asks the ODPT service for Yamanote Line train positions using your key. Deleting the folder below removes it all.

Stored in `%APPDATA%\Timetable\`:

| File | Contents |
| --- | --- |
| `settings.json` | Appearance, sound and behaviour settings |
| `sessions.json` | Sessions: agendas, tasks and colours |
| `packs\\yamanote\\` | Your Ride Along sound files (optional) |
| `ride\\schedule.json` | Exact Yamanote timetable built with the tool above (optional) |
| `history.jsonl` | One line per finished, skipped or stopped interval: time, session, interval, planned and actual seconds, task, colour |

## Development

```powershell
pip install -r requirements.txt pytest ruff
python -m pytest
ruff check .
```

The timer logic (`engine.py`, `agenda.py`), the stats maths (`stats.py`) and the Yamanote timetable model (`yamanote.py`) have no GUI dependency and are unit tested.

## Ideas for later

Round clock style for the normal timeline, Ride Along on other lines, using the live feed for the whole ride, not just boarding, a kanban board per session, a light theme, left/right docking, per-interval colours, seeking by clicking the timeline.

## License

[MIT](LICENSE)
