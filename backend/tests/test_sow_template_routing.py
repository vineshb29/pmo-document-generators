import unittest

from app.services.sow_generator import (
    build_template_replacements,
    get_sow_template_filename,
    normalize_sow_type,
    LEGACY_TEMPLATES_DIR,
)


class SOWTemplateRoutingTests(unittest.TestCase):
    def test_all_legacy_template_routes_have_files(self):
        for category in ("Business Consulting Services", "Tax Compliance/ Advisory", "CIT Return"):
            for language in ("EN", "NL"):
                filename = get_sow_template_filename({"sow_type": category}, language)
                self.assertTrue((LEGACY_TEMPLATES_DIR / filename).is_file(), filename)

    def test_fy_fields_route_to_cit_template_when_type_is_tax_services(self):
        data = {
            "sow_type": "Tax Compliance Services",
            "fy_proposal": "2026",
            "fy_period": "",
        }

        self.assertEqual(normalize_sow_type(data), "CIT Return")
        self.assertEqual(get_sow_template_filename(data, "EN"), "SOW CIT Template EN.pptx")

    def test_cit_literal_template_values_are_replaced(self):
        replacements = build_template_replacements(
            {
                "company": "Acme Holding B.V.",
                "sow_type": "Tax Compliance Services",
                "conversation_date": "18/05/2026",
                "scope_name": "CIT Return",
                "fee": "12000",
                "clarification": "Prepare the CIT return.",
                "signee_name": "Jane Doe",
                "fy_proposal": "2026",
                "fy_period": "",
            }
        )

        self.assertEqual(replacements["XYZ B.V."], "Acme Holding B.V.")
        self.assertEqual(replacements["Client Company C B.V."], "Acme Holding B.V.")
        self.assertEqual(replacements["January 1, 2025"], replacements["When did we have the conversation?"])
        self.assertEqual(replacements["XYZ/20250101/01"], replacements["Initial"] + "/" + replacements["Date"] + "/" + replacements["Version"])


if __name__ == "__main__":
    unittest.main()
