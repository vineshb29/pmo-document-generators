"""
SOW (Statement of Work) Generator
Generates SOW documents in Dutch or English from PDF input template
"""

import pdfplumber
import re
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.enum.text import PP_ALIGN
from app.services.sow_numbering import generate_initials, generate_sow_number

logger = logging.getLogger(__name__)
LEGACY_TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "SOW Templates" / "legacy-pptx"


def parse_input_pdf(pdf_path: str) -> Dict:
    """
    Parse the Input Template PDF and extract all relevant fields
    
    Returns:
        Dict with keys: company, sow_type, conversation_date, scope_name, fee, 
                       clarification, signee_name, language, team_members,
                       fy_proposal, fy_period
    """
    text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            # Standalone page numbers must not become answers or scope text.
            page_text = page.extract_text() or ""
            lines = page_text.splitlines()
            if lines and lines[0].strip() == str(page.page_number):
                lines.pop(0)
            if lines and lines[-1].strip() == str(page.page_number):
                lines.pop()
            text += "\n".join(lines) + "\n"
    
    data = {
        "company": "",
        "sow_type": "",
        "conversation_date": "",
        "scope_name": "",
        "fee": "",
        "clarification": "",
        "signee_name": "",
        "language": "EN",
        "team_members": [],
        "fy_proposal": "",  # For which FY is the proposal (YYYY format)
        "fy_period": ""     # For which period is the financial year
    }
    
    # Extract company name
    if match := re.search(r"For which company is the proposal\?\s*\n\s*(.+)", text):
        data["company"] = match.group(1).strip()
    
    # Extract Type of SoW
    if match := re.search(r"Type of SoW\s*\n\s*(.+)", text):
        data["sow_type"] = match.group(1).strip()
    
    # Extract conversation date
    if match := re.search(r"When did we have the conversation\?\s*\n\s*(.+)", text):
        data["conversation_date"] = match.group(1).strip()
    
    # Extract scope name (note: it's "Scope Name" not "Scope name")
    if match := re.search(r"Scope [Nn]ame\s*\n\s*(.+)", text):
        data["scope_name"] = match.group(1).strip()
    
    # Extract fee
    if match := re.search(r"Fee in EUR\s*\n\s*(.+)", text):
        data["fee"] = match.group(1).strip()
    
    # Extract clarification (note: sometimes has number before it like "1Clarification")
    if match := re.search(r"\d*Clarification of Scope\s*\n\s*(.+?)(?=\nWho is in the service team|$)", text, re.DOTALL):
        data["clarification"] = match.group(1).strip()
    
    # Extract signee name
    if match := re.search(r"Full name of Signee\s*\n\s*(.+)", text):
        data["signee_name"] = match.group(1).strip()
    
    # Extract language
    if match := re.search(r"Language used in (?:the )?SOW\s*\n\s*(.+)", text):
        language_raw = match.group(1).strip().upper()
        if "DUTCH" in language_raw or "NL" in language_raw:
            data["language"] = "NL"
        else:
            data["language"] = "EN"
    
    # Extract FY proposal year (for CIT SOW). Some PDF exports format 2026 as 2,026.
    if match := re.search(r"For which FY is the proposal\?\s*\n\s*([^\n]+)", text):
        data["fy_proposal"] = normalize_fy_proposal_year(match.group(1).strip())
    
    # Extract FY period (for CIT SOW)
    # Match only the date line, not subsequent content
    if match := re.search(r"For which period is the financial year\?\s*\n\s*(.+)", text):
        data["fy_period"] = match.group(1).strip()

    data["sow_type"] = normalize_sow_type(data)
    
    # Extract team members
    if match := re.search(r"Who is in the service team\?\s*\n\s*(.+?)(?=©|\Z)", text, re.DOTALL):
        team_section = match.group(1).strip()
        
        # Split by "Full Name" headers (case insensitive)
        team_entries = re.split(r'\n(?=Full [Nn]ame)', team_section)
        
        for entry in team_entries:
            member = {}
            
            # Match "Full Name" or "Full name"
            if name_match := re.search(r"Full [Nn]ame\s*\n\s*(.+)", entry):
                member["name"] = name_match.group(1).strip()
            
            if role_match := re.search(r"Role\s*\n\s*(.+)", entry):
                member["role"] = role_match.group(1).strip()
            
            if email_match := re.search(r"Email\s*\n\s*(.+)", entry):
                member["email"] = email_match.group(1).strip()
            
            if phone_match := re.search(r"Phone Number\s*\n\s*(.+)", entry):
                phone = phone_match.group(1).strip()
                # Keep the submitted number; country-code inference changes data.
                member["phone"] = phone
            
            if member.get("name"):  # Only add if we found at least a name
                data["team_members"].append(member)
    
    return data


