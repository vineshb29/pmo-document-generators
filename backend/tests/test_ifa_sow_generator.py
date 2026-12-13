import tempfile
import unittest
from pathlib import Path

from app.services.ifa_sow_generator import generate_ifa_sow_from_data, parse_ifa_input_pdf


class IFASOWGeneratorTests(unittest.TestCase):
    def test_intake_pdf_sets_existing_editable_signature_defaults(self):
        data = parse_ifa_input_pdf("IFA SOW Templates/input_ifa_sow.pdf")

        self.assertEqual(data["lead_partner_name"], "Staff Member")
        self.assertEqual(data["lead_signature_name"], "Staff Member")
        self.assertEqual(data["engagement_signature_name"], "Staff Member")
        self.assertEqual(data["lead_signature_date"], data["issue_date"])
        self.assertEqual(data["engagement_signature_date"], data["issue_date"])

    def test_rejects_missing_required_values(self):
        data = parse_ifa_input_pdf("IFA SOW Templates/input_ifa_sow.pdf")
        data["engagement_firm_name"] = ""
        data["principal_client"] = "Example Client B.V."
        data["principal_client_address"] = "Example address"

        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "fields: engagement_firm_name$"):
                generate_ifa_sow_from_data(data, Path(directory) / "generated.docx")


if __name__ == "__main__":
    unittest.main()
