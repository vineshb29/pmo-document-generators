import unittest
from unittest.mock import patch

from app.services.deterministic_scope import build_scope_rows, split_scope_sections


class DeterministicScopeTests(unittest.TestCase):
    def test_headings_create_rows_and_bullets_stay_in_description(self):
        text = "Payroll:\n- Monthly processing\n- New starters\nVAT:\n- Quarterly returns:\n0 invoices - EUR 200\n1 - 25 invoices - EUR 400"
        sections = split_scope_sections("Original scope", text)
        self.assertEqual([title for title, body in sections], ["Payroll", "VAT"])
        self.assertEqual(sections[0][1], "- Monthly processing\n- New starters")
        self.assertIn("- Quarterly returns:", sections[1][1])
        self.assertIn("1 - 25 invoices", sections[1][1])

    def test_no_headings_uses_normal_mapping_and_preserves_numbered_points(self):
        text = "A wrapped paragraph\ncontinues here.\n1) First item\n2) Second item"
        rows = build_scope_rows({"scope_name": "Original scope", "clarification": text, "fee": "3950", "language": "EN"}, fee_required=True)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["deliverable"], "Original scope")
        self.assertEqual(" ".join(rows[0]["description"]), " ".join(text.split()))
        self.assertEqual(rows[0]["fee"], "3,950")

    def test_dutch_headings_and_intro_text_are_preserved(self):
        sections = split_scope_sections("Algemene opdracht", "Inleiding.\nSalarisadministratie:\nMaandelijks verwerken.\nBTW:\nAangiften verzorgen.")
        self.assertEqual(sections, [("Algemene opdracht", "Inleiding."),
                                    ("Salarisadministratie", "Maandelijks verwerken."),
                                    ("BTW", "Aangiften verzorgen.")])

    def test_markdown_headings_are_explicit_and_empty_sections_are_reported(self):
        self.assertEqual(split_scope_sections("", "## Payroll\nMonthly processing"), [("Payroll", "Monthly processing")])
        with self.assertRaisesRegex(ValueError, "no description"):
            split_scope_sections("Scope", "Payroll:\nVAT:\nReturns")

    def test_numeric_fee_is_shared_without_inventing_allocations(self):
        rows = build_scope_rows({"scope_name": "Scope", "clarification": "Payroll:\nProcessing\nVAT:\nReturns", "fee": "4000", "language": "NL"}, fee_required=True)
        self.assertEqual([r["fee"] for r in rows], ["Onderdeel van totaal EUR 4,000"] * 2)

    def test_no_fee_column_requires_no_pricing_and_no_model_calls(self):
        with patch("app.services.sow_scope_extractor.chat", side_effect=AssertionError("Unexpected LLM request")) as mock:
            rows = build_scope_rows({"clarification": "Payroll:\nProcessing", "language": "EN"}, fee_required=False)
        self.assertEqual(rows, [{"deliverable": "Payroll", "description": ["Processing"], "fee": ""}])
        mock.assert_not_called()

    def test_employee_rate_still_uses_python_and_leaves_other_rates_in_description(self):
        rows = build_scope_rows({"scope_name": "Scope", "language": "EN", "fee": "EURO",
                                 "clarification": "Payroll:\nMonthly payroll (6 employees) - EUR 275\nAdditional employee - EUR 50\nVAT:\n0 invoices - EUR 200\n1-25 invoices - EUR 770"}, fee_required=True)
        self.assertEqual(rows[0]["fee"], "1,650")
        self.assertEqual(rows[1]["fee"], "See description")
        self.assertIn("Additional employee - EUR 50", " ".join(rows[0]["description"]))

    def test_explicit_package_is_not_multiplied(self):
        rows = build_scope_rows({"scope_name": "Payroll", "clarification": "Package for 6 employees: EUR 275 total", "language": "EN", "fee": "275"}, fee_required=True)
        self.assertEqual(rows[0]["fee"], "275")
