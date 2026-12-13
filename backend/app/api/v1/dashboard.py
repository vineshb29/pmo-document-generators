from pathlib import Path
from datetime import datetime
from fastapi import APIRouter
from pydantic import BaseModel
from typing import List, Optional

router = APIRouter()

class TemplateInfo(BaseModel):
    id: str
    name: str
    filename: str
    path: str
    extension: str
    tool: str
    lastModified: Optional[str]

@router.get("/templates", response_model=List[TemplateInfo])
async def get_templates():
    backend_dir = Path(__file__).parent.parent.parent.parent
    templates = []
    
    # Check SOW Templates
    sow_dir = backend_dir / "SOW Templates"
    if sow_dir.exists():
        for f in sow_dir.rglob("*"):
            if f.is_file() and f.suffix.lower() in {".docx", ".pptx"} and not f.name.startswith('.'):
                mtime = datetime.fromtimestamp(f.stat().st_mtime).isoformat() + "Z"
                templates.append(TemplateInfo(
                    id=f"sow_{f.relative_to(sow_dir).as_posix()}",
                    name=f.stem,
                    filename=f.name,
                    path=str(f.relative_to(backend_dir)),
                    extension=f.suffix.lstrip('.'),
                    tool="sow",
                    lastModified=mtime
                ))
                
    # Check IFA SOW Templates
    ifa_dir = backend_dir / "IFA SOW Templates"
    if ifa_dir.exists():
        for f in ifa_dir.iterdir():
            if f.is_file() and not f.name.startswith('.'):
                mtime = datetime.fromtimestamp(f.stat().st_mtime).isoformat() + "Z"
                templates.append(TemplateInfo(
                    id=f"ifa_{f.name}",
                    name=f.stem,
                    filename=f.name,
                    path=str(f.relative_to(backend_dir)),
                    extension=f.suffix.lstrip('.'),
                    tool="ifa",
                    lastModified=mtime
                ))
                
    el_dir = backend_dir / "EL Templates"
    if el_dir.exists():
        for f in el_dir.rglob("*.docx"):
            if not f.name.startswith((".", "~$")):
                templates.append(TemplateInfo(
                    id=f"el_{f.relative_to(el_dir).as_posix()}", name=f.stem, filename=f.name,
                    path=str(f.relative_to(backend_dir)), extension="docx", tool="el",
                    lastModified=datetime.fromtimestamp(f.stat().st_mtime).isoformat() + "Z",
                ))

    # Sort templates by name
    templates.sort(key=lambda x: x.name)
    return templates