def format_phone_number(phone: str) -> str:
    """Normalize Dutch country and trunk prefixes while preserving other numbers."""
    cleaned = "".join(c for c in phone if c.isdigit() or c == "+")
    match = re.fullmatch(r"(?:\+31|0031|31|0(?!0))(\d+)", cleaned)
    if not match:
        return phone
    digits = match[1]
    if len(digits) == 10 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) < 9:
        return f"+31 {digits}"
    if digits.startswith("6"):
        return f"+31 6 {digits[1:5]} {digits[5:]}"
    return f"+31 {digits[:2]} {digits[2:5]} {digits[5:]}"


def format_conversation_date(date_str: str) -> str:
    """
    Format date from dd-mm-yyyy or dd/mm/yyyy to dd-Month-yyyy (e.g., 26-November-2025)
    
    Args:
        date_str: Date string in dd-mm-yyyy or dd/mm/yyyy format
    
    Returns:
        Date string in dd-Month-yyyy format
    """
    try:
        # Try dd-mm-yyyy format first
        if "-" in date_str:
            dt = datetime.strptime(date_str.strip(), "%d-%m-%Y")
        else:
            dt = datetime.strptime(date_str.strip(), "%d/%m/%Y")
        # Format as dd-Month-yyyy
        return dt.strftime("%d-%B-%Y")
    except ValueError:
        # Fallback to original if parsing fails
        return date_str


def get_today_formatted() -> str:
    """
    Get today's date formatted with the month spelled out (e.g., 02-December-2025)
    
    Returns:
        Today's date string in dd-Month-yyyy format
    """
    return datetime.now().strftime("%d-%B-%Y")


def get_today_yyyymmdd() -> str:
    """
    Get today's date in YYYYMMDD format (e.g., 20251202)
    
    Returns:
        Today's date string in YYYYMMDD format
    """
    return datetime.now().strftime("%Y%m%d")


def format_fee(fee_str: str) -> str:
    """
    Format fee with comma as thousand separator (e.g., 10000 -> 10,000)
    
    Args:
        fee_str: Fee string (may include currency symbols or text)
    
    Returns:
        Formatted fee string with thousand separators
    """
    # Extract digits from the string
    digits = ''.join(c for c in fee_str if c.isdigit())
    if digits:
        # Convert to integer and format with thousand separators
        fee_value = int(digits)
        return f"{fee_value:,}"
    else:
        return fee_str


def normalize_fy_proposal_year(value: str) -> str:
    """
    Normalize a fiscal year value such as "2026", "2,026", or "FY2026".

    Returns a valid 4-digit year in the supported range, or an empty string.
    """
    if not value:
        return ""

    normalized = re.sub(r"(?<=\d),(?=\d)", "", str(value).strip())
    match = re.search(r"(?:^|\D)(\d{4})(?:\D|$)", normalized)
    if not match:
        return ""

    year = match.group(1)
    if 1900 <= int(year) <= 2100:
        return year
    return ""


def normalize_year_commas_in_text(value: str) -> str:
    """Remove numeric thousand separators from year-like values in free text."""
    return re.sub(r"(?<=\d),(?=\d)", "", str(value or "").strip())


def calculate_default_fy_year(conversation_date: str) -> str:
    """Calculate the default FY year from the conversation date."""
    try:
        date_value = str(conversation_date or "").strip()
        if "/" in date_value:
            dt = datetime.strptime(date_value, "%d/%m/%Y")
        else:
            dt = datetime.strptime(date_value, "%d-%m-%Y")
        return str(dt.year - 1)
    except Exception:
        return str(datetime.now().year - 1)


