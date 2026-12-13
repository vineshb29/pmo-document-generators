"""
Simple Proposal Generator
Generates 1 Pager and Short Proposals from PDF input template
"""
import re
import pdfplumber
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.enum.text import PP_ALIGN
from pptx.dml.color import RGBColor
from pptx.oxml.xmlchemy import OxmlElement
from app.core.llm_client import chat

# Company Brand Colors
COMPANY_BLUE = RGBColor(42, 143, 189)      # #2A8FBD (Primary blue - headers)
COMPANY_GREEN = RGBColor(63, 143, 90)     # #3F8F5A (Secondary green)
COMPANY_GRAY = RGBColor(138, 143, 148)    # #8A8F94 (Neutral gray - total row)
COMPANY_LIGHT_GRAY = RGBColor(217, 217, 217)  # #D9D9D9 (Very light gray for alternating rows)
COMPANY_DARK_GRAY = RGBColor(68, 68, 68)  # #444444 (Dark gray for text)
COMPANY_BORDER_GRAY = RGBColor(166, 166, 166)  # #A6A6A6 (Medium gray for borders)
COMPANY_WHITE = RGBColor(255, 255, 255)


def parse_input_pdf(pdf_path: str) -> Dict:
    """
    Parse the Input Template PDF and extract all relevant fields
    
    Returns:
        Dict with keys: company, services, deadline, phases, total_price, pmo_applicable, etc.
    """
    text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text += page.extract_text() + "\n"
    
    data = {
        "company": "",
        "services": "",
        "deadline": "",
        "phases": [],
        "total_price": "",
        "pmo_applicable": False,
        "pmo_included": False,
        "conversation_understanding": "",
        "approach": ""
    }

    def robust_search(patterns: List[str], target_text: str, flags=0) -> Optional[re.Match]:
        for pattern in patterns:
            if match := re.search(pattern, target_text, flags):
                return match
        return None
    
    # Extract company name
    if match := robust_search([
        r"For which company is the proposal\?\s*\n\s*(.+)",
        r"For which company is the proposal\s*\n\s*(.+)",
        r"Company Name\s*:\s*(.+)",
        r"Company\s*:\s*(.+)",
        r"Company\s*\n\s*(.+)",
        r"Client Name\s*\n\s*(.+)",
        r"Client\s*\n\s*(.+)"
    ], text, re.IGNORECASE):
        data["company"] = match.group(1).strip()
    
    # Extract services
    if match := robust_search([
        r"Which services are in scope\?\s*\n\s*(.+)",
        r"Which services are in scope\s*\n\s*(.+)",
        r"Services in scope\s*:\s*(.+)",
        r"Services\s*:\s*(.+)",
        r"Services\s*\n\s*(.+)",
        r"Scope of services\s*\n\s*(.+)"
    ], text, re.IGNORECASE):
        data["services"] = match.group(1).strip()
    
    # Extract deadline
    if match := robust_search([
        r"When is the deadline\?\s*\n\s*(.+)",
        r"When is the deadline\s*\n\s*(.+)",
        r"Deadline\s*:\s*(.+)",
        r"Deadline\s*\n\s*(.+)",
        r"Project Deadline\s*\n\s*(.+)"
    ], text, re.IGNORECASE):
        data["deadline"] = match.group(1).strip()
    
    # Extract conversation understanding
    if match := robust_search([
        r"What did we understand from the conversation with the client\?\s*\n\s*(.+?)(?=\nWhat is our approach|\nApproach)",
        r"What did we understand from the conversation with the client\s*\n\s*(.+?)(?=\nWhat is our approach|\nApproach)",
        r"Conversation Understanding\s*\n\s*(.+?)(?=\nWhat is our approach|\nApproach)",
        r"Client Understanding\s*\n\s*(.+?)(?=\nWhat is our approach|\nApproach)",
        r"Understanding\s*\n\s*(.+?)(?=\nWhat is our approach|\nApproach)"
    ], text, re.DOTALL | re.IGNORECASE):
        data["conversation_understanding"] = match.group(1).strip()
    
    # Extract approach
    if match := robust_search([
        r"What is our approach\?\s*\n\s*(.+?)(?=\nIndustry|\nPhases)",
        r"What is our approach\s*\n\s*(.+?)(?=\nIndustry|\nPhases)",
        r"Approach\s*\n\s*(.+?)(?=\nIndustry|\nPhases)"
    ], text, re.DOTALL | re.IGNORECASE):
        data["approach"] = match.group(1).strip()
    
    # Extract PMO
    if match := robust_search([
        r"Is PMO Costs applicable\?\s*\n\s*(.+)",
        r"Is PMO Costs applicable\s*\n\s*(.+)",
        r"PMO Costs applicable\s*:\s*(.+)",
        r"PMO applicable\s*:\s*(.+)",
        r"PMO applicable\s*\n\s*(.+)"
    ], text, re.IGNORECASE):
        data["pmo_applicable"] = match.group(1).strip().lower() == "yes"
    
    # Extract total price
    if match := robust_search([
        r"Total Price Project (EXCLUDING|INCLUDING) PMO\s*\n\s*([\d,]+)",
        r"Total Price.*?(EXCLUDING|INCLUDING) PMO\s*:\s*([\d,]+)",
        r"Total Price Project.*?\n\s*([\d,]+)",
        r"Total Price.*?\n\s*([\d,]+)"
    ], text, re.IGNORECASE):
        pmo_included_str = match.group(1) if len(match.groups()) > 1 else ""
        data["pmo_included"] = "INCLUDING" in pmo_included_str.upper()
        data["total_price"] = match.groups()[-1].strip()
    
    # Extract number of phases
    num_phases = 0
    if match := robust_search([
        r"How many phases does the project have.*?\n\s*(\d+)",
        r"Number of phases\s*:\s*(\d+)",
        r"Phases\s*\n\s*(\d+)"
    ], text, re.IGNORECASE):
        num_phases = int(match.group(1))
    
    # Extract phase details
    for phase_num in range(1, num_phases + 1):
        # Extract the entire phase section
        if phase_num < num_phases:
            phase_section_pattern = rf"Phase {phase_num}\s*\n.*?(?=Phase {phase_num+1})"
        else:
            phase_section_pattern = rf"Phase {phase_num}\s*\n.*?(?=Total Price Project)"
        
        phase_section_match = re.search(phase_section_pattern, text, re.DOTALL)
        if not phase_section_match:
            continue
        
        phase_section = phase_section_match.group(0)
        
        # Extract description
        desc_pattern = rf"Description Phase {phase_num}\s*\n\s*(.+?)(?=\n)"
        desc_match = re.search(desc_pattern, phase_section)
        description = desc_match.group(1).strip() if desc_match else ""
        
        # Extract price
        price_pattern = rf"Total Price Phase {phase_num}\s*\n\s*([\d,]+)"
        price_match = re.search(price_pattern, phase_section)
        price = price_match.group(1).strip() if price_match else "0"
        
        # Extract team members and hours from THIS phase section only
        team_info = []
        team_pattern = r"Who is in the service team for this phase\?\s*\n\s*(.+?)(?=\nHour distribution|\nDirector Rate|\nManager Rate|\nSenior Rate|\nStaff Rate)"
        if team_match := re.search(team_pattern, phase_section, re.DOTALL):
            team_text = team_match.group(1)
            # Extract unique roles
            role_lines = [line.strip() for line in team_text.split('\n') if line.strip()]
            roles = [line for line in role_lines if line not in ['Director Rate', 'Manager Rate', 'Senior Rate', 'Staff Rate']]
            
            # For each role, find its hours in this phase section
            for role in roles:
                hours_pattern = rf"Hour distribution {re.escape(role)}\s*\n\s*(\d+)"
                if hours_match := re.search(hours_pattern, phase_section):
                    hours = hours_match.group(1)
                    team_info.append({"role": role, "hours": hours})
        
        data["phases"].append({
            "number": phase_num,
            "description": description,
            "price": price,
            "team": team_info
        })
    
    return data


