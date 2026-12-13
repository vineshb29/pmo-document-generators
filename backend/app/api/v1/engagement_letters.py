"""EL registration upload to downloadable Word draft."""
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app.services.engagement_letter_generator import build_el_intake_pdf, generate_engagement_letter, parse_el_input_pdf
from app.utils.uploads import persist_upload

router = APIRouter()
logger = logging.getLogger(__name__)


class ParsedELData(BaseModel):
    company: str = Field(min_length=1)
    signee_name: str = Field(min_length=1)
    category: str
    language: str
    client_status: Literal["new", "current"]
    source_language: str = ""
    issue_date: str = ""
    requester_email: str = ""
    signee_email: str = ""
    signee_phone: str = ""
    client_address: str = ""


class GenerateELRequest(BaseModel):
    data: ParsedELData


async def _parse_upload(input_file: UploadFile, client_status: str) -> dict:
    if not (input_file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Input file must be a PDF")
    handle, path, _ = await persist_upload(input_file)
    try:
        return await run_in_threadpool(parse_el_input_pdf, path, client_status=client_status)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception:
        logger.exception("EL intake parsing failed")
        raise HTTPException(status_code=422, detail="Unable to read the EL registration PDF")
    finally:
        handle.close()
        os.unlink(path)


async def _download(data: dict) -> FileResponse:
    filename = re.sub(r'[<>:"/\\|?*]', "_", f"COMPANY ADVISORY - EL {data['category']} {data['language']} {data['client_status']} - {data['company']} - {data.get('issue_date') or 'Draft'}.docx")
    directory = tempfile.TemporaryDirectory(prefix="el-word-")
    output = Path(directory.name) / filename
    try:
        await run_in_threadpool(generate_engagement_letter, data, output)
    except ValueError as error:
        directory.cleanup()
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception:
        directory.cleanup()
        logger.exception("EL Word generation failed")
        raise HTTPException(status_code=500, detail="Engagement-letter generation failed; check backend logs")
    return FileResponse(output, filename=filename,
                        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Cache-Control": "no-store"}, background=BackgroundTask(directory.cleanup))


@router.get("/intake-form", response_class=Response)
def download_intake_form() -> Response:
    return Response(
        build_el_intake_pdf(),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="pmo-engagement-letter-intake.pdf"'},
    )


@router.post("/parse", response_model=ParsedELData)
async def parse_input(input_file: UploadFile = File(...), client_status: Literal["new", "current"] = Form(...)) -> ParsedELData:
    return ParsedELData(**await _parse_upload(input_file, client_status))


@router.post("/generate")
async def generate(request: GenerateELRequest) -> FileResponse:
    return await _download(request.data.model_dump())


@router.post("/generate-from-pdf")
async def generate_from_pdf(
    input_file: UploadFile = File(...),
    client_status: Literal["new", "current"] = Form(...),
    client_address: str = Form(""),
) -> FileResponse:
    data = await _parse_upload(input_file, client_status)
    if not data.get("client_address") and client_address.strip():
        data["client_address"] = client_address.strip()
    return await _download(data)
