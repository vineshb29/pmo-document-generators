from fastapi import APIRouter, Query
from app.core.config import settings
from app.core import llm_client

router = APIRouter()


@router.get("")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/llm")
async def health_llm(test: bool = Query(default=False, description="If true, perform a tiny chat call for a live check")):
    diagnostics = llm_client.diagnostics()
    present = {
        "AZURE_OPENAI_ENDPOINT": bool(settings.AZURE_OPENAI_ENDPOINT),
        "AZURE_OPENAI_API_KEY": bool(settings.AZURE_OPENAI_API_KEY),
        "ANSWER_DEPLOYMENT": bool(settings.ANSWER_DEPLOYMENT),
    }
    result: dict = {"env_present": present, "diagnostics": diagnostics}
    if test:
        try:
            txt = llm_client.chat(system="You are a helpful assistant.", user="Reply with: pong", max_tokens=5)
            result["live_test"] = txt.strip()
        except Exception as exc:
            result["live_test_error"] = str(exc)
    return result
