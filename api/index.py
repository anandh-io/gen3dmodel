from pathlib import Path
import secrets

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

app = FastAPI(title="SolidBody API", version="1.0.0")
bearer_scheme = HTTPBearer(auto_error=False)
API_TOKEN = "anandh123"


@app.get("/pipeline", response_class=PlainTextResponse)
def get_solidbody_code(
    outer_body: int = Query(
        default=0,
        ge=0,
        le=1,
        description="Outer-body source: 0 uses the manual HU threshold; 1 uses TotalSegmentator.",
    ),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> PlainTextResponse:
    if credentials is None or not secrets.compare_digest(credentials.credentials, API_TOKEN):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    code_path = Path(__file__).resolve().parent.parent / "SolidBody.py"
    script = code_path.read_text(encoding="utf-8")
    mode_setting = "OUTER_BODY_MODE = 0"
    if script.count(mode_setting) != 1:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not configure the requested outer-body mode.",
        )
    script = script.replace(
        mode_setting, "OUTER_BODY_MODE = %d" % outer_body, 1
    )
    return PlainTextResponse(content=script, media_type="text/plain; charset=utf-8")
