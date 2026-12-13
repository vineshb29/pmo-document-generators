"""Map a current IFA registration PDF into the configured native Word reference."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.ifa_template_generator import map_ifa_registration, generate_ifa_template


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="IFA registration PDF")
    parser.add_argument("output", type=Path, help="Output .docx, or .json with --mapping-only")
    parser.add_argument("--overrides", type=Path, help="JSON object with explicitly supplied missing fields")
    parser.add_argument("--issue-date", help="Explicit draft issue date; absent input renders as Not applicable")
    parser.add_argument("--mapping-only", action="store_true", help="Write mapping JSON without generating Word")
    parser.add_argument("--strict", action="store_true", help="Fail rather than use Not applicable for missing fields")
    args = parser.parse_args()
    try:
        if args.input.suffix.lower() != ".pdf":
            raise ValueError("Input must be an IFA registration PDF")
        if args.mapping_only and args.output.suffix.lower() != ".json":
            raise ValueError("--mapping-only output must be .json")
        if args.output.resolve() == args.input.resolve():
            raise ValueError("Output must not overwrite the input")
        overrides = json.loads(args.overrides.read_text(encoding="utf-8")) if args.overrides else {}
        if not isinstance(overrides, dict):
            raise ValueError("Overrides must be a JSON object")
        mapping = map_ifa_registration(args.input, overrides=overrides, issue_date=args.issue_date)
        report = args.output if args.mapping_only else args.output.with_suffix(".mapping.json")
        if not args.mapping_only:
            generate_ifa_template(mapping, args.output, strict=args.strict)
            print("Word draft:", args.output)
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("Mapping report:", report)
        print("Unresolved fields:", ", ".join(mapping["unresolved_fields"]) or "none")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
