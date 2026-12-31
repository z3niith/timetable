"""Sounds for Ride Along: your own sound pack, original built-in chimes, and optional spoken announcements.

Timetable ships no JR East recordings. Put your own files in %APPDATA%\\Timetable\\packs\\yamanote\\ :

    melody\\JY17.mp3         departure melody (or JY17-inner.mp3 / JY17-outer.mp3 for one direction)
    next\\JY17.mp3           "the next station is ..." announcement
    arrive\\JY17.mp3         "this is ..." announcement
    door-open.mp3, door-close.mp3
"""

from __future__ import annotations

import math
import os
import struct
import subprocess
import sys
import wave
from pathlib import Path

from .settings import Settings, config_dir
from .sound import RATE, _scaled_wav
from .yamanote import STATIONS, Event

AUDIO_EXT = (".wav", ".mp3", ".m4a", ".wma", ".aac")
KINDS = ("melody", "next", "arrive")
DOORS = ("door-open", "door-close")


def pack_dir() -> Path:
    path = config_dir() / "packs" / "yamanote"
    path.mkdir(parents=True, exist_ok=True)
    return path


class Pack:
    """Finds the user's audio files by station code and event kind."""

    def __init__(self, root: Path | None = None):
        self.root = root or pack_dir()

    def find(self, kind: str, code: str, direction: str) -> Path | None:
        names = ([f"melody/{code}-{direction}", f"melody/{code}"] if kind == "melody"
                 else [f"{kind}/{code}-{direction}", f"{kind}/{code}"] if kind in KINDS else [kind])
        for name in names:
            for ext in AUDIO_EXT:
                path = self.root / (name + ext)
                if path.is_file():
                    return path
        return None

    def summary(self) -> str:
        found = sum(1 for s in STATIONS for k in KINDS if self.find(k, s.code, "outer") or self.find(k, s.code, "inner"))
        return f"{found} of {len(STATIONS) * len(KINDS)} station sounds found"


# -- original built-in sounds (generated on first use, like the dings) ----------------------
def _note(freq: float, seconds: float, decay: float = 3.0) -> list[float]:
    n = int(RATE * seconds)
    return [0.45 * math.exp(-decay * i / RATE) * min(1.0, i / (0.005 * RATE))
            * (math.sin(2 * math.pi * freq * i / RATE) + 0.25 * math.sin(4 * math.pi * freq * i / RATE))
            for i in range(n)]


def _sequence(notes: list[tuple[float, float, float]], tail: float = 0.6) -> list[float]:
    """notes = (start seconds, frequency, length)."""
    out = [0.0] * int(RATE * (max(s + length for s, _, length in notes) + tail))
    for start, freq, length in notes:
        for i, v in enumerate(_note(freq, length + tail)):
            j = i + int(RATE * start)
            if j < len(out):
                out[j] += v
    return out


def _write(path: Path, samples: list[float]) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s)) * 32767)) for s in samples))


def builtin_sounds() -> dict[str, Path]:
    folder = config_dir() / "ride"
    folder.mkdir(exist_ok=True)
    specs = {
        "melody": [(0.0, 659.3, 0.5), (0.4, 784.0, 0.5), (0.8, 880.0, 0.5), (1.2, 1046.5, 0.5), (1.7, 880.0, 0.9)],
        "door-open": [(0.0, 1174.7, 0.3), (0.35, 880.0, 0.5)],
        "door-close": [(0.0, 1046.5, 0.15), (0.25, 1046.5, 0.15), (0.5, 1046.5, 0.3)],
        "chime": [(0.0, 784.0, 0.4), (0.3, 988.0, 0.6)],  # spoken announcements are introduced with this
    }
    out = {}
    for name, notes in specs.items():
        path = folder / f"{name}.wav"
        if not path.exists():
            _write(path, _sequence(notes))
        out[name] = path
    return out


# -- playback ---------------------------------------------------------------------------------
class WinMci:
    """Plays wav, mp3, m4a and wma through Windows' built-in media player (winmm); no packages needed."""

    def __init__(self):
        import ctypes

        self._mci = ctypes.windll.winmm.mciSendStringW
        self._open: list[str] = []
        self._n = 0

    def _send(self, command: str) -> int:
        return self._mci(command, None, 0, None)

    def play(self, path: Path, volume: float) -> None:
        self._reap()
        self._n += 1
        alias = f"tt{self._n}"
        kind = "mpegvideo" if path.suffix.lower() in (".mp3", ".m4a", ".aac") else "waveaudio"
        if self._send(f'open "{path}" type {kind} alias {alias}') != 0:
            if self._send(f'open "{path}" alias {alias}') != 0:
                return
        self._send(f"setaudio {alias} volume to {int(max(0.0, min(1.0, volume)) * 1000)}")
        self._send(f"play {alias}")
        self._open.append(alias)

    def _reap(self) -> None:
        import ctypes

        buf = ctypes.create_unicode_buffer(32)
        for alias in list(self._open):
            self._mci(f"status {alias} mode", buf, 32, None)
            if buf.value != "playing":
                self._send(f"close {alias}")
                self._open.remove(alias)


class QtBackend:
    """Off Windows (and in tests) wav files can play through Qt Multimedia if it is installed."""

    def __init__(self):
        self._effects: list = []

    def play(self, path: Path, volume: float) -> None:
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QSoundEffect
        except ImportError:
            return
        eff = QSoundEffect()
        eff.setSource(QUrl.fromLocalFile(str(path)))
        eff.setVolume(volume)
        eff.play()
        self._effects = [e for e in self._effects if e.isPlaying()] + [eff]


