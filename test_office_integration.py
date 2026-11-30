import csv
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from office_integration import (
    append_to_office_document,
    find_office_documents,
    is_office_request,
    read_office_document,
    whatsapp_chat_url,
)


class OfficeIntegrationTests(unittest.TestCase):
    def test_search_matches_office_filenames_and_ignores_other_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Plan Presupuesto 2025.xlsx").touch()
            (root / "Plan Presupuesto 2025.txt").touch()
            (root / "Notas.docx").touch()

            matches, errors = find_office_documents("presupuesto 2025", roots=[root])

        self.assertEqual(errors, 0)
        self.assertEqual([path.name for path in matches], ["Plan Presupuesto 2025.xlsx"])

    def test_csv_can_be_read_and_appended_locally(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "datos.csv"
            with path.open("w", encoding="utf-8-sig", newline="") as file:
                csv.writer(file).writerow(["Nombre", "Total"])
                csv.writer(file).writerow(["Ana", "10"])

            self.assertEqual(read_office_document(path), "Nombre | Total Ana | 10")
            append_to_office_document(path, "Luis, 20")
            with path.open("r", encoding="utf-8-sig", newline="") as file:
                rows = list(csv.reader(file))

        self.assertEqual(rows, [["Nombre", "Total"], ["Ana", "10"], ["Luis, 20"]])

    def test_cp1252_csv_keeps_its_encoding_when_appending(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.csv"
            path.write_text("Nombre;Ciudad\nAna;México\n", encoding="cp1252")

            append_to_office_document(path, "José;Bogotá")

            self.assertIn("José;Bogotá", read_office_document(path))

    def test_whatsapp_link_prepares_text_without_sending(self):
        url = whatsapp_chat_url("+1 (555) 123-4567", "Hola, Ana")
        parsed = urlsplit(url)

        self.assertEqual(parsed.netloc, "wa.me")
        self.assertEqual(parsed.path, "/15551234567")
        self.assertEqual(parse_qs(parsed.query), {"text": ["Hola, Ana"]})

    def test_whatsapp_requires_a_valid_international_number(self):
        with self.assertRaisesRegex(ValueError, "código de país"):
            whatsapp_chat_url("Ana", "Hola")

    def test_private_office_queries_are_not_treated_as_web_questions(self):
        self.assertTrue(is_office_request("lee mis correos de Outlook"))
        self.assertTrue(is_office_request("qué contiene mi documento"))


if __name__ == "__main__":
    unittest.main()