def build_cit_replacements(data: Dict) -> Dict[str, str]:
    """
    Build CIT-specific replacement values.

    The current CIT templates include both placeholder tokens and legacy
    hardcoded FY2024/boekjaar 2024 text, so support both forms.
    """
    year = normalize_fy_proposal_year(data.get("fy_proposal", ""))
    if not year:
        year = calculate_default_fy_year(data.get("conversation_date", ""))

    fy_period = normalize_year_commas_in_text(data.get("fy_period", ""))
    if not (10 < len(fy_period) < 100):
        fy_period = f"01/01/{year} - 31/12/{year}"

    dashed_period = fy_period
    if fy_period == f"01/01/{year} - 31/12/{year}":
        dashed_period = f"01-01-{year} / 31-12-{year}"

    return {
        "YYYY": year,
        "Period": fy_period,
        "FY2024": f"FY{year}",
        "FY 2024": f"FY {year}",
        "fiscaal Jaar 2024": f"fiscaal Jaar {year}",
        "fiscaal jaar 2024": f"fiscaal jaar {year}",
        "boekjaar 2024": f"boekjaar {year}",
        "financial year 2024": f"financial year {year}",
        "01-01-2024 / 31-12-2024": dashed_period,
        "01/01/2024 - 31/12/2024": fy_period,
    }


def normalize_sow_type(data: Dict) -> str:
    """Normalize parsed SOW type values to the canonical template keys."""
    raw_type = str(data.get("sow_type", "") or "").strip()
    normalized = raw_type.lower()

    has_fy_fields = bool(data.get("fy_proposal") or data.get("fy_period"))
    if (
        has_fy_fields
        or "cit" in normalized
        or "corporate income tax" in normalized
        or "vennootschapsbelasting" in normalized
    ):
        return "CIT Return"

    if "business consulting" in normalized:
        return "Business Consulting Services"

    if "tax" in normalized or "belasting" in normalized:
        return "Tax Compliance/ Advisory"

    return raw_type


def get_sow_template_filename(data: Dict, language: str) -> str:
    """Select the SOW template filename from normalized SOW type and language."""
    sow_type = normalize_sow_type(data)
    language = str(language or "EN").strip().upper()
    template_map = {
        ("Business Consulting Services", "EN"): "SOW BC Template EN.pptx",
        ("Business Consulting Services", "NL"): "SOW BC Template NL.pptx",
        ("Tax Compliance/ Advisory", "EN"): "SOW Tax Template EN.pptx",
        ("Tax Compliance/ Advisory", "NL"): "SOW Tax Template NL.pptx",
        ("CIT Return", "EN"): "SOW CIT Template EN.pptx",
        ("CIT Return", "NL"): "SOW CIT Template NL.pptx",
    }
    template_filename = template_map.get((sow_type, language))
    if not template_filename:
        raise ValueError(f"No template found for SOW type '{sow_type}' and language '{language}'")
    return template_filename


def build_template_replacements(data: Dict) -> Dict[str, str]:
    """Build all PowerPoint text replacements for SOW generation."""
    reference = generate_sow_number(data["company"])
    initials, date_yyyymmdd, version = reference.split("/")
    formatted_date = get_today_formatted()
    formatted_fee = format_fee(data["fee"])
    sow_type = normalize_sow_type(data)

    replacements = {
        "For which company is the proposal?": data["company"],
        "Type of SoW": sow_type,
        "When did we have the conversation?": formatted_date,
        "Scope Name": data["scope_name"],
        "Fee in EUR": formatted_fee,
        "Clarification of Scope": data["clarification"],
        "Full name of Signee": data["signee_name"],
        "Initial": initials,
        "Date": date_yyyymmdd,
        "Version": version,
        "SOW Number": reference,
        "Full Name": "",
        "Role": "",
        "Email": "",
        "Phone Number": "",
    }

    if sow_type == "CIT Return":
        replacements.update(
            {
                "XYZ B.V.": data["company"],
                "Client Company C B.V.": data["company"],
                "XYZ/20250101/01": reference,
                "XYZ/20250101/01": reference,
                "January 1, 2025": formatted_date,
                "January 1, 2025": formatted_date,
                "Tax Compliance Services": sow_type,
                "Belasting services": sow_type,
            }
        )
        replacements.update(build_cit_replacements(data))

    return replacements


def replacement_patterns(placeholder: str) -> List[str]:
    """Return supported placeholder syntaxes, plus literal legacy CIT year text."""
    patterns = [
        f"{{{{{placeholder}}}}}",
        f"[[{placeholder}]]",
        f"<<{placeholder}>>",
    ]
    literal_keys = {
        "XYZ B.V.",
        "Client Company C B.V.",
        "XYZ/20250101/01",
        "XYZ/20250101/01",
        "January 1, 2025",
        "January 1, 2025",
        "Tax Compliance Services",
        "Belasting services",
    }
    if "2024" in placeholder or placeholder in literal_keys:
        patterns.append(placeholder)
    return patterns


