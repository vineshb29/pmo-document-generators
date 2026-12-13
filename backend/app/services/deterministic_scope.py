"""Build Word scope rows from explicit text headings, without model calls."""
import re
from decimal import Decimal


def split_scope_sections(scope_name: str, clarification: str) -> list[tuple[str, str]]:
    """A short standalone colon/Markdown heading starts a new service section.

    PDF line wrapping alone, bullets and numbered list items do not create rows.
    Text before the first heading is retained under the submitted Scope Name.
    """
    sections, heading, lines = [], None, []

    def flush():
        text = "\n".join(lines).strip()
        if heading is not None or text:
            if not text:
                raise ValueError(f"Scope heading has no description: {heading}")
            title = heading if heading is not None else str(scope_name or "").strip()
            if not title:
                raise ValueError("Scope Name is required for text without a heading")
            sections.append((title, text))
        lines.clear()

    for line in str(clarification or "").splitlines():
        stripped = line.strip()
        markdown = re.fullmatch(r"#{1,6}\s+(.+?)\s*#*", stripped)
        is_heading = (stripped.endswith(":") and len(stripped) <= 80
                      and len(stripped.split()) <= 12 and bool(re.search(r"[^\W\d_]", stripped))
                      and not re.match(r"(?:[-–—•*]|\d+[.)])\s*", stripped)
                      and not re.search(r"https?://|\bEUR\b|€|\d", stripped, re.I))
        if markdown or is_heading:
            flush()
            heading = (markdown[1] if markdown else stripped).rstrip(":").strip()
        else:
            lines.append(line)
    flush()
    if not sections:
        raise ValueError("Clarification of Scope is required")
    return sections


def employee_price(raw: str, form_fee: str, *, allow_form_rate: bool) -> tuple[int, Decimal]:
    """Validate the agreed count × per-employee rate from source text."""
    from app.services.word_sow import format_eur
    units = r"(?:employees?|staff(?: members?)?|werknemers?|medewerkers?|personeelsleden)"
    if (re.search(r"\b(?:total|package|bundled|flat[ -]?fee|fixed[ -]?fee|totaal|pakket|all[ -]?in)\b", raw, re.I)
            or re.search(rf"\d+\s*[-–]\s*\d+\s*{units}|\b(?:up to|maximum|maximaal)\b", raw, re.I)):
        raise ValueError("A package, total or quantity range cannot be multiplied as an employee rate")
    counts = list(re.finditer(rf"(?<![\w.,-])(\d+)\s*{units}\b", raw, re.I))
    if len(counts) != 1 or int(counts[0][1]) < 1:
        raise ValueError("Employee pricing requires one explicit positive employee count")
    count = counts[0]
    remainder = raw[:count.start()] + raw[count.end():]
    rates = re.findall(r"(?:EUR|€)\s*(\d(?:[\d.,]*\d)?)", remainder, re.I)
    if not rates:
        rates = re.findall(r"(?<!\w)\d(?:[\d.,]*\d)?(?!\w)", remainder)
    if len(rates) > 1:
        raise ValueError("Employee pricing contains multiple possible unit rates")
    raw_rate = rates[0] if rates else form_fee if allow_form_rate else ""
    try:
        rate = Decimal(format_eur(raw_rate).replace(",", ""))
    except ValueError:
        raise ValueError("Employee unit rate is missing or invalid") from None
    return int(count[1]), rate


def build_scope_rows(data: dict, *, fee_required: bool, fee_text: str | None = None) -> list[dict]:
    from app.services.word_sow import description_paragraphs, format_eur
    sections = split_scope_sections(data.get("scope_name", ""), data.get("clarification", ""))
    raw_fee = str(data.get("fee") or "").strip()
    try:
        form_amount = format_eur(raw_fee)
    except ValueError:
        form_amount = None
    language = data.get("language")
    see_description = "Zie omschrijving" if language == "NL" else "See description"
    rows = []
    for title, text in sections:
        fee = ""
        if fee_required:
            if len(sections) > 1 and form_amount is not None:
                label = "Onderdeel van totaal EUR" if language == "NL" else "Part of total EUR"
                fee = f"{label} {form_amount}"
            else:
                # Apply the confirmed employee rule only when one source line
                # identifies one count/rate. Other tiered rates stay in the text.
                calculations = []
                fixed = re.search(r"\b(?:total|package|bundled|flat[ -]?fee|fixed[ -]?fee|totaal|pakket|all[ -]?in)\b", text, re.I)
                if not fixed:
                    for line in text.splitlines():
                        try:
                            calculations.append(employee_price(line, raw_fee, allow_form_rate=len(sections) == 1))
                        except ValueError:
                            pass
                if len(calculations) == 1:
                    count, rate = calculations[0]
                    total = count * rate
                    if form_amount is not None and Decimal(form_amount.replace(",", "")) not in (rate, total):
                        raise ValueError("Employee fee does not reconcile to the submitted fee")
                    fee = format_eur(str(total.quantize(Decimal("0.01"))))
                elif form_amount is not None:
                    fee = form_amount
                elif fee_text:
                    fee = fee_text
                elif re.search(r"(?:EUR|€)\s*\d|\d\s*(?:EUR|€)", text, re.I):
                    fee = see_description
                else:
                    match = re.fullmatch(r"(\d+)\s*[*x×]\s*(?:EUR\s*|€\s*)?([\d.,]+)", raw_fee, re.I)
                    if not match:
                        raise ValueError(f"No numeric fee or service-specific prices supplied for {title}")
                    total = int(match[1]) * Decimal(format_eur(match[2]).replace(",", ""))
                    if len(sections) > 1:
                        raise ValueError("A fee expression cannot be allocated across multiple services")
                    fee = format_eur(str(total.quantize(Decimal("0.01"))))
        rows.append({"deliverable": title, "description": description_paragraphs(text), "fee": fee})
    return rows
