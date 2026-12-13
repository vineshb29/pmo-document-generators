import runpy
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from fastapi.testclient import TestClient

from app.main import app
from app.services.sow_generator import parse_input_pdf
from app.services.tax_sow_generator import generate_tax_sow, REFERENCE_DOCX

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "SOW Templates/Tax/Inputs/input_sow_tax.pdf"
route_pdf = runpy.run_path(str(ROOT / "scripts/route_sow.py"))["route_pdf"]


class TaxWordTests(unittest.TestCase):
    def test_payroll_vat_mapping_preserves_prices_and_omits_out_of_scope(self):
        data = parse_input_pdf(str(INPUT))
        with tempfile.TemporaryDirectory() as directory:
            output = generate_tax_sow(data, Path(directory) / "tax.docx")
            table = Document(output).tables[0]
            self.assertEqual([row.cells[1].text for row in table.rows[1:]], ["Payroll", "VAT"])
            self.assertEqual(table.cell(1, 3).text, "1,650")
            self.assertEqual(table.cell(2, 3).text, "See description")
            expected = data["clarification"].split("Out of scope services:")[0]
            description = table.cell(1, 2)
            combined = " ".join(row.cells[1].text + ": " + row.cells[2].text for row in table.rows[1:])
            self.assertEqual(" ".join(expected.split()), " ".join(combined.split()))
            self.assertIn("0 invoices - EUR 200", [p.text for p in table.cell(2, 2).paragraphs])
            self.assertNotIn("Tax Assistant / PMO", description.text)

    def test_native_template_and_all_terms_are_preserved(self):
        data = parse_input_pdf(str(INPUT))
        with tempfile.TemporaryDirectory() as directory:
            output = generate_tax_sow(data, Path(directory) / "tax.docx")
            document = Document(output)
            original = Document(REFERENCE_DOCX["EN"])
            scope = document.tables[0]
            self.assertEqual(len(scope.rows), 3)
            self.assertEqual(scope.cell(1, 1).text, "Payroll")
            self.assertEqual(len(document.tables[1].rows), 3)
            self.assertEqual(document.tables[1].cell(2, 0).text, "Staff Member")
            self.assertEqual(document.tables[1].cell(2, 1).text, "Senior Tax Manager")
            self.assertEqual(document.tables[2].cell(1, 0).text, "Name: Example Signatory")
            texts = [p.text for p in document.paragraphs]
            self.assertNotIn("Specification of services", texts)
            description = [p.text for p in scope.cell(2, 2).paragraphs]
            self.assertIn("0 invoices - EUR 200", description)
            self.assertIn("1 - 25 invoices - EUR 400", description)
            self.assertIn("26 - 50 invoices - EUR 600", description)
            self.assertNotIn("Role A — EUR 100", " ".join(texts))
            self.assertNotIn("Role B — EUR 80", " ".join(texts))
            index = [p.text for p in original.paragraphs].index("Our terms and conditions")
            for paragraph in original.paragraphs[index:]:
                self.assertIn(paragraph.text, texts)
            with ZipFile(REFERENCE_DOCX["EN"]) as source, ZipFile(output) as result:
                self.assertEqual(source.namelist(), result.namelist())
                for part in source.namelist():
                    if part != "word/document.xml":
                        self.assertEqual(source.read(part), result.read(part), part)

    def test_router_and_api_use_tax_word(self):
        route = route_pdf(INPUT)
        self.assertEqual((route["generator"], route["output_format"]), ("tax_document", "docx"))
        with TestClient(app) as client:
            response = client.post("/api/sow/generate", json={"data": parse_input_pdf(str(INPUT)), "output_format": "docx"})
            self.assertEqual(response.status_code, 200)
            self.assertIn("wordprocessingml.document", response.headers["content-type"])

    def test_unsupported_language_is_not_replaced_with_english(self):
        data = {**parse_input_pdf(str(INPUT)), "language": "DE"}
        with self.assertRaisesRegex(ValueError, "EN or NL"):
            generate_tax_sow(data, Path("/tmp/unsupported-tax-language.docx"))

    def test_dutch_tax_route_and_native_template(self):
        source = ROOT / "SOW Templates/Business_ consulting/Inputs/input_sow_bc_nl.pdf"
        route = route_pdf(source)
        self.assertEqual(route["generator"], "tax_document")
        self.assertEqual(Path(route["template"]), REFERENCE_DOCX["NL"])
        data = parse_input_pdf(str(source))
        with tempfile.TemporaryDirectory() as directory:
            output = generate_tax_sow(data, Path(directory) / "dutch-tax.docx")
            document = Document(output)
            text = " ".join(p.text for p in document.paragraphs)
            self.assertIn("Geachte Example Contact,", text)
            self.assertIn("Example Beheer BV", text)
            self.assertIn("Onze operationele voorwaarden", text)
            self.assertEqual(document.tables[0].cell(1, 1).text, "Aangifte vennootschapsbelasting")
            self.assertEqual(document.tables[0].cell(1, 3).text, "4,000")
            self.assertEqual(len(document.tables[1].rows), 4)
            with ZipFile(REFERENCE_DOCX["NL"]) as original, ZipFile(output) as result:
                for part in original.namelist():
                    if part != "word/document.xml":
                        self.assertEqual(original.read(part), result.read(part), part)

    def test_dutch_service_labels_preserve_submitted_prices(self):
        clarification = "Payroll:\n- Salarisadministratie EUR 275\nBTW:\n- Aangifte EUR 370"
        data = {**parse_input_pdf(str(INPUT)), "language": "NL", "clarification": clarification}
        with tempfile.TemporaryDirectory() as directory:
            output = generate_tax_sow(data, Path(directory) / "nl.docx")
            table = Document(output).tables[0]
            self.assertEqual(table.cell(1, 3).text, "Zie omschrijving")
            self.assertEqual([row.cells[1].text for row in table.rows[1:]], ["Payroll", "BTW"])
            self.assertEqual(table.cell(1, 2).text, "- Salarisadministratie EUR 275")
            self.assertEqual(table.cell(2, 2).text, "- Aangifte EUR 370")

    def test_currency_label_without_prices_is_rejected(self):
        data = {**parse_input_pdf(str(INPUT)), "clarification": "Payroll services."}
        with self.assertRaisesRegex(ValueError, "No numeric fee"):
            generate_tax_sow(data, Path("/tmp/ambiguous-tax.docx"))

    def test_submitted_numeric_fee_is_used_without_inferred_calculations(self):
        data = {**parse_input_pdf(str(INPUT)), "fee": "4000"}
        with tempfile.TemporaryDirectory() as directory:
            output = generate_tax_sow(data, Path(directory) / "numeric.docx")
            table = Document(output).tables[0]
            self.assertEqual(table.cell(1, 3).text, "Part of total EUR 4,000")
            self.assertIn("6 employees", table.cell(1, 2).text)

    def test_ordinary_single_scope_still_uses_numeric_fee(self):
        data = {**parse_input_pdf(str(INPUT)), "scope_name": "VAT registration",
                "clarification": "Assist with the VAT registration.", "fee": "2400"}
        with tempfile.TemporaryDirectory() as directory:
            output = generate_tax_sow(data, Path(directory) / "simple.docx")
            table = Document(output).tables[0]
            self.assertEqual(len(table.rows), 2)
            self.assertEqual(table.cell(1, 3).text, "2,400")


class TaxTemplateCompanyClauseTests(unittest.TestCase):
    def test_company_clause_appears_once(self):
        """Feedback 10: the template used to repeat '(the “Company”).'"""
        data = parse_input_pdf(str(INPUT))
        with tempfile.TemporaryDirectory() as directory:
            output = generate_tax_sow(data, Path(directory) / "tax.docx")
            text = "\n".join(p.text for p in Document(output).paragraphs)
        self.assertEqual(text.count("(the \u201cCompany\u201d)"), 1)
        self.assertIn(f"will provide to {data['company']} (the \u201cCompany\u201d).", text)
