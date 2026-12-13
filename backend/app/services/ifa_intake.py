"""PMO's fillable IFA intake and its mapping to registration answers."""

from app.services.intake_pdf import Field, Section, render_intake_pdf

LEAD_FIRM_QUESTION = "Which firm is the Lead Firm?"
SCOPE_COUNT = 4
SOW_TYPES = ("Tax", "Business Consulting Services")
DEFAULT_BC_ENTITY = "Company Consulting B.V."
SCOPE_NOTE = (
    "Put each item on its own line. Start bullets with '-' and numbered items with '1)', '2)', and so on. "
    "Enter fees only in Fee in EUR."
)

REGISTRATION_LABELS = {
    "requestor": "Name of the Requestor",
    "requester_email": "Your E-mail",
    "manager": "Engagement Manager/ Director",
    "sow_type": "Type of SoWs",
    "other_office": "Name of the Company-office (Engagement Firm)",
    "signee": "Full name of Signee from engaging Company office",
    "signee_email": "E-mail Signee from engaging Company office",
    "signee_phone": "Phone Nr. Signee",
    "agreement_date": "Date of Inter Firm Services Agreement with the engaging Company Office",
    "lead_firm": LEAD_FIRM_QUESTION,
    "principal_client": "For which company is the proposal?",
    "principal_client_address": "Address of client",
    "project_name": "Project Name",
    "project_deadline": "Project Deadline (if unknown, leave blank)",
}


def _scope_section(number: int, *, note: str = "") -> Section:
    key = f"scope_{number}"
    return Section(
        title="Scope 1 (required)" if number == 1 else f"Scope {number} (optional)",
        note=note,
        fields=(
            Field(f"{key}_name", "Scope Name"),
            Field(f"{key}_fee", "Fee in EUR"),
            Field(f"{key}_clarification", "Clarification of Scope", multiline=True),
        ),
    )


def build_ifa_intake_pdf() -> bytes:
    firm_and_contacts = Section("Firms and contacts", (
        Field("sow_type", "Type of SOW (required)", options=SOW_TYPES),
        Field("nl_entity", "Company entity (optional)"),
        Field("other_office", "Name of the other Company office"),
        Field("lead_firm", LEAD_FIRM_QUESTION, options=("Company", "Other Company office")),
        Field("agreement_date", "Date of Inter Firm Services Agreement", hint="Use DD-MM-YYYY."),
        Field("signee", "Full name of signee from the other Company office"),
        Field("signee_email", "Signee email (optional)"),
        Field("signee_phone", "Signee phone number (optional)"),
        Field("manager", "Engagement Manager / Director"),
        Field("requestor", "Name of the requestor"),
        Field("requester_email", "Requestor email (optional)"),
    ))
    client_and_project = Section("Client and project", (
        Field("principal_client", "Full legal name of the principal client"),
        Field("principal_client_address", "Address of client (optional)", multiline=True),
        Field("project_name", "Project name"),
        Field("project_deadline", "Project deadline (optional)"),
    ))
    return render_intake_pdf(
        "ifa",
        "IFA Statement of Work Registration Form",
        "Complete scope 1 and add up to three more scopes if needed.",
        (
            (firm_and_contacts,),
            (client_and_project, _scope_section(1, note=SCOPE_NOTE), _scope_section(2)),
            (_scope_section(3, note=SCOPE_NOTE), _scope_section(4)),
        ),
    )


def parse_ifa_intake_fields(values: dict[str, str]) -> tuple[dict[str, str], list[dict]]:
    fields = {
        label: (value.strip() if name == "principal_client_address" else " ".join(value.split()))
        for name, label in REGISTRATION_LABELS.items()
        if (value := values.get(name, "")).strip()
    }
    category = fields.get("Type of SoWs", "")
    if category not in SOW_TYPES:
        raise ValueError("Choose Tax or Business Consulting Services as the Type of SOW")
    entity = " ".join(values.get("nl_entity", "").split())
    if category == "Business Consulting Services":
        fields["Entity Name BC"] = entity or DEFAULT_BC_ENTITY
    elif entity:
        fields["Entity Name Tax"] = entity

    services = []
    for number in range(1, SCOPE_COUNT + 1):
        prefix = f"scope_{number}_"
        title = " ".join(values.get(prefix + "name", "").split())
        fee = " ".join(values.get(prefix + "fee", "").split())
        clarification = values.get(prefix + "clarification", "").strip()
        if number == 1 or title or fee or clarification:
            if not title or not clarification:
                raise ValueError(f"Scope {number} requires both Scope Name and Clarification of Scope")
            services.append({"title": title, "fee": fee, "clarification": clarification})
    return fields, services
