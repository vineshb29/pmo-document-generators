import unittest

from app.services.sow_generator import build_cit_replacements, normalize_fy_proposal_year


class CITYearTests(unittest.TestCase):
    def test_normalizes_comma_formatted_proposal_year(self):
        self.assertEqual(normalize_fy_proposal_year("2,026"), "2026")

    def test_builds_replacements_for_new_hardcoded_cit_templates(self):
        replacements = build_cit_replacements(
            {
                "fy_proposal": "2,026",
                "fy_period": "",
                "conversation_date": "18/05/2026",
            }
        )

        self.assertEqual(replacements["YYYY"], "2026")
        self.assertEqual(replacements["FY2024"], "FY2026")
        self.assertEqual(replacements["boekjaar 2024"], "boekjaar 2026")
        self.assertEqual(
            replacements["01-01-2024 / 31-12-2024"],
            "01-01-2026 / 31-12-2026",
        )


if __name__ == "__main__":
    unittest.main()
