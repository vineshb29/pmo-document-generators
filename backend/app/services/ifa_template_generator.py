"""Map current IFA intake to the supplied Word reference, without legacy files/AI."""
import copy
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from lxml import etree
from num2words import num2words

from app.services.ifa_sow_generator import (
    read_ifa_registration, _all_paragraphs, _replace_marker, _render_services,
    separate_inline_numbered_items,
)
from app.services.word_sow import DEFAULT_LEAD_PARTNER, parse_eur

TEMPLATE_PATH = (Path(__file__).resolve().parents[2] / "IFA SOW Templates" /
                 "ifa_sow_output.docx")
DEFAULT_ADDITIONAL_SERVICES_CAP = "€10,000"

# COMPANY ADVISORY is always the Engagement Firm; its entity defaults to the Tax entity.
NL_ENGAGEMENT_FIRM = "Company Tax Advisory B.V."
# The lead partner signs for COMPANY ADVISORY on every IFA SOW. Title mirrors the supplied reference.
NL_SIGNEE_NAME = DEFAULT_LEAD_PARTNER["name"]
NL_SIGNEE_TITLE = "Partner"
_NAME_PARTICLES = {"van", "den", "der", "de", "het", "ten", "ter", "te", "von", "la", "le"}


def _format_ifa_date(value: str) -> str:
    """'2026-12-02' / '02-12-2026' -> 'December 2, 2026', the style of the IFA template."""
    for pattern in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            parsed = datetime.strptime(value.strip(), pattern)
        except ValueError:
            continue
        return f"{parsed:%B} {parsed.day}, {parsed.year}"
    return value


NO_DEADLINE = "The deadlines of this project are to be determined"
_LEGAL_SUFFIX = (r"(?:Pty\.? Ltd\.?|Ltd\.?|Limited|B\.?V\.?|N\.?V\.?|Inc\.?|LLC|LLP|GmbH|AG|S\.?A\.?"
                 r"|SRL|S\.?R\.?L\.?|PLC|Corp\.?|Co\.?)")


def split_project_name(project_name: str) -> tuple[str, str]:
    """(project, client) from the form's Project Name.

    "PERR (...) for: Client Company Q Pty Ltd" -> ("PERR (...)", "Client Company Q Pty Ltd")
    "Client Company R Inc." -> ("", "Client Company R Inc.")   (a bare company name)
    "Support for VAT filings" -> ("Support for VAT filings", "")
    """
    text = (project_name or "").strip()
    match = (re.search(r"^(.*?)\s*\bfor\s*:\s*(.+)$", text, re.I)
             or re.search(rf"^(.*?)\s+for\s+(.+?\b{_LEGAL_SUFFIX})\s*$", text, re.I))
    if match:
        return match.group(1).strip(" -–,"), match.group(2).strip()
    if re.search(rf"\b{_LEGAL_SUFFIX}\s*$", text):
        return "", text
    return text, ""


def _is_nl(firm: str) -> bool:
    return "company advisory" in (firm or "").lower()


def _initials(name: str) -> str:
    """Up to three initials of a person's name, e.g. Staff Member -> SM."""
    tokens = [t for t in re.split(r"[\s\-]+", name or "") if t[:1].isalpha()]
    significant = [t for t in tokens if t.lower() not in _NAME_PARTICLES] or tokens
    return "".join(t[0] for t in significant[:3]).upper()


def _sow_type_label(answers: dict) -> str:
    kind = (answers.get("Type of SoWs") or "").lower()
    if "business" in kind or "consult" in kind or kind.strip() == "bc":
        return "BC"
    return "Tax"


def fee_clause_from_services(services: list) -> str:
    """'nine thousand euros (9,000 EUR)' from the scope fees, or '' if not derivable."""
    total = Decimal(0)
    for service in services:
        try:
            total += parse_eur(service.get("fee") or "")
        except ValueError:
            return ""  # A blank or rate-based scope prevents a fixed total.
    if total <= 0:
        return ""
    whole = int(total)
    cents = int((total - whole) * 100)
    words = num2words(whole, lang="en").replace(",", "") + (" euro" if whole == 1 else " euros")
    if cents:
        words += f" and {num2words(cents, lang='en')}" + (" cent" if cents == 1 else " cents")
        return f"{words} ({total:,.2f} EUR)"
    return f"{words} ({whole:,} EUR)"


