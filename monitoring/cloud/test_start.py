import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import start


class StartupTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.values = {"GRAFANA_ADMIN_PASSWORD": "mock-admin"}
        self.mount = self.mock("os.path.ismount", return_value=True)
        self.fetch = self.mock("fetch", return_value=self.values)
        self.command = self.mock("subprocess.run")
        self.mock("Path", return_value=self.directory)
        self.mock("os.chown", create=True)

    def mock(self, name, **kwargs):
        manager = patch("start." + name, **kwargs)
        self.addCleanup(manager.stop)
        return manager.start()

    def test_missing_disk_stops_before_fetch(self):
        self.mount.return_value = False
        with self.assertRaises(RuntimeError):
            start.start("example", "mailpit")
        self.fetch.assert_not_called()
        self.command.assert_not_called()

    def test_local_delivery(self):
        start.start("example", "mailpit")
        self.assertIn("mailpit", self.command.call_args.args[0])
        self.assertEqual((self.directory / "grafana_password").read_text(), "mock-admin")
        self.assertFalse((self.directory / "gmail_app_password").exists())

    def test_missing_gmail_credentials_fails_closed(self):
        with self.assertRaises(ValueError):
            start.start("example", "gmail")
        self.command.assert_not_called()

    def test_gmail_password_is_file_only(self):
        self.values.update(GMAIL_ADDRESS="sender@example.test", ALERT_EMAIL="test@example.test",
                           GMAIL_APP_PASSWORD="mock-smtp")
        with patch.dict(os.environ, {}, clear=True):
            start.start("example", "gmail")
        self.assertIn("compose.gmail.yml", self.command.call_args.args[0])
        self.assertEqual((self.directory / "gmail_app_password").read_text(), "mock-smtp")
        for password in ("mock-smtp", "mock-admin"):
            self.assertNotIn(password, str(self.command.call_args))


if __name__ == "__main__":
    unittest.main()