def generate_scope_table_markdown(data: Dict) -> str:
    """
    Use AI to generate a Scope Table in markdown format
    
    Args:
        data: Parsed input data with phases, prices, services
    
    Returns:
        Markdown table string
    """
    prompt = f"""You are generating a proposal scope table for {data['company']}.

Service Category: {data['services']}
Understanding: {data.get('conversation_understanding', 'N/A')}
Approach: {data.get('approach', 'N/A')}

Phases:
"""
    for phase in data["phases"]:
        prompt += f"\nPhase {phase['number']}: {phase['description']}"
        prompt += f"\n  Price: €{phase['price']}"
        if phase.get('team'):
            prompt += f"\n  Team: {', '.join([f'{t['role']} ({t['hours']}h)' for t in phase['team']])}"
    
    prompt += f"""

Total Price: €{data['total_price']} ({'INCLUDING' if data['pmo_included'] else 'EXCLUDING'} PMO)

Generate a professional scope table with exactly 4 columns:
1. # (phase number)
2. Services (the service category/phase name)
3. Description (CONCISE 1 sentence, max 15 words describing what's included)
4. Annual Fee (EUR) (the price with thousand separator comma)

Requirements:
- Keep descriptions VERY SHORT and professional (max 15 words each)
- The last row MUST be "TOTAL" with the total price in the Annual Fee column
- Use the exact format below
- Do NOT include any explanation, just output the markdown table

Example format:
| # | Services | Description | Annual Fee (EUR) |
|---|----------|-------------|------------------|
| 1 | Phase Name | Description here | 1,234 |
| 2 | Phase Name | Description here | 5,678 |
| **TOTAL** | | | **9,912** |

Now generate the table:"""
    
    try:
        response = chat(
            system="You are a professional proposal writer creating scope tables for Company consulting proposals.",
            user=prompt,
            temperature=0.7,
            max_tokens=1000
        )
        return response.strip()
    except RuntimeError:
        rows = [
            "| # | Services | Description | Annual Fee (EUR) |",
            "|---|----------|-------------|------------------|",
        ]
        for phase in data["phases"]:
            rows.append(
                f"| {phase['number']} | {data['services']} | {phase['description']} | {phase['price']} |"
            )
        rows.append(f"| **TOTAL** | | | **{data['total_price']}** |")
        return "\n".join(rows)


