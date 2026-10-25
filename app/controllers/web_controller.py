from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

VIEWS_DIR = Path(__file__).resolve().parent.parent / "views"

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def home():
    return (VIEWS_DIR / "index.html").read_text(encoding="utf-8")


@router.get("/health")
def health():
    return {"status": "ok"}
