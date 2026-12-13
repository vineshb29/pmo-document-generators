"""Render approved 2026 IFA Statements of Work from reviewed intake data."""

import copy
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List

import pdfplumber
from docx import Document
from docx.text.paragraph import Paragraph
from num2words import num2words

from app.services.ifa_intake import LEAD_FIRM_QUESTION, parse_ifa_intake_fields
from app.services.intake_pdf import read_intake_fields


TEMPLATE_PATH = (
    Path(__file__).resolve().parents[2]
    / "IFA SOW Templates"
    / "ifa_sow_master.docx"
)
EXAMPLE_VALUES = ("Client Company E", "German Compliance Review")


def separate_inline_numbered_items(text: str) -> list[str]:
    """Split semicolon-separated consecutive '1)...; 2)...' items."""
    items = re.split(r";\s*(?=\d{1,2}\))", text)
    markers = [re.match(r"^(\d{1,2})\)\s*(?=\S)", item) for item in items]
    if not markers[0]:
        return [text]
    numbers = [int(marker[1]) for marker in markers if marker]
    if len(numbers) != len(items) or numbers != list(range(numbers[0], numbers[0] + len(items))):
        items = [text]
    return [re.sub(r"^(\d{1,2}\))\s*", r"\1 ", item.strip()) for item in items]


def read_ifa_registration(pdf_path: str | Path) -> Dict[str, Any]:
    """Read complete labelled answers and repeated scopes, including blank fees."""
    with pdfplumber.open(pdf_path) as pdf:
        intake = read_intake_fields(pdf, "ifa")
        if intake is None:
            fields, services = _read_ifa_export(pdf)
        else:
            fields, services = parse_ifa_intake_fields(intake)
    from app.services.word_sow import description_paragraphs
    for service in services:
        lines = [item for line in service["clarification"].splitlines()
                 for item in separate_inline_numbered_items(line.strip())]
        service["approaches"] = description_paragraphs("\n".join(lines), split_inline_items=False)
    return {"fields": fields, "services": services}


def _read_ifa_export(pdf: pdfplumber.PDF) -> tuple[dict[str, str], list[dict]]:
    labels = (
        "Name of the Requestor", "Your E-mail", "Engagement Manager/ Director",
        "Type of SoWs", "Entity Name Tax", "Entity Name BC",
        "Name of the Company-office (Engagement Firm)",
        "Full name of Signee from engaging Company office",
        "E-mail Signee from engaging Company office", "Phone Nr. Signee",
        "When did we have the conversation?",
        "Date of Inter Firm Services Agreement with the engaging Company Office",
        "Project Name", "Scope of work", "Scope Name", "Fee in EUR",
        "Clarification of Scope", "Project Deadline (if unknown, leave blank)",
        "For which company is the proposal?", "Address of client", LEAD_FIRM_QUESTION,
    )
    lookup = {" ".join(label.lower().split()): label for label in labels}
    for ending in ("", ":"):
        lookup[LEAD_FIRM_QUESTION.casefold().rstrip("?") + ending] = LEAD_FIRM_QUESTION
    fields, services = {}, []
    active, answer = None, []

    def flush():
        if active is None:
            return
        value = "\n".join(answer).strip()
        if active == "Scope Name":
            services.append({"title": value, "clarification": "", "fee": ""})
        elif active in {"Fee in EUR", "Clarification of Scope"}:
            if not services:
                raise ValueError(f"IFA {active} appears before Scope Name")
            services[-1]["fee" if active == "Fee in EUR" else "clarification"] = value
        elif active != "Scope of work":
            if active in fields and fields[active] != value:
                raise ValueError(f"Conflicting IFA form answers: {active}")
            fields[active] = value
        answer.clear()

    for page_number, page in enumerate(pdf.pages, 1):
        lines = (page.extract_text() or "").splitlines()
        # Form page numbers sit at the page edges. Never remove numeric
        # answers from the middle of a page (a fee can be just digits).
        while lines and lines[0].strip() == str(page_number):
            lines.pop(0)
        while lines and lines[-1].strip() == str(page_number):
            lines.pop()
        for line in lines:
            if line.strip().startswith("©"):
                continue
            label = lookup.get(" ".join(line.lower().split()))
            if label:
                flush()
                active = label
            else:
                answer.append(line)
    flush()
    return fields, services


