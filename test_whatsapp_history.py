import tempfile
import unittest
from pathlib import Path

from whatsapp_history import (
    load_export_directory,
    save_export_directory,
    search_exported_messages,
)


class WhatsappHistoryTests(unittest.TestCase):
    def test_search_is_accent_insensitive_and_only_reads_txt_in_selected_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Familia.txt").write_text(
                "Café el sábado\nOtro mensaje\n", encoding="utf-8"
            )
            (root / "ignore.csv").write_text("cafe\n", encoding="utf-8")
            nested = root / "nested"
            nested.mkdir()
            (nested / "Otro chat.txt").write_text("cafe\n", encoding="utf-8")

            results, total, scanned, skipped = search_exported_messages(root, "CAFE")

        self.assertEqual(total, 1)
        self.assertEqual(scanned, 1)
        self.assertEqual(skipped, 0)
        self.assertEqual(results, [("Familia", 1, "Café el sábado")])

    def test_search_limits_results_but_reports_total_matches(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Chat.txt"
            path.write_text("cita uno\ncita dos\ncita tres\n", encoding="utf-8")

            results, total, scanned, skipped = search_exported_messages(
                directory, "cita", limit=2
            )

        self.assertEqual(total, 3)
        self.assertEqual(len(results), 2)
        self.assertEqual(scanned, 1)
        self.assertEqual(skipped, 0)

    def test_search_supports_legacy_windows_text_encoding(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Chat.txt"
            path.write_text("Mañana en México\n", encoding="cp1252")

            results, total, _, _ = search_exported_messages(directory, "mexico")

        self.assertEqual(total, 1)
        self.assertEqual(results[0][2], "Mañana en México")

    def test_selected_directory_is_persisted_without_copying_chat_contents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            exports = root / "exports"
            exports.mkdir()
            (exports / "Chat.txt").write_text("mensaje privado", encoding="utf-8")
            settings = root / "settings" / "whatsapp_export_directory.txt"

            selected = save_export_directory(exports, settings)
            loaded = load_export_directory(settings)
            saved_value = settings.read_text(encoding="utf-8")

        self.assertEqual(selected, exports.resolve())
        self.assertEqual(loaded, exports.resolve())
        self.assertEqual(saved_value, str(exports.resolve()))
        self.assertNotIn("mensaje privado", saved_value)

    def test_missing_settings_means_no_folder_is_selected(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Path(directory) / "missing.txt"

            self.assertIsNone(load_export_directory(settings))

    def test_search_rejects_missing_folder_and_empty_query(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing"
            existing = Path(directory)

            with self.assertRaises(FileNotFoundError):
                search_exported_messages(missing, "hola")
            with self.assertRaises(ValueError):
                search_exported_messages(existing, "  ")


if __name__ == "__main__":
    unittest.main()
