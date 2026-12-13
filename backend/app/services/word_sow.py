"""Shared Word mechanics; category-specific templates and mappings live separately."""
import copy
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zipfile import ZipFile
from docx import Document
from docx.oxml import OxmlElement
from lxml import etree
from app.services.ifa_sow_generator import _replace_marker
from app.services.sow_numbering import generate_sow_number, validate_sow_number
from app.services.sow_generator import format_phone_number

DEFAULT_LEAD_PARTNER = {
    "name": "Staff Member",
    "role": "Lead Partner",
    "email": "user@example.com",
    "phone": "+31 6 0000 0000",
}

def split_clarification(value: str) -> tuple[str, list[str]]:
    """Split explicit paragraphs/numbered specifications, never PDF line wraps.

    The Client Company R format has a complete summary sentence on its own line followed
    by an introduction and numbered items. Otherwise a blank paragraph boundary
    is needed. With no clear boundary, retain all text in the description.
    """
    value = str(value or "").strip()
    paragraphs = re.split(r"\n\s*\n", value, maxsplit=1)
    if len(paragraphs) == 2:
        description, detail = paragraphs
    else:
        first, separator, remainder = value.partition("\n")
        if separator and re.search(r"[.!?]$", first.strip()) and re.search(r"(?<!\w)1\)\s+", remainder):
            description, detail = first, remainder
        else:
            return " ".join(value.split()), []
    detail = " ".join(detail.split())
    markers = list(re.finditer(r"(?<!\w)(\d+)\)\s+", detail))
    if markers:
        numbers = [int(marker.group(1)) for marker in markers]
        if numbers != list(range(1, len(numbers) + 1)):
            raise ValueError("Specification numbering is ambiguous; edit the clarification before generating")
        items = [detail[:markers[0].start()].strip()]
        for index, marker in enumerate(markers):
            end = markers[index + 1].start() if index + 1 < len(markers) else len(detail)
            # Preserve each point's wording and punctuation; change only layout.
            items.append(detail[marker.start():end].strip())
        return " ".join(description.split()), [item for item in items if item]
    return " ".join(description.split()), [detail] if detail else []


def parse_eur(value: str) -> Decimal:
    """Parse a fixed EUR amount written in Dutch or English notation."""
    raw = re.sub(r"^(?:EUR|€)\s*|\s*(?:EUR|€)$", "", str(value).strip(), flags=re.I)
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?", raw):
        raw = raw.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?", raw):
        raw = raw.replace(",", "")
    elif re.fullmatch(r"\d+(?:,\d{1,2})?", raw):
        raw = raw.replace(",", ".")
    elif not re.fullmatch(r"\d+\.\d{1,2}", raw):
        raise ValueError("Fee must be an explicit EUR amount, e.g. 3.950, 3950.00 or 3.950,50")
    try:
        return Decimal(raw)
    except InvalidOperation as error:
        raise ValueError("Invalid EUR fee") from error


def format_eur(value: str) -> str:
    amount = parse_eur(value)
    return f"{amount:,.0f}" if amount == amount.to_integral_value() else f"{amount:,.2f}"


def _replace(paragraph, marker, value):
    for _ in range(paragraph.text.count(marker)):
        _replace_marker(paragraph, marker, value)
    # Remove placeholder highlighting only from paragraphs we populated.
    for run in paragraph.runs:
        if run.text and marker not in run.text:
            run.font.highlight_color = None


def _set_cell(cell, value):
    values = value if isinstance(value, list) else [value]
    prototype = copy.deepcopy(cell.paragraphs[0]._p)
    for paragraph in list(cell.paragraphs)[1:]:
        paragraph._p.getparent().remove(paragraph._p)
    for index, text in enumerate(values):
        if index:
            cell._tc.append(copy.deepcopy(prototype))
        paragraph = cell.paragraphs[index]
        if paragraph.text:
            _replace(paragraph, paragraph.text, text)
        else:
            paragraph.add_run(text)
        if isinstance(value, list):
            paragraph.paragraph_format.keep_with_next = False


def description_paragraphs(value: str, *, split_inline_items: bool = True) -> list[str]:
    """Keep all wording inside Description; separate explicit list items/headings."""
    value = str(value).strip()
    if split_inline_items:
        value = re.sub(r"(?<!\w)(?=\d{1,2}\)\s+)", "\n\n", value)
    paragraphs, pending = [], []

    def flush():
        if pending:
            paragraphs.append(" ".join(pending))
            pending.clear()

    for line in value.splitlines():
        line = line.strip()
        if not line:
            flush()
            continue
        starts_item = bool(re.match(r"^(?:[-•]\s|\d{1,2}[).]\s|\d+\s|Additional fee\b)", line, re.I))
        heading = line.endswith(":")
        sentence_boundary = pending and re.search(r"[.!?]$", pending[-1]) and line[0].isupper()
        if starts_item or heading or sentence_boundary:
            flush()
        pending.append(line)
        if heading:
            flush()
    flush()
    return paragraphs


def _find_table(document, heading):
    matches = [t for t in document.tables if heading in [c.text.strip() for c in t.rows[0].cells]]
    if len(matches) != 1 or len(matches[0].rows) < 2:
        raise ValueError(f"Template table missing or ambiguous: {heading}")
    return matches[0]


