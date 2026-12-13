"""General Tax templates and the agreed submitted out-of-scope exclusion."""
import re
from pathlib import Path

from app.services.word_sow import populate_word_sow

REFERENCE_DIR = Path(__file__).resolve().parents[2] / "SOW Templates" / "Tax" / "output"
REFERENCE_DOCX = {
    "EN": REFERENCE_DIR / "sow_tax_output_en.docx",
    "NL": REFERENCE_DIR / "sow_tax_output_nl.docx",
}
LABELS = {
    "EN": {"entity": "Entity Name", "contact": "Contact Name", "number": "SOW Number",
           "honorific": "Mr/Mrs. ", "scope": "Deliverable", "team": "Team Member Name",
           "heading": "In-scope services", "specification": "Specification of services"},
    "NL": {"entity": "Naam entiteit", "contact": "Naam contactpersoon", "number": "SOW-nummer",
           "honorific": "heer/mevrouw ", "scope": "Op te leveren resultaat", "team": "Naam teamlid",
           "heading": "Diensten binnen de reikwijdte", "specification": "Specificatie van de diensten"},
}


def generate_tax_sow(data: dict, output_path: str | Path) -> Path:
    if data.get("sow_type") != "Tax Compliance/ Advisory":
        raise ValueError("General Tax Word output requires Tax Compliance/ Advisory")
    if data.get("language") not in REFERENCE_DOCX:
        raise ValueError("Tax Word output supports language EN or NL")
    # The user explicitly excluded submitted out-of-scope text. Keep the
    # template's existing standard terms; retain the original request data.
    clarification = re.split(
        r"(?im)^\s*(?:Out[ -]of[ -]scope services|Diensten buiten de reikwijdte)\s*:",
        str(data.get("clarification") or ""), maxsplit=1)[0].strip()
    return populate_word_sow({**data, "clarification": clarification}, output_path,
                             templates=REFERENCE_DOCX, labels_by_language=LABELS,
                             expected_type="Tax Compliance/ Advisory")