def generate_service_breakdown_markdown(data: Dict) -> str:
    """
    Use AI to generate a detailed Service Breakdown table in markdown format
    
    Args:
        data: Parsed input data with phases
    
    Returns:
        Markdown table string with 2 columns: # and Scope Name with detailed breakdown
    """
    prompt = f"""You are generating a detailed service breakdown for {data['company']}.

Service Category: {data['services']}
Understanding: {data.get('conversation_understanding', 'N/A')}
Approach: {data.get('approach', 'N/A')}

Phases:
"""
    for phase in data["phases"]:
        prompt += f"\nPhase {phase['number']}: {phase['description']}"
        prompt += f"\n  Price: €{phase['price']}"
        if phase.get('team'):
            prompt += f"\n  Team: {', '.join([t['role'] for t in phase['team']])})"
    
    prompt += f"""

Generate a DETAILED service breakdown table with exactly 2 columns:
1. # (phase number)
2. Scope Name: {data['services']} (detailed breakdown of deliverables)

Requirements:
- Keep the format "Scope Name: {data['services']}" in the header row
- For EACH phase, create ONE row with the phase number and ALL details in the second column
- In the second column, include:
  * Phase title in BOLD
  * Multiple service items (3-4 items per phase)
  * Each service item: subtitle + ONE concise sentence (max 20 words)
  * End with "Fee: €X,XXX" for that phase
- Use <br><br> to separate items within the cell (double line break)
- Keep descriptions CONCISE to fit in the table
- Make it professional and specific to the context

Example format:
| # | Scope Name: TAX services |
|---|--------------------------|
| 1 | **Set up and registration**<br><br>Set-up of accounting<br>Configuration of accounting, reporting and communication applications<br><br>VAT registration<br>Registration with the Dutch tax authorities. The setup of the software/portals required to file the VAT returns.<br><br>Corporate Income Tax Registration<br>Registration with the Dutch tax authorities. Determine preliminary assessment.<br><br>Compliance Calendar<br>Preparation of the tax compliance calendar taking into consideration the business operations.<br><br>Fee: €5,000 |
| 2 | **Implementation Phase**<br><br>Service Item 1<br>Description here...<br><br>Service Item 2<br>Description here...<br><br>Fee: €X,XXX |

Now generate the detailed breakdown table for all {len(data['phases'])} phases:"""
    
    try:
        response = chat(
            system="You are a professional proposal writer creating detailed service breakdowns for Company consulting proposals. Be specific and comprehensive. Output ONLY the markdown table, no other text.",
            user=prompt,
            temperature=0.7,
            max_tokens=2000
        )
    except RuntimeError:
        rows = [
            f"| # | Scope Name: {data['services']} |",
            "|---|--------------------------|",
        ]
        for phase in data["phases"]:
            rows.append(
                f"| {phase['number']} | **{phase['description']}**<br><br>Scope delivery<br>Perform the agreed services for this phase.<br><br>Client coordination<br>Align deliverables and timing with the client team.<br><br>Fee: EUR {phase['price']} |"
            )
        return "\n".join(rows)
    
    # Clean up response - extract only the table
    lines = response.strip().split('\n')
    table_lines = []
    in_table = False
    
    for line in lines:
        if line.strip().startswith('|'):
            in_table = True
            table_lines.append(line)
        elif in_table and not line.strip().startswith('|'):
            # Table ended
            break
    
    return '\n'.join(table_lines)