def parse_date_to_yyyymmdd(date_str: str) -> str:
    """
    Convert date from dd-mm-yyyy or dd/mm/yyyy format to YYYYMMDD
    
    Args:
        date_str: Date string in dd-mm-yyyy or dd/mm/yyyy format
    
    Returns:
        Date string in YYYYMMDD format
    """
    try:
        # Try dd-mm-yyyy format first
        date_obj = datetime.strptime(date_str.strip(), "%d-%m-%Y")
        return date_obj.strftime("%Y%m%d")
    except ValueError:
        try:
            # Try dd/mm/yyyy format
            date_obj = datetime.strptime(date_str.strip(), "%d/%m/%Y")
            return date_obj.strftime("%Y%m%d")
        except ValueError:
            # Fallback to today's date if parsing fails
            return datetime.now().strftime("%Y%m%d")


def populate_team_table(table, team_members: List[Dict]):
    """
    Populate team member rows in existing table
    Preserves Staff Member row and fills placeholder rows with team members
    Adds additional rows if needed
    
    Args:
        table: PowerPoint table object
        team_members: List of dicts with keys: name, role, email, phone
    """
    from pptx.util import Inches
    
    # Find rows with placeholder patterns like {{Full Name}}
    placeholder_rows = []
    lead_row_idx = None
    empty_row_idx = None
    
    for idx, row in enumerate(table.rows):
        if idx == 0:  # Skip header
            continue
        
        cell_text = " ".join([cell.text for cell in row.cells])
        
        # Check if this is the lead partner's row
        if "Lead Partner" in cell_text or "Member" in cell_text:
            lead_row_idx = idx
        
        # Check if this row has placeholders
        if "{{Full Name}}" in cell_text or "{{Role}}" in cell_text:
            placeholder_rows.append(idx)
        
        # Check if this is an empty row (for template reference)
        if not cell_text.strip() or cell_text.strip() == "":
            if empty_row_idx is None:
                empty_row_idx = idx
    
    # Get reference row for styling (use placeholder row or the lead partner's row)
    reference_row_idx = placeholder_rows[0] if placeholder_rows else lead_row_idx
    if reference_row_idx is None:
        reference_row_idx = 1  # Default to first data row
    
    # If we found placeholder rows, replace them with team members
    rows_to_populate = []
    
    # First, use placeholder rows
    for i, member in enumerate(team_members):
        if i < len(placeholder_rows):
            rows_to_populate.append(placeholder_rows[i])
    
    # If we need more rows, try to use empty rows
    if len(team_members) > len(placeholder_rows):
        current_row = max(placeholder_rows) + 1 if placeholder_rows else (lead_row_idx + 1 if lead_row_idx else 2)
        
        for i in range(len(placeholder_rows), len(team_members)):
            if current_row < len(table.rows):
                rows_to_populate.append(current_row)
                current_row += 1
            else:
                # Need to add a new row - python-pptx doesn't support this directly
                # We'll populate what we can
                break
    
    # Populate all identified rows
    for i, row_idx in enumerate(rows_to_populate):
        if i >= len(team_members):
            break
        
        member = team_members[i]
        row = table.rows[row_idx]
        
        if len(row.cells) >= 4:
            # Get reference cell formatting from the reference row
            ref_row = table.rows[reference_row_idx]
            
            # Replace text in each cell while preserving formatting
            for cell_idx, value in enumerate([
                member.get("name", ""),
                member.get("role", ""),
                member.get("email", ""),
                member.get("phone", "")
            ]):
                if cell_idx < len(row.cells):
                    cell = row.cells[cell_idx]
                    
                    # Capitalize first letter of email
                    if cell_idx == 2 and value:  # Email column
                        value = value[0].upper() + value[1:] if len(value) > 0 else value
                    
                    # Format phone number as +31 6 XXXX XXXX
                    if cell_idx == 3 and value:  # Phone number column
                        value = format_phone_number(value)
                    
                    # Clear existing text and set new value
                    if cell.text_frame:
                        # Preserve the paragraph structure
                        if len(cell.text_frame.paragraphs) > 0:
                            # Clear all paragraphs except first
                            while len(cell.text_frame.paragraphs) > 1:
                                p = cell.text_frame.paragraphs[1]._element
                                cell.text_frame._element.remove(p)
                            
                            # Set text in first paragraph
                            paragraph = cell.text_frame.paragraphs[0]
                            if paragraph.runs:
                                # Keep first run, clear others
                                paragraph.runs[0].text = value
                                
                                # Apply Company blue and underline to email
                                if cell_idx == 2:  # Email column
                                    from pptx.util import Pt
                                    from pptx.enum.text import PP_ALIGN
                                    from pptx.dml.color import RGBColor
                                    paragraph.runs[0].font.color.rgb = RGBColor(42, 143, 189)  # Company blue #2A8FBD
                                    paragraph.runs[0].font.underline = True
                                
                                for j in range(len(paragraph.runs) - 1, 0, -1):
                                    r = paragraph.runs[j]._r
                                    paragraph._element.remove(r)
                            else:
                                # No runs, add one
                                paragraph.text = value
                    else:
                        cell.text = value