OFFICE_LABEL = "Name of the Company-office (Engagement Firm)"


def _lead_firm_answer(answers: dict) -> tuple[str, str] | None:
    """The form's 'Which firm is the Lead Firm?' style question, if present."""
    for label, value in answers.items():
        if "lead firm" in label.lower() and value.strip():
            return label, value.strip()
    return None


def _answer_means_nl(value: str) -> bool:
    text = value.lower()
    return (_is_nl(text) or re.search(r"\bcompany\s*nl\b", text) is not None
            or text in {"nl", "netherlands", "yes", "ja"})


def map_ifa_registration(input_pdf: str | Path, *, overrides: dict | None = None,
                         issue_date: str | None = None, nl_is_lead: bool | None = None) -> dict:
    registration = read_ifa_registration(input_pdf)
    answers = registration["fields"]
    # The form's Company office is always the *other* firm. Who leads comes from (in order):
    # the explicit nl_is_lead switch, a "Lead Firm" form question, else the other office leads.
    office = answers.get(OFFICE_LABEL, "").strip()
    lead_answer = _lead_firm_answer(answers)
    if nl_is_lead is not None:
        lead_source = "COMPANY ADVISORY lead firm switch"
    elif lead_answer:
        nl_is_lead, lead_source = _answer_means_nl(lead_answer[1]), lead_answer[0]
    else:
        # Legacy input: COMPANY ADVISORY typed as the office means NL leads and the other firm is unknown.
        nl_is_lead, lead_source = _is_nl(office), OFFICE_LABEL
    nl_label = "Entity Name Tax" if answers.get("Entity Name Tax") else "Entity Name BC"
    nl_entity = answers.get(nl_label, "").strip() or NL_ENGAGEMENT_FIRM
    other_firm = "" if _is_nl(office) else office
    lead_firm, engagement_firm = (nl_entity, other_firm) if nl_is_lead else (other_firm, nl_entity)
    sources = {
        "agreement_date": "Date of Inter Firm Services Agreement with the engaging Company Office",
        "lead_firm_name": f"{nl_label} ({lead_source})" if nl_is_lead else OFFICE_LABEL,
        "engagement_firm_name": OFFICE_LABEL if nl_is_lead else nl_label,
        "principal_client": "For which company is the proposal?",
        "principal_client_address": "Address of client", "project_name": "Project Name",
        "project_deadline": "Project Deadline (if unknown, leave blank)",
        "lead_manager_name": "Engagement Manager/ Director",
        "requestor": "Name of the Requestor",
    }
    fields = {key: answers.get(label, "") for key, label in sources.items()}
    fields["lead_firm_name"], fields["engagement_firm_name"] = lead_firm, engagement_firm
    if not fields["principal_client"].strip():
        # The form has no client question: Project Name holds "<project> for: <Client>"
        # or just the client (as in the reference SOW).
        project, client = split_project_name(fields["project_name"])
        if client:
            fields["principal_client"], sources["principal_client"] = client, "Project Name (client part)"
            titles = "; ".join(s["title"] for s in registration["services"] if s.get("title"))
            fields["project_name"] = project or titles or fields["project_name"]
            sources["project_name"] = ("Project Name (project part)" if project
                                       else "Scope Names (Project Name holds the client)")
    if not fields["project_deadline"].strip():
        fields["project_deadline"] = NO_DEADLINE
        sources["project_deadline"] = "blank on form: to be determined"
    if not answers.get(nl_label):
        key = "lead_firm_name" if nl_is_lead else "engagement_firm_name"
        sources[key] = "default COMPANY ADVISORY entity"
    signee = answers.get("Full name of Signee from engaging Company office", "")
    lead_is_nl = nl_is_lead
    # The lead partner is always the COMPANY ADVISORY partner and signee; the form signee is the other firm's.
    lead_person = NL_SIGNEE_NAME if lead_is_nl else signee
    engagement_person = signee if lead_is_nl else NL_SIGNEE_NAME
    today = datetime.now().strftime("%Y-%m-%d")
    fields.update({"issue_date": issue_date or today,
                   "lead_partner_name": lead_person, "engagement_partner_name": engagement_person,
                   "lead_signature_name": lead_person, "engagement_signature_name": engagement_person,
                   "lead_signature_title": NL_SIGNEE_TITLE,
                   "engagement_signature_title": NL_SIGNEE_TITLE,
                   "lead_signature_date": issue_date or today,
                   "engagement_signature_date": issue_date or today,
                   "country_client": "", "ubo_details": "",
                   "additional_services_cap": DEFAULT_ADDITIONAL_SERVICES_CAP,
                   "fee_clause": fee_clause_from_services(registration["services"]),
                   "file_initials": _initials(answers.get("Engagement Manager/ Director", "")
                                              or answers.get("Name of the Requestor", "")),
                   "sow_type_label": _sow_type_label(answers),
                   "client_subcontractor_claims": "", "client_subcontractor_liability": "",
                   "client_liability_limit": "", "third_party_beneficiaries": ""})
    sources.update({
        "issue_date": "explicit issue date" if issue_date else "generation date",
        "lead_signature_date": "generation date", "engagement_signature_date": "generation date",
        "lead_partner_name": "COMPANY ADVISORY signee" if lead_is_nl else "Full name of Signee from engaging Company office",
        "engagement_partner_name": "Full name of Signee from engaging Company office" if lead_is_nl else "COMPANY ADVISORY signee",
        "file_initials": "Engagement Manager/ Director initials (fallback: Requestor)",
        "fee_clause": "sum of scope fees" if fields["fee_clause"] else None,
        "additional_services_cap": "standard Section G cap",
    })
    overrides = overrides or {}
    unknown = set(overrides) - set(fields)
    if unknown:
        raise ValueError("Unknown IFA override fields: " + ", ".join(sorted(unknown)))
    for key, value in overrides.items():
        if not isinstance(value, str):
            raise ValueError(f"IFA override {key} must be text")
        fields[key] = value.strip()
        sources[key] = "explicit override"
    if not fields["additional_services_cap"]:
        fields["additional_services_cap"] = DEFAULT_ADDITIONAL_SERVICES_CAP
        sources["additional_services_cap"] = "standard Section G cap"
    services = registration["services"]
    if not services or any(not service["title"] or not service["clarification"] for service in services):
        raise ValueError("Each IFA scope requires Scope Name and Clarification of Scope")
    # No fixed zero fee, guessed partner titles, signed dates or inferred client.
    missing = [key for key, value in fields.items() if not value.strip()]
    return {"input": str(input_pdf), "template": str(TEMPLATE_PATH), "fields": fields,
            "field_sources": sources, "registration_fields": answers, "services": services,
            "unresolved_fields": missing,
            "warnings": [
                "Draft only: unmatched or blank input fields render as Not applicable.",
                "Project Name is not automatically treated as Principal Client.",
                "Blank service fees remain blank; hourly and per-quarter rates remain in the scope text.",
                "The submitted Engagement Manager is shown under the office named in the form.",
                "The agreement party the parent entity is replaced by the COMPANY ADVISORY Engagement Firm entity; standard payment/legal terms are retained from the supplied reference; confirm their applicability.",
                "Issue and signature dates are the generation date; Staff Member is the COMPANY ADVISORY partner and signee.",
            ] + ([f"COMPANY ADVISORY is the Lead Firm but '{OFFICE_LABEL}' names COMPANY ADVISORY, not the other Company office; "
                  "the Engagement Firm is left blank. Enter the other Company office in that field."]
                 if nl_is_lead and not other_firm else [])}


