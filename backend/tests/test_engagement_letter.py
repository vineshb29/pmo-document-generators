import hashlib
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pdfplumber
from docx import Document
from fastapi.testclient import TestClient
from pdfminer.pdftypes import resolve1
from reportlab.pdfgen.canvas import Canvas

from app.main import app
from app.services.engagement_letter_generator import TEMPLATES, parse_el_input_pdf, generate_engagement_letter, split_client_address

TEMPLATE_PATH = TEMPLATES[("EN", "Tax", "new")]
ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "EL Templates/input_el.pdf"


def registration_pdf(category="Tax", language="English - ENG", address="", address_label="Address of client"):
    buffer = BytesIO()
    canvas = Canvas(buffer)
    lines = ["Type of EL", category, "Your E-mail", "request@example.test",
             "Full name of Signee", "Example Person", "E-mail Signee", "signer@example.test",
             "Phone number Signee", "+31000000000", "Full entity name of the company",
             "Example Client B.V.", "Language used in the EL", language]
    if address:
        lines.extend([address_label, *address.splitlines()])
    for index, line in enumerate(lines):
        canvas.drawString(30, 780 - index * 25, line)
    canvas.save()
    return buffer.getvalue()


class EngagementLetterTests(unittest.TestCase):
    def test_dutch_language_values_select_dutch_templates(self):
        for language in ("Dutch", "Dutch - NL", "Nederlands", "Nederlands – NL", "NL"):
            with self.subTest(language=language), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "intake.pdf"
                path.write_bytes(registration_pdf(language=language))
                data = parse_el_input_pdf(path, client_status="new")
                self.assertEqual(data["language"], "NL")
                self.assertEqual(data["source_language"], language)

    def test_dutch_dates_use_dutch_months_even_for_tax_current_english_placeholder(self):
        for category in ("Tax", "BC"):
            for status in ("new", "current"):
                with self.subTest(category=category, status=status), tempfile.TemporaryDirectory() as directory:
                    data = {**parse_el_input_pdf(INPUT, client_status=status), "language": "NL", "category": category, "issue_date": "2026-03-07"}
                    output = generate_engagement_letter(data, Path(directory) / "el.docx")
                    self.assertEqual(Document(output).paragraphs[5].text, "City, 7 maart 2026")

    def test_unsupported_and_conflicting_language_values_are_rejected(self):
        for language in ("German", "English - NL", "Dutch - ENG"):
            with self.subTest(language=language), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "intake.pdf"
                path.write_bytes(registration_pdf(language=language))
                with self.assertRaises(ValueError):
                    parse_el_input_pdf(path, client_status="current")

    def test_all_eight_templates_keep_their_own_terms_and_artwork(self):
        for (language, category, status), template in TEMPLATES.items():
            with self.subTest(language=language, category=category, status=status), tempfile.TemporaryDirectory() as directory:
                data = {**parse_el_input_pdf(INPUT, client_status=status), "category": category, "language": language}
                output = generate_engagement_letter(data, Path(directory) / "el.docx")
                source, document = Document(template), Document(output)
                text = "\n".join(p.text for p in document.paragraphs)
                firm = "Company Consulting B.V." if category == "BC" else "Company Tax Advisory B.V."
                self.assertIn(firm, text)
                self.assertEqual(document.tables[0].cell(0, 1).text, firm)
                continuation = "confirms the continuation" if language == "EN" else "voortzetting"
                self.assertEqual(continuation in document.paragraphs[11].text, status == "current")
                self.assertEqual("Customer Due Diligence" in text, status == "new")
                self.assertEqual(document.paragraphs[2].text, "")
                self.assertEqual(document.paragraphs[3].text, "")
                self.assertIn("City", document.paragraphs[5].text)
                self.assertNotIn("XX", document.paragraphs[5].text)
                name_label = "Name" if language == "EN" else "Naam"
                self.assertEqual(document.tables[0].cell(1, 0).text, f"{name_label}: Staff Member")
                self.assertNotIn("[Entity Name]", document.tables[0].cell(0, 0).text)
                self.assertNotIn("[Naam entiteit]", document.tables[0].cell(0, 0).text)
                if language == "NL":
                    self.assertEqual(document.paragraphs[1].text, "T.a.v. Staff Member")
                    self.assertEqual(" ".join(document.paragraphs[10].text.split()), "Geachte Staff Member,")
                    self.assertEqual(document._element.xpath("//w:highlight"), [])
                for index, paragraph in enumerate(source.paragraphs):
                    if "[" not in paragraph.text and "XX" not in paragraph.text:
                        self.assertEqual(document.paragraphs[index].text, paragraph.text)
                with ZipFile(template) as original, ZipFile(output) as result:
                    for part in original.namelist():
                        if part != "word/document.xml":
                            self.assertEqual(original.read(part), result.read(part), part)

    def test_sow_business_consulting_category_is_recognised_in_the_el_form(self):
        for category in ("Business Consulting Services", "Business Consulting", "BC"):
            with self.subTest(category=category), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "bc.pdf"
                path.write_bytes(registration_pdf(category))
                data = parse_el_input_pdf(path, client_status="current")
                self.assertEqual(data["category"], "BC")
                self.assertEqual(data["client_status"], "current")

    def test_actual_intake_and_confirmed_us_language_mapping(self):
        data = parse_el_input_pdf(INPUT, client_status="new")
        self.assertEqual(data["company"], "Client Company H Netherlands BV")
        self.assertEqual(data["signee_name"], "Staff Member")
        self.assertEqual(data["signee_email"], "user@example.com")
        self.assertEqual(data["signee_phone"], "+31600000000")
        self.assertEqual(data["source_language"], "United States")
        self.assertEqual((data["category"], data["language"]), ("Tax", "EN"))

    def test_client_address_from_the_form_fills_both_address_lines(self):
        data = {**parse_el_input_pdf(INPUT, client_status="new"), "issue_date": "2026-11-16",
                "client_address": "Damrak 1\n1012 LG Amsterdam, The Netherlands"}
        with tempfile.TemporaryDirectory() as directory:
            document = Document(generate_engagement_letter(data, Path(directory) / "el.docx"))
            self.assertEqual(document.paragraphs[2].text, "Damrak 1")
            self.assertEqual(document.paragraphs[3].text, "1012 LG Amsterdam, The Netherlands")
        self.assertEqual(split_client_address("Damrak 1, 1012 LG Amsterdam"), ("Damrak 1", "1012 LG Amsterdam"))

    def test_word_fields_blank_client_address_and_original_package_are_preserved(self):
        source_hash = hashlib.sha256(TEMPLATE_PATH.read_bytes()).hexdigest()
        data = {**parse_el_input_pdf(INPUT, client_status="new"), "issue_date": "2026-11-16"}
        with tempfile.TemporaryDirectory() as directory:
            output = generate_engagement_letter(data, Path(directory) / "el.docx")
            source, document = Document(TEMPLATE_PATH), Document(output)
            self.assertEqual(document.paragraphs[0].text, data["company"])
            self.assertEqual(document.paragraphs[1].text, "Attn: Staff Member")
            self.assertEqual(document.paragraphs[2].text, "")
            self.assertEqual(document.paragraphs[3].text, "")
            self.assertEqual(document.paragraphs[5].text, "City, November 16, 2026")
            self.assertEqual(" ".join(document.paragraphs[10].text.split()), "Dear Staff Member,")
            self.assertIn(data["company"], document.paragraphs[11].text)
            self.assertEqual(document.tables[0].cell(1, 0).text, "Name: Staff Member")
            self.assertEqual(document.tables[0].cell(2, 0).text, "Date: ")
            self.assertEqual(document.tables[0].cell(1, 1).text, "Name: Staff Member")
            for index in [12, 13, 14, 15, 16, 20, 21, 22, 23, 24, 25, 28, 29, 33, 50]:
                self.assertEqual(source.paragraphs[index].text, document.paragraphs[index].text)
            self.assertEqual(document._element.xpath("//w:highlight"), [])
            for original_section, result_section in zip(source.sections, document.sections):
                self.assertEqual(original_section._sectPr.xml, result_section._sectPr.xml)
            with ZipFile(TEMPLATE_PATH) as original, ZipFile(output) as result:
                self.assertEqual(original.namelist(), result.namelist())
                for part in original.namelist():
                    if part != "word/document.xml":
                        self.assertEqual(original.read(part), result.read(part), part)
        self.assertEqual(source_hash, hashlib.sha256(TEMPLATE_PATH.read_bytes()).hexdigest())

    def test_no_guessed_surname_or_title_for_compound_names(self):
        data = {**parse_el_input_pdf(INPUT, client_status="new"), "signee_name": "Staff Member"}
        with tempfile.TemporaryDirectory() as directory:
            output = generate_engagement_letter(data, Path(directory) / "el.docx")
            self.assertEqual(" ".join(Document(output).paragraphs[10].text.split()), "Dear Staff Member,")

    def test_unsupported_routes_missing_fields_invalid_date_and_overwrite_are_rejected(self):
        data = parse_el_input_pdf(INPUT, client_status="new")
        for changes in ({"language": "DE"}, {"category": "Audit"}, {"client_status": ""}, {"company": ""},
                        {"signee_name": ""}, {"issue_date": "not a date"}):
            with self.subTest(changes=changes), tempfile.TemporaryDirectory() as directory:
                with self.assertRaises(ValueError):
                    generate_engagement_letter({**data, **changes}, Path(directory) / "el.docx")
        with self.assertRaisesRegex(ValueError, "overwrite"):
            generate_engagement_letter(data, TEMPLATE_PATH)

    def test_blank_form_answer_does_not_consume_the_next_question(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "blank.pdf"
            canvas = Canvas(str(path))
            for index, line in enumerate(["Type of EL", "Tax", "Your E-mail", "Full name of Signee", "Example Person",
                                          "E-mail Signee", "example@example.test", "Phone number Signee",
                                          "Full entity name of the company", "Example BV", "Language used in the EL", "English - ENG", "1"]):
                canvas.drawString(30, 780 - index * 25, line)
            canvas.save()
            data = parse_el_input_pdf(path, client_status="new")
            self.assertEqual(data["signee_phone"], "")
            self.assertEqual(data["requester_email"], "")
            self.assertEqual(data["company"], "Example BV")
            self.assertEqual(data["language"], "EN")


class EngagementLetterAPITests(unittest.TestCase):
    def test_pmo_intake_download_contains_blank_address_widget(self):
        with TestClient(app) as client:
            response = client.get("/api/engagement-letter/intake-form")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertIn("pmo-engagement-letter-intake.pdf", response.headers["content-disposition"])
        with pdfplumber.open(BytesIO(response.content)) as pdf:
            form = resolve1(pdf.doc.catalog["AcroForm"])
            widgets = {resolve1(ref)["T"]: resolve1(ref) for ref in form["Fields"]}
            self.assertEqual(widgets[b"pmo_el_client_address"]["V"], b"")
            self.assertTrue(widgets[b"pmo_el_client_address"]["Ff"] & (1 << 12))
            self.assertIn("postcode, city, and country", pdf.pages[0].extract_text())

    def test_saved_widget_address_overrides_fallback_in_generated_letter(self):
        address = "Herengracht 100\n1015 BS Amsterdam, The Netherlands"
        buffer = BytesIO()
        canvas = Canvas(buffer)
        # These answers are stored as widget values, outside the visible page text.
        canvas.drawString(30, 800, "PMO Engagement Letter registration")
        for index, (key, value) in enumerate({
            "company": "Example Client B.V.",
            "category": "Business Consulting",
            "source_language": "Dutch",
            "signee_name": "Example Person",
            "client_address": address,
        }.items()):
            canvas.acroForm.textfield(
                name=f"pmo_el_{key}", value=value, x=30, y=740 - index * 75, width=400,
                height=48 if key == "client_address" else 22,
                fieldFlags="multiline" if key == "client_address" else "",
            )
        canvas.save()
        with TestClient(app) as client:
            response = client.post(
                "/api/engagement-letter/generate-from-pdf",
                files={"input_file": ("answered-intake.pdf", buffer.getvalue(), "application/pdf")},
                data={"client_status": "current", "client_address": "Fallback 1"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        document = Document(BytesIO(response.content))
        self.assertEqual([p.text for p in document.paragraphs[2:4]], address.splitlines())
        self.assertEqual(document.tables[0].cell(0, 1).text, "Company Consulting B.V.")
        self.assertIn("voortzetting", document.paragraphs[11].text)

    def test_address_aliases_reach_both_word_lines(self):
        address = "Herengracht 100\n1015 BS Amsterdam, The Netherlands"
        with TestClient(app) as client:
            for label in ("Address of client", "Client address:", "Client's address", "Client’s address", "Adres van de klant"):
                with self.subTest(label=label):
                    response = client.post(
                        "/api/engagement-letter/generate-from-pdf",
                        files={"input_file": ("intake.pdf", registration_pdf(address=address, address_label=label), "application/pdf")},
                        data={"client_status": "new", "client_address": "Fallback 1"},
                    )
                    self.assertEqual(response.status_code, 200, response.text)
                    paragraphs = Document(BytesIO(response.content)).paragraphs
                    self.assertEqual([p.text for p in paragraphs[2:4]], address.splitlines())

    def test_address_fallback_only_applies_when_pdf_has_no_address(self):
        manual = "Damrak 1\n1012 LG Amsterdam, The Netherlands"
        from_pdf = "Herengracht 100\n1015 BS Amsterdam, The Netherlands"
        with TestClient(app) as client:
            for address in ("", from_pdf):
                with self.subTest(address=address):
                    response = client.post(
                        "/api/engagement-letter/generate-from-pdf",
                        files={"input_file": ("intake.pdf", registration_pdf(address=address), "application/pdf")},
                        data={"client_status": "new", "client_address": manual},
                    )
                    self.assertEqual(response.status_code, 200)
                    paragraphs = Document(BytesIO(response.content)).paragraphs
                    self.assertEqual([p.text for p in paragraphs[2:4]], (address or manual).splitlines())

    def test_required_client_choice_and_eight_pdf_upload_routes(self):
        with TestClient(app) as client:
            files = {"input_file": (INPUT.name, INPUT.read_bytes(), "application/pdf")}
            self.assertEqual(client.post("/api/engagement-letter/generate-from-pdf", files=files).status_code, 422)
            self.assertEqual(client.post("/api/engagement-letter/generate-from-pdf", files=files,
                                         data={"client_status": "unknown"}).status_code, 422)
            for language in ("English - ENG", "Nederlands - NL"):
                for category in ("Tax", "Business Consulting Services"):
                    for status in ("new", "current"):
                        with self.subTest(language=language, category=category, status=status):
                            result = client.post("/api/engagement-letter/generate-from-pdf",
                                                 files={"input_file": ("intake.pdf", registration_pdf(category, language), "application/pdf")},
                                                 data={"client_status": status})
                            self.assertEqual(result.status_code, 200)
                            doc = Document(BytesIO(result.content))
                            phrase = "confirms the continuation" if language.startswith("English") else "voortzetting"
                            self.assertEqual(phrase in doc.paragraphs[11].text, status == "current")
                            self.assertEqual("Business Consulting" in doc.tables[0].cell(0, 1).text, category != "Tax")
                            self.assertIn(status, result.headers["content-disposition"])
                            self.assertIn("EN" if language.startswith("English") else "NL", result.headers["content-disposition"])

    def upload(self, client, route="generate-from-pdf"):
        return client.post(f"/api/engagement-letter/{route}", files={"input_file": (INPUT.name, INPUT.read_bytes(), "application/pdf")}, data={"client_status": "new"})

    def test_upload_and_parse_generate_roundtrip_return_current_word_without_llm(self):
        with TestClient(app) as client, patch("app.services.sow_scope_extractor.chat", side_effect=AssertionError("Unexpected LLM call")) as mock:
            response = self.upload(client)
            self.assertEqual(response.status_code, 200)
            self.assertIn("wordprocessingml.document", response.headers["content-type"])
            self.assertIn(".docx", response.headers["content-disposition"])
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(Document(BytesIO(response.content)).paragraphs[0].text, "Client Company H Netherlands BV")
            parsed = self.upload(client, "parse")
            self.assertEqual(parsed.status_code, 200)
            data = parsed.json()
            data["company"] = "Example Client B.V."
            generated = client.post("/api/engagement-letter/generate", json={"data": data})
            self.assertEqual(generated.status_code, 200)
            self.assertEqual(Document(BytesIO(generated.content)).paragraphs[0].text, "Example Client B.V.")
            data["language"] = "DE"
            self.assertEqual(client.post("/api/engagement-letter/generate", json={"data": data}).status_code, 422)
            mock.assert_not_called()

    def test_errors_are_visible_and_not_returned_as_word_downloads(self):
        with TestClient(app) as client:
            response = client.post("/api/engagement-letter/generate-from-pdf", files={"input_file": ("wrong.docx", b"invalid")}, data={"client_status": "new"})
            self.assertEqual(response.status_code, 400)
            with self.assertLogs("app.api.v1.engagement_letters", level="ERROR"):
                response = client.post("/api/engagement-letter/generate-from-pdf", files={"input_file": ("wrong.pdf", b"invalid")}, data={"client_status": "new"})
            self.assertEqual(response.status_code, 422)
            self.assertIn("detail", response.json())

    def test_each_download_has_an_isolated_directory_that_is_cleaned_up(self):
        created = []
        original = tempfile.TemporaryDirectory

        def tracked(*args, **kwargs):
            directory = original(*args, **kwargs)
            created.append(Path(directory.name))
            return directory

        with TestClient(app) as client, patch("app.api.v1.engagement_letters.tempfile.TemporaryDirectory", side_effect=tracked):
            for _ in range(2):
                self.assertEqual(self.upload(client).status_code, 200)
        self.assertEqual(len(set(created)), 2)
        self.assertTrue(all(not path.exists() for path in created))

    def test_template_inventory_includes_the_el_template(self):
        with TestClient(app) as client:
            response = client.get("/api/dashboard/templates")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(item["tool"] == "el" and item["filename"] == TEMPLATE_PATH.name for item in response.json()))


class ELTemplateSpellingTests(unittest.TestCase):
    def test_place_name_is_city_in_every_template(self):
        import re
        import zipfile
        templates = sorted((Path(__file__).resolve().parents[1] / "EL Templates").rglob("*.docx"))
        self.assertEqual(len(templates), 8)
        for template in templates:
            text = re.sub(r"<[^>]+>", "", zipfile.ZipFile(template).read("word/document.xml").decode("utf-8"))
            self.assertIn("City", text, template.name)
