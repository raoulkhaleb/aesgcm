"""Graphical interface. For the command line, run index.py."""

import os
import sys

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QLocale,
    QStandardPaths,
    Qt,
    QThread,
    QUrl,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QKeySequence, QPainter, QPalette, QPen, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from crypto import (
    EXTENSION,
    Cancelled,
    CryptoError,
    decrypt_file,
    decrypted_name,
    encrypt_file,
    encrypted_name,
    looks_encrypted,
)
from padlock import DECRYPT_COLOR, ENCRYPT_COLOR, Padlock

ICON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.png")

LIGHT = {
    "bg": "#F1F5F4", "card": "#FFFFFF", "ink": "#14211D", "muted": "#56665F",
    "line": "#C3CFCA", "error": "#B3261E", "encrypt": "#0B7A5F", "decrypt": "#2F5BD0",
    "weak": "#C93A2E", "fair": "#B87700", "good": "#0B7A5F",
}  # fmt: skip
DARK = {
    "bg": "#121A18", "card": "#1D2825", "ink": "#EAF1EE", "muted": "#A0B0AA",
    "line": "#3A4944", "error": "#FF9A90", "encrypt": "#4FD6AE", "decrypt": "#9DB8FF",
    "weak": "#FF8A7E", "fair": "#FFC83D", "good": "#4FD6AE",
}  # fmt: skip

STYLE = """
QWidget { color: %(ink)s; font-size: 14px; }
QWidget#window, QMessageBox, QFileDialog { background: %(bg)s; }
QLabel#title { font-size: 22px; font-weight: 700; }
QLabel#muted { color: %(muted)s; }
QLabel#message { color: %(error)s; }
QLabel#name { font-weight: 600; }
QLabel#badge {
    background: %(fill)s; color: white; border-radius: 8px; font-size: 11px; font-weight: 700;
}
QWidget#card { background: %(card)s; border-radius: 12px; }
QLineEdit {
    background: %(card)s; border: 2px solid %(line)s; border-radius: 10px; padding: 9px 12px;
    selection-background-color: %(fill)s; selection-color: white;
}
QLineEdit:focus { border-color: %(accent)s; }
QPushButton {
    background: %(card)s; border: 2px solid %(line)s; border-radius: 10px; padding: 9px 16px;
    font-weight: 600;
}
QPushButton:hover, QPushButton:focus { border-color: %(accent)s; }
QPushButton:pressed { background: %(line)s; }
QPushButton#primary {
    background: %(fill)s; border-color: %(fill)s; color: white; font-size: 16px; padding: 12px 20px;
}
QPushButton#primary:hover { background: %(hover)s; border-color: %(hover)s; }
QPushButton#primary:focus { border-color: %(ink)s; }
QPushButton#primary:pressed { background: %(pressed)s; }
QPushButton#encrypt, QPushButton#decrypt { color: white; font-size: 16px; padding: 12px 20px; }
QPushButton#encrypt { background: %(green)s; border-color: %(green)s; }
QPushButton#encrypt:hover { background: %(green_hover)s; border-color: %(green_hover)s; }
QPushButton#decrypt { background: %(blue)s; border-color: %(blue)s; }
QPushButton#decrypt:hover { background: %(blue_hover)s; border-color: %(blue_hover)s; }
QPushButton#encrypt:focus, QPushButton#decrypt:focus { border-color: %(ink)s; }
QFileDialog QWidget { font-size: 13px; }
QFileDialog QPushButton, QFileDialog QLineEdit { padding: 4px 10px; border-radius: 7px; }
QFileDialog QAbstractItemView {
    background: %(card)s; border: 1px solid %(line)s;
    selection-background-color: %(fill)s; selection-color: white;
}
QPushButton#link {
    background: transparent; border: 2px solid transparent; color: %(accent)s; padding: 5px 8px;
}
QPushButton#link:hover { text-decoration: underline; }
QPushButton#link:focus { border-color: %(accent)s; }
"""


def strength(password):
    """Rough guide from length and variety: (level, label, filled fraction)."""
    score = min(len(password), 2 * len(set(password)))
    if score < 8:
        return "weak", "Easy to guess", max(0.08, score / 24)
    if score < 14:
        return "fair", "Okay, longer is better", score / 18
    return "good", "Good length", 1.0