def _paragraph(document, prefix: str):
    matches = [p for p in document.paragraphs if p.text.startswith(prefix)]
    if len(matches) != 1:
        raise ValueError(f"IFA template paragraph missing or ambiguous: {prefix}")
    return matches[0]


def _replace(paragraph, old: str, new: str, *, once: bool = False):
    if old not in paragraph.text:
        raise ValueError(f"IFA reference mapping no longer matches: {old}")
    while _replace_marker(paragraph, old, new):
        if once:
            break


def _suffix(document, prefix: str, marker: str):
    p = _paragraph(document, prefix)
    value = p.text[len(prefix):].strip()
    if not value:
        raise ValueError(f"IFA reference has no value after {prefix}")
    _replace(p, value, marker)


def _prepare_template(document, *, lead_is_nl: bool = False):
    """Convert this reference's case values to the existing renderer's markers."""
    reference_values = []
    opening = _paragraph(document, "This Statement of Work, dated ")
    dates = re.search(r"dated (.+?) is issued pursuant to the Inter Firm Services Agreement dated as of (.+?) between ", opening.text)
    firms = re.search(r"between (.+?) and (.+?), on behalf of themselves", opening.text)
    lead = re.search(r"the Lead Firm shall mean (.+?) and the Engagement Firm shall mean ", opening.text)
    if not dates or not firms or not lead:
        raise ValueError("IFA reference opening no longer matches the agreement/date fields")
    for value, marker in [(dates[1], "{{ISSUE_DATE}}"), (dates[2], "{{AGREEMENT_DATE}}")]:
        _replace(opening, value, marker, once=True)
    # The reference names the agreement party as the Holding and puts the firms
    # in swapped roles: COMPANY ADVISORY is the Engagement Firm, the form's office the Lead Firm.
    reference_values.extend([firms[1], firms[2]])
    # Replace each firm name on its own so only the (bold) names change and the plain
    # connecting words keep their formatting. First occurrences are the "between" clause,
    # the remaining ones the "Lead Firm shall mean X and the Engagement Firm shall mean Y" sentence.
    _replace(opening, firms[1], "{{ENGAGEMENT_FIRM_NAME}}", once=True)
    _replace(opening, firms[2], "{{LEAD_FIRM_NAME}}", once=True)
    _replace(opening, lead[1], "{{LEAD_FIRM_NAME}}", once=True)
    _replace(opening, firms[2] + ".", "{{ENDING_ENGAGEMENT_FIRM_NAME}}", once=True)
    for prefix, marker in [
        ("Name and Address of Principal Client:", "{{PRINCIPAL_CLIENT_DETAILS}}"),
        ("Name and Address of Country Client (if applicable):", "{{COUNTRY_CLIENT}}"),
        ("Names and addresses of ultimate beneficial owners", "{{UBO_DETAILS}}"),
        ("Project Name:", "{{PROJECT_NAME}}"),
        ("Due dates and deadlines:", "{{PROJECT_DEADLINE}}"),
        ("Country Engagement Partner:", "{{LEAD_PARTNER_NAME}}"),
        ("Name of Country Engagement Partner:", "{{ENGAGEMENT_PARTNER_NAME}}"),
    ]:
        p = _paragraph(document, prefix)
        if prefix.startswith(("Name and Address", "Names and addresses")):
            # Long client/address text must not be justified-stretched.
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        if prefix == "Names and addresses of ultimate beneficial owners":
            prefix = p.text.split(":", 1)[0] + ":"
        value = p.text[len(prefix):].strip()
        if value != "Not applicable":
            reference_values.append(value)
        _suffix(document, prefix, marker)
    lead_block = _paragraph(document, "Country Engagement Partner:")
    engagement_block = _paragraph(document, "Name of Country Engagement Partner:")
    _replace(lead_block, "Country Engagement Partner:", "Country Lead Partner:")
    _replace(engagement_block, "Name of Country Engagement Partner:", "Country Engagement Partner:")
    manager = _paragraph(document, "Engagement Manager:")
    _suffix(document, "Engagement Manager:", "{{LEAD_MANAGER_NAME}}")
    for paragraph in document.paragraphs:
        if paragraph.text.strip() in {"Staffing Requirements", "Lead Firm", "Engagement Firm"}:
            paragraph.paragraph_format.keep_with_next = True
    manager_block = engagement_block if lead_is_nl else lead_block
    manager_block.paragraph_format.keep_with_next = True
    if not lead_is_nl:
        lead_block._p.addnext(manager._p)
        # The two firm blocks now have separate, unnumbered entries.
        for paragraph in (manager, engagement_block):
            props = paragraph._p.get_or_add_pPr()
            if props.numPr is not None:
                props.remove(props.numPr)
            paragraph.paragraph_format.left_indent = lead_block.paragraph_format.left_indent
    # Feedback 12: no page break after the Engagement Firm information.
    for br in document.element.body.xpath('.//w:p[w:r/w:br[@w:type="page"]]'):
        br.getparent().remove(br)
    services_heading = _paragraph(document, "Services, Scope of Work and Approach:")
    deadline = _paragraph(document, "Due dates and deadlines:")
    block, cursor = [], services_heading._p.getnext()
    while cursor is not None and cursor is not deadline._p:
        if cursor.tag != "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p":
            raise ValueError("IFA reference service block contains unsupported non-paragraph content")
        block.append(cursor)
        cursor = cursor.getnext()
    populated = [p for p in block if Paragraph(p, document._body).text.strip()]
    if cursor is None or not populated:
        raise ValueError("IFA reference is missing its scope paragraph prototype")
    title = populated[0]
    reference_values.extend(Paragraph(p, document._body).text for p in populated)
    for element in block:
        if element is not title:
            element.getparent().remove(element)
    title_p = Paragraph(title, document._body)
    approach = copy.deepcopy(title)
    title.addnext(approach)
    approach_p = Paragraph(approach, document._body)
    _replace(approach_p, approach_p.text, "{{SERVICE_APPROACH}}")
    _replace(title_p, title_p.text, "{{SERVICE_TITLE}}")
    for numbering in title.xpath("./w:pPr/w:numPr"):
        numbering.getparent().remove(numbering)
    for run in title_p.runs:
        run.bold = True
    fee_paragraph = _paragraph(document, "As a result, in consideration")
    if "the sum as described above" in fee_paragraph.text:
        _replace(fee_paragraph, "the sum as described above", "{{FEE_SUM}}")
    else:
        fee = re.search(r"the sum of (.+?), upon satisfactory completion", fee_paragraph.text)
        if not fee:
            raise ValueError("IFA reference fee clause no longer matches its expected structure")
        _replace(fee_paragraph, f"the sum of {fee[1]}", "{{FEE_SUM}}")
    # Preserve the new 'sum as described above' clause verbatim: its rates are
    # populated in the scope above and it contains no aggregate fee field.
    additional = _paragraph(document, "Additional services will be")
    cap = re.search(r"where the fees for such services do not exceed (.+?), and such services", additional.text)
    if not cap:
        raise ValueError("IFA reference additional-services cap is missing")
    _replace(additional, cap[1], "{{ADDITIONAL_SERVICES_CAP}}")
    for prefix, old, marker in [
        ("Does the Principal Client Agreement include a provision limiting the ability", "Yes", "{{CLIENT_SUBCONTRACTOR_CLAIMS}}"),
        ("Does the Principal Client Agreement include a provision limiting liability", "Yes", "{{CLIENT_SUBCONTRACTOR_LIABILITY}}"),
        ("If YES to ii. above", "One time the total amount of the fees paid or payable", "{{CLIENT_LIABILITY_LIMIT}}"),
        ("If YES to either of i. or ii.", "Yes", "{{THIRD_PARTY_BENEFICIARIES}}"),
    ]:
        _replace(_paragraph(document, prefix), old, marker)
    if len(document.tables) != 1 or len(document.tables[0].rows) != 7:
        raise ValueError("IFA reference signature table has changed")
    table = document.tables[0]
    # Left column: Lead Firm (the form's office); right column: COMPANY ADVISORY Engagement Firm.
    for column, side in [(0, "LEAD"), (1, "ENGAGEMENT")]:
        for row, new in [(0, "{{" + side + "_FIRM_NAME}}"), (4, "Name: {{" + side + "_SIGNATURE_NAME}}"),
                         (5, "Title: {{" + side + "_SIGNATURE_TITLE}}"),
                         (6, "Date: {{" + side + "_SIGNATURE_DATE}}")]:
            p = table.cell(row, column).paragraphs[0]
            _replace(p, p.text, new)
    return reference_values


