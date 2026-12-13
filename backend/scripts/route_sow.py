"""Read explicit SOW intake choices and route to an existing generator.

python scripts/route_sow.py INPUT.pdf [--output-dir DIRECTORY]
Without --output-dir, print the route only. Input is a local PDF; no mailbox access.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import pdfplumber

BACKEND = Path(__file__).resolve().parents[1]


def route_pdf(path: Path, output_format: str = "docx") -> dict:
    if output_format != "docx":
        raise ValueError("Word templates produce editable docx output only")
    with pdfplumber.open(path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)

    def field(label):
        values = set(re.findall(rf"^{label}[^\S\n]*\n([^\n]+)", text, re.I | re.M))
        if len(values) != 1:
            raise ValueError(f"Missing or conflicting field: {label}")
        return values.pop().strip()

    languages = {"english": "EN", "eng": "EN", "en": "EN",
                 "dutch": "NL", "nederlands": "NL", "nl": "NL"}
    tokens = re.split(r"\s*[-–]\s*", field(r"Language used in (?:the )?SOW").lower())
    choices = {languages.get(token) for token in tokens}
    if len(choices) != 1 or None in choices:
        raise ValueError("Language must explicitly identify English or Dutch")
    language = choices.pop()
    categories = {"businessconsultingservices": "BC", "businessconsulting": "BC", "bc": "BC",
                  "taxcomplianceadvisory": "Tax", "taxcomplianceservices": "Tax", "tax": "Tax",
                  "citreturn": "CIT", "cit": "CIT"}
    category = categories.get(re.sub(r"[^a-z]", "", field("Type of SoW").lower()))
    if not category:
        raise ValueError("Unsupported SOW type; expected Business Consulting, Tax or CIT")
    bc_document = category == "BC"
    if bc_document:
        reference_names = {"EN": "sow_bc_output_en.docx",
                           "NL": "sow_bc_output_nl.docx"}
        template = BACKEND / "SOW Templates" / "Business_ consulting" / "outputs" / reference_names[language]
    elif category == "CIT":
        reference_names = {"EN": "sow_cit_output_en.docx",
                           "NL": "sow_cit_output_nl.docx"}
        template = BACKEND / "SOW Templates" / "CIT" / "outputs" / reference_names[language]
    elif category == "Tax":
        reference_names = {"EN": "sow_tax_output_en.docx",
                           "NL": "sow_tax_output_nl.docx"}
        template = BACKEND / "SOW Templates" / "Tax" / "output" / reference_names[language]
    else:
        template = BACKEND / "SOW Templates" / "legacy-pptx" / f"SOW {category} Template {language}.pptx"
    if not template.is_file():
        raise ValueError(f"Template not found: {template}")
    generator = {"BC": "bc_document", "CIT": "cit_document"}.get(category, "sow_pptx")
    if category == "Tax":
        generator = "tax_document"
    return {"input": str(path), "language": language, "category": category,
            "template": str(template), "generator": generator,
            "output_format": "pptx" if generator == "sow_pptx" else output_format}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--format", choices=["docx"], default="docx",
                        help="Word output for BC, CIT and Tax in English or Dutch")
    args = parser.parse_args()
    try:
        route = route_pdf(args.input, args.format)
        if args.output_dir:
            sys.path.insert(0, str(BACKEND))
            from app.services.sow_generator import parse_input_pdf, generate_sow, get_sow_template_filename
            data = parse_input_pdf(str(args.input))
            data["language"] = route["language"]
            expected = f"SOW {route['category']} Template {route['language']}.pptx"
            if get_sow_template_filename(data, route["language"]) != expected:
                raise ValueError("Intake choices conflict with existing parser routing; manual review required")
            args.output_dir.mkdir(parents=True, exist_ok=True)
            if route["generator"] == "bc_document":
                from app.services.bc_sow_generator import generate_bc_sow
                output = generate_bc_sow(data, args.output_dir / f"{args.input.stem}-BC-SOW.{route['output_format']}")
            elif route["generator"] == "cit_document":
                from app.services.cit_sow_generator import generate_cit_sow
                output = generate_cit_sow(data, args.output_dir / f"{args.input.stem}-CIT-SOW.docx")
            elif route["generator"] == "tax_document":
                from app.services.tax_sow_generator import generate_tax_sow
                output = generate_tax_sow(data, args.output_dir / f"{args.input.stem}-Tax-SOW.docx")
            else:
                output = generate_sow(str(args.input), output_dir=str(args.output_dir), language=route["language"])
            route["output"] = str(output)
        print(json.dumps(route, indent=2))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
