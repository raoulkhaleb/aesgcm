import os
import tempfile
import time
import unittest
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

import gui

app = QApplication.instance() or QApplication([])


class GuiTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.plain = os.path.join(folder.name, "a & b.txt")
        self.enc = self.plain + ".enc"
        with open(self.plain, "wb") as f:
            f.write(b"hello")
        self.window = gui.Window()
        self.window.show()
        self.addCleanup(self.window.close)

    def run_file(self, path, password, confirm=None):
        self.window.set_file(path)
        self.window.password.setText(password)
        self.window.confirm.setText(password if confirm is None else confirm)
        self.window.run_button.click()
        self.wait_for_worker()

    def wait_for_worker(self):
        deadline = time.monotonic() + 10
        while self.window.worker is not None and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertIsNone(self.window.worker)

    def test_round_trip(self):
        self.run_file(self.plain, "pw")
        self.assertIs(self.window.pages.currentWidget(), self.window.done_page)
        self.assertEqual(self.window.output, self.enc)
        self.assertEqual(self.window.done_card.texts[self.window.done_card.name], "a & b.txt.enc")
        self.assertEqual(self.window.done_card.toolTip(), self.enc)
        self.assertFalse(os.path.exists(self.plain))
        self.assertEqual(self.window.password.text(), "")

        self.run_file(self.enc, "wrong")
        self.assertFalse(self.window.encrypting)
        self.assertIn("Wrong password", self.window.message.text())
        self.assertIs(self.window.pages.currentWidget(), self.window.form_page)

        self.run_file(self.enc, "pw")
        with open(self.plain, "rb") as f:
            self.assertEqual(f.read(), b"hello")

    def test_mismatched_or_empty_password_does_not_start(self):
        self.run_file(self.plain, "pw", "pv")
        self.assertIn("do not match", self.window.message.text())
        self.run_file(self.plain, "")
        self.assertIn("Enter a password", self.window.message.text())
        self.assertFalse(os.path.exists(self.enc))

    def test_keeps_original_when_asked(self):
        self.window.delete_original.setChecked(False)
        self.run_file(self.plain, "pw")
        self.assertTrue(os.path.exists(self.plain) and os.path.exists(self.enc))

    def test_declining_to_replace_keeps_both_files(self):
        with open(self.enc, "wb") as f:
            f.write(b"precious")
        with mock.patch.object(gui.Window, "confirm_overwrite", return_value=False):
            self.run_file(self.plain, "pw")
        with open(self.enc, "rb") as f:
            self.assertEqual(f.read(), b"precious")
        self.assertTrue(os.path.exists(self.plain))

    def test_mode_can_be_switched(self):
        self.window.set_file(self.plain)
        self.window.password.setText("pw")
        door = self.window.padlock.door
        QTest.mouseClick(door, Qt.MouseButton.LeftButton)
        self.assertFalse(self.window.encrypting)
        self.assertEqual(self.window.run_button.text(), "Decrypt file")
        self.assertEqual(self.window.password.text(), "pw")
        QTest.keyClick(door, Qt.Key.Key_Space)
        self.assertTrue(self.window.encrypting)

    def test_next_buttons_open_home_in_their_mode(self):
        for button, encrypting in (
            (self.window.decrypt_next, False),
            (self.window.encrypt_next, True),
        ):
            self.window.show_page(self.window.done_page)
            self.assertFalse(self.window.padlock.door.isVisible())
            button.click()
            self.assertIs(self.window.pages.currentWidget(), self.window.home_page)
            self.assertTrue(self.window.padlock.door.isVisible())
            self.assertEqual(self.window.encrypting, encrypting)

    def test_cancel_returns_to_the_form(self):
        self.window.set_file(self.plain)
        self.window.password.setText("pw")
        self.window.confirm.setText("pw")
        self.window.run_button.click()
        self.window.cancel_button.click()
        self.wait_for_worker()
        self.assertIn("Cancelled", self.window.message.text())
        self.assertEqual(os.listdir(os.path.dirname(self.plain)), ["a & b.txt"])

    def test_file_dialog_is_small_and_its_choice_is_used(self):
        sizes = []

        def choose():
            dialog = QApplication.activeModalWidget()
            sizes.append((dialog.width(), dialog.height()))
            dialog.findChild(QLineEdit, "fileNameEdit").setText(self.plain)
            dialog.accept()
            if dialog.isVisible():  # Not accepted: fail instead of hanging.
                dialog.reject()

        QTimer.singleShot(300, choose)
        self.window.browse()
        self.assertLessEqual(sizes[0], (600, 420))
        self.assertEqual(self.window.filename, self.plain)

    def test_folder_is_refused(self):
        self.window.set_file(os.path.dirname(self.plain))
        self.assertIn("not a file", self.window.home_message.text())
        self.assertIsNone(self.window.filename)

    def test_encrypting_an_encrypted_file_asks_first(self):
        os.rename(self.plain, self.enc)
        self.window.set_file(self.enc)
        self.window.padlock.door.click()
        self.window.password.setText("pw")
        self.window.confirm.setText("pw")
        for answer in (False, True):
            with mock.patch.object(gui.Window, "confirm_again", return_value=answer) as asked:
                self.window.run_button.click()
                self.wait_for_worker()
            asked.assert_called_once()
            self.assertEqual(os.path.exists(self.enc + ".enc"), answer)

    def test_closing_while_running_leaves_no_partial_output(self):
        self.window.set_file(self.plain)
        self.window.password.setText("pw")
        self.window.confirm.setText("pw")
        self.window.run_button.click()
        self.window.close()
        self.wait_for_worker()
        self.assertFalse(self.window.isVisible())
        self.assertEqual(os.listdir(os.path.dirname(self.plain)), ["a & b.txt"])


if __name__ == "__main__":
    unittest.main()