_NUMBERED = re.compile(r"^\d{1,2}[).]\s")


def _keep_numbered_items(document, services: list) -> None:
    """Numbered scope items keep their own numbers instead of getting a bullet on top."""
    numbered = {text for service in services for text in service["approaches"] if _NUMBERED.match(text)}
    for paragraph in document.paragraphs:
        if paragraph.text not in numbered:
            continue
        pPr = paragraph._p.get_or_add_pPr()
        for numPr in pPr.findall(qn("w:numPr")):
            pPr.remove(numPr)
        paragraph.paragraph_format.left_indent = 685800  # 0.75 inch: number sits where bullets do
        paragraph.paragraph_format.first_line_indent = -228600  # hanging 0.25 inch


def _add_fee_lines(document, services: list) -> None:
    """Section D: one 'Fee in EUR' line per scope, directly after the fee sentence."""
    template = _paragraph(document, "Ad-hoc tax advisory work")
    anchor = _paragraph(document, "As a result, in consideration")._p
    for service in services:
        fee = (service.get("fee") or "").strip()
        if not fee:
            continue
        line = copy.deepcopy(template._p)
        anchor.addnext(line)
        anchor = line
        paragraph = Paragraph(line, document._body)
        paragraph.runs[0].text = f"Fee in EUR for {service['title']}: {fee}"
        for extra in paragraph.runs[1:]:
            extra.text = ""


