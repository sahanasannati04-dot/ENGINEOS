
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="AI-powered software engineering automation platform",
    debug=settings.debug,
    docs_url=(
        None
        if settings.environment.strip().lower() == "production"
        else "/docs"
    ),
    redoc_url=(
        None
        if settings.environment.strip().lower() == "production"
        else "/redoc"
    ),
    openapi_url=(
        None
        if settings.environment.strip().lower() == "production"
        else "/openapi.json"
    ),
)

# Allow the local Next.js frontend to call the FastAPI backend.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api/v1")
