"""SOW initials and creation-date formatting; no persistence or daily counter."""
import re
from datetime import date, datetime


def generate_initials(company_name: str) -> str:
    # The supplied examples omit a trailing B.V. but retain "Limited".
    name = re.sub(r"(?:^|\s)b\.?\s*v\.?[\s.,-]*$", "", company_name.strip(), flags=re.I)
    words = ["".join(char for char in word.upper() if char.isalpha()) for word in name.split()]
    words = [word for word in words if word]
    if not words:
        raise ValueError("An entity name containing letters is required to generate SOW initials")
    if len(words) == 1:
        return words[0][:3]
    if len(words) == 2:
        return words[0][0] + words[1][:2]
    return "".join(word[0] for word in words[:3])


def validate_sow_number(number: str) -> str:
    error = "SOW number must use one to three letters, a valid YYYYMMDD date and a two-digit sequence"
    parts = number.split("/")
    if len(parts) != 3:
        raise ValueError(error)
    initials, date_code, sequence = parts
    initials = initials.upper()
    if not initials.isalpha() or len(initials) > 3 or not re.fullmatch(r"[0-9]{8}/[0-9]{2}", f"{date_code}/{sequence}"):
        raise ValueError(error)
    try:
        date(int(date_code[:4]), int(date_code[4:6]), int(date_code[6:]))
    except ValueError as exc:
        raise ValueError(error) from exc
    return f"{initials}/{date_code}/{sequence}"


def generate_sow_number(company_name: str, created_on: date | None = None) -> str:
    """Use the creation date, never the conversation date or financial year.

    Sequence stays 01 until persistent numbering is implemented. The default
    date uses the backend host's local timezone, like the existing filenames.
    """
    created_on = created_on or datetime.now().date()
    return f"{generate_initials(company_name)}/{created_on:%Y%m%d}/01"
