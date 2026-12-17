"""The animated padlock at the top of the window."""

import math
import random

from PySide6.QtCore import (
    QEasingCurve,
    QElapsedTimer,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QWidget

ENCRYPT_COLOR = "#0B7A5F"
DECRYPT_COLOR = "#2F5BD0"
ERROR_COLOR = "#C93A2E"
BODY = QColor("#FFC83D")
BODY_SHADE = QColor("#E9A91C")
METAL = QColor("#E6EEEB")
FACE = QColor("#3A2A05")
CONFETTI = [QColor(c) for c in ("#FFC83D", "#FF7A66", "#FFFFFF", "#8FE8CB", "#A9C0FF")]

RING = 94
DOOR = 100  # Radius of the circle that peeks in from the side.
DOOR_INSET = 78  # How much of it shows.
Curve = QEasingCurve.Type


def blend(a, b, amount):
    return QColor.fromRgbF(
        a.redF() + (b.redF() - a.redF()) * amount,
        a.greenF() + (b.greenF() - a.greenF()) * amount,
        a.blueF() + (b.blueF() - a.blueF()) * amount,
    )


class Door(QAbstractButton):
    """The clickable area over the other mode's circle. Padlock does the drawing."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def paintEvent(self, event):
        pass

    def enterEvent(self, event):
        self.parent().glide("hover", 1, 250, Curve.OutBack)

    def leaveEvent(self, event):
        self.parent().glide("hover", 0, 250)


class Padlock(QWidget):
    """Also where the mode is switched: the other mode peeks in from the side, and its
    colour floods the panel when it is chosen. Decrypt is on the right, Encrypt on the left.
    """

    clicked = Signal()
    mode_picked = Signal(bool)  # True for encrypt

    def __init__(self):
        super().__init__()
        self.setFixedHeight(240)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mood = "idle"
        self.phase = "rest"  # rest, ready, work or done
        self.hungry = False
        self.measured = False  # Whether real progress has arrived yet.
        self.progress = 0.0  # What the ring shows; it chases progress_target.
        self.progress_target = 0.0
        self.look = QPointF()
        self.time = 0.0
        self.next_blink = 2.0
        self.confetti = []

        # Everything that glides from one value to another.
        self.values = {
            "flood": 1.0,  # How far the chosen colour has spread
            "door": 1.0,  # How far the other mode's circle has come in
            "hover": 0.0,
            "open": 1.0,
            "scale": 1.0,
            "shake": 0.0,
            "alarm": 0.0,
            "blink": 0.0,
        }
        self.animations = {}
        for name in self.values:
            animation = QVariantAnimation(self)
            animation.valueChanged.connect(lambda value, name=name: self.set_value(name, value))
            self.animations[name] = animation

        self.encrypting = True
        self.door_wanted = True
        self.door = Door(self)
        self.door.clicked.connect(lambda: self.mode_picked.emit(not self.encrypting))
        self.animations["flood"].finished.connect(self.flooded)
        self.place_door()

        self.clock = QElapsedTimer()
        self.ticker = QTimer(self, interval=25)
        self.ticker.timeout.connect(self.tick)

    def set_value(self, name, value):
        self.values[name] = value
        self.update()

    def glide(self, name, target, duration=300, curve=Curve.OutCubic, start=None):
        animation = self.animations[name]
        animation.stop()
        animation.setStartValue(float(self.values[name] if start is None else start))
        animation.setEndValue(float(target))
        animation.setDuration(duration)
        animation.setEasingCurve(curve)
        animation.start()

    # What the window tells it

    def set_mode(self, encrypting):
        self.confetti.clear()
        if encrypting != self.encrypting:
            self.encrypting = encrypting
            self.animations["door"].stop()
            self.values["door"] = 0.0
            self.glide("hover", 0, 1)
            self.glide("flood", 1, 520, Curve.InOutCubic, start=0)
            self.place_door()
        self.glide("open", 1 if encrypting else 0, 450, Curve.OutBack)

    def flooded(self):
        if self.door_wanted:
            self.glide("door", 1, 400, Curve.OutBack)

    def show_door(self, wanted):
        if wanted != self.door_wanted:
            self.door_wanted = wanted
            self.door.setVisible(wanted)
            if self.values["flood"] == 1 or not wanted:
                self.glide("door", 1 if wanted else 0, 300)

    def place_door(self):
        self.door.setAccessibleName(f"Switch to {'Decrypt' if self.encrypting else 'Encrypt'}")
        left = self.width() - DOOR_INSET - 8 if self.encrypting else 0
        self.door.setGeometry(left, 30, DOOR_INSET + 8, self.height() - 60)

    def resizeEvent(self, event):
        self.place_door()

    def set_mood(self, mood):
        self.mood = mood
        self.phase = "ready"
        self.update()

    def set_hungry(self, hungry):
        self.hungry = hungry
        self.glide("scale", 1.14 if hungry else 1, 350, Curve.OutBack)

    def rest(self):
        self.phase = "rest"
        self.mood = "idle"
        self.update()

    def bounce(self):
        self.glide("scale", 1, 700, Curve.OutElastic, start=0.82)

    def refuse(self):
        self.mood = "sad"
        self.glide("shake", 0, 500, Curve.Linear, start=1)
        self.glide("alarm", 0, 900, Curve.InCubic, start=1)

    def start_work(self):
        self.phase = "work"
        self.mood = "idle"
        self.measured = False
        self.progress = self.progress_target = 0.0
        self.glide("alarm", 0, 150)

    def set_progress(self, fraction):
        self.measured = True
        self.progress_target = fraction

    def stop_work(self):
        self.phase = "ready"
        self.mood = "idle"
        self.update()

    def celebrate(self, encrypted):
        self.phase = "done"
        self.mood = "happy"
        self.glide("open", 0 if encrypted else 1, 350, Curve.OutBack)
        self.bounce()
        for _ in range(60):
            angle = random.uniform(-math.pi, 0)
            speed = random.uniform(120, 380)
            self.confetti.append(
                {
                    "x": 0.0,
                    "y": 0.0,
                    "vx": math.cos(angle) * speed,
                    "vy": math.sin(angle) * speed,
                    "turn": random.uniform(0, 360),
                    "spin": random.uniform(-400, 400),
                    "color": random.choice(CONFETTI),
                }
            )

    # Time passing

    def showEvent(self, event):
        self.clock.start()
        self.ticker.start()

    def hideEvent(self, event):
        self.ticker.stop()

    def tick(self):
        step = min(self.clock.restart() / 1000, 0.1)
        if not self.window().isActiveWindow() and self.phase != "work" and not self.confetti:
            return  # Do not keep the processor awake for a window nobody is using.
        self.time += step

        offset = QPointF(self.mapFromGlobal(QCursor.pos())) - QPointF(self.rect().center())
        distance = math.hypot(offset.x(), offset.y())
        target = offset * (min(distance / 120, 1) / distance) if distance > 1 else QPointF()
        self.look += (target - self.look) * min(1, step * 10)

        self.progress += (self.progress_target - self.progress) * min(1, step * 14)

        if self.time > self.next_blink:
            self.next_blink = self.time + random.uniform(2, 5)
            self.glide("blink", 0, 220, Curve.OutCubic, start=1)

        for piece in self.confetti:
            piece["vy"] += 520 * step
            piece["x"] += piece["vx"] * step
            piece["y"] += piece["vy"] * step
            piece["turn"] += piece["spin"] * step
        self.confetti = [piece for piece in self.confetti if piece["y"] < self.height()]
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    # Drawing

    def paintEvent(self, event):
        values = self.values
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw_background(painter)
        painter.translate(self.width() / 2, self.height() / 2)
        self.draw_ring(painter)

        painter.save()
        shake = math.sin(values["shake"] * math.pi * 8) * 12 * values["shake"]
        float_up = math.sin(self.time * 2) * 4 if self.phase == "rest" else 0
        painter.translate(shake, float_up - 4)
        painter.scale(values["scale"], values["scale"])
        self.draw_shackle(painter)
        self.draw_body(painter)
        self.draw_face(painter)
        painter.restore()

        painter.setPen(Qt.PenStyle.NoPen)
        for piece in self.confetti:
            painter.save()
            painter.translate(piece["x"], piece["y"])
            painter.rotate(piece["turn"])
            painter.setBrush(piece["color"])
            painter.drawRect(QRectF(-5, -3, 10, 6))
            painter.restore()

    def draw_background(self, painter):
        values = self.values
        error = QColor(ERROR_COLOR)
        green = blend(QColor(ENCRYPT_COLOR), error, values["alarm"])
        blue = blend(QColor(DECRYPT_COLOR), error, values["alarm"])
        chosen, other = (green, blue) if self.encrypting else (blue, green)
        middle = self.height() / 2
        beyond = DOOR - DOOR_INSET  # From the edge of the panel to the circle's centre.
        painter.setPen(Qt.PenStyle.NoPen)

        if values["flood"] < 1:
            painter.fillRect(self.rect(), other)
            full = math.hypot(self.width() + beyond, middle)
            radius = DOOR + (full - DOOR) * values["flood"]
            x = -beyond if self.encrypting else self.width() + beyond
            painter.setBrush(chosen)
            painter.drawEllipse(QPointF(x, middle), radius, radius)
            return

        painter.fillRect(self.rect(), chosen)
        if values["door"] < 0.01:
            return
        side = 1 if self.encrypting else -1
        edge = self.width() if self.encrypting else 0
        # It slides in, breathes gently, and leans out to meet the mouse.
        out = (1 - values["door"]) * (DOOR_INSET + 8) - 10 * values["hover"]
        out -= 2 * math.sin(self.time * 2.5)
        center = QPointF(edge + side * (beyond + out), middle)
        painter.setBrush(QColor(DECRYPT_COLOR if self.encrypting else ENCRYPT_COLOR))
        painter.setPen(QPen(QColor("white"), 6 if self.door.hasFocus() else 3))
        painter.drawEllipse(center, DOOR, DOOR)

        text = "Decrypt" if self.encrypting else "Encrypt"
        x = edge + side * (out - DOOR_INSET / 2 + 4)
        self.draw_small_lock(painter, x, middle - 16, opened=self.encrypting)
        font = self.font()
        font.setPixelSize(14)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("white"))
        painter.drawText(
            QRectF(x - 50, middle + 4, 100, 24), Qt.AlignmentFlag.AlignCenter, text
        )

    def draw_small_lock(self, painter, x, y, opened):
        painter.save()
        painter.translate(x, y)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("white"), 3.5))
        painter.save()
        if opened:
            painter.translate(6, -3)
            painter.rotate(25)
            painter.translate(-6, 0)
        path = QPainterPath(QPointF(6, 4))
        path.lineTo(6, -5)
        path.arcTo(QRectF(-6, -11, 12, 12), 0, 180)
        path.lineTo(-6, 4)
        painter.drawPath(path)
        painter.restore()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("white"))
        painter.drawRoundedRect(QRectF(-11, 0, 22, 16), 4, 4)
        painter.restore()

    def draw_ring(self, painter):
        circle = QRectF(-RING, -RING, 2 * RING, 2 * RING)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.phase == "rest" or self.hungry:
            # The dashed circle says "drop it here".
            pen = QPen(QColor(255, 255, 255, 255 if self.hungry else 130), 3)
            pen.setDashPattern([4, 3.87])
            pen.setDashOffset(-self.time * (8 if self.hungry else 1.5))
            painter.setPen(pen)
            painter.drawEllipse(circle)
        elif self.phase == "work":
            painter.setPen(QPen(QColor(255, 255, 255, 60), 8))
            painter.drawEllipse(circle)
            pen = QPen(QColor("white"), 8)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            if self.measured:
                painter.drawArc(circle, 90 * 16, round(-360 * 16 * self.progress))
            else:
                painter.drawArc(circle, round(-self.time * 300 * 16) % (360 * 16), 80 * 16)

    def draw_shackle(self, painter):
        opened = self.values["open"]
        painter.save()
        painter.translate(24, -14 * opened)
        painter.rotate(25 * opened)
        path = QPainterPath(QPointF(0, 24))
        path.lineTo(0, -20)
        path.arcTo(QRectF(-48, -44, 48, 48), 0, 180)
        path.lineTo(-48, 24)
        pen = QPen(METAL, 13)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.restore()

    def draw_body(self, painter):
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(BODY_SHADE)
        painter.drawRoundedRect(QRectF(-46, 0, 92, 70), 17, 17)
        painter.setBrush(BODY)
        painter.drawRoundedRect(QRectF(-46, 0, 92, 64), 17, 17)

    def draw_face(self, painter):
        mood = "hungry" if self.hungry else self.mood
        pen = QPen(FACE, 4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        look = QPointF(self.look.x() * 5, self.look.y() * 4)
        for side in (-1, 1):
            center = QPointF(side * 18, 26)
            lid = QRectF(center.x() - 6, center.y() - 5, 12, 10)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(pen)
            if mood == "happy":
                painter.drawArc(lid, 0, 180 * 16)
            elif mood == "shy" or (mood == "peek" and side < 0):
                painter.drawArc(lid, 180 * 16, 180 * 16)
            else:
                radius = 7.5 if mood == "hungry" else 5.5
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(FACE)
                painter.drawEllipse(
                    center + look, radius, max(0.8, radius * (1 - self.values["blink"]))
                )

        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if mood == "hungry":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(FACE)
            painter.drawEllipse(QPointF(0, 46), 8, 9)
        elif mood == "sad":
            painter.drawArc(QRectF(-8, 44, 16, 12), 30 * 16, 120 * 16)
        elif mood == "happy":
            painter.drawArc(QRectF(-11, 34, 22, 18), 200 * 16, 140 * 16)
        else:
            painter.drawArc(QRectF(-7, 38, 14, 10), 210 * 16, 120 * 16)