def set_cell_border(cell, border_color=None, border_width='12700'):
    """
    Set borders for a table cell
    
    Args:
        cell: PowerPoint table cell
        border_color: RGBColor for border (defaults to COMPANY_BORDER_GRAY)
        border_width: Width in EMUs (12700 = 1pt)
    """
    if border_color is None:
        border_color = RGBColor(166, 166, 166)  # Medium gray for borders
    
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    
    # Create borders for all sides
    for border_name in ['lnL', 'lnR', 'lnT', 'lnB']:
        ln = OxmlElement(f'a:{border_name}')
        ln.set('w', border_width)
        ln.set('cap', 'flat')
        ln.set('cmpd', 'sng')
        ln.set('algn', 'ctr')
        
        solidFill = OxmlElement('a:solidFill')
        srgbClr = OxmlElement('a:srgbClr')
        # RGBColor is a tuple-like object (r, g, b)
        srgbClr.set('val', '%02x%02x%02x' % (border_color[0], border_color[1], border_color[2]))
        solidFill.append(srgbClr)
        ln.append(solidFill)
        
        tcPr.append(ln)


def parse_markdown_table(markdown_table: str) -> List[List[str]]:
    """
    Parse markdown table into 2D list
    
    Args:
        markdown_table: Markdown formatted table string
    
    Returns:
        List of lists representing table rows
    """
    lines = [line.strip() for line in markdown_table.strip().split('\n') if line.strip()]
    
    # Filter out separator lines (|---|---| or |:---|---:| etc.)
    data_lines = []
    for line in lines:
        # Skip lines that are only pipes, dashes, colons, and spaces
        if re.match(r'^\|[\s\-:]+\|$', line):
            continue
        # Skip lines where all cells contain only dashes and colons
        cells = [cell.strip() for cell in line.strip('|').split('|')]
        if all(re.match(r'^[\-:\s]*$', cell) for cell in cells):
            continue
        data_lines.append(line)
    
    table_data = []
    for line in data_lines:
        # Remove leading/trailing pipes and split
        cells = [cell.strip() for cell in line.strip('|').split('|')]
        # Clean up cells - remove any remaining "---" or dashes
        cells = [re.sub(r'-{2,}', '', cell).strip() for cell in cells]
        # Skip empty rows
        if any(cell for cell in cells):
            table_data.append(cells)
    
    return table_data


