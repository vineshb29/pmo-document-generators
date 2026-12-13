"""Deterministic English/Dutch Tax/BC EL routing and native Word population."""
import re
from datetime import date
from pathlib import Path
from zipfile import ZipFile

import pdfplumber
from docx import Document
from lxml import etree

from app.services.ifa_sow_generator import _replace_marker
from app.services.intake_pdf import Field, Section, read_intake_fields, render_intake_pdf

TEMPLATE_ROOT = Path(__file__).resolve().parents[2] / "EL Templates"
TEMPLATES = {
    ("EN", "Tax", "new"): TEMPLATE_ROOT / "English/Tax/New/el_tax_new_en.docx",
    ("EN", "Tax", "current"): TEMPLATE_ROOT / "English/Tax/Current/el_tax_current_en.docx",
    ("EN", "BC", "new"): TEMPLATE_ROOT / "English/BC/New/el_bc_new_en.docx",
    ("EN", "BC", "current"): TEMPLATE_ROOT / "English/BC/Current/el_bc_current_en.docx",
    ("NL", "Tax", "new"): TEMPLATE_ROOT / "Dutch/Tax/New/el_tax_new_nl.docx",
    ("NL", "Tax", "current"): TEMPLATE_ROOT / "Dutch/Tax/Current/el_tax_current_nl.docx",
    ("NL", "BC", "new"): TEMPLATE_ROOT / "Dutch/BC/New/el_bc_new_nl.docx",
    ("NL", "BC", "current"): TEMPLATE_ROOT / "Dutch/BC/Current/el_bc_current_nl.docx",
}
FIELD_MARKERS = {
    "EN": {
        "entity": ("[Entity Name]",), "full_name": ("[Contact Full Name]",),
        "acceptance_name": ("[Contact Name]",), "salutation": ("[Contact Surname]",),
        "street": ("[Street address, suburb]",), "city": ("[City, post code, country]",),
    },
    "NL": {
        "entity": ("[Naam entiteit]",), "full_name": ("[Volledige naam contactpersoon]",),
        "acceptance_name": ("[Naam contactpersoon]",), "salutation": ("[Achternaam contactpersoon]",),
        "street": ("[Straatnaam, plaats]", "[Straat en huisnummer]"),
        "city": ("[Plaats, postcode, land]", "[Postcode, plaats, land]"),
    },
}
DUTCH_MONTHS = ("januari", "februari", "maart", "april", "mei", "juni",
                "juli", "augustus", "september", "oktober", "november", "december")


def build_el_intake_pdf() -> bytes:
    return render_intake_pdf(
        "el", "Engagement Letter registration",
        "Enter the client and signatory details. Choose New client or Existing client in PMO.",
        ((
            Section("Client and letter details", (
                Field("company", "Full entity name of the company"),
                Field(
                    "client_address", "Address of client",
                    hint="First line: street and house number. Second line: postcode, city, and country.",
                    multiline=True,
                ),
                Field("category", "Type of Engagement Letter", options=("Tax", "Business Consulting")),
                Field("source_language", "Language used in the Engagement Letter", options=("English", "Dutch")),
            )),
            Section("Signatory and requestor", (
                Field("signee_name", "Full name of signatory"),
                Field("signee_email", "Signatory email (optional)"),
                Field("signee_phone", "Signatory phone number (optional)"),
                Field("requester_email", "Requestor email (optional)"),
            )),
        ),),
    )


def _validate_route(category: str, language: str):
    if category not in {"Tax", "BC"} or language not in FIELD_MARKERS:
        raise ValueError("Engagement letters support Tax or Business Consulting (BC), in English (EN) or Dutch (NL)")


def select_el_template(category: str, language: str, client_status: str) -> Path:
    _validate_route(category, language)
    if client_status not in {"new", "current"}:
        raise ValueError("Choose new or current client for the engagement letter")
    template = TEMPLATES[(language, category, client_status)]
    if not template.is_file():
        raise ValueError(f"Configured {language}/{category}/{client_status} engagement-letter template is unavailable")
    return template


