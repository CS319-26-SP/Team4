from fastapi import APIRouter
from fastapi.responses import JSONResponse

from models.schemas import SubmissionRequest
from services import pipeline


router = APIRouter()


@router.post("/submissions")
async def create_submission(payload: SubmissionRequest) -> JSONResponse:
    try:
        result = await pipeline.run(
            str(payload.overleaf_url),
            add_comments=payload.add_comments,
        )
        return JSONResponse(
            content={"status": "completed", **result.model_dump()},
        )
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={"status": "failed", "error": str(exc)},
        )
