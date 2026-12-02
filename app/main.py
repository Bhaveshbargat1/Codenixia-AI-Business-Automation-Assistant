"""FastAPI application entry point and template routes."""

from __future__ import annotations

from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.config import Settings, get_settings
from app.db.database import Database
from app.routes.api import router as api_router
from app.services.knowledge_service import KnowledgeService
from app.services.llm_service import LLMService

BASE_DIR = Path(__file__).resolve().parent


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = custom_settings or get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="AI-Powered Business Automation Assistant with Lead Capture, Automation Workflows & Admin Dashboard.",
    )

    app.state.settings = settings
    app.state.db = Database(settings.database_path)
    app.state.kb = KnowledgeService()
    app.state.llm = LLMService(settings)

    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    app.include_router(api_router)

    @app.get("/", response_class=HTMLResponse)
    def login_page(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"app_name": settings.app_name},
        )

    @app.get("/client", response_class=HTMLResponse)
    def client_page(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={"app_name": settings.app_name},
        )

    @app.get("/admin", response_class=HTMLResponse)
    def admin_page(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="admin.html",
            context={"app_name": settings.app_name},
        )

    return app


app = create_app()
