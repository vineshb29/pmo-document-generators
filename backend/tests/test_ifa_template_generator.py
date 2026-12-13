import hashlib
from datetime import datetime
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from reportlab.pdfgen.canvas import Canvas

from app.services.ifa_sow_generator import read_ifa_registration, parse_ifa_input_pdf, _all_paragraphs
from app.services.ifa_template_generator import (
    TEMPLATE_PATH, map_ifa_registration, generate_ifa_template, fee_clause_from_services, _initials,
)

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "IFA SOW Templates/input_ifa_sow.pdf"


class CurrentIFATemplateTests(unittest.TestCase):
    def test_reused_reader_keeps_both_scopes_all_lines_and_blank_answers(self):
        registration = read_ifa_registration(INPUT)
        self.assertEqual(registration["fields"]["Phone Nr. Signee"], "")
        self.assertEqual(registration["fields"]["Project Deadline (if unknown, leave blank)"], "")
        services = registration["services"]
        self.assertEqual(len(services), 2)
        self.assertEqual([len(s["approaches"]) for s in services], [3, 2])
        self.assertEqual([s["fee"] for s in services], ["", ""])
        self.assertIn("EUR 500 per quarter", services[0]["approaches"][-1])
        self.assertIn("(hourly based)", services[1]["approaches"][-1])
        # The existing public parser reuses the same complete scope reader.
        self.assertEqual(parse_ifa_input_pdf(str(INPUT))["services"], services)

    def test_no_client_partner_or_fee_defaults_are_inferred_for_new_mapping(self):
        mapping = map_ifa_registration(INPUT)
        fields = mapping["fields"]
        # The form's Project Name holds only the client (as in the reference SOW).
        self.assertEqual(fields["principal_client"], "Client Company R Inc.")
        self.assertEqual(fields["project_name"],
                         "Consulting services for Dutch VAT purposes; Consulting services for Dutch wage tax purposes")
        self.assertEqual(fields["project_deadline"], "The deadlines of this project are to be determined")
        # The form's Company office is the Lead Firm (with the form signee); COMPANY ADVISORY
        # is the Engagement Firm and is always signed for by the lead partner.
        self.assertEqual(fields["lead_firm_name"], "Partner Firm LLP")
        self.assertEqual(fields["engagement_firm_name"], "Company Tax Advisory B.V.")
        self.assertEqual(fields["lead_partner_name"], "Staff Member")
        self.assertEqual(fields["lead_signature_name"], "Staff Member")
        self.assertEqual(fields["lead_signature_title"], "Partner")
        self.assertEqual(fields["engagement_partner_name"], "Staff Member")
        self.assertEqual(fields["engagement_signature_name"], "Staff Member")
        self.assertEqual(fields["engagement_signature_title"], "Partner")
        self.assertEqual(fields["file_initials"], "SM")
        self.assertEqual(fields["lead_manager_name"], "Staff Member")
        self.assertEqual(fields["agreement_date"], "01-01-2025")
        self.assertEqual(fields["issue_date"], datetime.now().strftime("%Y-%m-%d"))
        self.assertEqual(fields["fee_clause"], "")
        self.assertEqual(fields["additional_services_cap"], "€10,000")
        self.assertNotIn("additional_services_cap", mapping["unresolved_fields"])

    def test_supplied_reference_is_populated_and_artwork_package_is_preserved(self):
        before = hashlib.sha256(TEMPLATE_PATH.read_bytes()).hexdigest()
        mapping = map_ifa_registration(INPUT)
        with tempfile.TemporaryDirectory() as directory:
            output = generate_ifa_template(mapping, Path(directory) / "ifa.docx")
            document = Document(output)
            text = "\n".join(p.text for p in _all_paragraphs(document))
            self.assertIn("dated as of January 1, 2025", text)
            self.assertIn("Partner Firm LLP", text)
            self.assertIn("Staff Member", text)
            self.assertIn("Name and Address of Principal Client: Client Company R Inc.", text)
            self.assertIn("Engagement Manager: Staff Member", text)
            self.assertNotIn("Not applicable, Not applicable", text)
            self.assertIn("dated ", text)
            for service in mapping["services"]:
                self.assertIn(service["title"], text)
                for paragraph in service["approaches"]:
                    self.assertIn(paragraph.lstrip("- "), text)
            self.assertEqual(document.tables[0].cell(0, 0).text, "Partner Firm LLP")
            self.assertEqual(document.tables[0].cell(0, 1).text, "Company Tax Advisory B.V.")
            now = datetime.now()
            today = f"{now:%B} {now.day}, {now.year}"  # "December 2, 2026"
            self.assertEqual(document.tables[0].cell(6, 0).text, f"Date: {today}")
            self.assertEqual(document.tables[0].cell(6, 1).text, f"Date: {today}")
            self.assertEqual(document.tables[0].cell(4, 1).text, "Name: Staff Member")
            self.assertEqual(document.tables[0].cell(5, 1).text, "Title: Partner")
            self.assertIn(f"This Statement of Work, dated {today} is issued", text)
            self.assertIn("between Company Tax Advisory B.V. and Partner Firm LLP", text)
            self.assertIn("the Lead Firm shall mean Partner Firm LLP and the Engagement Firm shall mean Company Tax Advisory B.V.", text)
            self.assertNotIn("Holding", text)
            self.assertIn(
                "Lead Firm\nCountry Lead Partner: Staff Member\n"
                "Engagement Manager: Staff Member\nEngagement Firm\n"
                "Country Engagement Partner: Staff Member", text)
            self.assertEqual(document._element.xpath('//w:br[@w:type="page"]'), [])
            for value in ("Client Company S", "Other Firm LLP", "Income Tax Compliance", "CAD $", "Staff Member", "{{", "TO CONFIRM"):
                self.assertNotIn(value, text)
            self.assertIn("Termination Rights", text)
            highlighted = [(run.text, run.font.highlight_color) for p in _all_paragraphs(document)
                           for run in p.runs if run.font.highlight_color is not None]
            self.assertEqual(highlighted, [("€10,000", WD_COLOR_INDEX.YELLOW)])
            self.assertIn("fees for such services do not exceed €10,000, and such services", text)
            self.assertEqual(text.count("If the answer to any of i., ii., or iv."), 1)
            self.assertIn("once the Lead Firm has invoiced the Principal Client and received payment", text)
            for typo in ("Check One:", "Principle Client", "N.V.."):
                self.assertNotIn(typo, text)
            self.assertEqual(document._element.xpath("//w:shd"), [])
            # No numeric fees on this form: the template's example fee wording is replaced.
            self.assertIn("agrees to pay the Engagement Firm the sum as described above, upon satisfactory", text)
            self.assertNotIn("the associated hourly rate", text)
            self.assertIn("the sum as described above", text)
            original_document = Document(TEMPLATE_PATH)
            self.assertEqual(original_document.sections[0]._sectPr.xml, document.sections[0]._sectPr.xml)
            with ZipFile(TEMPLATE_PATH) as original, ZipFile(output) as generated:
                self.assertEqual(original.namelist(), generated.namelist())
                for part in original.namelist():
                    if part != "word/document.xml":
                        self.assertEqual(original.read(part), generated.read(part), part)
        self.assertEqual(before, hashlib.sha256(TEMPLATE_PATH.read_bytes()).hexdigest())

    def test_explicit_overrides_populate_missing_fields_without_changing_project(self):
        mapping = map_ifa_registration(INPUT, issue_date="2026-11-12", overrides={
            "principal_client": "Example Client B.V.", "principal_client_address": "Example address",
            "lead_signature_name": "Example Signatory", "lead_signature_title": "Director"})
        with tempfile.TemporaryDirectory() as directory:
            output = generate_ifa_template(mapping, Path(directory) / "ifa.docx")
            text = "\n".join(p.text for p in _all_paragraphs(Document(output)))
            self.assertIn("dated November 12, 2026", text)
            self.assertIn("Example Client B.V., Example address", text)
            self.assertIn("Project Name: Consulting services for Dutch VAT purposes;", text)
            self.assertIn("Name: Example Signatory", text)
        self.assertEqual(mapping["field_sources"]["principal_client"], "explicit override")

    def test_strict_mode_and_source_overwrite_are_rejected_before_writing(self):
        mapping = map_ifa_registration(INPUT)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "strict.docx"
            with self.assertRaisesRegex(ValueError, "Unresolved IFA fields"):
                generate_ifa_template(mapping, output, strict=True)
            self.assertFalse(output.exists())
        with self.assertRaisesRegex(ValueError, "overwrite"):
            generate_ifa_template(mapping, TEMPLATE_PATH)

    def test_saved_mapping_defaults_the_cap_and_preserves_explicit_values(self):
        mapping = map_ifa_registration(INPUT)
        mapping["unresolved_fields"] = ["additional_services_cap"]
        with tempfile.TemporaryDirectory() as directory:
            for value, expected in (("", "€10,000"), ("€2,500", "€2,500")):
                with self.subTest(value=value):
                    mapping["fields"]["additional_services_cap"] = value
                    output = generate_ifa_template(mapping, Path(directory) / "ifa.docx", strict=True)
                    paragraph = next(p for p in Document(output).paragraphs if p.text.startswith("Additional services"))
                    self.assertIn(f"do not exceed {expected},", paragraph.text)
                    self.assertEqual([run.text for run in paragraph.runs if run.font.highlight_color], [expected])

    def test_blank_answer_does_not_consume_next_label_or_numeric_fee(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "form.pdf"
            canvas = Canvas(str(path))
            lines = ["Phone Nr. Signee", "Project Name", "Example project", "Scope of work",
                     "Scope Name", "Scope A", "Fee in EUR", "750", "Clarification of Scope",
                     "First line", "continues here.", "Project Deadline (if unknown, leave blank)"]
            for index, line in enumerate(lines):
                canvas.drawString(30, 780 - index * 25, line)
            canvas.save()
            registration = read_ifa_registration(path)
            self.assertEqual(registration["fields"]["Phone Nr. Signee"], "")
            self.assertEqual(registration["services"][0]["fee"], "750")
            self.assertEqual(registration["services"][0]["approaches"], ["First line continues here."])

    def test_fee_answers_are_not_lost_when_a_future_form_contains_them(self):
        mapping = map_ifa_registration(INPUT)
        mapping["services"][0]["fee"] = "740 per quarter"
        with tempfile.TemporaryDirectory() as directory:
            output = generate_ifa_template(mapping, Path(directory) / "ifa.docx")
            text = "\n".join(p.text for p in _all_paragraphs(Document(output)))
            # Fee in EUR is moved out of the scope and into the fee section.
            self.assertIn("Fee in EUR for Consulting services for Dutch VAT purposes: 740 per quarter", text)
            scope = text.split("Services, Scope of Work and Approach:")[1].split("Due dates")[0]
            self.assertNotIn("Fee in EUR", scope)

    def test_fee_sentence_is_built_from_the_scope_fees(self):
        mapping = map_ifa_registration(INPUT)
        mapping["services"][0]["fee"], mapping["services"][1]["fee"] = "6000", "EUR 3,000"
        self.assertEqual(fee_clause_from_services(mapping["services"]), "nine thousand euros (9,000 EUR)")
        mapping["fields"]["fee_clause"] = "an old total"
        mapping["services"][0]["fee"] = "9.000,00"
        mapping["services"][1]["fee"] = "0"
        with tempfile.TemporaryDirectory() as directory:
            output = generate_ifa_template(mapping, Path(directory) / "ifa.docx")
            text = "\n".join(p.text for p in _all_paragraphs(Document(output)))
            self.assertIn("the sum of nine thousand euros (9,000 EUR), upon satisfactory completion", text)

    def test_fee_totals_require_fixed_amounts_in_all_scopes(self):
        cases = [
            (("600,50", "250"), "eight hundred and fifty euros and fifty cents (850.50 EUR)"),
            (("1.250", "250"), "one thousand five hundred euros (1,500 EUR)"),
            (("8,000", "2,500"), "ten thousand five hundred euros (10,500 EUR)"),
            (("1250,5", "250.5"), "one thousand five hundred and one euros (1,501 EUR)"),
            (("250", ""), ""), (("250", "EUR 200 hourly"), ""),
            (("250", "NaN"), ""), (("250", "12,34,567"), ""),
        ]
        for fees, expected in cases:
            with self.subTest(fees=fees):
                self.assertEqual(fee_clause_from_services([{"fee": fee} for fee in fees]), expected)

    def test_file_initials(self):
        self.assertEqual(_initials("Staff Member"), "SM")
        self.assertEqual(_initials("Staff Member"), "SM")
        self.assertEqual(_initials(""), "")


class LeadFirmSelectionTests(unittest.TestCase):
    """The form's Company office is always the other firm; who leads is chosen separately."""

    def _mapping(self, extra=None, office=None, **kwargs):
        from unittest import mock
        registration = read_ifa_registration(INPUT)
        if office is not None:
            registration["fields"]["Name of the Company-office (Engagement Firm)"] = office
        registration["fields"].update(extra or {})
        with mock.patch("app.services.ifa_template_generator.read_ifa_registration",
                        return_value=registration):
            return map_ifa_registration(INPUT, **kwargs)

    def assert_nl_leads(self, fields):
        self.assertEqual(fields["lead_firm_name"], "Company Tax Advisory B.V.")
        self.assertEqual(fields["engagement_firm_name"], "Partner Firm LLP")
        self.assertEqual(fields["lead_partner_name"], "Staff Member")
        self.assertEqual(fields["lead_signature_title"], "Partner")
        self.assertEqual(fields["engagement_partner_name"], "Staff Member")

    def test_default_other_office_leads(self):
        fields = self._mapping()["fields"]
        self.assertEqual(fields["lead_firm_name"], "Partner Firm LLP")
        self.assertEqual(fields["engagement_firm_name"], "Company Tax Advisory B.V.")

    def test_switch_makes_nl_lead_with_distinct_firms(self):
        self.assert_nl_leads(self._mapping(nl_is_lead=True)["fields"])

    def test_form_lead_firm_question(self):
        self.assert_nl_leads(self._mapping({"Which firm is the Lead Firm?": "Company"})["fields"])
        fields = self._mapping({"Which firm is the Lead Firm?": "The engaging Company office"})["fields"]
        self.assertEqual(fields["lead_firm_name"], "Partner Firm LLP")

    def test_switch_overrides_form_question(self):
        fields = self._mapping({"Which firm is the Lead Firm?": "Company"}, nl_is_lead=False)["fields"]
        self.assertEqual(fields["lead_firm_name"], "Partner Firm LLP")

    def test_nl_typed_as_office_never_duplicates_company_nl(self):
        mapping = self._mapping(office="Company Tax Advisory B.V.")
        fields = mapping["fields"]
        self.assertEqual(fields["lead_firm_name"], "Company Tax Advisory B.V.")
        self.assertEqual(fields["engagement_firm_name"], "")
        self.assertTrue(any("Engagement Firm is left blank" in w for w in mapping["warnings"]))

    def test_nl_lead_document_lists_both_firms(self):
        mapping = self._mapping(nl_is_lead=True)
        with tempfile.TemporaryDirectory() as directory:
            document = Document(generate_ifa_template(mapping, Path(directory) / "ifa.docx"))
        text = "\n".join(p.text for p in _all_paragraphs(document))
        self.assertIn("the Lead Firm shall mean Company Tax Advisory B.V. "
                      "and the Engagement Firm shall mean Partner Firm LLP.", text)
        self.assertIn(
            "Lead Firm\nCountry Lead Partner: Staff Member\nEngagement Firm\n"
            "Country Engagement Partner: Staff Member\nEngagement Manager: Staff Member", text)
        self.assertIn("Staff Member", text)
        self.assertIn("Staff Member", text)