def generate_ifa_template(mapping: dict, output_path: str | Path, *, strict: bool = False) -> Path:
    output = Path(output_path)
    if output.suffix.lower() != ".docx":
        raise ValueError("IFA Word output must be .docx")
    if output.resolve() == TEMPLATE_PATH.resolve():
        raise ValueError("Output must not overwrite the IFA reference")
    if strict:
        unresolved = [key for key in mapping["unresolved_fields"] if key != "additional_services_cap"]
        if unresolved:
            raise ValueError("Unresolved IFA fields: " + ", ".join(unresolved))
    document = Document(TEMPLATE_PATH)
    fields = dict(mapping["fields"])
    cap = fields.get("additional_services_cap", "").strip() or DEFAULT_ADDITIONAL_SERVICES_CAP
    fields["additional_services_cap"] = cap
    engagement_firm = fields.get("engagement_firm_name") or "Not applicable"
    fields["ending_engagement_firm_name"] = engagement_firm if engagement_firm.endswith(".") else engagement_firm + "."
    reference_values = _prepare_template(document, lead_is_nl=_is_nl(fields.get("lead_firm_name", "")))
    # Bullets are kept; "Fee in EUR" is no longer part of the scope (see section D below).
    services = [
        {"title": service["title"], "approaches": [
            item for paragraph in service["approaches"]
            for item in separate_inline_numbered_items(re.sub(r"^[-•]\s*", "", paragraph))
        ]}
        for service in mapping["services"]
    ]
    _render_services(document, services)
    _keep_numbered_items(document, services)
    _add_fee_lines(document, mapping["services"])
    service_texts = {text for service in services for text in [service["title"], *service["approaches"]]}
    if mapping.get("field_sources", {}).get("fee_clause") == "explicit override":
        fee_clause = fields.get("fee_clause", "").strip()
    else:
        fee_clause = fee_clause_from_services(mapping["services"])
    fields["fee_sum"] = f"the sum of {fee_clause}" if fee_clause else "the sum as described above"
    client, address = fields.get("principal_client", ""), fields.get("principal_client_address", "")
    fields["principal_client_details"] = ", ".join(part for part in (client, address) if part) or "Not applicable"
    for paragraph in _all_paragraphs(document):
        for key, value in fields.items():
            marker = "{{" + key.upper() + "}}"
            if marker not in paragraph.text:
                continue
            if value and key in {"issue_date", "agreement_date", "lead_signature_date", "engagement_signature_date"}:
                value = _format_ifa_date(value)
            replacement = value or "Not applicable"
            _replace(paragraph, marker, replacement)
    text = "\n".join(p.text for p in _all_paragraphs(document))
    stale = (*reference_values, "MONTH ##", "{{")
    supplied = "\n".join(fields.values()) + "\n" + "\n".join(service_texts)
    if any(value in text and (value in {"{{", "MONTH ##"} or value not in supplied) for value in stale):
        raise ValueError("IFA output contains unresolved markers or reference case values")
    # Keep a yellow highlight only on the Section G amount.
    for highlight in document.element.body.xpath(".//w:highlight"):
        highlight.getparent().remove(highlight)
    section_g = _paragraph(document, "Additional services will be")
    cap_run = next((run for run in section_g.runs if run.text == cap), None)
    if cap_run is None:
        raise ValueError("IFA reference Section G cap must occupy its own Word run")
    cap_run.font.highlight_color = WD_COLOR_INDEX.YELLOW
    xml = etree.tostring(document._element, encoding="UTF-8", xml_declaration=True, standalone=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(TEMPLATE_PATH) as source, ZipFile(output, "w") as target:
        for part in source.infolist():
            target.writestr(part, xml if part.filename == "word/document.xml" else source.read(part.filename))
    return output
