# PMO Document Generators — intake PDF in, contract-ready Word out

A small full-stack app that generates Statements of Work (SOW), inter-firm agreement SOWs and engagement letters from a filled-in intake PDF. It replaced hours of copy-paste per engagement for a project-management office.

## What it does

- **SOW generator** — reads an intake PDF, extracts scope, team, fees and dates, and fills the right Word template (business consulting, corporate tax or tax).
- **Inter-firm agreement SOW** — up to four scopes with separate fee fields, for cross-border engagements.
- **Engagement letter** — picks one of eight templates by service line (Tax / Business Consulting), client type (new / existing) and language (English / Dutch), then fills it.
- **Fillable intake PDFs** — users can download a blank fillable form, complete it and upload it back.

## Design choices

- **Deterministic first, LLM only where needed.** Engagement letters use no LLM at all — field mapping and template routing are rules. Scope extraction uses an LLM only for free-text sections (`sow_scope_extractor.py`), with deterministic fallbacks (`deterministic_scope.py`).
- **Fail loudly.** Unsupported service lines or languages stop with a clear error instead of producing a wrong letter.
- **Consistent numbering.** `sow_numbering.py` keeps scope/section numbering stable across templates.

## Tech stack

Python · FastAPI · python-docx · PDF form parsing · Azure OpenAI (scope extraction only) · Next.js frontend · pytest

## Layout

```
backend/app/services/
  intake_pdf.py, ifa_intake.py         read intake PDFs
  sow_generator.py, bc_/cit_/tax_*     SOW variants
  engagement_letter_generator.py       routing to 8 templates
  sow_scope_extractor.py               LLM scope extraction
  deterministic_scope.py               rule-based fallback
frontend/app/dashboard/modules/        upload + generate pages
```

Templates expected (not included): `backend/SOW Templates/`, `backend/IFA SOW Templates/`, `backend/EL Templates/{English,Dutch}/{Tax,BC}/{New,Current}/`.

## Run locally

```bash
cd backend && pip install -r requirements.txt && uvicorn app.main:app --reload
cd frontend && npm install && npm run dev
cd backend && pytest
```

## How I built it

I collected the PMO team's real intake forms and templates, mapped every field, and agreed the routing rules with them before writing code. The generators were built test-first with AI coding agents; every template path has a test.