def format_team_table_emails(table):
    """
    Apply Company blue color and underline to all email addresses in team table
    This is called after table population to ensure all emails (including pre-existing ones) are formatted
    
    Args:
        table: PowerPoint table object
    """
    from pptx.dml.color import RGBColor
    
    # Skip header row, process all data rows
    for row_idx, row in enumerate(table.rows):
        if row_idx == 0:  # Skip header
            continue
        
        # Assume email is in the 3rd column (index 2)
        # Check if this row has enough cells
        if len(row.cells) >= 3:
            email_cell = row.cells[2]
            
            if email_cell.text_frame:
                for paragraph in email_cell.text_frame.paragraphs:
                    # Check if paragraph has text that looks like an email
                    if paragraph.text and '@' in paragraph.text:
                        # Capitalize first letter
                        if len(paragraph.text) > 0:
                            capitalized_text = paragraph.text[0].upper() + paragraph.text[1:]
                            
                            # Apply formatting to all runs
                            if paragraph.runs:
                                # Update text in first run
                                paragraph.runs[0].text = capitalized_text
                                paragraph.runs[0].font.color.rgb = RGBColor(42, 143, 189)  # Company blue #2A8FBD
                                paragraph.runs[0].font.underline = True
                                
                                # Remove other runs
                                for j in range(len(paragraph.runs) - 1, 0, -1):
                                    r = paragraph.runs[j]._r
                                    paragraph._element.remove(r)
                            else:
                                # No runs, set paragraph text and create a run
                                paragraph.text = capitalized_text
                                if paragraph.runs:
                                    paragraph.runs[0].font.color.rgb = RGBColor(42, 143, 189)
                                    paragraph.runs[0].font.underline = True


def replace_text_in_shape(shape, replacements: Dict[str, str]):
    """Replace placeholder text in a shape"""
    if not hasattr(shape, "text_frame"):
        return
    
    for paragraph in shape.text_frame.paragraphs:
        # First, try to replace at the paragraph level (in case placeholder spans multiple runs)
        full_text = paragraph.text
        new_full_text = full_text
        
        for placeholder, value in replacements.items():
            for pattern in replacement_patterns(placeholder):
                if pattern in new_full_text:
                    new_full_text = new_full_text.replace(pattern, str(value))
        
        # If we made changes at paragraph level, update the runs
        if new_full_text != full_text and paragraph.runs:
            # Clear all runs except the first one and put all text in first run
            paragraph.runs[0].text = new_full_text
            # Remove other runs from the paragraph
            for i in range(len(paragraph.runs) - 1, 0, -1):
                r = paragraph.runs[i]._r
                paragraph._element.remove(r)
        else:
            # Try run-by-run replacement (for cases where placeholder is in one run)
            for run in paragraph.runs:
                original_text = run.text
                new_text = original_text
                
                for placeholder, value in replacements.items():
                    for pattern in replacement_patterns(placeholder):
                        if pattern in new_text:
                            new_text = new_text.replace(pattern, str(value))
                
                if new_text != original_text:
                    run.text = new_text


