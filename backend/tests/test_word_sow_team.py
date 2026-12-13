import copy
import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient

from app.main import app
from app.services.bc_sow_generator import generate_bc_sow
from app.services.cit_sow_generator import generate_cit_sow
from app.services.tax_sow_generator import generate_tax_sow
from app.services.sow_generator import format_phone_number


SAMPLE = json.loads((Path(__file__).resolve().parents[1] / "examples/sample_bc_sow.json").read_text())
LEAD = ["Staff Member", "Lead Partner", "user@example.com", "+31 6 0000 0000"]


class DefaultServiceTeamTests(unittest.TestCase):
    def test_lead_partner_is_first_once_in_every_category_and_language(self):
        other_members = SAMPLE["team_members"][:-1]
        cases = [
            other_members,
            SAMPLE["team_members"],  # Lead partner last, with outdated role/phone.
            [other_members[0], {**SAMPLE["team_members"][-1], "name": "  STAFF  Member "},
             *other_members[1:], {**SAMPLE["team_members"][-1], "name": "M. Member",
                                 "email": " user@example.com "}],
            [],
        ]
        for category, generate in [
            ("Business Consulting Services", generate_bc_sow),
            ("CIT Return", generate_cit_sow),
            ("Tax Compliance/ Advisory", generate_tax_sow),
        ]:
            for language in ("EN", "NL"):
                for members in cases:
                    with self.subTest(category=category, language=language, members=members), tempfile.TemporaryDirectory() as directory:
                        data = {**copy.deepcopy(SAMPLE), "sow_type": category,
                                "language": language, "team_members": copy.deepcopy(members)}
                        original = copy.deepcopy(data)
                        output = generate(data, Path(directory) / "team.docx")
                        rows = [[cell.text for cell in row.cells] for row in Document(output).tables[1].rows[1:]]
                        expected = [LEAD] + [
                            [format_phone_number(member[key]) if key == "phone" else member[key]
                             for key in ("name", "role", "email", "phone")]
                            for member in (other_members if members else [])
                        ]
                        self.assertEqual(rows, expected)
                        self.assertEqual(data, original)

    def test_api_can_generate_with_only_the_default_partner(self):
        with TestClient(app) as client:
            response = client.post("/api/sow/generate", json={
                "data": {**SAMPLE, "team_members": []}, "output_format": "docx",
            })
        self.assertEqual(response.status_code, 200)
        table = Document(BytesIO(response.content)).tables[1]
        self.assertEqual(len(table.rows), 2)
        self.assertEqual([cell.text for cell in table.rows[1].cells], LEAD)

    def test_dutch_phone_forms_and_sow_number_override_in_word(self):
        phones = ("0031 6 1234 5678", "+31 (0)6 1234 5678", "06-1234-5678")
        template_data = {**SAMPLE, "sow_number": "CCR/20261209/02"}
        with TestClient(app) as client:
            for phone in phones:
                data = {**template_data, "team_members": [{**SAMPLE["team_members"][0], "phone": phone}]}
                response = client.post("/api/sow/generate", json={"data": data, "output_format": "docx"})
                self.assertEqual(response.status_code, 200, response.text)
                document = Document(BytesIO(response.content))
                self.assertEqual(document.tables[1].cell(2, 3).text, "+31 6 1234 5678")
                self.assertIn("CCR/20261209/02", "\n".join(p.text for p in document.paragraphs))
            for number in ("ABCD/20261209/02", "3DG/20261209/02", "ABC/20260229/02", "ABC/20261209/002"):
                data = {**template_data, "sow_number": number}
                response = client.post("/api/sow/generate", json={"data": data, "output_format": "docx"})
                self.assertEqual(response.status_code, 422)
                self.assertIn("SOW number", response.json()["detail"])
        for unchanged in ("", "0044 20 7946 0958", "+44 20 7946 0958"):
            self.assertEqual(format_phone_number(unchanged), unchanged)
