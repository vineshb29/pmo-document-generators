#!/usr/bin/env bash
# Route every intake PDF to its BC, CIT or general Tax generator.
# Usage: bash backend/scripts/test_bc_inputs.sh [input-directory] [output-directory] [docx]

set -uo pipefail
shopt -s nullglob nocaseglob

backend_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
input_dir="${1:-$backend_dir/test-inputs}"
output_dir="${2:-$backend_dir/../generated/multiple-inputs}"
output_format="${3:-docx}"
if [[ "$output_format" != "docx" ]]; then
  echo "Word output format must be docx" >&2
  exit 1
fi

if [[ -x "$backend_dir/.venv-pmo/bin/python" ]]; then
  python_bin="$backend_dir/.venv-pmo/bin/python"
elif [[ -x "$backend_dir/.venv/bin/python" ]]; then
  python_bin="$backend_dir/.venv/bin/python"
else
  python_bin="python3"
fi

if [[ ! -d "$input_dir" ]]; then
  echo "Input directory does not exist: $input_dir" >&2
  exit 1
fi

inputs=("$input_dir"/*.pdf)
if (( ${#inputs[@]} == 0 )); then
  echo "No PDF files found in: $input_dir" >&2
  exit 1
fi

mkdir -p -- "$output_dir" || exit 1
passed=0
failed=0

for input_file in "${inputs[@]}"; do
  [[ -f "$input_file" ]] || continue
  filename="${input_file##*/}"
  if "$python_bin" "$backend_dir/scripts/route_sow.py" "$input_file" --output-dir "$output_dir"; then
    echo "PASS: $filename"
    passed=$((passed + 1))
  else
    echo "FAILED: $filename" >&2
    failed=$((failed + 1))
  fi
done

echo "Generated: $passed; failed: $failed"
echo "Outputs: $output_dir"
(( failed == 0 && passed > 0 ))
