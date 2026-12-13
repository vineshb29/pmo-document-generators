"""Build and read the downloadable PMO AcroForm intake PDFs."""

from dataclasses import dataclass
from io import BytesIO

from pdfminer.pdftypes import resolve1
from pdfminer.psparser import literal_name
from pdfminer.utils import decode_text
from pdfplumber import PDF
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    hint: str = ""
    multiline: bool = False
    options: tuple[str, ...] = ()


@dataclass(frozen=True)
class Section:
    title: str
    fields: tuple[Field, ...]
    note: str = ""


_NAVY = HexColor("#1b2a4a")
_BLUE = HexColor("#2b6f93")
_INK = HexColor("#38536b")
_RULE = HexColor("#b9c9d7")
_FILL = HexColor("#f4f9fc")


def render_intake_pdf(
    kind: str, title: str, intro: str, pages: tuple[tuple[Section, ...], ...]
) -> bytes:
    """Render a blank, labeled AcroForm using a common PMO page layout."""
    buffer = BytesIO()
    pdf = Canvas(buffer, pagesize=A4, pageCompression=1)
    pdf.setTitle(title)
    pdf.setAuthor("PMO Tool")
    width, height = A4
    left = 44
    content_width = width - 2 * left
    page_number = 0

    def write(text: str, y: float, size: int = 10, *, bold: bool = False, color=_INK) -> float:
        font = "Helvetica-Bold" if bold else "Helvetica"
        pdf.setFont(font, size)
        pdf.setFillColor(color)
        for line in simpleSplit(text, font, size, content_width):
            pdf.drawString(left, y, line)
            y -= size + 3
        return y

    def start_page() -> float:
        nonlocal page_number
        if page_number:
            pdf.showPage()
        page_number += 1
        pdf.setFillColor(_BLUE)
        pdf.rect(0, height - 7, width, 7, fill=1, stroke=0)
        write("Company  /  PMO Tool", height - 42, 10, bold=True, color=_BLUE)
        y = write(title, height - 73, 24, bold=True, color=_NAVY) - 5
        if page_number == 1:
            y = write(intro, y) - 4
        y = write("Save the filled PDF with your changes and upload it in PMO.", y) - 16
        pdf.setStrokeColor(_RULE)
        pdf.line(left, 38, width - left, 38)
        write("PMO registration PDF", 23, 8)
        pdf.setFont("Helvetica", 8)
        pdf.drawRightString(width - left, 23, f"Page {page_number}")
        return y

    def section_header(section: Section, y: float, continuing: bool = False) -> float:
        heading = f"{section.title} (continued)" if continuing else section.title
        y = write(heading, y, 13, bold=True, color=_BLUE) - 2
        if section.note and not continuing:
            y = write(section.note, y, 9) - 3
        return y

    for sections in pages:
        y = start_page()
        for section in sections:
            if y < 150:
                y = start_page()
            y = section_header(section, y)
            for field in section.fields:
                field_height = 74 if field.multiline else 24
                hint_lines = len(simpleSplit(field.hint, "Helvetica", 9, content_width))
                if y - field_height - 12 * hint_lines - 20 < 50:
                    y = section_header(section, start_page(), continuing=True)
                y = write(field.label, y, 10, bold=True, color=_NAVY)
                if field.hint:
                    y = write(field.hint, y, 9)
                bottom = y - field_height + 2
                widget = dict(
                    name=f"pmo_{kind}_{field.name}", tooltip=field.label, x=left, y=bottom,
                    width=content_width, height=field_height, fillColor=_FILL,
                    borderColor=_RULE, textColor=_NAVY, fontName="Helvetica", fontSize=10,
                )
                if field.options:
                    # The one-item value list selects the empty first option in ReportLab.
                    pdf.acroForm.choice(value=[""], options=("", *field.options), **widget)
                else:
                    pdf.acroForm.textfield(
                        fieldFlags="multiline" if field.multiline else "",
                        maxlen=4000 if field.multiline else 240, **widget,
                    )
                y = bottom - 8
            y -= 3
    pdf.save()
    return buffer.getvalue()


def _pdf_text(value) -> str:
    if isinstance(value, bytes):
        return decode_text(value)
    return value if isinstance(value, str) else ""


def read_intake_fields(pdf: PDF, kind: str) -> dict[str, str] | None:
    """Read PMO field values. Return None for the legacy text-extraction path."""
    form = resolve1(pdf.doc.catalog.get("AcroForm"))
    if not isinstance(form, dict):
        return None
    fields = resolve1(form.get("Fields"))
    if not isinstance(fields, list):
        return None
    prefix = f"pmo_{kind}_"
    values = {}
    other_intake = False
    for reference in fields:
        widget = resolve1(reference)
        if not isinstance(widget, dict):
            continue
        name = _pdf_text(resolve1(widget.get("T")))
        if not name.startswith(prefix):
            other_intake |= name.startswith(("pmo_ifa_", "pmo_el_"))
            continue
        key = name.removeprefix(prefix)
        field_type = resolve1(widget.get("FT"))
        if field_type is None or literal_name(field_type) not in ("Tx", "Ch"):
            continue
        value = _pdf_text(resolve1(widget.get("V"))).replace("\r\n", "\n").replace("\r", "\n").strip()
        if key in values and values[key] != value:
            raise ValueError(f"Conflicting intake PDF answers for {key}")
        values[key] = value
    if other_intake:
        raise ValueError("This intake PDF belongs to another PMO generator")
    return values or None
