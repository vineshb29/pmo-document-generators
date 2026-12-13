"""
SOW (Statement of Work) Generation API
Handles Dutch and English SOW documents
"""
import os
from pathlib import Path
from typing import Dict, List, Literal
from fastapi import APIRouter, File, HTTPException, UploadFile, Body
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.utils.uploads import persist_upload
from app.services.sow_generator import (
    LEGACY_TEMPLATES_DIR,
    parse_input_pdf,
    generate_sow,
    format_team_table_emails,
)

router = APIRouter()


class TeamMember(BaseModel):
    """Team member information"""
    name: str
    role: str
    email: str
    phone: str


class ParsedSOWData(BaseModel):
    """Parsed data from input PDF"""
    company: str
    sow_type: str
    conversation_date: str
    scope_name: str
    fee: str
    clarification: str
    signee_name: str
    language: str  # "NL" or "EN"
    team_members: List[TeamMember]
    fy_proposal: str = ""  # For which FY is the proposal (YYYY format)
    fy_period: str = ""    # For which period is the financial year
    sow_number: str = ""  # Optional BC override; blank uses initials/date/01


class GenerateSOWRequest(BaseModel):
    """Request to generate SOW with edited data"""
    data: ParsedSOWData
    output_format: Literal["pptx", "docx"] = "pptx"


@router.post("/parse")
async def parse_sow_input(
    input_file: UploadFile = File(...),
) -> ParsedSOWData:
    """
    Parse the input PDF and return extracted data for user review/editing
    
    Args:
        input_file: Input Template PDF uploaded by user
    
    Returns:
        ParsedSOWData: Extracted fields from PDF
    """
    if not input_file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Input file must be a PDF")
    
    # Save uploaded file temporarily
    handle, temp_path, original_name = await persist_upload(input_file)
    
    try:
        # Parse the PDF
        data = parse_input_pdf(temp_path)
        
        return ParsedSOWData(**data)
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to parse input: {str(e)}")
    
    finally:
        try:
            handle.close()
            os.unlink(temp_path)
        except Exception:
            pass


