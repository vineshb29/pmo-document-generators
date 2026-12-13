import runpy
import tempfile
import unittest
from pathlib import Path

from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
route_pdf = runpy.run_path(str(ROOT / "scripts/route_sow.py"))["route_pdf"]


class BCLanguageRoutingTests(unittest.TestCase):
    def test_language_field_wins_over_filename(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "English-input.pdf"
            canvas = Canvas(str(path))
            for index, line in enumerate(["Type of SoW", "Business Consulting Services",
                                          "Language used in the SOW", "Dutch - NL"]):
                canvas.drawString(40, 780 - index * 20, line)
            canvas.save()
            route = route_pdf(path)
            self.assertEqual(route["language"], "NL")
            self.assertEqual(Path(route["template"]).name, "sow_bc_output_nl.docx")
            self.assertEqual(route["generator"], "bc_document")
            self.assertEqual(route["output_format"], "docx")

    def test_tax_input_in_bc_folder_is_not_silently_reclassified(self):
        source = ROOT / "SOW Templates/Business_ consulting/Inputs/input_sow_bc_nl.pdf"
        route = route_pdf(source)
        self.assertEqual((route["category"], route["language"]), ("Tax", "NL"))
        self.assertEqual(route["generator"], "tax_document")
        self.assertEqual(route["output_format"], "docx")

    def test_english_sample_routes_to_moved_reference(self):
        route = route_pdf(ROOT / "SOW Templates/Business_ consulting/Inputs/input_sow_bc_en.pdf")
        self.assertEqual((route["category"], route["language"]), ("BC", "EN"))
        self.assertTrue(Path(route["template"]).is_file())
