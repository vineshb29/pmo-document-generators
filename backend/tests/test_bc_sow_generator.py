import copy
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from docx import Document
from zipfile import ZipFile
from fastapi.testclient import TestClient

from app.main import app
from app.services.bc_sow_generator import format_eur, generate_bc_sow, split_clarification, REFERENCE_DOCX
from app.services.sow_generator import format_phone_number

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = json.loads((ROOT / "examples/sample_bc_sow.json").read_text())


def document_text(path):
    document = Document(path)
    return "\\n".join([p.text for p in document.paragraphs] +
                      [c.text for t in document.tables for row in t.rows for c in row.cells])


class BCGenerationTests(unittest.TestCase):
    def test_scope_split_preserves_every_numbered_point(self):
        description, items = split_clarification(SAMPLE["clarification"])
        self.assertEqual(description, "Validation and advisory memorandum.")
        self.assertEqual(len(items), 6)  # Introduction plus five full points
        for number, item in enumerate(items[1:], 1):
            self.assertTrue(item.startswith(f"{number}) "))
        original = " ".join(SAMPLE["clarification"].split())
        self.assertEqual(" ".join([description, *items]), original)

    def test_does_not_split_an_arbitrary_pdf_line_wrap(self):
        description, items = split_clarification("A wrapped explanation\ncontinues here.")
        self.assertEqual(description, "A wrapped explanation continues here.")
        self.assertEqual(items, [])

    def test_formats_eur_without_losing_cents(self):
        for value in ("3.950", "3,950", "3950"):
            self.assertEqual(format_eur(value), "3,950")
        for value in ("3.950,50", "3,950.50", "3950.50", "3950,50"):
            self.assertEqual(format_eur(value), "3,950.50")
        with self.assertRaises(ValueError):
            format_eur("about 4000")


    def test_native_templates_are_preserved_in_both_languages(self):
        for language, title in [("EN", "Statement of Work"), ("NL", "Werkopdracht")]:
            with self.subTest(language=language), tempfile.TemporaryDirectory() as directory:
                output = generate_bc_sow({**SAMPLE, "language": language}, Path(directory) / "draft.docx")
                document = Document(output)
                text = document_text(output)
                self.assertIn(title, text)
                self.assertIn("Client Company R B.V.", text)
                self.assertIn("Example Person", text)
                self.assertIn(f"CCR/{datetime.now():%Y%m%d}/01", text)
                self.assertIn("3,950", text)
                self.assertIn("5) conclusions", text)
                self.assertEqual(len(document.tables), 3)
                self.assertEqual(len(document.tables[0].rows), 2)
                description = document.tables[0].cell(1, 2)
                self.assertEqual(" ".join(description.text.split()), " ".join(SAMPLE["clarification"].split()))
                self.assertGreater(len(description.paragraphs), 5)
                self.assertNotIn("Specification of services", [p.text for p in document.paragraphs])
                self.assertNotIn("Specificatie van de diensten", [p.text for p in document.paragraphs])
                self.assertEqual(len(document.tables[1].rows), 5)
                expected_team = [dict(name="Staff Member", role="Lead Partner",
                                      email="user@example.com", phone="+31 6 0000 0000"),
                                 *SAMPLE["team_members"][:-1]]
                for row, member in zip(document.tables[1].rows[1:], expected_team):
                    self.assertEqual([c.text for c in row.cells],
                                     [format_phone_number(member[k]) if k == "phone" else member[k]
                                      for k in ("name", "role", "email", "phone")])
                for marker in ("[Entity Name]", "[Naam entiteit]", "Example: ESG", "Voorbeeld: ESG", "Mr/Mrs.", "heer/mevrouw"):
                    self.assertNotIn(marker, text)
                with ZipFile(REFERENCE_DOCX[language]) as source, ZipFile(output) as rendered:
                    self.assertEqual(source.namelist(), rendered.namelist())
                    for part in source.namelist():
                        if part != "word/document.xml":
                            self.assertEqual(source.read(part), rendered.read(part), part)
                original = Document(REFERENCE_DOCX[language])
                self.assertEqual(original.sections[0]._sectPr.xml, document.sections[0]._sectPr.xml)

    def test_explicit_number_override_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = generate_bc_sow({**SAMPLE, "sow_number": "CCR/20261105/02"}, Path(directory) / "draft.docx")
            self.assertIn("CCR/20261105/02", document_text(path))

    def test_fee_is_not_required_when_template_has_no_fee_column(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            template = Document(REFERENCE_DOCX["EN"])
            table = template.tables[0]
            for row in table.rows:
                row._tr.remove(row.cells[-1]._tc)
            grid = table._tbl.tblGrid
            grid.remove(list(grid)[-1])
            source = Path(directory) / "no-fee-template.docx"
            template.save(source)
            data = {key: value for key, value in SAMPLE.items() if key != "fee"}
            with patch.dict(REFERENCE_DOCX, {"EN": source}):
                output = generate_bc_sow(data, Path(directory) / "no-fee-output.docx")
            self.assertEqual(len(Document(output).tables[0].columns), 3)

    def test_all_eighty_members_get_rows_with_template_formatting(self):
        data = copy.deepcopy(SAMPLE)
        data["team_members"] = [dict(name=f"Member {i:03}", role="Consultant",
                                     email=f"member{i:03}@example.test", phone="+31000000000")
                                for i in range(80)]
        with tempfile.TemporaryDirectory() as directory:
            output = generate_bc_sow(data, Path(directory) / "large.docx")
            table = Document(output).tables[1]
            self.assertEqual(len(table.rows), 82)
            self.assertTrue(table.rows[0]._tr.xpath("./w:trPr/w:tblHeader"))
            for row, member in zip(table.rows[2:], data["team_members"]):
                self.assertEqual(row.cells[0].text, member["name"])
                self.assertEqual(row.cells[2].text, member["email"])

    def test_source_template_cannot_be_overwritten(self):
        with self.assertRaisesRegex(ValueError, "overwrite"):
            generate_bc_sow(SAMPLE, REFERENCE_DOCX["EN"])

    def test_pdf_output_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "docx"):
            generate_bc_sow(SAMPLE, Path("/tmp/unsupported-output.pdf"))

    def test_api_word_and_existing_powerpoint(self):
        from io import BytesIO
        with TestClient(app) as client:
            response = client.post("/api/sow/generate", json={"data": {**SAMPLE, "language": "NL"}, "output_format": "docx"})
            self.assertEqual(response.status_code, 200)
            self.assertIn("wordprocessingml.document", response.headers["content-type"])
            self.assertIn("Werkopdracht", [p.text for p in Document(BytesIO(response.content)).paragraphs])
            legacy = client.post("/api/sow/generate", json={"data": SAMPLE})
            self.assertEqual(legacy.status_code, 200)
            self.assertIn("presentationml.presentation", legacy.headers["content-type"])
            for updates in ({"company": ""}, {"language": "DE"}):
                response = client.post("/api/sow/generate", json={"data": {**SAMPLE, **updates}, "output_format": "docx"})
                self.assertEqual(response.status_code, 422)

    def test_intake_pdf_handles_page_numbers_and_language_label(self):
        from io import BytesIO
        from reportlab.pdfgen.canvas import Canvas
        from app.services.sow_generator import parse_input_pdf
        buffer = BytesIO()
        canvas = Canvas(buffer)
        canvas.drawString(50, 800, "1")
        lines = ["For which company is the proposal?", "Example B.V.",
                 "Type of SoW", "Business Consulting Services", "Language used in the SOW", "Dutch - NL",
                 "Scope Name", "Original scope", "Fee in EUR", "3.950", "Clarification of Scope",
                 "Summary.", "Who is in the service team?", "Full Name", "Example Person", "Role", "Consultant",
                 "Email", "person@example.test", "Phone Number", "0612345678"]
        for index, line in enumerate(lines):
            canvas.drawString(50, 770 - index * 20, line)
        canvas.save()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "intake.pdf"
            path.write_bytes(buffer.getvalue())
            data = parse_input_pdf(str(path))
            self.assertEqual(data["language"], "NL")
            self.assertEqual(data["company"], "Example B.V.")
            self.assertEqual(data["team_members"][0]["phone"], "0612345678")
