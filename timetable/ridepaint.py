"""Draws the Ride Along HUD: a Yamanote Line station strip and a 30-station loop clock."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPen

from .agenda import format_clock
from .yamanote import LINE_GREEN, N, STATIONS, RideView, order

TEXT, DIM, FAINT = QColor(232, 238, 246), QColor(138, 152, 172), QColor(88, 102, 124)
GREEN = QColor(LINE_GREEN)


def _status(view: RideView) -> str:
    if view.phase == "platform":
        return f"Boarding  ·  departs in {format_clock(view.eta)}"
    if view.phase == "stopped":
        return f"Doors open  ·  departs in {format_clock(view.eta)}"
    if view.phase == "ended":
        return "End of ride"
    nxt = STATIONS[view.nxt]
    return f"Next  {nxt.jp} {nxt.en}  ·  {format_clock(view.eta)}"


def _badge(hud, p, cx: float, cy: float, size: float, code: str) -> None:
    """The JR-style numbered station sign: green outline, line letters over the number."""
    rect = QRectF(cx - size / 2, cy - size / 2, size, size)
    p.setPen(QPen(GREEN, max(2.0, size / 14)))
    p.setBrush(QColor(8, 14, 26))
    p.drawRoundedRect(rect, size * 0.28, size * 0.28)
    hud._text(p, code[:2], QRectF(rect.left(), rect.top() + size * 0.08, size, size * 0.36), hud._font(size * 0.26, True), GREEN, Qt.AlignCenter)
    hud._text(p, code[2:], QRectF(rect.left(), rect.top() + size * 0.40, size, size * 0.5), hud._font(size * 0.42, True), TEXT, Qt.AlignCenter)


def _ring(hud, p, cx: float, cy: float, r: float, view: RideView, accent: QColor) -> None:
    """Thirty ticks like a clock face, Tokyo at the top; the outer loop runs clockwise."""
    def point(pos: float, radius: float) -> QPointF:
        a = math.radians(pos / N * 360 - 90)
        return QPointF(cx + radius * math.cos(a), cy + radius * math.sin(a))

    p.setPen(QPen(QColor(255, 255, 255, 18), 1))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(cx, cy), r, r)
    p.setPen(Qt.NoPen)
    for i in range(N):
        here = i == view.cur
        p.setBrush(accent if i == view.dest else (TEXT if here else (GREEN if i % 5 == 0 else QColor(110, 150, 90))))
        p.drawEllipse(point(i, r), 2.6 if i in (view.dest, view.cur) else 1.8, 2.6 if i in (view.dest, view.cur) else 1.8)
    pos = point(view.loop_position, r)
    halo = QColor(accent)
    halo.setAlpha(70)
    p.setBrush(halo)
    p.drawEllipse(pos, 7, 7)
    p.setBrush(accent)
    p.drawEllipse(pos, 4, 4)
    hud._text(p, STATIONS[view.cur].code[2:], QRectF(cx - r * 0.6, cy - 10, r * 1.2, 20), hud._font(13, True, True), TEXT, Qt.AlignCenter)


def _strip(hud, p, left: float, right: float, y: float, view: RideView, accent: QColor, labels: bool = True) -> None:
    """Upcoming stations along the line, evenly spaced, with the train between two of them."""
    seq = order(view.direction)
    start = seq.index(view.cur)
    slots = max(4, min(10, int((right - left) / (96 if labels else 48))))
    ahead = [seq[(start + k) % N] for k in range(-1, slots - 1)]  # one station behind, the rest ahead
    step = (right - left) / (slots - 1)
    xs = [left + k * step for k in range(slots)]
    moving = view.frac if view.phase == "running" else 0.0
    train_x = xs[1] + step * moving

    p.setPen(QPen(QColor(GREEN.red(), GREEN.green(), GREEN.blue(), 70), 4, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(xs[0], y), QPointF(train_x, y))
    p.setPen(QPen(GREEN, 4, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(train_x, y), QPointF(xs[-1], y))
    fm = QFontMetrics(hud._font(10))
    for k, (x, idx) in enumerate(zip(xs, ahead)):
        st, passed = STATIONS[idx], k == 0 or (k == 1 and moving > 0)
        is_dest = idx == view.dest and k > 0
        p.setPen(QPen(accent if is_dest else GREEN, 2))
        p.setBrush(accent if is_dest else (QColor(60, 74, 56) if passed else QColor(240, 246, 252)))
        p.drawEllipse(QPointF(x, y), 5.5 if is_dest else 4.5, 5.5 if is_dest else 4.5)
        if not labels:
            continue
        label = fm.elidedText(f"{st.jp} {st.en}" if step >= 110 else st.jp, Qt.ElideRight, int(step) - 4)
        hud._text(p, label, QRectF(max(2.0, x - step / 2), y + 7, step, 14), hud._font(10, k == 1 and moving == 0), FAINT if passed else (TEXT if is_dest or k == 2 else DIM), Qt.AlignCenter)
    halo = QColor(accent)
    halo.setAlpha(70)
    p.setPen(Qt.NoPen)
    p.setBrush(halo)
    p.drawEllipse(QPointF(train_x, y), 10, 10)
    p.setBrush(accent)
    p.drawRoundedRect(QRectF(train_x - 6, y - 4, 12, 8), 3, 3)


def paint(hud, p, view: RideView, w: float, compact: bool, accent: QColor, clock_color: QColor, task: str | None = None, task_done: bool = False) -> None:
    """task is None when the session has no tasks; otherwise the current task's text (task_done: all ticked)."""
    e = hud.engine
    cur, nxt, dest = STATIONS[view.cur], STATIONS[view.nxt], STATIONS[view.dest]
    countdown = format_clock(e.remaining)
    if compact:
        _badge(hud, p, 32, 24, 32, cur.code)
        task_w = 0
        if task is not None:
            f_task = hud._font(11)
            ttext = "All tasks done" if task_done else f"Task: {task}"
            task_w = min(300, QFontMetrics(f_task).horizontalAdvance(ttext) + 6, int(w * 0.28))
            ttext = QFontMetrics(f_task).elidedText(ttext, Qt.ElideRight, task_w)
            hud._text(p, ttext, QRectF(w - 160 - task_w, 2, task_w, 40), f_task, accent if task_done else DIM, Qt.AlignRight | Qt.AlignVCenter)
        label = f"{cur.jp} {cur.en}" if view.phase != "running" else f"{cur.jp}  →  {nxt.jp} {nxt.en}  {format_clock(view.eta)}"
        room = int(w - 60 - 170 - task_w - 16)
        label = QFontMetrics(hud._font(13)).elidedText(label, Qt.ElideRight, room)
        hud._text(p, label, QRectF(60, 2, room, 40), hud._font(13), TEXT, Qt.AlignLeft | Qt.AlignVCenter)
        hud._text(p, countdown, QRectF(w - 150, 8, 132, 32), hud._font(20, True, True), clock_color, Qt.AlignRight | Qt.AlignVCenter)
        _strip(hud, p, 64, w - 170, 47, view, accent)
        return

    _badge(hud, p, 42, 28, 40, cur.code)
    f_en, f_jp = hud._font(15, True), hud._font(12)
    hud._text(p, cur.en, QRectF(72, 6, 230, 22), f_en, TEXT, Qt.AlignLeft | Qt.AlignVCenter)
    en_w = QFontMetrics(f_en).horizontalAdvance(cur.en)
    hud._text(p, cur.jp, QRectF(72 + en_w + 8, 6, 120, 22), f_jp, DIM, Qt.AlignLeft | Qt.AlignVCenter)
    status = QFontMetrics(hud._font(11)).elidedText(_status(view), Qt.ElideRight, int(w * 0.36))
    hud._text(p, status, QRectF(72, 28, w * 0.36, 18), hud._font(11), GREEN if view.phase == "running" else DIM, Qt.AlignLeft | Qt.AlignVCenter)

    f_clock = hud._font(22, True, True)
    name = e.current.name if e.current else ""
    f_name = hud._font(13)
    nw, cw = QFontMetrics(f_name).horizontalAdvance(name), QFontMetrics(f_clock).horizontalAdvance(countdown)
    x0 = (w - 110 - (nw + 14 + cw)) / 2 + 40
    hud._text(p, name, QRectF(x0, 0, nw + 4, 38), f_name, DIM, Qt.AlignLeft | Qt.AlignVCenter)
    hud._text(p, countdown, QRectF(x0 + nw + 14, 0, cw + 8, 38), f_clock, clock_color, Qt.AlignLeft | Qt.AlignVCenter)

    tag = f"Get off  {dest.jp} {dest.en}"
    if view.simulated:
        tag += "   ·   simulated, line closed"
    elif view.live:
        tag += f"   ·   live, train {view.live}"
    elif hud.s.ride_online:
        tag += "   ·   timetable (no live data)"
    hud._text(p, tag, QRectF(w - 560, 4, 450, 20), hud._font(11), accent if not view.simulated else DIM, Qt.AlignRight | Qt.AlignVCenter)
    if task is not None:
        f_task = hud._font(11)
        ttext = "All tasks done" if task_done else f"Task: {task}"
        ttext = QFontMetrics(f_task).elidedText(ttext, Qt.ElideRight, 300)
        hud._text(p, ttext, QRectF(w - 420, 22, 310, 16), f_task, accent if task_done else DIM, Qt.AlignRight | Qt.AlignVCenter)
    _strip(hud, p, 44, w - 130, 62, view, accent)
    _ring(hud, p, w - 56, 43, 32, view, accent)
