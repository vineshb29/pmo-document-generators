"""Generate an English/Dutch Tax/BC EL with an explicit new/current client choice."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.engagement_letter_generator import parse_el_input_pdf, generate_engagement_letter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--client-status", choices=["new", "current"], required=True)
    parser.add_argument("--issue-date", help="YYYY-MM-DD; defaults to document creation date")
    args = parser.parse_args()
    try:
        data = parse_el_input_pdf(args.input, client_status=args.client_status)
        if args.issue_date:
            data["issue_date"] = args.issue_date
        generate_engagement_letter(data, args.output)
        report = args.output.with_suffix(".mapping.json")
        report.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("Word draft:", args.output)
        print("Mapping report:", report)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
