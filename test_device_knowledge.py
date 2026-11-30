import json
import sqlite3
import tempfile
import unittest
import urllib.error
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from device_knowledge import (
    answer_web_question,
    browser_bookmarks_answer,
    browser_history_answer,
    browser_profiles,
    is_local_question,
)


class DeviceKnowledgeTests(unittest.TestCase):
    def test_discovers_chromium_profiles_without_opening_browser_data(self):
        with tempfile.TemporaryDirectory() as directory:
            local = Path(directory) / "Local"
            profile = local / "Google" / "Chrome" / "User Data" / "Profile 1"
            profile.mkdir(parents=True)
            (profile / "History").touch()

            with patch.dict(
                "os.environ",
                {"LOCALAPPDATA": str(local), "APPDATA": str(Path(directory) / "Roaming")},
            ):
                profiles = browser_profiles()

        self.assertEqual(len(profiles), 1)
        self.assertEqual(profiles[0]["browser"], "Google Chrome")
        self.assertEqual(profiles[0]["profile"], "Profile 1")
        self.assertIsNone(profiles[0]["bookmarks"])

    def test_reads_recent_history_read_only_and_hides_url_parameters(self):
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / "History"
            timestamp = int((11_644_473_600 + 1_700_000_000) * 1_000_000)
            connection = sqlite3.connect(history)
            try:
                connection.execute(
                    "CREATE TABLE urls (title TEXT, url TEXT, last_visit_time INTEGER)"
                )
                connection.execute(
                    "INSERT INTO urls VALUES (?, ?, ?)",
                    ("Página de prueba", "https://example.test/private?token=secret", timestamp),
                )
                connection.commit()
            finally:
                connection.close()
            profile = {
                "browser": "Google Chrome",
                "kind": "chromium",
                "history": history,
                "bookmarks": None,
            }

            with patch("device_knowledge.browser_profiles", return_value=[profile]):
                answer = browser_history_answer("historial")

        self.assertIn("Página de prueba", answer)
        self.assertIn("example.test", answer)
        self.assertNotIn("secret", answer)

    def test_partial_history_failure_gives_browser_close_guidance(self):
        profiles = [
            {"browser": "Chrome", "history": Path("chrome-history"), "kind": "chromium"},
            {"browser": "Edge", "history": Path("edge-history"), "kind": "chromium"},
        ]
        with patch("device_knowledge.browser_profiles", return_value=profiles), patch(
            "device_knowledge._read_history_profile",
            side_effect=[
                [(2.0, "Página reciente (example.test, Chrome)")],
                sqlite3.OperationalError("database is locked"),
            ],
        ):
            answer = browser_history_answer("historial")

        self.assertIn("Página reciente", answer)
        self.assertIn("cierra los navegadores", answer)

    def test_reads_bookmark_titles_without_exposing_url_parameters(self):
        with tempfile.TemporaryDirectory() as directory:
            bookmarks = Path(directory) / "Bookmarks"
            bookmarks.write_text(
                json.dumps(
                    {
                        "roots": {
                            "bookmark_bar": {
                                "children": [
                                    {
                                        "type": "url",
                                        "name": "Marcador de prueba",
                                        "url": "https://example.test/path?token=secret",
                                    }
                                ]
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            profile = {
                "browser": "Brave",
                "kind": "chromium",
                "history": None,
                "bookmarks": bookmarks,
            }

            with patch("device_knowledge.browser_profiles", return_value=[profile]):
                answer = browser_bookmarks_answer("marcadores")

        self.assertIn("Marcador de prueba", answer)
        self.assertIn("example.test", answer)
        self.assertNotIn("secret", answer)

    def test_web_answer_sends_only_the_spoken_question(self):
        payload = {"Answer": "42", "AbstractSource": "Wolfram Alpha"}
        response = BytesIO(json.dumps(payload).encode("utf-8"))
        with patch("device_knowledge.urllib.request.urlopen", return_value=response) as urlopen:
            answer = answer_web_question("cuánto es seis por siete")

        request = urlopen.call_args.args[0]
        self.assertEqual(
            parse_qs(urlsplit(request.full_url).query)["q"],
            ["cuánto es seis por siete"],
        )
        self.assertIn("42", answer)
        self.assertIn("Wolfram Alpha", answer)

    def test_web_failure_is_fast_and_leaves_local_functions_available(self):
        with patch(
            "device_knowledge.urllib.request.urlopen",
            side_effect=urllib.error.URLError("offline"),
        ) as urlopen, patch("webbrowser.open") as open_browser:
            answer = answer_web_question("pregunta general")

        self.assertIn("Las funciones locales siguen disponibles", answer)
        self.assertLessEqual(urlopen.call_args.kwargs["timeout"], 3)
        open_browser.assert_not_called()

    def test_system_and_browser_questions_are_local(self):
        self.assertTrue(is_local_question("cuánta memoria tiene este equipo"))
        self.assertTrue(is_local_question("qué vi en el historial de Chrome"))
        self.assertTrue(is_local_question("qué páginas visité en Chrome"))
        self.assertTrue(is_local_question("qué he visitado en Chrome"))
        self.assertFalse(is_local_question("qué es Chrome"))
        self.assertFalse(is_local_question("Windows o Linux"))
        self.assertFalse(is_local_question("quién descubrió Neptuno"))


if __name__ == "__main__":
    unittest.main()
