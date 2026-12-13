import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pdfplumber
from docx import Document
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from app.main import app
from app.services.ifa_sow_generator import _all_paragraphs
from app.services.ifa_template_generator import TEMPLATE_PATH
from app.services.intake_pdf import read_intake_fields

INPUT = Path(__file__).resolve().parents[1] / "IFA SOW Templates/input_ifa_sow.pdf"


def form_with_ifa_answers(values: dict[str, str]) -> bytes:
    """Create PDF widgets containing saved values without a PDF writer dependency."""
    buffer = BytesIO()
    canvas = Canvas(buffer)
    for i, (name, value) in enumerate(values.items()):
        canvas.acroForm.textfield(
            name=f"pmo_ifa_{name}",
            value=value,
            x=40, y=790 - 44 * i, width=450, height=32,
            fieldFlags="multiline" if "\n" in value else "",
        )
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


class IFAFillableIntakeTests(unittest.TestCase):
    def test_download_is_a_blank_fillable_form_with_scope_help(self):
        with TestClient(app) as client:
            response = client.get("/api/ifa-sow/intake-form")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertIn('filename="pmo-ifa-sow-intake.pdf"', response.headers["content-disposition"])
        with pdfplumber.open(BytesIO(response.content)) as pdf:
            fields = read_intake_fields(pdf, "ifa")
            text = " ".join(page.extract_text() or "" for page in pdf.pages)
        self.assertIsNotNone(fields)
        self.assertIn("Put each item on its own line", text)
        self.assertIn("Enter fees only in Fee in EUR", " ".join(text.split()))
        scope_names = {"name", "fee", "clarification"}
        self.assertTrue({f"scope_{i}_{name}" for i in range(1, 5) for name in scope_names} <= fields.keys())
        self.assertTrue(all(not value for value in fields.values()))

    def test_saved_form_values_generate_word_with_fees_and_numbered_items(self):
        intake = form_with_ifa_answers({
            "sow_type": "Business Consulting Services",
            "other_office": "Partner Firm LLP", "lead_firm": "Company", "signee": "Example Signer",
            "manager": "Example Manager", "principal_client": "Example Client B.V.",
            "principal_client_address": "Teststraat 1\n1000 AA Amsterdam",
            "project_name": "Advisory support", "agreement_date": "24-08-2025",
            "scope_1_name": "Planning", "scope_1_fee": "650,50",
            "scope_1_clarification": "1) Review documentation\n2) Prepare a work plan",
            "scope_4_name": "Delivery", "scope_4_fee": "250", "scope_4_clarification": "Deliver the final report.",
        })
        files = {"input_file": ("intake.pdf", intake, "application/pdf")}
        with TestClient(app) as client:
            parsed = client.post("/api/ifa-sow/parse", files=files)
            self.assertEqual(parsed.status_code, 200, parsed.text)
            data = parsed.json()
            self.assertEqual(data["fields"]["lead_firm_name"], "Company Consulting B.V.")
            self.assertEqual(data["fields"]["engagement_firm_name"], "Partner Firm LLP")
            self.assertEqual(data["fields"]["sow_type_label"], "BC")
            self.assertEqual([scope["title"] for scope in data["services"]], ["Planning", "Delivery"])
            self.assertEqual(data["services"][0]["approaches"], ["1) Review documentation", "2) Prepare a work plan"])
            generated = client.post("/api/ifa-sow/generate-from-pdf", files=files, data={"nl_is_lead": "false"})
        self.assertEqual(generated.status_code, 200, generated.text[:300])
        word = Document(BytesIO(generated.content))
        paragraphs = [p.text for p in word.paragraphs]
        self.assertIn("Name and Address of Principal Client: Example Client B.V., Teststraat 1\n1000 AA Amsterdam",
                      paragraphs)
        self.assertIn("Fee in EUR for Planning: 650,50", paragraphs)
        self.assertIn("Fee in EUR for Delivery: 250", paragraphs)
        self.assertIn("(900.50 EUR)", "\n".join(paragraphs))
        self.assertEqual(word.tables[0].cell(0, 0).text, "Partner Firm LLP")
        self.assertEqual(word.tables[0].cell(4, 1).text, "Name: Staff Member")

    def test_blank_or_incomplete_scopes_produce_a_field_specific_error(self):
        cases = [
            ({"scope_1_name": ""}, 1),
            ({"scope_1_name": "Planning", "scope_1_clarification": "First task.", "scope_2_fee": "250"}, 2),
        ]
        with TestClient(app) as client:
            for values, expected in cases:
                with self.subTest(scope=expected):
                    response = client.post("/api/ifa-sow/generate-from-pdf", files={
                        "input_file": ("intake.pdf", form_with_ifa_answers({"sow_type": "Tax", **values}), "application/pdf"),
                    })
                    self.assertEqual(response.status_code, 422)
                    self.assertIn(f"Scope {expected} requires", response.json()["detail"])

    def test_fillable_intake_requires_an_explicit_supported_sow_type(self):
        with TestClient(app) as client:
            for category in ("", "Audit"):
                with self.subTest(category=category):
                    response = client.post("/api/ifa-sow/parse", files={
                        "input_file": ("intake.pdf", form_with_ifa_answers({"sow_type": category}), "application/pdf"),
                    })
                    self.assertEqual(response.status_code, 422)
                    self.assertIn("Choose Tax or Business Consulting Services", response.json()["detail"])