_SPEECH_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$lang = $env:TT_LANG
try {
  Add-Type -AssemblyName System.Speech
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like ($lang + '*') } | Select-Object -First 1
  if ($v) {
    $s.SelectVoice($v.VoiceInfo.Name)
    $s.Volume = [int]$env:TT_VOL
    $s.Speak($env:TT_SAY)
    exit 0
  }
} catch { }
# Windows 10/11 also keeps newer "natural" voices that only the WinRT speech engine can see.
try {
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
  $null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime]
  $voice = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.Language -like ($lang + '*') } | Select-Object -First 1
  if (-not $voice) { exit 3 }
  $synth = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
  $synth.Voice = $voice
  $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
  $task = $asTask.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null, @($synth.SynthesizeTextToStreamAsync($env:TT_SAY)))
  $task.Wait()
  $tmp = Join-Path $env:TEMP ('timetable-' + [guid]::NewGuid().ToString() + '.wav')
  $fs = [IO.File]::Create($tmp)
  $task.Result.AsStreamForRead().CopyTo($fs)
  $fs.Close()
  $player = New-Object System.Media.SoundPlayer $tmp
  $player.PlaySync()
  Remove-Item $tmp -ErrorAction SilentlyContinue
  exit 0
} catch { exit 4 }
"""


def speak_command(text: str, language: str) -> tuple[list[str], dict[str, str]]:
    """PowerShell command and environment that speak `text`. The text travels in an environment
    variable, never inside the script, so nothing in a station name can run as code.
    Exit code 3 means no voice for that language is installed."""
    return ["powershell", "-NoProfile", "-NonInteractive", "-Command", _SPEECH_SCRIPT], {"TT_SAY": text, "TT_LANG": language}


def voice_check(language: str) -> str:
    """Speak a short test line and say in plain words how it went (used by Settings)."""
    if sys.platform != "win32":
        return "Spoken announcements only work on Windows."
    text = "次は、東京、東京。" if language == "ja" else "The next station is Tokyo."
    cmd, extra = speak_command(text, language)
    try:
        done = subprocess.run(cmd, env={**os.environ, **extra, "TT_VOL": "100"}, creationflags=0x08000000,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=40)
    except (OSError, subprocess.TimeoutExpired):
        return "Could not start Windows speech."
    if done.returncode == 0:
        return "Played. If you heard nothing, check the volume mixer."
    if done.returncode == 3:
        name = "Japanese" if language == "ja" else "English"
        return (f"No {name} voice is installed. In Windows Settings go to Time & language > Language & region, "
                f"add {name}, and install its Speech option (the text-to-speech voice). Then restart Timetable.")
    return "Windows could not play the voice. Try restarting Timetable."


class RideAudio:
    def __init__(self, settings: Settings, pack: Pack | None = None, backend=None, spawn=subprocess.Popen):
        self.s = settings
        self.pack = pack or Pack()
        self.backend = backend if backend is not None else self._default_backend()
        self._spawn = spawn
        self._builtin = builtin_sounds()
        self._speech = None

    @staticmethod
    def _default_backend():
        if sys.platform == "win32":
            try:
                return WinMci()
            except (OSError, AttributeError):
                return None
        return QtBackend()

    def play_event(self, ev: Event) -> None:
        if not self.s.ride_sound:
            return
        station = STATIONS[ev.idx]
        volume = max(0.0, min(1.0, self.s.volume))
        path = self.pack.find(ev.kind, station.code, ev.direction)
        if path is None:
            if ev.kind in ("melody", "door-open", "door-close"):
                path = self._builtin[ev.kind]
            else:
                self._announce(ev, station, volume)
                return
        self._play(path, volume)

    def _play(self, path: Path, volume: float) -> None:
        if self.backend is None:
            return
        try:
            if path.suffix.lower() == ".wav" and path.parent == self._builtin["chime"].parent:
                path = self._scaled(path, volume)
                volume = 1.0
            self.backend.play(path, volume)
        except (OSError, RuntimeError, wave.Error):
            pass  # sound trouble must never disturb the timer

    def _scaled(self, path: Path, volume: float) -> Path:
        out = path.parent / f"{path.stem}-{round(volume * 100)}.wav"
        if not out.exists():
            out.write_bytes(_scaled_wav(path, volume))
        return out

    def _announce(self, ev: Event, station, volume: float) -> None:
        """No recording for this station: a short chime, then (optionally) a spoken line."""
        if self.s.ride_voice == "off":
            self._play(self._builtin["chime"], volume)
            return
        ja = self.s.ride_voice == "ja"
        if ev.kind == "next":
            text = f"次は、{station.jp}、{station.jp}。" if ja else f"The next station is {station.en}."
        else:
            text = f"{station.jp}、{station.jp}です。" if ja else f"This is {station.en}."
        self._play(self._builtin["chime"], volume)
        self.speak(text, "ja" if ja else "en", volume)

    def speak(self, text: str, language: str, volume: float) -> None:
        if sys.platform != "win32":
            return
        cmd, extra = speak_command(text, language)
        env = {**os.environ, **extra, "TT_VOL": str(int(volume * 100))}
        try:
            if self._speech is not None and self._speech.poll() is None:
                self._speech.terminate()
            self._speech = self._spawn(cmd, env=env, creationflags=0x08000000,  # CREATE_NO_WINDOW
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
