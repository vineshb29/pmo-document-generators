"""BC-only Word templates and language-specific field mappings."""
from pathlib import Path
from app.services.word_sow import populate_word_sow, split_clarification, format_eur

REFERENCE_DIR = Path(__file__).resolve().parents[2] / "SOW Templates" / "Business_ consulting" / "outputs"
REFERENCE_DOCX = {
    "EN": REFERENCE_DIR / "sow_bc_output_en.docx",
    "NL": REFERENCE_DIR / "sow_bc_output_nl.docx",
}
LABELS = {
    "EN": {"entity": "Entity Name", "contact": "Contact Name", "number": "SOW Number",
           "honorific": "Mr/Mrs. ", "scope": "Deliverable", "team": "Team Member Name",
           "heading": "In-scope services", "specification": "Specification of services"},
    "NL": {"entity": "Naam entiteit", "contact": "Naam contactpersoon", "number": "SOW-nummer",
           "honorific": "heer/mevrouw ", "scope": "Op te leveren resultaat", "team": "Naam teamlid",
           "heading": "Diensten binnen de reikwijdte", "specification": "Specificatie van de diensten"},
}


def generate_bc_sow(data: dict, output_path: str | Path) -> Path:
    return populate_word_sow(data, output_path, templates=REFERENCE_DOCX,
                             labels_by_language=LABELS, expected_type="Business Consulting Services")