def insert_table_in_pptx(slide, placeholder_shape, table_data: List[List[str]], is_scope_table: bool = True):
    """
    Replace a placeholder with a formatted table
    
    Args:
        slide: PowerPoint slide object
        placeholder_shape: The shape containing the placeholder text
        table_data: 2D list of table data
        is_scope_table: True for scope table (4 cols), False for service breakdown (2 cols)
    """
    if not table_data or len(table_data) < 2:
        return
    
    # Get position and size of placeholder
    left = placeholder_shape.left
    top = placeholder_shape.top
    width = placeholder_shape.width
    
    # Count rows
    num_rows = len(table_data)
    
    # Dynamically scale font size and row height if there are many rows to prevent slide bounds overflow
    font_scale = 1.0
    if num_rows > 5:
        font_scale = 0.85
    if num_rows > 8:
        font_scale = 0.70
        
    # Calculate height based on rows - allow more height per row for text wrapping
    if is_scope_table:
        row_height = Inches(0.6 * font_scale)
    else:
        # Service breakdown needs much more height for detailed content
        row_height = Inches(0.35 * font_scale)  # Base header height
    
    height = row_height * len(table_data)
    
    # Add extra height for service breakdown data rows (not header)
    if not is_scope_table and len(table_data) > 1:
        height = Inches(0.35 * font_scale) + Inches(1.8 * font_scale) * (len(table_data) - 1)  # Header + detailed rows
    
    # Delete the placeholder
    sp = placeholder_shape.element
    sp.getparent().remove(sp)
    
    # Add table
    num_cols = len(table_data[0])
    
    table_shape = slide.shapes.add_table(num_rows, num_cols, left, top, width, height)
    table = table_shape.table
    
    # Set column widths based on table type
    if is_scope_table and num_cols >= 4:
        # 4 columns: #, Services, Description, Annual Fee
        table.columns[0].width = Inches(0.4)   # # - narrow
        table.columns[1].width = Inches(1.8)   # Services - medium
        table.columns[2].width = Inches(3.8)   # Description - wide (main content)
        table.columns[3].width = Inches(1.2)   # Annual Fee - medium
    elif not is_scope_table and num_cols >= 2:
        # 2 columns: #, Scope Name
        table.columns[0].width = Inches(0.4)   # # - narrow
        table.columns[1].width = Inches(6.8)   # Scope Name - rest of space
    
    # Apply Company styling
    for row_idx, row_data in enumerate(table_data):
        for col_idx, cell_text in enumerate(row_data):
            cell = table.rows[row_idx].cells[col_idx]
            
            # Enable word wrap
            cell.text_frame.word_wrap = True
            
            # Clear existing paragraphs
            cell.text_frame.clear()
            
            # Process text with formatting (bold, line breaks)
            # Split by <br> or <br/> tags for line breaks
            text_parts = re.split(r'<br\s*/?>', cell_text)
            
            for part_idx, part in enumerate(text_parts):
                part = part.strip()
                if not part:
                    continue
                
                # Add paragraph
                if part_idx == 0:
                    p = cell.text_frame.paragraphs[0]
                else:
                    p = cell.text_frame.add_paragraph()
                
                # Determine base font size before scaling
                base_size = 10
                if row_idx == 0:  # Header row
                    base_size = 10
                elif not is_scope_table and col_idx == 1:  # Service breakdown detail column
                    base_size = 8
                elif is_scope_table and col_idx == 2:  # Description column
                    base_size = 9
                else:
                    base_size = 10
                
                scaled_size = max(6, int(base_size * font_scale))
                
                # Check for bold markers
                if '**' in part:
                    # Split by bold markers
                    segments = re.split(r'\*\*(.+?)\*\*', part)
                    for seg_idx, segment in enumerate(segments):
                        if not segment:
                            continue
                        run = p.add_run()
                        run.text = segment
                        
                        # Odd indices are bold (between ** markers)
                        if seg_idx % 2 == 1:
                            run.font.bold = True
                        
                        run.font.size = Pt(scaled_size)
                        run.font.name = 'Calibri'
                else:
                    # No bold formatting, just add text
                    run = p.add_run()
                    run.text = part
                    run.font.size = Pt(scaled_size)
                    run.font.name = 'Calibri'
                
                # Paragraph alignment - all left-aligned like Company tables
                if row_idx == 0:
                    # Headers: left-aligned
                    p.alignment = PP_ALIGN.LEFT
                elif "TOTAL" in cell_text.upper() or (row_idx == num_rows - 1 and is_scope_table):
                    # Total row: right-align numbers, left-align labels
                    p.alignment = PP_ALIGN.RIGHT if col_idx == num_cols - 1 else PP_ALIGN.LEFT
                elif is_scope_table and col_idx == num_cols - 1:
                    # Annual Fee column: right-aligned
                    p.alignment = PP_ALIGN.RIGHT
                else:
                    # All other cells: left-aligned
                    p.alignment = PP_ALIGN.LEFT
                
                # Reduce spacing between paragraphs (more compact for service breakdown)
                if not is_scope_table and col_idx == 1:
                    p.space_after = Pt(2)
                    p.space_before = Pt(0)
                else:
                    p.space_after = Pt(3)
            
            # Add generous padding like Company tables
            cell.margin_left = Inches(0.1)
            cell.margin_right = Inches(0.1)
            cell.margin_top = Inches(0.05)
            cell.margin_bottom = Inches(0.05)
            
            # Apply cell background colors and borders
            if row_idx == 0:  # Header row
                cell.fill.solid()
                cell.fill.fore_color.rgb = COMPANY_BLUE  # Blue header
                # Set all runs to white and bold for header
                for para in cell.text_frame.paragraphs:
                    for run in para.runs:
                        run.font.color.rgb = COMPANY_WHITE
                        run.font.bold = True
            
            # Total row styling (last row with "TOTAL")
            elif "TOTAL" in cell_text.upper() or (row_idx == num_rows - 1 and is_scope_table):
                cell.fill.solid()
                cell.fill.fore_color.rgb = COMPANY_GRAY  # Gray for total row background
                # Set all runs to white and bold for total row
                for para in cell.text_frame.paragraphs:
                    for run in para.runs:
                        run.font.color.rgb = COMPANY_WHITE
                        run.font.bold = True
            
            # Data rows - alternating colors (zebra striping)
            else:
                cell.fill.solid()
                # Alternating row colors: odd rows = light gray, even rows = white
                if row_idx % 2 == 0:
                    cell.fill.fore_color.rgb = COMPANY_LIGHT_GRAY  # Light gray
                else:
                    cell.fill.fore_color.rgb = COMPANY_WHITE  # White
                
                # Set all runs to dark gray for data rows
                for para in cell.text_frame.paragraphs:
                    for run in para.runs:
                        if not run.font.bold:  # Don't override bold text color
                            run.font.color.rgb = COMPANY_DARK_GRAY
            
            # Add borders to all cells
            set_cell_border(cell)