class IFAWordDownloadTests(unittest.TestCase):
    def upload(self, client, route="generate-from-pdf"):
        return client.post(f"/api/ifa-sow/{route}", files={"input_file": (INPUT.name, INPUT.read_bytes(), "application/pdf")})

    def test_pdf_upload_returns_new_template_word_attachment_without_llm(self):
        with TestClient(app) as client, patch("app.services.sow_scope_extractor.chat", side_effect=AssertionError("No model calls")) as mock:
            response = self.upload(client)
        self.assertEqual(response.status_code, 200, response.text if response.status_code != 200 else "")
        self.assertEqual(response.headers["content-type"], "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        self.assertIn("attachment;", response.headers["content-disposition"])
        self.assertIn(".docx", response.headers["content-disposition"])
        self.assertEqual(response.headers["cache-control"], "no-store")
        document = Document(BytesIO(response.content))
        text = "\n".join(p.text for p in _all_paragraphs(document))
        for value in ("Partner Firm LLP", "Staff Member", "Client Company R Inc.", "EUR 500 per quarter",
                      "Consulting services for Dutch VAT purposes", "Consulting services for Dutch wage tax purposes",
                      "Name and Address of Principal Client: Client Company R Inc.",
                      "Engagement Manager: Staff Member", "Title: Partner"):
            self.assertIn(value, text)
        for value in ("Client Company S", "Other Firm LLP", "Staff Member", "CAD $", "{{", "TO CONFIRM", "Client Company E", "Person X", "Person Y", "Other Firm", "MONTH ##"):
            self.assertNotIn(value, text)
        self.assertIn("do not exceed €10,000,", text)
        self.assertEqual(len(document._element.xpath("//w:highlight")), 1)
        with ZipFile(TEMPLATE_PATH) as source, ZipFile(BytesIO(response.content)) as result:
            for part in source.namelist():
                if part != "word/document.xml":
                    self.assertEqual(source.read(part), result.read(part), part)
        mock.assert_not_called()

    def test_parse_generate_roundtrip_uses_current_mapping_and_supports_explicit_values(self):
        with TestClient(app) as client:
            parsed = self.upload(client, "parse")
            self.assertEqual(parsed.status_code, 200)
            data = parsed.json()
            self.assertEqual(data["input"], INPUT.name)
            self.assertEqual(data["fields"]["principal_client"], "Client Company R Inc.")
            self.assertEqual(data["fields"]["lead_signature_title"], "Partner")
            self.assertEqual([len(s["approaches"]) for s in data["services"]], [3, 2])
            self.assertEqual([s["fee"] for s in data["services"]], ["", ""])
            data["fields"]["principal_client"] = "Example Client B.V."
            response = client.post("/api/ifa-sow/generate", json={"data": data})
            self.assertEqual(response.status_code, 200)
            text = "\n".join(p.text for p in _all_paragraphs(Document(BytesIO(response.content))))
            self.assertIn("Example Client B.V.", text)
            self.assertIn("Project Name: Consulting services for Dutch VAT purposes;", text)

    def test_pdf_lead_answer_and_inline_list_reach_word(self):
        intake = BytesIO()
        canvas = Canvas(intake)
        lines = [
            "Engagement Manager/ Director", "Example Manager", "Type of SoWs", "Tax",
            "Name of the Company-office (Engagement Firm)", "Partner Firm LLP",
            "Full name of Signee from engaging Company office", "Example Signer",
            "Project Name", "Research for: Example Client B.V.",
            "Which firm is the Lead Firm?", "Company",
            "Scope Name", "Research", "Fee in EUR", "600,50", "Clarification of Scope",
            "1)requesting documentation; 2)preparing the materials",
            "Scope Name", "Review", "Fee in EUR", "250", "Clarification of Scope",
            "See paragraph 2) for the applicable terms.",
        ]
        for i, line in enumerate(lines):
            canvas.drawString(35, 795 - 20 * i, line)
        canvas.save()
        files = {"input_file": ("intake.pdf", intake.getvalue(), "application/pdf")}
        with TestClient(app) as client:
            parsed = client.post("/api/ifa-sow/parse", files=files).json()
            self.assertEqual(parsed["fields"]["principal_client"], "Example Client B.V.")
            self.assertEqual(parsed["fields"]["engagement_firm_name"], "Partner Firm LLP")
            for selection, nl_column in (({}, 0), ({"nl_is_lead": "false"}, 1)):
                response = client.post("/api/ifa-sow/generate-from-pdf", files=files, data=selection)
                self.assertEqual(response.status_code, 200, response.text)
                word = Document(BytesIO(response.content))
                paragraphs = {p.text: p for p in word.paragraphs}
                for item in ("1) requesting documentation", "2) preparing the materials"):
                    self.assertFalse(paragraphs[item]._p.xpath("./w:pPr/w:numPr"))
                self.assertIn("See paragraph 2) for the applicable terms.", paragraphs)
                self.assertIn("(850.50 EUR)", "\n".join(paragraphs))
                self.assertEqual(word.tables[0].cell(4, nl_column).text, "Name: Staff Member")
            parsed["services"][0]["fee"], parsed["services"][1]["fee"] = "8,000", "2,500"
            updated = client.post("/api/ifa-sow/generate", json={"data": parsed})
            self.assertEqual(updated.status_code, 200, updated.text)
            self.assertIn("(10,500 EUR)", "\n".join(p.text for p in Document(BytesIO(updated.content)).paragraphs))

    def test_upload_errors_are_reported_instead_of_downloaded(self):
        with TestClient(app) as client:
            for filename, content, status in [("input.docx", b"invalid", 400), ("input.pdf", b"invalid", 422)]:
                response = client.post("/api/ifa-sow/generate-from-pdf", files={"input_file": (filename, content)})
                self.assertEqual(response.status_code, status)
                self.assertIn("detail", response.json())
            data = self.upload(client, "parse").json()
            data["services"] = []
            self.assertEqual(client.post("/api/ifa-sow/generate", json={"data": data}).status_code, 422)

    def test_downloads_use_unique_directories_and_clean_up_after_response(self):
        created = []
        original = tempfile.TemporaryDirectory

        def tracked(*args, **kwargs):
            directory = original(*args, **kwargs)
            created.append(Path(directory.name))
            return directory

        with TestClient(app) as client, patch("app.api.v1.ifa_sow.tempfile.TemporaryDirectory", side_effect=tracked):
            for _ in range(2):
                self.assertEqual(self.upload(client).status_code, 200)
        self.assertEqual(len(created), 2)
        self.assertNotEqual(created[0], created[1])
        self.assertTrue(all(not path.exists() for path in created))


class IFAFileNameTests(unittest.TestCase):
    """Feedback 17: COMPANY ADVISORY - IFA SOW - Tax - <Client> - <YYYYMMDD>XYZ"""

    def test_client_label(self):
        from app.api.v1.ifa_sow import ifa_client_label
        perr = ("Platform Economy Reporting Rules (PERR) (Digital platform economy reporting) "
                "for: Client Company Q Pty Ltd")
        cases = [
            ({"project_name": perr}, "Client Company Q Pty Ltd"),
            ({"project_name": "VAT advice for Client Company C B.V."}, "Client Company C B.V."),
            ({"project_name": "Support for VAT filings"}, "Support for VAT filings"),
            ({"project_name": "Client Company R Inc."}, "Client Company R Inc."),
            ({"principal_client": "Acme B.V.", "project_name": perr}, "Acme B.V."),
            ({}, "Generated"),
        ]
        for fields, expected in cases:
            self.assertEqual(ifa_client_label(fields), expected, fields)

    def test_download_name_for_feedback_example(self):
        from datetime import datetime
        from urllib.parse import unquote
        from app.services.ifa_template_generator import map_ifa_registration
        mapping = map_ifa_registration(INPUT)
        mapping["fields"]["principal_client"] = ""  # the Client Company Q form had no client answer
        mapping["fields"]["project_name"] = ("Platform Economy Reporting Rules (PERR) (Digital platform "
                                             "economy reporting) for: Client Company Q Pty Ltd")
        with TestClient(app) as client, patch("app.api.v1.ifa_sow.map_ifa_registration", return_value=mapping):
            response = client.post("/api/ifa-sow/generate-from-pdf",
                                   files={"input_file": (INPUT.name, INPUT.read_bytes(), "application/pdf")})
        self.assertEqual(response.status_code, 200, response.text)
        expected = f"COMPANY ADVISORY - IFA SOW - Tax - Client Company Q Pty Ltd - {datetime.now():%Y%m%d}XYZ.docx"
        self.assertIn(expected, unquote(response.headers["content-disposition"]))
