"""Current IFA intake mapping and downloadable native Word drafts."""
import logging
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List

from fastapi import APIRouter, Body, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app.services.ifa_intake import build_ifa_intake_pdf
from app.services.ifa_template_generator import (
    map_ifa_registration, generate_ifa_template, split_project_name,
)
from app.utils.uploads import persist_upload

IFA_FILE_SUFFIX = "XYZ"


def ifa_client_label(fields: dict) -> str:
    """Client part of the IFA file name (feedback 17).

    Project names often read "<scope> for: <Client>"; only the client belongs in the name.
    """
    client = (fields.get("principal_client") or "").strip()
    if client:
        return client
    project, client = split_project_name(fields.get("project_name") or "")
    return client or project or "Generated"


router = APIRouter()
logger = logging.getLogger(__name__)


class IFAService(BaseModel):
    title: str = Field(min_length=1)
    approaches: List[str] = Field(min_length=1)
    clarification: str = Field(min_length=1)
    fee: str = ""


class ParsedIFASOWData(BaseModel):
    fields: Dict[str, str]
    services: List[IFAService] = Field(min_length=1)
    field_sources: Dict[str, str | None] = Field(default_factory=dict)
    registration_fields: Dict[str, str] = Field(default_factory=dict)
    unresolved_fields: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    input: str = ""


class GenerateIFASOWRequest(BaseModel):
    data: ParsedIFASOWData


def _validate_upload(input_file: UploadFile):
    if not (input_file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Input file must be a PDF")


async def _mapping_from_upload(input_file: UploadFile, nl_is_lead: bool | None = None) -> dict:
    _validate_upload(input_file)
    handle, temp_path, original_name = await persist_upload(input_file)
    try:
        mapping = await run_in_threadpool(
            lambda: map_ifa_registration(temp_path, nl_is_lead=nl_is_lead))
        mapping["input"] = original_name
        return mapping
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception:
        logger.exception("IFA intake parsing failed")
        raise HTTPException(status_code=422, detail="Unable to read the IFA registration PDF")
    finally:
        handle.close()
        if os.path.exists(temp_path):
            os.unlink(temp_path)


@router.get(
    "/intake-form",
    responses={200: {"content": {"application/pdf": {}}, "description": "Fillable IFA registration PDF"}},
    response_class=Response,
)
def download_intake_form() -> Response:
    return Response(
        content=build_ifa_intake_pdf(),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="pmo-ifa-sow-intake.pdf"'},
    )


@router.post("/parse", response_model=ParsedIFASOWData)
async def parse_ifa_sow_input(input_file: UploadFile = File(...),
                              nl_is_lead: bool | None = Form(None)) -> ParsedIFASOWData:
    return ParsedIFASOWData(**await _mapping_from_upload(input_file, nl_is_lead))


async def _file_response(mapping: dict) -> FileResponse:
    fields = mapping["fields"]
    label = ifa_client_label(fields)
    # COMPANY ADVISORY - IFA SOW - <Tax|BC> - <Client> - <YYYYMMDD><INITIALS>
    kind = fields.get("sow_type_label") or "Tax"
    # Both reference names (…20260101XYZ, …20260201XYZ) end in the same fixed code.
    stamp = f"{datetime.now():%Y%m%d}{IFA_FILE_SUFFIX}"
    filename = re.sub(r'[<>:"/\\|?*]', "_", f"COMPANY ADVISORY - IFA SOW - {kind} - {label} - {stamp}.docx")
    directory = tempfile.TemporaryDirectory(prefix="ifa-word-")
    output_path = Path(directory.name) / filename
    try:
        await run_in_threadpool(generate_ifa_template, mapping, output_path)
    except ValueError as error:
        directory.cleanup()
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception:
        directory.cleanup()
        logger.exception("IFA Word generation failed")
        raise HTTPException(status_code=500, detail="IFA Word generation failed; check backend logs")
    return FileResponse(
        output_path, filename=filename,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Cache-Control": "no-store"},
        background=BackgroundTask(directory.cleanup),
    )


@router.post("/generate")
async def generate_ifa_sow_endpoint(request: GenerateIFASOWRequest = Body(...)) -> FileResponse:
    return await _file_response(request.data.model_dump())


@router.post("/generate-from-pdf")
async def generate_ifa_sow_from_pdf(input_file: UploadFile = File(...),
                                    nl_is_lead: bool | None = Form(None)) -> FileResponse:
    return await _file_response(await _mapping_from_upload(input_file, nl_is_lead))
