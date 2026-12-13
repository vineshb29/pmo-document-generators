"""CIT-only Word generation; retains the supplied operational tax clauses."""
from pathlib import Path

from app.services.word_sow import populate_word_sow

REFERENCE_DIR = Path(__file__).resolve().parents[2] / "SOW Templates" / "CIT" / "outputs"
REFERENCE_DOCX = {
    "EN": REFERENCE_DIR / "sow_cit_output_en.docx",
    "NL": REFERENCE_DIR / "sow_cit_output_nl.docx",
}
LABELS = {
    "EN": {"entity": "Entity Name", "contact": "Contact Name", "number": "SOW Number",
           "honorific": "Mr/Mrs. ", "scope": "Deliverable", "team": "Team Member Name",
           "heading": "In-scope services", "specification": "Specification of services"},
    "NL": {"entity": "Naam entiteit", "contact": "Naam contactpersoon", "number": "SOW-nummer",
           "honorific": "heer/mevrouw ", "scope": "Op te leveren resultaat", "team": "Naam teamlid",
           "heading": "Diensten binnen de reikwijdte", "specification": "Specificatie van de diensten"},
}


def generate_cit_sow(data: dict, output_path: str | Path) -> Path:
    if data.get("sow_type") != "CIT Return" or data.get("language") not in LABELS:
        raise ValueError("CIT Word output requires CIT Return with language EN or NL")
    # The supplied templates have no separate year/period placeholders.
    # Keep those form fields as metadata, without adding new document sections.
    return populate_word_sow(data, output_path, templates=REFERENCE_DOCX,
                             labels_by_language=LABELS, expected_type="CIT Return")

