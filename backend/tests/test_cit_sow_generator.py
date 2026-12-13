import runpy
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from fastapi.testclient import TestClient

from app.main import app
from app.services.cit_sow_generator import generate_cit_sow, REFERENCE_DOCX
from app.services.sow_generator import parse_input_pdf
from app.services.sow_generator import format_phone_number

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "SOW Templates/CIT/Inputs/input_sow_cit.pdf"
route_pdf = runpy.run_path(str(ROOT / "scripts/route_sow.py"))["route_pdf"]


class CITWordTests(unittest.TestCase):
    def test_both_languages_preserve_operational_terms_and_artwork(self):
        data = parse_input_pdf(str(INPUT))
        self.assertEqual(data["fy_proposal"], "2025")
        for language, operational in [("EN", "Our operational terms and conditions"),
                                       ("NL", "Onze operationele voorwaarden")]:
            with self.subTest(language=language), tempfile.TemporaryDirectory() as directory:
                output = generate_cit_sow({**data, "language": language}, Path(directory) / "cit.docx")
                document = Document(output)
                source = Document(REFERENCE_DOCX[language])
                texts = [p.text for p in document.paragraphs]
                self.assertIn(operational, texts)
                index = [p.text for p in source.paragraphs].index(operational)
                for paragraph in source.paragraphs[index:index + 6]:
                    self.assertIn(paragraph.text, texts)
                self.assertIn(f"CCB/{datetime.now():%Y%m%d}/01", texts)
                self.assertIn("Client Company B B.V.", " ".join(texts))
                self.assertEqual(document.tables[0].cell(1, 1).text, data["scope_name"])
                self.assertIn("FY 2025", document.tables[0].cell(1, 2).text)
                self.assertEqual(document.tables[0].cell(1, 3).text, "7,500")
                self.assertEqual(len(document.tables[1].rows), len(data["team_members"]) + 2)
                for row, member in zip(document.tables[1].rows[2:], data["team_members"]):
                    self.assertEqual([c.text for c in row.cells], [format_phone_number(member[k]) if k == "phone" else member[k] for k in ("name", "role", "email", "phone")])
                self.assertIn("Staff Member", document.tables[2].cell(1, 0).text)
                self.assertNotIn("Financial year:", " ".join(texts))
                self.assertNotIn("Boekjaar:", " ".join(texts))
                with ZipFile(REFERENCE_DOCX[language]) as original, ZipFile(output) as result:
                    self.assertEqual(original.namelist(), result.namelist())
                    for part in original.namelist():
                        if part != "word/document.xml":
                            self.assertEqual(original.read(part), result.read(part), part)

    def test_unmapped_year_fields_are_optional(self):
        data = parse_input_pdf(str(INPUT))
        data.pop("fy_proposal")
        data.pop("fy_period")
        with tempfile.TemporaryDirectory() as directory:
            self.assertTrue(generate_cit_sow(data, Path(directory) / "cit.docx").is_file())

    def test_route_selects_cit_word(self):
        route = route_pdf(INPUT)
        self.assertEqual(route["generator"], "cit_document")
        self.assertEqual(route["output_format"], "docx")
        self.assertEqual(Path(route["template"]), REFERENCE_DOCX["EN"])

    def test_cit_does_not_accept_bc_category(self):
        data = parse_input_pdf(str(INPUT))
        with self.assertRaisesRegex(ValueError, "CIT Return"):
            generate_cit_sow({**data, "sow_type": "Business Consulting Services"}, Path("/tmp/wrong-cit.docx"))

    def test_many_members_keep_original_roles(self):
        data = parse_input_pdf(str(INPUT))
        member = data["team_members"][1]
        data["team_members"] = [{**member, "name": f"Member {i:03}"} for i in range(60)]
        with tempfile.TemporaryDirectory() as directory:
            path = generate_cit_sow(data, Path(directory) / "large.docx")
            table = Document(path).tables[1]
            self.assertEqual(len(table.rows), 62)
            self.assertTrue(table.rows[0]._tr.xpath("./w:trPr/w:tblHeader"))
            self.assertEqual(table.rows[-1].cells[0].text, "Member 059")
            self.assertEqual(table.rows[-1].cells[1].text, "Senior Manager")

    def test_api_cit_word(self):
        data = parse_input_pdf(str(INPUT))
        with TestClient(app) as client:
            response = client.post("/api/sow/generate", json={"data": data, "output_format": "docx"})
            self.assertEqual(response.status_code, 200)
            self.assertIn("wordprocessingml.document", response.headers["content-type"])
            from urllib.parse import unquote
            self.assertIn("SOW CIT", unquote(response.headers["content-disposition"]))