def replace_text_in_shape(shape, replacements: Dict[str, str]):
    """Replace placeholder text in a shape and remove any highlighting"""
    if not hasattr(shape, "text_frame"):
        return
    
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            # Remove any text highlighting
            if hasattr(run.font, 'highlight_color'):
                run.font.highlight_color = None
            
            for placeholder, value in replacements.items():
                # Support multiple placeholder formats
                patterns = [
                    f"{{{{{placeholder}}}}}",
                    f"[[{placeholder}]]",
                    f"<<{placeholder}>>",
                ]
                for pattern in patterns:
                    if pattern in run.text:
                        run.text = run.text.replace(pattern, value)
                        # Remove highlighting after replacement
                        if hasattr(run.font, 'highlight_color'):
                            run.font.highlight_color = None
            
        # Also handle text in the full paragraph text (for cases where placeholder spans multiple runs)
        for placeholder, value in replacements.items():
            full_text = paragraph.text
            patterns = [
                f"{{{{{placeholder}}}}}",
                f"[[{placeholder}]]",
                f"<<{placeholder}>>",
            ]
            for pattern in patterns:
                if pattern in full_text:
                    # Replace in all runs and remove highlighting
                    paragraph.text = full_text.replace(pattern, value)
                    # Remove highlighting from all runs in paragraph
                    for run in paragraph.runs:
                        if hasattr(run.font, 'highlight_color'):
                            run.font.highlight_color = None
                    break


