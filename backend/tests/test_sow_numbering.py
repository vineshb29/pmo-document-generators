import unittest
from datetime import date

from app.services.sow_numbering import generate_initials, generate_sow_number


class SOWNumberingTests(unittest.TestCase):
    def test_supplied_examples(self):
        examples = [
            ("Client Company I Limited", date(2026, 11, 5), "CCI/20261105/01"),
            ("Client Company J B.V.", date(2026, 3, 18), "CCJ/20260318/01"),
            ("Client Company T B.V.", date(2026, 5, 28), "CCT/20260528/01"),
        ]
        for name, created_on, expected in examples:
            with self.subTest(name=name):
                self.assertEqual(generate_sow_number(name, created_on), expected)

    def test_long_names_are_capped_at_three_letters(self):
        # Feedback 4: never more than three letters.
        self.assertEqual(generate_initials("Example Trading Limited"), "ETL")
        self.assertEqual(generate_initials("aßc"), "ASS")
        self.assertEqual(generate_initials("Example Deutschland GmbH"), "EDG")
        self.assertEqual(generate_initials("A"), "A")

    def test_suffix_punctuation_and_whitespace(self):
        for name in ("Client Company J B.V.-", "  client   company j bv  ", "Client Company J B. V."):
            self.assertEqual(generate_initials(name), "CCJ")
        self.assertEqual(generate_initials("Client Company I Limited"), "CCI")

    def test_missing_entity_is_not_replaced_with_fake_initials(self):
        for name in ("", "  ", "B.V.", "&"):
            with self.assertRaises(ValueError):
                generate_initials(name)

    def test_no_counter_or_persistence(self):
        self.assertEqual(generate_sow_number("Client Company T B.V.", date(2026, 5, 28)),
                         generate_sow_number("Client Company T B.V.", date(2026, 5, 28)))
