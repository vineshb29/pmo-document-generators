"""
Simple Proposal Generation API
Handles 1 Pager, Short, Regular, and Extended proposals
"""
import os
from pathlib import Path
from typing import Dict, List
from fastapi import APIRouter, File, HTTPException, UploadFile, Body
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from pydantic import BaseModel

from app.utils.uploads import persist_upload
from app.services.simple_proposal_generator import (
    parse_input_pdf,
    generate_proposal,
)

router = APIRouter()


class ParsedData(BaseModel):
    """Parsed data from input PDF"""
    company: str
    services: str
    deadline: str
    conversation_understanding: str
    approach: str
    phases: List[Dict]
    total_price: str
    pmo_applicable: bool
    pmo_included: bool


class GenerateRequest(BaseModel):
    """Request to generate proposal with edited data"""
    proposal_type: str  # "1pager", "short", "regular", "extended"
    data: ParsedData


@router.post("/parse")
async def parse_input(
    input_file: UploadFile = File(...),
) -> ParsedData:
    """
    Parse the input PDF and return extracted data for user review/editing
    
    Args:
        input_file: Input Template PDF uploaded by user
    
    Returns:
        ParsedData: Extracted fields from PDF
    """
    if not input_file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Input file must be a PDF")
    
    # Save uploaded file temporarily
    handle, temp_path, original_name = await persist_upload(input_file)
    
    try:
        # Parse the PDF
        data = parse_input_pdf(temp_path)
        
        return ParsedData(**data)
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to parse input: {str(e)}")
    
    finally:
        try:
            handle.close()
            os.unlink(temp_path)
        except Exception:
            pass


@router.post("/generate")
async def generate_proposal_endpoint(
    request: GenerateRequest = Body(...),
) -> FileResponse:
    """
    Generate proposal PowerPoint based on edited data
    
    Args:
        request: Contains proposal_type and edited data
    
    Returns:
        FileResponse: Generated PowerPoint file
    """
    proposal_type = request.proposal_type.lower()
    
    # Validate proposal type
    valid_types = ["1pager", "short", "regular", "extended"]
    if proposal_type not in valid_types:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid proposal type. Must be one of: {', '.join(valid_types)}"
        )
    
    # Currently only 1pager and short are implemented
    if proposal_type not in ["1pager", "short"]:
        raise HTTPException(
            status_code=501,
            detail=f"{proposal_type.title()} proposal is not yet implemented. Currently available: 1pager, short"
        )
    
    # Convert ParsedData back to dict
    data = request.data.dict()
    
    # Determine template path
    backend_dir = Path(__file__).parent.parent.parent.parent
    
    if proposal_type == "1pager":
        template_path = backend_dir / "Proposal Templates" / "1 Pager Proposal Template.pptx"
        output_name = f"{data['company']}_1Pager_Proposal.pptx"
    elif proposal_type == "short":
        template_path = backend_dir / "Proposal Templates" / "Short Proposal Template.pptx"
        output_name = f"{data['company']}_Short_Proposal.pptx"
    else:
        # Placeholder for future proposal types
        raise HTTPException(status_code=501, detail=f"{proposal_type} not yet implemented")
    
    if not template_path.exists():
        raise HTTPException(
            status_code=500,
            detail=f"Template not found: {template_path.name}"
        )
    
    # Generate temporary output path
    import tempfile
    temp_dir = tempfile.gettempdir()
    output_path = os.path.join(temp_dir, output_name)
    
    try:
        # Generate the proposal using the centralized, robust, and dynamically scaled helper
        generate_proposal(
            data=data,
            template_pptx_path=str(template_path),
            output_path=output_path,
            proposal_type=proposal_type
        )
        
        if not os.path.exists(output_path):
            raise HTTPException(status_code=500, detail="Proposal generation failed")
        
        # Return file with background task to cleanup
        background = BackgroundTask(lambda: os.unlink(output_path) if os.path.exists(output_path) else None)
        
        return FileResponse(
            path=output_path,
            filename=output_name,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            background=background
        )
    
    except Exception as e:
        # Cleanup on error
        if os.path.exists(output_path):
            try:
                os.unlink(output_path)
            except:
                pass
        raise HTTPException(status_code=500, detail=f"Failed to generate proposal: {str(e)}")