def replace_text_in_table(table, replacements: Dict[str, str]):
    """Replace placeholder text in table cells"""
    for row in table.rows:
        for cell in row.cells:
            if hasattr(cell, "text_frame"):
                # First try at paragraph level (in case placeholder spans multiple runs)
                for paragraph in cell.text_frame.paragraphs:
                    full_text = paragraph.text
                    new_full_text = full_text
                    
                    for placeholder, value in replacements.items():
                        for pattern in replacement_patterns(placeholder):
                            if pattern in new_full_text:
                                new_full_text = new_full_text.replace(pattern, str(value))
                    
                    # If we made changes at paragraph level, update the runs
                    if new_full_text != full_text:
                        if paragraph.runs:
                            paragraph.runs[0].text = new_full_text
                            # Remove other runs from the paragraph
                            for i in range(len(paragraph.runs) - 1, 0, -1):
                                r = paragraph.runs[i]._r
                                paragraph._element.remove(r)
                        else:
                            # No runs present; set paragraph text directly
                            paragraph.text = new_full_text
                    else:
                        # Try run-by-run replacement
                        for run in paragraph.runs:
                            original_text = run.text
                            new_text = original_text
                            
                            for placeholder, value in replacements.items():
                                for pattern in replacement_patterns(placeholder):
                                    if pattern in new_text:
                                        new_text = new_text.replace(pattern, str(value))
                            
                            if new_text != original_text:
                                run.text = new_text


def generate_sow(
    input_pdf_path: str,
    output_dir: str = None,
    language: str = None
) -> str:
    """
    Generate a SOW PowerPoint from input PDF
    
    Args:
        input_pdf_path: Path to Input Template PDF
        output_dir: Where to save the generated SOW (default: same as input)
        language: Force language ("NL" or "EN"), or None to use PDF value
    
    Returns:
        Path to generated SOW
    """
    # Parse input PDF
    data = parse_input_pdf(input_pdf_path)
    
    # Override language if specified
    if language:
        data["language"] = language.upper()
    
    # Use today's date (SOW creation date) in YYYYMMDD format for the {{Date}} placeholder
    date_yyyymmdd = get_today_yyyymmdd()

    # Template selection logic
    sow_type = normalize_sow_type(data)
    data["sow_type"] = sow_type
    language = data["language"].strip().upper()
    template_filename = get_sow_template_filename(data, language)
    template_path = LEGACY_TEMPLATES_DIR / template_filename

    if not template_path.exists():
        raise FileNotFoundError(f"Template not found: {template_path}")

    # Load template
    prs = Presentation(str(template_path))
    replacements = build_template_replacements(data)
    
    # Process all slides
    for slide in prs.slides:
        # Replace text in shapes
        for shape in slide.shapes:
            if shape.has_table:
                # Check if this is the team table
                table = shape.table
                is_team_table = False
                
                # Look for team table indicators (e.g., headers with "Name", "Role", "Email", "Phone")
                if len(table.rows) > 0:
                    first_row_text = " ".join([cell.text for cell in table.rows[0].cells]).lower()
                    if any(keyword in first_row_text for keyword in ["name", "role", "email", "phone", "naam", "functie", "telefoon"]):
                        is_team_table = True
                
                if is_team_table and data["team_members"]:
                    # Populate team table
                    populate_team_table(table, data["team_members"])
                
                # Always do placeholder replacement in tables (catches any remaining placeholders)
                replace_text_in_table(table, replacements)
                
                # If this is team table, format all emails (including pre-existing ones like the lead partner's)
                if is_team_table:
                    format_team_table_emails(table)
            else:
                # Regular shape text replacement
                replace_text_in_shape(shape, replacements)
    
    # Determine output path
    if output_dir is None:
        output_dir = Path(input_pdf_path).parent
    
    # Generate output filename: "COMPANY ADVISORY - SOW {{Scope Name}} - {{Client Name}} - {{Date Created}}"
    # Date Created is today's date in YYYYMMDD format
    output_filename = f"COMPANY ADVISORY - SOW {data['scope_name']} - {data['company']} - {date_yyyymmdd}.pptx"
    
    # Clean filename (remove invalid characters)
    output_filename = re.sub(r'[<>:"/\\|?*]', '_', output_filename)
    output_path = Path(output_dir) / output_filename
    
    # Save output
    prs.save(str(output_path))
    return str(output_path)


def generate_sow_nl(input_pdf_path: str, output_dir: str = None) -> str:
    """Generate Dutch SOW"""
    return generate_sow(input_pdf_path, output_dir, language="NL")


def generate_sow_en(input_pdf_path: str, output_dir: str = None) -> str:
    """Generate English SOW"""
    return generate_sow(input_pdf_path, output_dir, language="EN")