def parse_ifa_input_pdf(pdf_path: str) -> Dict[str, Any]:
    """Extract the original intake fields and provide safe editable defaults."""
    registration = read_ifa_registration(pdf_path)

    def field(label: str, default: str = "") -> str:
        return registration["fields"].get(label) or default

    sow_type = field("Type of SoWs")
    lead_firm = (
        "Company Consulting B.V."
        if sow_type == "Business Consulting Services"
        else "Company Tax Advisory B.V."
    )
    issue_date = datetime.now().strftime("%d %B %Y")
    lead_manager_name = field("Engagement Manager/ Director")
    engagement_partner_name = field("Full name of Signee from engaging Company office")
    scopes = registration["services"]

    return {
        "issue_date": issue_date,
        "agreement_date": field("Date of Inter Firm Services Agreement with the engaging Company Office"),
        "lead_firm_name": lead_firm,
        # Older intake PDFs only contain the engagement manager.  Use it as
        # an editable staffing/signature default rather than blocking output.
        "lead_partner_name": lead_manager_name,
        "lead_partner_title": "Partner",
        "lead_manager_name": lead_manager_name,
        "engagement_firm_name": field("Name of the Company-office (Engagement Firm)"),
        "engagement_partner_name": engagement_partner_name,
        "engagement_partner_title": "Partner",
        "principal_client": field("For which company is the proposal?"),
        "principal_client_address": field("Address of client"),
        "country_client": "Not applicable",
        "ubo_details": "Not applicable",
        "project_name": field("Project Name"),
        "project_deadline": field("Project Deadline (if unknown, leave blank)", "To be determined"),
        "services": scopes or [{"title": "", "approaches": []}],
        "fee_model": "fixed",
        "total_fee": "0",
        "office_cost_note": "",
        "payment_terms": "Invoices will be rendered monthly with payment to be made within thirty (30) days of delivery of an undisputed invoice.",
        "additional_services_cap": "0",
        "lead_signature_name": lead_manager_name,
        "lead_signature_title": "Partner",
        "lead_signature_date": issue_date,
        "engagement_signature_name": engagement_partner_name,
        "engagement_signature_title": "Partner",
        "engagement_signature_date": issue_date,
        "requestor": field("Name of the Requestor"),
        "email": field("Your E-mail"),
        "signee_email": field("E-mail Signee from engaging Company office"),
        "signee_phone": field("Phone Nr. Signee"),
        "sow_type": sow_type,
    }


def format_date_long(date_str: str) -> str:
    for pattern in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(date_str, pattern).strftime("%d %B %Y")
        except ValueError:
            pass
    return date_str


def _parse_amount(value: Any) -> float:
    text = str(value).strip().replace("€", "").replace("EUR", "").replace(" ", "")
    if text.count(",") == 1 and text.count(".") >= 1 and text.rfind(",") > text.rfind("."):
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", "")
    try:
        return float(text)
    except ValueError as error:
        raise ValueError("total_fee must be a valid amount") from error


def _fee_clause(data: Dict[str, Any]) -> str:
    if data["fee_model"] == "hourly":
        return "the associated hourly rate"
    amount = _parse_amount(data["total_fee"])
    words = num2words(int(amount), lang="en").replace(",", "") + " euros"
    note = str(data.get("office_cost_note", "")).strip()
    return f"{words} ({note})" if note else words


def _all_paragraphs(document: Document) -> Iterable[Paragraph]:
    yield from document.paragraphs
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs
                for nested in cell.tables:
                    for nested_row in nested.rows:
                        for nested_cell in nested_row.cells:
                            yield from nested_cell.paragraphs
    for section in document.sections:
        yield from section.header.paragraphs
        yield from section.footer.paragraphs


def _replace_marker(paragraph: Paragraph, marker: str, value: str) -> bool:
    """Replace one marker without rebuilding unrelated Word runs."""
    text = paragraph.text
    if marker not in text:
        return False
    start, end = text.index(marker), text.index(marker) + len(marker)
    cursor = 0
    runs = paragraph.runs
    start_index = end_index = None
    start_offset = end_offset = 0
    for index, run in enumerate(runs):
        next_cursor = cursor + len(run.text)
        if start_index is None and start < next_cursor:
            start_index, start_offset = index, start - cursor
        if end <= next_cursor:
            end_index, end_offset = index, end - cursor
            break
        cursor = next_cursor
    if start_index is None or end_index is None:
        raise ValueError(f"Could not locate {marker} in Word runs")
    if start_index == end_index:
        run = runs[start_index]
        run.text = run.text[:start_offset] + value + run.text[end_offset:]
        return True
    runs[start_index].text = runs[start_index].text[:start_offset] + value
    for run in runs[start_index + 1:end_index]:
        run.text = ""
    runs[end_index].text = runs[end_index].text[end_offset:]
    return True


def _render_services(document: Document, services: List[Dict[str, Any]]) -> None:
    title_template = next((paragraph for paragraph in document.paragraphs if "{{SERVICE_TITLE}}" in paragraph.text), None)
    approach_template = next((paragraph for paragraph in document.paragraphs if "{{SERVICE_APPROACH}}" in paragraph.text), None)
    if title_template is None or approach_template is None:
        raise ValueError("Master template is missing the service block markers")
    parent = title_template._element.getparent()
    anchor = title_template._element
    title_prototype = copy.deepcopy(title_template._element)
    approach_prototype = copy.deepcopy(approach_template._element)
    for service in services:
        title = str(service.get("title", "")).strip()
        if not title:
            raise ValueError("services must contain a title")
        title_element = copy.deepcopy(title_prototype)
        anchor.addnext(title_element)
        anchor = title_element
        _replace_marker(Paragraph(title_element, document._body), "{{SERVICE_TITLE}}", title)
        for approach in service.get("approaches", []):
            approach_text = str(approach).strip()
            if not approach_text:
                continue
            approach_element = copy.deepcopy(approach_prototype)
            anchor.addnext(approach_element)
            anchor = approach_element
            _replace_marker(Paragraph(approach_element, document._body), "{{SERVICE_APPROACH}}", approach_text)
    parent.remove(title_template._element)
    approach_template._element.getparent().remove(approach_template._element)