def generate_proposal(
    input_pdf_path: Optional[str] = None,
    template_pptx_path: str = None,
    output_path: str = None,
    proposal_type: str = "1pager",
    data: Optional[Dict] = None
) -> str:
    """
    Generate a proposal PowerPoint from either input PDF or pre-parsed data dict
    
    Args:
        input_pdf_path: Path to Input Template.pdf (optional if data is provided)
        template_pptx_path: Path to 1 Pager or Short Proposal Template.pptx
        output_path: Where to save the generated proposal
        proposal_type: "1pager" or "short"
        data: Optional pre-parsed/edited data dictionary
    
    Returns:
        Path to generated proposal
    """
    if data is None:
        if input_pdf_path is None:
            raise ValueError("Either input_pdf_path or data dictionary must be provided")
        # Parse input PDF
        data = parse_input_pdf(input_pdf_path)
    
    # Load template
    prs = Presentation(template_pptx_path)
    
    # Basic replacements - support multiple placeholder variations
    replacements = {
        "For which company is the proposal": data["company"],
        "Which services are in scope?": data["services"],
        "Which services are in scope": data["services"],  # Without question mark
        "When is the deadline?": data["deadline"],
        "When is the deadline": data["deadline"],  # Without question mark
        "What did we understand from the conversation with the client?": data.get("conversation_understanding", ""),
        "What did we understand from the conversation with the client": data.get("conversation_understanding", ""),
        "What is our approach?": data.get("approach", ""),
        "What is our approach": data.get("approach", ""),
    }
    
    # Generate AI tables
    scope_table_markdown = generate_scope_table_markdown(data)
    scope_table_data = parse_markdown_table(scope_table_markdown)
    
    service_breakdown_markdown = None
    service_breakdown_data = None
    if proposal_type == "short":
        service_breakdown_markdown = generate_service_breakdown_markdown(data)
        service_breakdown_data = parse_markdown_table(service_breakdown_markdown)
    
    # Process slides
    for slide in prs.slides:
        shapes_to_process = []
        
        for shape in slide.shapes:
            if hasattr(shape, "text"):
                # Check for table placeholders
                if "{{Scope Table}}" in shape.text:
                    shapes_to_process.append(("scope_table", shape))
                elif "{{Service Breakdown}}" in shape.text and proposal_type == "short":
                    shapes_to_process.append(("service_breakdown", shape))
                else:
                    # Regular text replacement
                    replace_text_in_shape(shape, replacements)
        
        # Insert tables (do this after iterating to avoid modifying collection during iteration)
        for table_type, shape in shapes_to_process:
            if table_type == "scope_table":
                insert_table_in_pptx(slide, shape, scope_table_data, is_scope_table=True)
            elif table_type == "service_breakdown":
                insert_table_in_pptx(slide, shape, service_breakdown_data, is_scope_table=False)
    
    # Save output
    prs.save(output_path)
    return output_path


def generate_1pager(input_pdf_path: str, output_dir: str = None) -> str:
    """Generate 1 Pager Proposal"""
    if output_dir is None:
        output_dir = Path(__file__).parent.parent.parent / "tests"
    
    template_path = Path(__file__).parent.parent.parent / "Proposal Templates" / "1 Pager Proposal Template.pptx"
    output_path = Path(output_dir) / "Generated_1Pager_Proposal.pptx"
    
    return generate_proposal(
        input_pdf_path=input_pdf_path,
        template_pptx_path=str(template_path),
        output_path=str(output_path),
        proposal_type="1pager"
    )


def generate_short_proposal(input_pdf_path: str, output_dir: str = None) -> str:
    """Generate Short Proposal"""
    if output_dir is None:
        output_dir = Path(__file__).parent.parent.parent / "tests"
    
    template_path = Path(__file__).parent.parent.parent / "Proposal Templates" / "Short Proposal Template.pptx"
    output_path = Path(output_dir) / "Generated_Short_Proposal.pptx"
    
    return generate_proposal(
        input_pdf_path=input_pdf_path,
        template_pptx_path=str(template_path),
        output_path=str(output_path),
        proposal_type="short"
    )
