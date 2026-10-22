from pathlib import Path
import secrets

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

app = FastAPI(title="SolidBody API", version="1.0.0")
bearer_scheme = HTTPBearer(auto_error=False)
API_TOKEN = "anandh123"


@app.get("/pipeline", response_class=PlainTextResponse)
def get_solidbody_code(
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
    return PlainTextResponse(content=script, media_type="text/plain; charset=utf-8")