def short_path(folder):
    """The folder as people write it, with ~ for the home folder."""
    home = os.path.expanduser("~")
    if folder.startswith(home + os.sep):
        return "~" + folder[len(home) :]
    return folder


class Worker(QThread):
    progressed = Signal(int)
    succeeded = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, process, filename, password, options, parent):
        super().__init__(parent)
        self.process = process
        self.filename = filename
        self.password = password
        self.options = options

    def run(self):
        try:
            output = self.process(
                self.filename, self.password, progress=self.report, **self.options
            )
        except Cancelled:
            self.cancelled.emit()
        except CryptoError as error:
            self.failed.emit(str(error))
        except Exception as error:  # Never leave the window stuck in its busy state.
            self.failed.emit(f"Unexpected error: {error or type(error).__name__}")
        else:
            self.succeeded.emit(output)

    def report(self, done, total):
        if self.isInterruptionRequested():
            raise Cancelled
        self.progressed.emit(min(100, done * 100 // total) if total else 100)


class Animated:
    """Mixin for a widget that repaints while a value glides to its target."""

    def setup_animation(self, value):
        self.value = float(value)
        self.animation = QVariantAnimation(self, duration=220)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.valueChanged.connect(self.set_value)

    def set_value(self, value):
        self.value = value
        self.update()

    def glide(self, target):
        self.animation.stop()
        self.animation.setStartValue(self.value)
        self.animation.setEndValue(float(target))
        self.animation.start()


class Switch(Animated, QCheckBox):
    """A check box drawn as a sliding switch."""

    def __init__(self):
        super().__init__(checked=True)
        self.on_color = QColor(ENCRYPT_COLOR)
        self.off_color = QColor("gray")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(32)
        self.setup_animation(1)
        self.toggled.connect(self.glide)

    def hitButton(self, position):
        return self.rect().contains(position)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        top = (self.height() - 24) // 2
        if self.hasFocus():
            painter.setPen(QPen(self.palette().windowText().color(), 2))
            painter.drawRoundedRect(1, top - 3, 48, 30, 15, 15)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.on_color if self.isChecked() else self.off_color)
        painter.drawRoundedRect(4, top, 42, 24, 12, 12)
        painter.setBrush(QColor("white"))
        painter.drawEllipse(round(7 + 18 * self.value), top + 3, 18, 18)
        painter.setPen(self.palette().windowText().color())
        painter.drawText(
            self.rect().adjusted(58, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.text()
        )


class Meter(Animated, QWidget):
    """A thin bar that shows password strength."""

    def __init__(self):
        super().__init__()
        self.color = QColor("gray")
        self.track = QColor("gray")
        self.setFixedHeight(6)
        self.setup_animation(0)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.track)
        painter.drawRoundedRect(self.rect(), 3, 3)
        if self.value > 0.01:
            painter.setBrush(self.color)
            painter.drawRoundedRect(0, 0, round(self.width() * self.value), 6, 3, 3)


def make_label(name="", text="", wrap=False, center=False):
    label = QLabel(text, objectName=name, wordWrap=wrap, textFormat=Qt.TextFormat.PlainText)
    # A long file name must be clipped, not widen the window.
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    if center:
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


def make_button(text, action, name=""):
    button = QPushButton(text, objectName=name, autoDefault=True)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.clicked.connect(action)
    return button


class FilePicker(QFileDialog):
    """A small file dialog. The system's own one ignores any size we ask for."""

    def __init__(self, parent, start, kinds):
        super().__init__(parent, "Choose a file", start, kinds)
        self.chosen = None
        self.setOption(QFileDialog.Option.DontUseNativeDialog)
        self.setFileMode(QFileDialog.FileMode.ExistingFile)
        places = QStandardPaths.StandardLocation
        folders = [
            QStandardPaths.writableLocation(place)
            for place in (
                places.HomeLocation, places.DesktopLocation, places.DocumentsLocation,
                places.DownloadLocation, places.PicturesLocation,
            )
        ]  # fmt: skip
        self.setSidebarUrls(
            [QUrl.fromLocalFile(path) for path in dict.fromkeys(folders) if os.path.isdir(path)]
        )
        # Name and size are all that fits comfortably in a small window.
        tree = self.findChild(QTreeView, "treeView")
        tree.hideColumn(2)
        tree.hideColumn(3)
        tree.header().setStretchLastSection(False)
        tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.resize(560, 380)
        self.findChild(QSplitter, "splitter").setSizes([140, 400])

    def accept(self):
        # Qt does not react to the full path of a file in another folder.
        typed = os.path.expanduser(self.findChild(QLineEdit, "fileNameEdit").text())
        if os.path.isabs(typed) and os.path.isfile(typed):
            self.chosen = typed
            self.done(QFileDialog.DialogCode.Accepted)
            return
        files = self.selectedFiles()
        self.chosen = files[0] if files else None
        super().accept()


class FileCard(QWidget):
    """A file's type, name and one more detail."""

    def __init__(self):
        super().__init__(objectName="card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.badge = QLabel(objectName="badge", textFormat=Qt.TextFormat.PlainText)
        self.badge.setFixedSize(44, 40)
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name = make_label("name")
        self.detail = make_label("muted")
        self.texts = {self.name: "", self.detail: ""}
        names = QVBoxLayout()
        names.setSpacing(2)
        for label in self.texts:
            label.installEventFilter(self)
            names.addWidget(label)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 10, 8, 10)
        row.setSpacing(10)
        row.addWidget(self.badge)
        row.addLayout(names, 1)

    def show_file(self, name, detail, tooltip):
        extension = os.path.splitext(name)[1][1:].upper()
        self.badge.setText(extension if 0 < len(extension) <= 4 else "FILE")
        self.texts = {self.name: name, self.detail: detail}
        self.setToolTip(tooltip)
        self.fit()

    def eventFilter(self, label, event):
        if event.type() == QEvent.Type.Resize:
            self.fit()
        return False

    def fit(self):
        for label, text in self.texts.items():
            label.ensurePolished()
            label.setText(
                label.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, label.width())
            )