@router.post("/generate")
async def generate_sow_endpoint(
    request: GenerateSOWRequest = Body(...),
) -> FileResponse:
    """
    Generate SOW PowerPoint based on edited data
    
    Args:
        request: Contains edited SOW data
    
    Returns:
        FileResponse: Generated SOW PowerPoint file
    """
    import logging
    logger = logging.getLogger(__name__)
    
    try:
        # Convert ParsedSOWData to dict
        data = request.data.model_dump()
        logger.info(f"Received request to generate SOW for company: {data.get('company')}, type: {data.get('sow_type')}, language: {data.get('language')}")
    except Exception as e:
        logger.error(f"Failed to parse request data: {str(e)}")
        raise HTTPException(status_code=400, detail=f"Invalid request data: {str(e)}")

    if request.output_format == "docx":
        import re
        import tempfile
        from datetime import datetime
        from app.services.bc_sow_generator import generate_bc_sow
        from app.services.cit_sow_generator import generate_cit_sow
        from app.services.tax_sow_generator import generate_tax_sow

        generators = {"CIT Return": ("CIT", generate_cit_sow),
                      "Business Consulting Services": ("BC", generate_bc_sow),
                      "Tax Compliance/ Advisory": ("Tax", generate_tax_sow)}
        if data["sow_type"] not in generators:
            raise HTTPException(status_code=422, detail="Unsupported Word SOW category")
        category, generator = generators[data["sow_type"]]

        filename = re.sub(r'[<>:"/\\|?*]', '_',
                          f"COMPANY ADVISORY - SOW {category} - {data['company']} - {datetime.now():%Y%m%d}.{request.output_format}")
        # Unique directory prevents concurrent requests for the same client
        # from overwriting or deleting one another's download.
        directory = tempfile.TemporaryDirectory(prefix="word-sow-")
        path = Path(directory.name) / filename
        try:
            await run_in_threadpool(generator, data, path)
        except ValueError as error:
            directory.cleanup()
            raise HTTPException(status_code=422, detail=str(error)) from error
        except Exception:
            directory.cleanup()
            logger.exception("SOW Word generation failed")
            raise HTTPException(status_code=500, detail="SOW Word generation failed; check backend logs")
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        return FileResponse(path, filename=filename, media_type=media_type,
                            background=BackgroundTask(directory.cleanup))
    
    try:
        # Validate language
        language = data.get("language", "EN").upper()
        if language not in ["NL", "EN"]:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid language. Must be 'NL' or 'EN'"
            )
        
        # Save data to a temporary PDF to process (or we can process dict directly)
        # Since generate_sow expects a PDF path, we need to either:
        # 1. Modify generate_sow to accept dict directly
        # 2. Create a temporary PDF (complex)
        # 3. Create an alternative function that accepts dict
        
        # For simplicity, let's create a wrapper that bypasses PDF parsing
        import tempfile
        from app.services.sow_generator import (
            get_today_yyyymmdd,
            replace_text_in_shape,
            replace_text_in_table,
            populate_team_table,
            format_team_table_emails,
            build_template_replacements,
            get_sow_template_filename,
            normalize_sow_type,
        )
        from pptx import Presentation
        import re
        
        # Get the backend directory - more robust path resolution for Vercel
        backend_dir = Path(__file__).parent.parent.parent.parent
        logger.info(f"Backend directory resolved to: {backend_dir}")
        logger.info(f"Backend directory exists: {backend_dir.exists()}")
        logger.info(f"Backend directory absolute path: {backend_dir.absolute()}")
        
        # Determine template based on normalized SOW type and language
        sow_type = normalize_sow_type(data)
        data["sow_type"] = sow_type
        try:
            template_filename = get_sow_template_filename(data, language)
        except ValueError:
            logger.error(f"No template mapping for SOW type '{sow_type}' and language '{language}'")
            raise HTTPException(
                status_code=500,
                detail=f"Template not found for SOW type '{sow_type}' and language '{language}'"
            )
        
        templates_dir = LEGACY_TEMPLATES_DIR
        logger.info(f"Templates directory: {templates_dir}")
        logger.info(f"Templates directory exists: {templates_dir.exists()}")
        
        if templates_dir.exists():
            logger.info(f"Contents of templates directory: {list(templates_dir.iterdir())}")
        
        template_path = templates_dir / template_filename
        logger.info(f"Template path: {template_path}")
        logger.info(f"Template path exists: {template_path.exists()}")
        
        if not template_path.exists():
            logger.error(f"Template file not found at: {template_path}")
            logger.error(f"Looking for: {template_filename}")
            raise HTTPException(
                status_code=500,
                detail=f"Template not found: {template_path} (absolute: {template_path.absolute()})"
            )
        
        # Use today's date (SOW creation date) in YYYYMMDD format for the {{Date}} placeholder
        date_yyyymmdd = get_today_yyyymmdd()
        
        # Load template
        prs = Presentation(str(template_path))
        replacements = build_template_replacements(data)
        
        # Process all slides
        for slide in prs.slides:
            for shape in slide.shapes:
                if shape.has_table:
                    table = shape.table
                    is_team_table = False
                    
                    # Check if this is the team table
                    if len(table.rows) > 0:
                        first_row_text = " ".join([cell.text for cell in table.rows[0].cells]).lower()
                        if any(keyword in first_row_text for keyword in ["name", "role", "email", "phone", "naam", "functie", "telefoon"]):
                            is_team_table = True
                    
                    if is_team_table and data["team_members"]:
                        # Populate team table
                        populate_team_table(table, data["team_members"])
                    
                    # Always do placeholder replacement in tables (catches any remaining placeholders)
                    replace_text_in_table(table, replacements)
                    
                    # If this is team table, format all emails (including pre-existing ones like the lead partner's)
                    if is_team_table:
                        format_team_table_emails(table)
                else:
                    # Regular shape text replacement
                    replace_text_in_shape(shape, replacements)
        
        # Generate output filename: "COMPANY ADVISORY - SOW {{Scope Name}} - {{Client Name}} - {{Date Created}}"
        # Date Created is today's date in YYYYMMDD format
        output_filename = f"COMPANY ADVISORY - SOW {data['sow_type']} - {data['company']} - {date_yyyymmdd}.pptx"
        
        # Clean filename (remove invalid characters)
        output_filename = re.sub(r'[<>:"/\\|?*]', '_', output_filename)
        
        # Save to temporary location
        temp_dir = tempfile.gettempdir()
        output_path = os.path.join(temp_dir, output_filename)
        
        logger.info(f"Saving generated SOW to: {output_path}")
        
        try:
            # Save output
            prs.save(output_path)
            logger.info(f"SOW saved successfully to: {output_path}")
            
            if not os.path.exists(output_path):
                logger.error(f"SOW file was not created at: {output_path}")
                raise HTTPException(status_code=500, detail="SOW generation failed - file not created")
            
            # Return file with background task to cleanup
            background = BackgroundTask(lambda: os.unlink(output_path) if os.path.exists(output_path) else None)
            
            logger.info(f"Returning SOW file: {output_filename}")
            return FileResponse(
                path=output_path,
                filename=output_filename,
                media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                background=background
            )
        
        except HTTPException:
            # Re-raise HTTP exceptions
            raise
        except Exception as e:
            # Cleanup on error
            logger.error(f"Error during SOW generation: {str(e)}", exc_info=True)
            if os.path.exists(output_path):
                try:
                    os.unlink(output_path)
                except:
                    pass
            raise HTTPException(status_code=500, detail=f"Failed to generate SOW: {str(e)}")
    
    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        # Catch any unexpected errors at the top level
        logger.error(f"Unexpected error in generate_sow_endpoint: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Unexpected error generating SOW: {str(e)}")


@router.post("/generate-from-pdf")
async def generate_sow_from_pdf(
    input_file: UploadFile = File(...),
) -> FileResponse:
    """
    Generate SOW PowerPoint directly from input PDF (one-step process)
    
    Args:
        input_file: Input Template PDF uploaded by user
    
    Returns:
        FileResponse: Generated SOW PowerPoint file
    """
    if not input_file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Input file must be a PDF")
    
    # Save uploaded file temporarily
    handle, temp_path, original_name = await persist_upload(input_file)
    
    try:
        # Generate SOW directly
        import tempfile
        output_dir = tempfile.gettempdir()
        
        output_path = generate_sow(temp_path, output_dir=output_dir)
        
        if not os.path.exists(output_path):
            raise HTTPException(status_code=500, detail="SOW generation failed")
        
        # Get filename from path
        output_filename = Path(output_path).name
        
        # Return file with background task to cleanup both temp files
        def cleanup():
            try:
                if os.path.exists(output_path):
                    os.unlink(output_path)
            except:
                pass
            try:
                handle.close()
                os.unlink(temp_path)
            except:
                pass
        
        background = BackgroundTask(cleanup)
        
        return FileResponse(
            path=output_path,
            filename=output_filename,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            background=background
        )
    
    except Exception as e:
        # Cleanup on error
        try:
            handle.close()
            os.unlink(temp_path)
        except:
            pass
        raise HTTPException(status_code=500, detail=f"Failed to generate SOW: {str(e)}")