def _fill_rows(table, rows):
    prototype = copy.deepcopy(table.rows[1]._tr)
    for row in list(table.rows)[1:]:
        table._tbl.remove(row._tr)
    for values in rows:
        table._tbl.append(copy.deepcopy(prototype))
        row = table.rows[-1]
        # Long Description cells must be able to expand and continue on a page.
        for height in row._tr.xpath("./w:trPr/w:trHeight"):
            height.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}hRule", "atLeast")
        for constraint in row._tr.xpath("./w:trPr/w:cantSplit"):
            constraint.getparent().remove(constraint)
        if len(row.cells) != len(values):
            raise ValueError("Unexpected template column count")
        for cell, value in zip(row.cells, values):
            _set_cell(cell, value)
    properties = table.rows[0]._tr.get_or_add_trPr()
    if not properties.findall("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tblHeader"):
        properties.append(OxmlElement("w:tblHeader"))


def populate_word_sow(data: dict, output_path: str | Path, *, templates: dict, labels_by_language: dict,
                      expected_type: str, fee_text: str | None = None) -> Path:
    """Populate a copy of the language-selected Word template."""
    language = data.get("language")
    if data.get("sow_type") != expected_type or language not in labels_by_language:
        raise ValueError(f"Word output requires {expected_type} with language EN or NL")
    output = Path(output_path)
    if output.suffix.lower() != ".docx":
        raise ValueError("Native Word templates produce .docx; PDF export is no longer provided")
    template = templates[language]
    if output.resolve() in {p.resolve() for p in templates.values()}:
        raise ValueError("Output must not overwrite a source template")
    for field in ("company", "signee_name"):
        if not str(data.get(field, "")).strip():
            raise ValueError(f"Missing required field: {field}")
    members = data.get("team_members")
    if not isinstance(members, list):
        raise ValueError("Team members must be a list")
    for index, member in enumerate(members, 1):
        for field in ("name", "role", "email", "phone"):
            if not isinstance(member, dict) or not str(member.get(field, "")).strip():
                raise ValueError(f"Team member {index} is missing {field}")
    # Keep the lead partner first with the agreed contact details, including
    # when an intake lists the lead partner later or contains outdated details.
    members = [DEFAULT_LEAD_PARTNER, *[
        member for member in members
        if " ".join(member["name"].split()).casefold() != DEFAULT_LEAD_PARTNER["name"].casefold()
        and member["email"].strip().casefold() != DEFAULT_LEAD_PARTNER["email"].casefold()
    ]]
    labels = labels_by_language[language]
    document = Document(template)
    body_prototype = next((p for p in document.paragraphs if f"[{labels['entity']}]" in p.text), None)
    if body_prototype is None:
        raise ValueError(f"Template is missing entity placeholder: [{labels['entity']}]")
    scope = _find_table(document, labels["scope"])
    team = _find_table(document, labels["team"])
    override_number = str(data.get("sow_number") or "").strip()
    number = validate_sow_number(override_number) if override_number else generate_sow_number(data["company"])
    replacements = {
        f"[{labels['entity']}]": data["company"].strip(),
        f"[{labels['contact']}]": data["signee_name"].strip(),
        f"[{labels['number']}]": number,
    }
    paragraphs = list(document.paragraphs) + [
        p for t in document.tables for row in t.rows for c in row.cells for p in c.paragraphs]
    for marker in replacements:
        if not any(marker in p.text for p in paragraphs):
            raise ValueError(f"Template is missing required placeholder: {marker}")
    for paragraph in paragraphs:
        if f"[{labels['contact']}]" in paragraph.text:
            _replace(paragraph, labels["honorific"], "")
        for marker, value in replacements.items():
            if marker in paragraph.text:
                _replace(paragraph, marker, value)
        if "\u200b" in paragraph.text:
            _replace(paragraph, "\u200b", "")
    description_label = "Omschrijving" if language == "NL" else "Description"
    if description_label not in [" ".join(cell.text.split()) for cell in scope.rows[0].cells]:
        raise ValueError(f"Template is missing Description column: {description_label}")
    headers = [" ".join(cell.text.split()) for cell in scope.rows[0].cells]
    for header in headers:
        if header not in {"#", labels["scope"], description_label} and not header.lower().startswith(("fee", "vergoeding")):
            raise ValueError(f"Unmapped scope table column: {header}")
    from app.services.deterministic_scope import build_scope_rows
    services = build_scope_rows(data, fee_required=any(
        header.lower().startswith(("fee", "vergoeding")) for header in headers), fee_text=fee_text)
    rows = []
    for index, service in enumerate(services, 1):
        values = {"#": str(index), labels["scope"]: service["deliverable"],
                  description_label: service["description"]}
        rows.append([values.get(header, service["fee"]) for header in headers])
    _fill_rows(scope, rows)
    # Phone numbers always render as "+31 6 1234 5678".
    _fill_rows(team, [[format_phone_number(member[key]) if key == "phone" else member[key]
                       for key in ("name", "role", "email", "phone")] for member in members])
    text = "\n".join(p.text for p in document.paragraphs)
    text += "\n".join(c.text for t in document.tables for row in t.rows for c in row.cells)
    if any(marker in text for marker in replacements):
        raise ValueError("Unresolved template input placeholder")
    xml = etree.tostring(document._element, encoding="UTF-8", xml_declaration=True, standalone=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    # Keep every other package part byte-identical: original EMF/SVG/PNG artwork,
    # headers/footers, relationships, styles, numbering, page settings and metadata.
    with ZipFile(template) as source, ZipFile(output, "w") as target:
        for part in source.infolist():
            target.writestr(part, xml if part.filename == "word/document.xml" else source.read(part.filename))
    return output