class Window(QWidget):
    def __init__(self):
        super().__init__(objectName="window")
        self.filename = None
        self.output = None
        self.worker = None
        self.closing = False
        self.encrypting = True
        self.setWindowTitle("AES-256-GCM File Encryption")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setAcceptDrops(True)
        self.setMinimumSize(420, 660)
        self.resize(440, 680)

        self.padlock = Padlock()
        self.padlock.clicked.connect(self.padlock_clicked)
        self.padlock.mode_picked.connect(self.mode_picked)
        self.pages = QStackedWidget()
        self.home_page = self.build_home()
        self.form_page = self.build_form()
        self.busy_page = self.build_busy()
        self.done_page = self.build_done()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.padlock)
        layout.addWidget(self.pages, 1)

        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.escape)
        QShortcut(QKeySequence.StandardKey.Open, self, self.browse)
        QApplication.styleHints().colorSchemeChanged.connect(self.apply_theme)
        self.set_mode(True)
        self.go_home()

    # Building the pages

    def add_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 22, 28, 20)
        layout.setSpacing(10)
        self.pages.addWidget(page)
        return page, layout

    def build_home(self):
        page, layout = self.add_page()
        self.choose_button = make_button("Choose a file", self.browse, "primary")
        self.home_message = make_label("message", wrap=True, center=True)
        layout.addStretch()
        self.home_title = make_label("title", center=True)
        self.home_detail = make_label("muted", center=True)
        layout.addWidget(self.home_title)
        layout.addWidget(self.home_detail)
        layout.addSpacing(10)
        layout.addWidget(self.choose_button)
        layout.addWidget(self.home_message)
        layout.addStretch()
        return page

    def build_form(self):
        page, layout = self.add_page()

        self.file_card = FileCard()
        self.file_card.layout().addWidget(make_button("Change", self.browse, "link"))
        layout.addWidget(self.file_card)

        self.password = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("Password")
        self.password.setAccessibleName("Password")
        self.confirm = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.confirm.setPlaceholderText("Type it again")
        self.confirm.setAccessibleName("Confirm password")
        for field in (self.password, self.confirm):
            field.textChanged.connect(self.password_changed)
            field.returnPressed.connect(self.start)
        self.show_password = make_button("Show", self.password_visibility_changed)
        self.show_password.setCheckable(True)
        self.show_password.setAccessibleName("Show password")
        self.show_password.setFixedWidth(76)
        row = QHBoxLayout()
        row.addWidget(self.password, 1)
        row.addWidget(self.show_password)
        layout.addLayout(row)

        self.meter = Meter()
        self.hint = make_label("muted")
        self.encrypt_only = QWidget()
        extra = QVBoxLayout(self.encrypt_only)
        extra.setContentsMargins(0, 0, 0, 0)
        extra.setSpacing(8)
        extra.addWidget(self.meter)
        extra.addWidget(self.confirm)
        extra.addWidget(self.hint)
        layout.addWidget(self.encrypt_only)

        self.delete_original = Switch()
        layout.addWidget(self.delete_original)
        self.message = make_label("message", wrap=True)
        layout.addWidget(self.message)
        layout.addStretch()
        self.run_button = make_button("", self.start, "primary")
        layout.addWidget(self.run_button)
        return page

    def build_busy(self):
        page, layout = self.add_page()
        self.busy_title = make_label("title", center=True)
        self.busy_detail = make_label("muted", center=True)
        self.cancel_button = make_button("Cancel", self.cancel)
        layout.addStretch()
        layout.addWidget(self.busy_title)
        layout.addWidget(self.busy_detail)
        layout.addSpacing(10)
        layout.addWidget(self.cancel_button, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        return page

    def build_done(self):
        page, layout = self.add_page()
        self.done_title = make_label("title", center=True)
        self.done_card = FileCard()
        self.done_note = make_label("muted")
        self.encrypt_next = make_button("Encrypt", lambda: self.go_home(True), "encrypt")
        self.decrypt_next = make_button("Decrypt", lambda: self.go_home(False), "decrypt")
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.encrypt_next, 1)
        row.addWidget(self.decrypt_next, 1)
        layout.addStretch()
        layout.addWidget(self.done_title)
        layout.addSpacing(6)
        layout.addWidget(self.done_card)
        under_card = QHBoxLayout()
        under_card.setContentsMargins(10, 0, 0, 0)
        under_card.addWidget(self.done_note, 1)
        under_card.addWidget(make_button("Open folder", self.show_folder, "link"))
        layout.addLayout(under_card)
        layout.addSpacing(16)
        layout.addLayout(row)
        layout.addStretch()
        return page

    # Look

    def apply_theme(self):
        dark = QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        self.colors = colors = DARK if dark else LIGHT
        fill = QColor(ENCRYPT_COLOR if self.encrypting else DECRYPT_COLOR)
        self.setStyleSheet(
            STYLE
            % {
                **colors,
                "accent": colors["encrypt" if self.encrypting else "decrypt"],
                "fill": fill.name(),
                "hover": fill.darker(112).name(),
                "pressed": fill.darker(130).name(),
                "green": ENCRYPT_COLOR,
                "green_hover": QColor(ENCRYPT_COLOR).darker(112).name(),
                "blue": DECRYPT_COLOR,
                "blue_hover": QColor(DECRYPT_COLOR).darker(112).name(),
            }
        )
        for widget in (self.password, self.confirm):
            palette = widget.palette()
            palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(colors["muted"]))
            widget.setPalette(palette)
        self.delete_original.on_color = fill
        self.delete_original.off_color = QColor("#7C8A85")
        self.delete_original.update()
        self.meter.track = QColor(colors["line"])
        self.password_changed()

    def show_page(self, page):
        self.padlock.show_door(page in (self.home_page, self.form_page))
        if self.pages.currentWidget() is page:
            return
        self.pages.setCurrentWidget(page)
        effect = QGraphicsOpacityEffect(page, opacity=0.0)
        page.setGraphicsEffect(effect)  # Also deletes a fade that is still running.
        fade = QVariantAnimation(effect, duration=240, startValue=0.0, endValue=1.0)
        fade.valueChanged.connect(effect.setOpacity)
        # Text is sharper without an effect, so drop it once it has done its job.
        fade.finished.connect(lambda: effect.setEnabled(False))
        fade.start()

    # Choosing a file

    def padlock_clicked(self):
        if self.pages.currentWidget() is self.home_page:
            self.browse()
        else:
            self.padlock.bounce()

    def browse(self):
        if self.worker is not None:
            return
        start = os.path.dirname(self.filename) if self.filename else os.path.expanduser("~")
        kinds = "All files (*)"
        if not self.encrypting:
            kinds = f"Encrypted files (*{EXTENSION});;{kinds}"
        picker = FilePicker(self, start, kinds)
        if picker.exec():
            self.set_file(picker.chosen)
        picker.deleteLater()

    def dragEnterEvent(self, event):
        if self.worker is None and self.dropped_file(event):
            event.acceptProposedAction()
            self.padlock.set_hungry(True)

    def dragLeaveEvent(self, event):
        self.padlock.set_hungry(False)

    def dropEvent(self, event):
        self.padlock.set_hungry(False)
        filename = self.dropped_file(event)
        if self.worker is None and filename:
            event.acceptProposedAction()
            self.set_file(filename)

    @staticmethod
    def dropped_file(event):
        urls = event.mimeData().urls()
        return urls[0].toLocalFile() if len(urls) == 1 else ""

    def set_file(self, filename):
        filename = os.path.normpath(filename)
        try:
            if not os.path.isfile(filename):
                raise OSError
            size = os.path.getsize(filename)
        except OSError:
            self.go_home()
            self.home_message.setText("That is not a file. Folders need to be zipped first.")
            self.padlock.refuse()
            return
        self.filename = filename
        name = os.path.basename(filename)
        self.file_card.show_file(name, QLocale().formattedDataSize(size), filename)
        self.password.clear()
        self.confirm.clear()
        self.set_mode(not name.lower().endswith(EXTENSION))
        self.show_page(self.form_page)
        self.update_mood()
        self.padlock.bounce()
        self.password.setFocus()

    # Filling in the form

    def set_mode(self, encrypting):
        self.encrypting = encrypting
        self.encrypt_only.setVisible(encrypting)
        self.delete_original.setText(
            "Delete the original afterwards" if encrypting else "Delete the .enc file afterwards"
        )
        self.run_button.setText("Encrypt file" if encrypting else "Decrypt file")
        self.home_title.setText(f"Drop a file to {'encrypt' if encrypting else 'decrypt'}")
        self.home_detail.setText(
            "It gets locked with a password you choose."
            if encrypting
            else "Pick a .enc file and enter its password."
        )
        self.padlock.set_mode(encrypting)
        self.apply_theme()

    def mode_picked(self, encrypting):
        self.set_mode(encrypting)
        if self.pages.currentWidget() is self.form_page and not self.padlock.door.hasFocus():
            self.password.setFocus()

    def password_visibility_changed(self, visible):
        mode = QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password
        self.password.setEchoMode(mode)
        self.confirm.setEchoMode(mode)
        self.show_password.setText("Hide" if visible else "Show")
        self.update_mood()

    def password_changed(self):
        password, confirm = self.password.text(), self.confirm.text()
        self.message.clear()
        if not password:
            self.meter.glide(0)
            self.hint.setText("A forgotten password cannot be recovered.")
        else:
            level, label, fraction = strength(password)
            self.meter.color = QColor(self.colors[level])
            self.meter.glide(fraction)
            if confirm == password:
                label = "Passwords match"
            elif confirm and not password.startswith(confirm):
                label = "Passwords do not match"
            self.hint.setText(label)
        self.update_mood()

    def update_mood(self):
        """The padlock shuts its eyes for a hidden password and peeks at a shown one."""
        if self.pages.currentWidget() is self.form_page:
            if not self.password.text():
                self.padlock.set_mood("idle")
            else:
                self.padlock.set_mood("peek" if self.show_password.isChecked() else "shy")

    def complain(self, text, field=None):
        self.message.setText(text)
        self.padlock.refuse()
        if field is not None:
            field.setFocus()
            field.selectAll()

    # Running

    def start(self):
        if self.worker is not None or self.filename is None:
            return
        password = self.password.text()
        if self.encrypting and not password:
            self.complain("Enter a password.", self.password)
            return
        if self.encrypting and password != self.confirm.text():
            self.hint.clear()
            self.complain("The passwords do not match.", self.confirm)
            return

        if self.encrypting and looks_encrypted(self.filename) and not self.confirm_again():
            return
        output = (encrypted_name if self.encrypting else decrypted_name)(self.filename)
        overwrite = os.path.lexists(output)
        if overwrite and not self.confirm_overwrite(output):
            return

        self.message.clear()
        self.busy_title.setText("Encrypting" if self.encrypting else "Decrypting")
        self.busy_detail.setText("Turning your password into a key")
        self.cancel_button.setEnabled(True)
        self.show_page(self.busy_page)
        self.cancel_button.setFocus()
        self.padlock.start_work()
        self.worker = Worker(
            encrypt_file if self.encrypting else decrypt_file,
            self.filename,
            password,
            {"overwrite": overwrite, "delete_original": self.delete_original.isChecked()},
            self,
        )
        self.worker.progressed.connect(self.show_progress)
        self.worker.succeeded.connect(self.succeeded)
        self.worker.failed.connect(self.failed)
        self.worker.cancelled.connect(self.cancelled)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def confirm_again(self):
        return self.ask(
            "Encrypt again?",
            "This file is already encrypted. Encrypt it again?\n"
            "You would have to decrypt it twice to get it back.",
        )

    def confirm_overwrite(self, output):
        return self.ask(
            "Replace file?",
            f"{os.path.basename(output)} already exists in this folder. Replace it?",
        )

    def ask(self, title, text):
        answer = QMessageBox.question(
            self,
            title,
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Yes

    def cancel(self):
        if self.worker is not None:
            self.worker.requestInterruption()
            self.cancel_button.setEnabled(False)
            self.busy_detail.setText("Stopping")

    def show_progress(self, percent):
        self.padlock.set_progress(percent / 100)
        if self.cancel_button.isEnabled():
            self.busy_detail.setText(f"{percent}%")

    def succeeded(self, output):
        self.output = output
        self.filename = None
        self.password.clear()
        self.confirm.clear()
        self.show_password.setChecked(False)
        self.password_visibility_changed(False)
        self.done_title.setText("Encrypted" if self.encrypting else "Decrypted")
        output = os.path.abspath(output)
        self.done_card.show_file(
            os.path.basename(output), short_path(os.path.dirname(output)), output
        )
        source = "Original" if self.encrypting else ".enc file"
        fate = "deleted" if self.delete_original.isChecked() else "kept"
        self.done_note.setText(f"{source} {fate}")
        self.show_page(self.done_page)
        (self.encrypt_next if self.encrypting else self.decrypt_next).setFocus()
        self.padlock.celebrate(self.encrypting)

    def failed(self, text):
        self.padlock.stop_work()
        self.show_page(self.form_page)
        self.complain(text, self.password)

    def cancelled(self):
        self.padlock.stop_work()
        self.show_page(self.form_page)
        self.update_mood()
        self.message.setText("Cancelled. Nothing was changed.")

    def finished(self):
        self.worker.deleteLater()
        self.worker = None
        if self.closing:
            self.close()

    # Getting around

    def go_home(self, encrypting=None):
        self.filename = None
        self.password.clear()
        self.confirm.clear()
        self.home_message.clear()
        self.set_mode(self.encrypting if encrypting is None else encrypting)
        self.padlock.rest()
        self.show_page(self.home_page)
        self.choose_button.setFocus()

    def escape(self):
        if self.worker is not None:
            self.cancel()
        else:
            self.go_home()

    def show_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(os.path.abspath(self.output))))

    def closeEvent(self, event):
        if self.worker is None:
            event.accept()
            return
        # Destroying the window now would crash on the worker's pending signals,
        # so stop the worker and let finished() close the window.
        self.closing = True
        self.worker.requestInterruption()
        event.ignore()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(ICON))
    window = Window()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
