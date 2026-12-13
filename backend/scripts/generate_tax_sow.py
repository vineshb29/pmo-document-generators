"""python scripts/generate_tax_sow.py INPUT.pdf (or .json) OUTPUT.docx"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.tax_sow_generator import generate_tax_sow
from app.services.sow_generator import parse_input_pdf


def main():
    parser = argparse.ArgumentParser(description="Populate the supplied general Tax Word template")
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        if args.input.suffix.lower() == ".pdf":
            data = parse_input_pdf(str(args.input))
        elif args.input.suffix.lower() == ".json":
            data = json.loads(args.input.read_text(encoding="utf-8"))
            data = data.get("data", data)
        else:
            parser.error("Input must be an intake PDF or JSON")
        print(generate_tax_sow(data, args.output))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