def _validate_data(data: Dict[str, Any]) -> None:
    required = (
        "issue_date", "agreement_date", "lead_firm_name", "lead_partner_name", "lead_manager_name",
        "engagement_firm_name", "engagement_partner_name", "principal_client", "principal_client_address",
        "project_name", "project_deadline", "fee_model", "total_fee", "payment_terms",
        "lead_signature_name", "lead_signature_date", "engagement_signature_name", "engagement_signature_date",
    )
    missing = [field for field in required if not str(data.get(field, "")).strip()]
    if missing:
        raise ValueError(f"Missing required IFA SOW fields: {', '.join(missing)}")
    if data["fee_model"] not in {"fixed", "hourly"}:
        raise ValueError("fee_model must be 'fixed' or 'hourly'")
    if not isinstance(data.get("services"), list) or not data["services"]:
        raise ValueError("services must contain at least one service")
    if data["fee_model"] == "fixed":
        _parse_amount(data["total_fee"])
    _parse_amount(data.get("additional_services_cap", "0"))


def generate_ifa_sow_from_data(data: Dict[str, Any], output_path: Path | str) -> Path:
    """Generate a completed IFA SOW from reviewed data and the approved master."""
    _validate_data(data)
    if not TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"IFA SOW master template not found: {TEMPLATE_PATH}")
    document = Document(TEMPLATE_PATH)
    _render_services(document, data["services"])
    replacements = {
        "{{ISSUE_DATE}}": format_date_long(str(data["issue_date"])),
        "{{AGREEMENT_DATE}}": format_date_long(str(data["agreement_date"])),
        "{{LEAD_FIRM_NAME}}": str(data["lead_firm_name"]),
        "{{LEAD_PARTNER_NAME}}": str(data["lead_partner_name"]),
        "{{LEAD_MANAGER_NAME}}": str(data["lead_manager_name"]),
        "{{ENGAGEMENT_FIRM_NAME}}": str(data["engagement_firm_name"]),
        "{{ENGAGEMENT_PARTNER_NAME}}": str(data["engagement_partner_name"]),
        "{{PRINCIPAL_CLIENT}}": str(data["principal_client"]),
        "{{PRINCIPAL_CLIENT_ADDRESS}}": str(data["principal_client_address"]),
        "{{COUNTRY_CLIENT}}": str(data.get("country_client") or "Not applicable"),
        "{{UBO_DETAILS}}": str(data.get("ubo_details") or "Not applicable"),
        "{{PROJECT_NAME}}": str(data["project_name"]),
        "{{PROJECT_DEADLINE}}": str(data["project_deadline"]),
        "{{FEE_CLAUSE}}": _fee_clause(data),
        "{{PAYMENT_TERMS}}": str(data["payment_terms"]),
        "{{ADDITIONAL_SERVICES_CAP}}": f"{_parse_amount(data.get('additional_services_cap', '0')):,.0f}",
        "{{LEAD_SIGNATURE_NAME}}": str(data["lead_signature_name"]),
        "{{LEAD_SIGNATURE_TITLE}}": str(data.get("lead_signature_title") or "Partner"),
        "{{LEAD_SIGNATURE_DATE}}": format_date_long(str(data["lead_signature_date"])),
        "{{ENGAGEMENT_SIGNATURE_NAME}}": str(data["engagement_signature_name"]),
        "{{ENGAGEMENT_SIGNATURE_TITLE}}": str(data.get("engagement_signature_title") or "Partner"),
        "{{ENGAGEMENT_SIGNATURE_DATE}}": format_date_long(str(data["engagement_signature_date"])),
    }
    for paragraph in _all_paragraphs(document):
        for marker, value in replacements.items():
            while _replace_marker(paragraph, marker, value):
                pass
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    document.save(output)
    rendered_text = "\n".join(paragraph.text for paragraph in _all_paragraphs(Document(output)))
    if "{{" in rendered_text:
        raise ValueError("Generated IFA SOW contains unresolved template markers")
    if any(value in rendered_text for value in EXAMPLE_VALUES):
        raise ValueError("Generated IFA SOW contains example data")
    return output


def generate_ifa_sow(input_pdf_path: str, output_dir: str | None = None) -> str:
    data = parse_ifa_input_pdf(input_pdf_path)
    output_dir = output_dir or str(Path(input_pdf_path).parent)
    filename = f"COMPANY ADVISORY - IFA SOW - {data['principal_client'] or 'Generated'} - {datetime.now():%Y%m%d}.docx"
    return str(generate_ifa_sow_from_data(data, Path(output_dir) / re.sub(r'[<>:"/\\|?*]', "_", filename)))
