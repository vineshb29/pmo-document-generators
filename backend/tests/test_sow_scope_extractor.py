import copy
import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document
from fastapi.testclient import TestClient

from app.main import app
from app.services.bc_sow_generator import generate_bc_sow, REFERENCE_DOCX
from app.services.sow_scope_extractor import (
    ScopeNeedsReview, ScopePlan, extract_scope_rows, validate_scope_plan,
)


def quote(field, value):
    return {"field": field, "quote": value}


def service(title, description, fee_kind="description", fee_source=None):
    return {"deliverable": title, "title_evidence": description,
            "description": description, "fee": {"kind": fee_kind, "source": fee_source}}


class ScopeExtractionTests(unittest.TestCase):
    def setUp(self):
        self.fields = {"scope_name": "NEW SOW", "fee": "EURO",
                       "clarification": "Payroll: 6 employees - EUR 275. VAT: quarterly returns - EUR 370."}
        self.plan = {"rows": [
            service("Payroll services", [quote("clarification", "Payroll: 6 employees - EUR 275.")]),
            service("VAT returns", [quote("clarification", "VAT: quarterly returns - EUR 370.")]),
        ], "unresolved": []}

    def validate(self, plan=None, fields=None, **kwargs):
        return validate_scope_plan(ScopePlan.model_validate(plan or self.plan), fields or self.fields,
                                   fee_required=kwargs.get("fee_required", True), language=kwargs.get("language", "EN"))

    def test_description_fee_mapping_preserves_source_prices(self):
        rows = self.validate()
        self.assertEqual([r["deliverable"] for r in rows], ["Payroll services", "VAT returns"])
        self.assertEqual([r["fee"] for r in rows], ["See description"] * 2)
        self.assertIn("6 employees - EUR 275", rows[0]["description"][0])

    def test_paragraph_can_be_split_into_distinct_services_without_losing_text(self):
        rows = self.validate()
        self.assertEqual(" ".join(p for r in rows for p in r["description"]), self.fields["clarification"])

    def test_missing_scope_name_can_be_derived_from_clarification(self):
        fields = {**self.fields, "scope_name": ""}
        self.assertEqual(self.validate(fields=fields)[0]["deliverable"], "Payroll services")

    def test_omitted_detail_duplicate_and_hallucinated_quotes_are_rejected(self):
        for change in ("omit", "duplicate", "invent"):
            with self.subTest(change=change):
                plan = copy.deepcopy(self.plan)
                if change == "omit":
                    plan["rows"].pop()
                elif change == "duplicate":
                    plan["rows"].append(copy.deepcopy(plan["rows"][0]))
                else:
                    plan["rows"][0]["description"][0]["quote"] = "Payroll EUR 900"
                with self.assertRaises(ScopeNeedsReview):
                    self.validate(plan)

    def test_uncertainty_is_visible_and_no_plan_is_rendered(self):
        with self.assertRaisesRegex(ScopeNeedsReview, "Is 275 a total"):
            self.validate({**self.plan, "unresolved": ["Is 275 a total or an hourly rate?"]})

    def test_explicit_expression_uses_decimal_arithmetic(self):
        fields = {"scope_name": "Payroll", "clarification": "Payroll: 5 * EUR 275,50", "fee": ""}
        plan = {"rows": [service("Payroll", [quote("clarification", fields["clarification"])],
                                 "expression", quote("clarification", "5 * EUR 275,50"))], "unresolved": []}
        self.assertEqual(self.validate(plan, fields)[0]["fee"], "1,377.50")
        plan["rows"][0]["fee"]["source"]["quote"] = "Payroll: 5 * EUR 275,50"
        with self.assertRaisesRegex(ScopeNeedsReview, "explicit quantity"):
            self.validate(plan, fields)

    def test_employee_quantity_times_rate_for_english_dutch_and_decimal_amounts(self):
        for text, expected in [("Monthly payroll: 6 employees - EUR 275", "1,650"),
                               ("Payroll: 6 employees 275", "1,650"),
                               ("Salarisadministratie: 6 werknemers - EUR 275", "1,650"),
                               ("Salarisadministratie: 6 medewerkers - EUR 275,50", "1,653")]:
            with self.subTest(text=text):
                fields = {"scope_name": "Payroll", "clarification": text, "fee": "EURO"}
                plan = {"rows": [service("Payroll", [quote("clarification", text)],
                                         "employee_rate", quote("clarification", text))], "unresolved": []}
                rows = self.validate(plan, fields)
                self.assertEqual(rows[0]["fee"], expected)
                self.assertEqual(rows[0]["description"], [text])

    def test_employee_count_and_form_rate_can_be_in_different_fields(self):
        text = "Monthly payroll for 6 employees"
        fields = {"scope_name": "Payroll", "clarification": text, "fee": "275"}
        plan = {"rows": [service("Payroll", [quote("clarification", text)],
                                 "employee_rate", quote("clarification", text))], "unresolved": []}
        self.assertEqual(self.validate(plan, fields)[0]["fee"], "1,650")

    def test_employee_subtotal_reconciles_to_an_explicit_total(self):
        text = "Payroll: 6 employees - EUR 275"
        fields = {"scope_name": "Payroll", "clarification": text, "fee": "1650"}
        plan = {"rows": [service("Payroll", [quote("clarification", text)],
                                 "employee_rate", quote("clarification", text))], "unresolved": []}
        self.assertEqual(self.validate(plan, fields)[0]["fee"], "1,650")
        with self.assertRaisesRegex(ScopeNeedsReview, "reconcile"):
            self.validate(plan, {**fields, "fee": "2000"})

    def test_employee_base_fee_keeps_conditional_prices_without_adding_them(self):
        text = "Monthly payroll: 6 employees - EUR 275. Additional employee - EUR 50. New employee setup - EUR 75."
        fields = {"scope_name": "Payroll", "clarification": text, "fee": "EURO"}
        plan = {"rows": [service("Payroll", [quote("clarification", text)], "employee_rate",
                                 quote("clarification", "6 employees - EUR 275"))], "unresolved": []}
        rows = self.validate(plan, fields)
        self.assertEqual(rows[0]["fee"], "1,650")
        self.assertIn("EUR 50", rows[0]["description"][0])
        self.assertIn("EUR 75", rows[0]["description"][0])

    def test_employee_package_missing_quantity_and_ranges_are_not_multiplied(self):
        for text in ("Payroll package: 6 employees - EUR 275 total", "Payroll EUR 275",
                     "Payroll for 1-6 employees - EUR 275", "Payroll: 6 employees - EUR 275 or EUR 300"):
            with self.subTest(text=text):
                fields = {"scope_name": "Payroll", "clarification": text, "fee": "EURO"}
                plan = {"rows": [service("Payroll", [quote("clarification", text)],
                                         "employee_rate", quote("clarification", text))], "unresolved": []}
                with self.assertRaises(ScopeNeedsReview):
                    self.validate(plan, fields)
        # A quoted fragment must not hide the surrounding package/total wording.
        plan["rows"][0]["description"] = [quote("clarification", "Package for 6 employees - EUR 275")]
        plan["rows"][0]["title_evidence"] = plan["rows"][0]["description"]
        plan["rows"][0]["fee"]["source"] = quote("clarification", "6 employees - EUR 275")
        with self.assertRaisesRegex(ScopeNeedsReview, "must not be multiplied"):
            self.validate(plan, {"scope_name": "Payroll", "clarification": "Package for 6 employees - EUR 275", "fee": "EURO"})

    def test_explicit_package_fee_stays_fixed(self):
        text = "Payroll package for 6 employees: EUR 275 total"
        fields = {"scope_name": "Payroll", "clarification": text, "fee": "275"}
        plan = {"rows": [service("Payroll", [quote("clarification", text)],
                                 "amount", quote("clarification", "EUR 275"))], "unresolved": []}
        self.assertEqual(self.validate(plan, fields)[0]["fee"], "275")

    def test_form_total_is_shared_instead_of_duplicated_as_service_amounts(self):
        fields = {**self.fields, "fee": "3.950"}
        plan = copy.deepcopy(self.plan)
        for row in plan["rows"]:
            row["fee"] = {"kind": "shared_total", "source": quote("fee", "3.950")}
        self.assertEqual([r["fee"] for r in self.validate(plan, fields)], ["Part of total EUR 3,950"] * 2)
        plan["rows"][0]["fee"]["kind"] = "amount"
        with self.assertRaisesRegex(ScopeNeedsReview, "cannot be allocated"):
            self.validate(plan, fields)

    def test_service_amounts_must_reconcile_to_form_total(self):
        fields = {"scope_name": "Services", "clarification": "Payroll EUR 275. VAT EUR 370.", "fee": "645"}
        plan = {"rows": [
            service("Payroll", [quote("clarification", "Payroll EUR 275.")], "amount", quote("clarification", "EUR 275")),
            service("VAT", [quote("clarification", "VAT EUR 370.")], "amount", quote("clarification", "EUR 370")),
        ], "unresolved": []}
        self.assertEqual([r["fee"] for r in self.validate(plan, fields)], ["275", "370"])
        with self.assertRaisesRegex(ScopeNeedsReview, "reconcile"):
            self.validate(plan, {**fields, "fee": "700"})

    def test_dutch_reference_and_no_fee_column(self):
        self.assertEqual(self.validate(language="NL")[0]["fee"], "Zie omschrijving")
        plan = copy.deepcopy(self.plan)
        for row in plan["rows"]:
            row["fee"] = {"kind": "missing", "source": None}
        self.assertEqual(self.validate(plan, fee_required=False)[0]["fee"], "")
        with self.assertRaisesRegex(ScopeNeedsReview, "No fee"):
            self.validate(plan)

    def test_fee_must_belong_to_its_service_description(self):
        plan = copy.deepcopy(self.plan)
        plan["rows"][0]["fee"] = {"kind": "amount", "source": quote("clarification", "EUR 370")}
        with self.assertRaisesRegex(ScopeNeedsReview, "not part of this service"):
            self.validate(plan)

    def configured(self):
        return patch.multiple("app.services.sow_scope_extractor.settings", SOW_SCOPE_MODE="llm",
                              AZURE_OPENAI_ENDPOINT="https://example.openai.azure.com",
                              AZURE_OPENAI_API_KEY="test-only", SOW_SCOPE_DEPLOYMENT="test-deployment")

    def test_llm_receives_only_scope_fields_and_strict_schema(self):
        data = {**self.fields, "language": "EN", "sow_type": "Business Consulting Services",
                "company": "Private entity", "signee_name": "Private contact"}
        with self.configured(), patch("app.services.sow_scope_extractor.chat", return_value=json.dumps(self.plan)) as mock:
            self.assertEqual(len(extract_scope_rows(data, fee_required=True)), 2)
        sent = json.loads(mock.call_args.args[1])
        self.assertEqual(sent["form"], self.fields)
        self.assertEqual(sent["currency"], "EUR")
        self.assertNotIn("Private", mock.call_args.args[1])
        self.assertEqual(mock.call_args.kwargs["model"], "test-deployment")
        self.assertFalse(mock.call_args.kwargs["response_schema"]["additionalProperties"])

    def test_invalid_json_and_provider_failure_never_fall_back_to_literal_mapping(self):
        data = {**self.fields, "language": "EN", "sow_type": "Business Consulting Services"}
        with self.configured(), patch("app.services.sow_scope_extractor.chat", return_value="not json"):
            with self.assertRaisesRegex(ScopeNeedsReview, "Invalid LLM"):
                extract_scope_rows(data, fee_required=True)
        with self.configured(), patch("app.services.sow_scope_extractor.chat", side_effect=RuntimeError("offline")):
            with self.assertRaisesRegex(RuntimeError, "SOW LLM extraction failed"):
                extract_scope_rows(data, fee_required=True)

    def test_one_source_repair_is_allowed_but_uncertainty_is_not_retried(self):
        data = {**self.fields, "language": "EN", "sow_type": "Business Consulting Services"}
        bad = copy.deepcopy(self.plan)
        bad["rows"][0]["description"][0]["quote"] = "Invented description"
        with self.configured(), patch("app.services.sow_scope_extractor.chat",
                                      side_effect=[json.dumps(bad), json.dumps(self.plan)]) as mock:
            self.assertEqual(len(extract_scope_rows(data, fee_required=True)), 2)
            self.assertEqual(mock.call_count, 2)
            self.assertIn("repair", json.loads(mock.call_args.args[1]))
        with self.configured(), patch("app.services.sow_scope_extractor.chat",
                                      return_value=json.dumps({**self.plan, "unresolved": ["Clarify rate"]})) as mock:
            with self.assertRaisesRegex(ScopeNeedsReview, "Clarify rate"):
                extract_scope_rows(data, fee_required=True)
            self.assertEqual(mock.call_count, 1)
    def test_missing_configuration_fails_before_any_network_call(self):
        with patch.multiple("app.services.sow_scope_extractor.settings", SOW_SCOPE_MODE="llm", AZURE_OPENAI_API_KEY=None), \
                patch("app.services.sow_scope_extractor.chat") as mock:
            with self.assertRaisesRegex(ScopeNeedsReview, "not configured"):
                extract_scope_rows(self.fields, fee_required=True)
            mock.assert_not_called()

    def test_word_generation_uses_headings_without_llm_in_both_languages(self):
        sample = json.loads((Path(__file__).resolve().parents[1] / "examples/sample_bc_sow.json").read_text())
        for language in ("EN", "NL"):
            with self.subTest(language=language), tempfile.TemporaryDirectory() as directory, self.configured(), \
                    patch("app.services.sow_scope_extractor.chat", side_effect=AssertionError("LLM must not be called")) as mock:
                data = {**sample, **self.fields, "language": language,
                        "clarification": "Payroll:\n6 employees - EUR 275.\nVAT:\nQuarterly returns - EUR 370."}
                output = generate_bc_sow(data, Path(directory) / "smart.docx")
                doc = Document(output)
                self.assertEqual(len(doc.tables[0].rows), 3)
                self.assertEqual(doc.tables[0].cell(1, 1).text, "Payroll")
                self.assertEqual(doc.tables[0].cell(2, 1).text, "VAT")
                self.assertEqual(doc.tables[0].cell(2, 2).text, "Quarterly returns - EUR 370.")
                mock.assert_not_called()
                with ZipFile(REFERENCE_DOCX[language]) as source, ZipFile(output) as result:
                    for part in source.namelist():
                        if part != "word/document.xml":
                            self.assertEqual(source.read(part), result.read(part), part)

    def test_frontend_api_path_uses_deterministic_headings_and_reports_empty_sections(self):
        sample = json.loads((Path(__file__).resolve().parents[1] / "examples/sample_bc_sow.json").read_text())
        data = {**sample, **self.fields, "clarification": "Payroll:\n6 employees - EUR 275\nVAT:\nQuarterly returns - EUR 370"}
        with TestClient(app) as client, self.configured(), \
                patch("app.services.sow_scope_extractor.chat", return_value=json.dumps(self.plan)) as mock:
            result = client.post("/api/sow/generate", json={"data": data, "output_format": "docx"})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(len(Document(BytesIO(result.content)).tables[0].rows), 3)
            data["clarification"] = "Payroll:\nVAT:\nQuarterly returns - EUR 370"
            result = client.post("/api/sow/generate", json={"data": data, "output_format": "docx"})
            self.assertEqual(result.status_code, 422)
            self.assertIn("no description", result.json()["detail"])
            mock.assert_not_called()