def parse_el_input_pdf(input_path: str | Path, *, client_status: str) -> dict:
    def normalize_label(value: str) -> str:
        value = value.strip().rstrip(":").replace("'", "").replace("’", "")
        return " ".join(value.casefold().split())

    labels = {
        "Type of EL": "category", "Your E-mail": "requester_email",
        "Full name of Signee": "signee_name", "E-mail Signee": "signee_email",
        "Phone number Signee": "signee_phone", "Full entity name of the company": "company",
        "Language used in the EL": "source_language",
        # Older registration exports may omit the address.
        "Address of client": "client_address", "Client address": "client_address",
        "Address of the company": "client_address", "Client’s address": "client_address",
        "Adres van de klant": "client_address",
    }
    lookup = {normalize_label(label): key for label, key in labels.items()}
    fields, active, values = {}, None, []

    def flush():
        if active is not None:
            value = ("\n" if active == "client_address" else " ").join(values).strip()
            if active in fields and fields[active] != value:
                raise ValueError(f"Conflicting EL form answers for {active}")
            fields[active] = value
        values.clear()

    with pdfplumber.open(input_path) as pdf:
        widget_fields = read_intake_fields(pdf, "el")
        if widget_fields is not None:
            fields = {key: value for key, value in widget_fields.items() if key in labels.values()}
        else:
            for page_number, page in enumerate(pdf.pages, 1):
                lines = (page.extract_text() or "").splitlines()
                while lines and lines[0].strip() == str(page_number):
                    lines.pop(0)
                while lines and lines[-1].strip() == str(page_number):
                    lines.pop()
                for line in lines:
                    if line.strip().startswith("©"):
                        continue
                    key = lookup.get(normalize_label(line))
                    if key:
                        flush()
                        active = key
                    elif active is not None:
                        values.append(line.strip())
            flush()
    for key in ("company", "signee_name", "category", "source_language"):
        if not fields.get(key):
            raise ValueError(f"Missing required EL field: {key}")
    category = re.sub(r"[^a-z]", "", fields["category"].casefold())
    categories = {"tax": "Tax", "taxservices": "Tax", "bc": "BC",
                  "businessconsulting": "BC", "businessconsultingservices": "BC"}
    fields["category"] = categories.get(category, fields["category"])
    # Exact US alias confirmed by the user for this registration form.
    languages = {"english": "EN", "english - eng": "EN", "english - en": "EN",
                 "english (us)": "EN", "united states": "EN", "eng": "EN", "en": "EN",
                 "dutch": "NL", "dutch - nl": "NL", "nederlands": "NL",
                 "nederlands - nl": "NL", "nl": "NL"}
    language_value = re.sub(r"\s*[-–—]\s*", " - ", fields["source_language"].casefold())
    fields["language"] = languages.get(language_value, "")
    select_el_template(fields["category"], fields["language"], client_status)
    fields["client_status"] = client_status
    fields["issue_date"] = date.today().isoformat()
    return fields


def split_client_address(address: str) -> tuple[str, str]:
    """Street line and 'city, post code, country' line from a one- or multi-line address."""
    lines = [line.strip(" ,") for line in str(address or "").splitlines() if line.strip(" ,")]
    if len(lines) >= 2:
        return lines[0], ", ".join(lines[1:])
    if lines:
        street, _, rest = lines[0].partition(",")
        return street.strip(), rest.strip()
    return "", ""


def generate_engagement_letter(data: dict, output_path: str | Path) -> Path:
    template = select_el_template(data.get("category", ""), data.get("language", ""), data.get("client_status", ""))
    company, signee = (str(data.get(key) or "").strip() for key in ("company", "signee_name"))
    if not company or not signee:
        raise ValueError("Company and signatory name are required")
    try:
        issued = date.fromisoformat(data.get("issue_date") or date.today().isoformat())
    except (TypeError, ValueError):
        raise ValueError("EL issue date must use YYYY-MM-DD") from None
    output = Path(output_path)
    if output.suffix.lower() != ".docx":
        raise ValueError("Engagement-letter output must be .docx")
    if output.resolve() in {path.resolve() for path in TEMPLATES.values()}:
        raise ValueError("Output must not overwrite the EL template")
    document = Document(template)
    paragraphs = list(document.paragraphs) + [p for table in document.tables for row in table.rows for cell in row.cells for p in cell.paragraphs]
    replacements = {}
    street, city = split_client_address(data.get("client_address", ""))
    values = {"entity": company, "full_name": signee, "acceptance_name": signee,
              "salutation": signee, "street": street, "city": city}
    for field, aliases in FIELD_MARKERS[data["language"]].items():
        found = [marker for marker in aliases if any(marker in p.text for p in paragraphs)]
        if not found:
            raise ValueError(f"EL template is missing its expected field: {field}")
        replacements.update({marker: values[field] for marker in found})
    for paragraph in paragraphs:
        populated = False
        for marker, value in replacements.items():
            for _ in range(paragraph.text.count(marker)):
                _replace_marker(paragraph, marker, value)
                populated = True
        if populated:
            for honorific in ("Mr/Mrs. ", "Mr/Mrs ", "de heer/mevrouw ", "heer/mevrouw "):
                while _replace_marker(paragraph, honorific, ""):
                    pass
            for run in paragraph.runs:
                run.font.highlight_color = None
            # This template also highlights paragraph marks, including an empty
            # address line. Clearing runs alone leaves that coloured background.
            for highlight in paragraph._p.xpath(".//w:highlight"):
                highlight.getparent().remove(highlight)
    dates = [(p, re.fullmatch(r"[^,\n]+,\s*((?:[A-Za-z]+ XX, \d{4}|XX [A-Za-z]+ \d{4}))\s*", p.text)) for p in document.paragraphs]
    dates = [(p, match) for p, match in dates if match]
    if len(dates) != 1:
        raise ValueError("EL template's date field has changed")
    date_text = (f"{issued.day} {DUTCH_MONTHS[issued.month - 1]} {issued.year}" if data["language"] == "NL"
                 else f"{issued:%B} {issued.day}, {issued.year}")
    _replace_marker(dates[0][0], dates[0][1][1], date_text)
    for highlight in dates[0][0]._p.xpath(".//w:highlight"):
        highlight.getparent().remove(highlight)
    text = "\n".join(p.text for p in paragraphs)
    if any(marker in text for marker in replacements):
        raise ValueError("EL output contains unresolved input fields")
    xml = etree.tostring(document._element, encoding="UTF-8", xml_declaration=True, standalone=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    # All letterhead/artwork/header/footer/style parts remain exactly as supplied.
    with ZipFile(template) as source, ZipFile(output, "w") as target:
        for part in source.infolist():
            target.writestr(part, xml if part.filename == "word/document.xml" else source.read(part.filename))
    return output
