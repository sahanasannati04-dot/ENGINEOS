from pydantic import BaseModel, ConfigDict, HttpUrl, field_validator

from app.services.repository.url_security import (
    validate_repository_url,
)
from datetime import datetime

class RepositoryCreate(BaseModel):
    name: str
    url: HttpUrl
    default_branch: str = "main"
    language: str | None = None

    @field_validator("url")
    @classmethod
    def validate_url(cls, value):
        validate_repository_url(str(value))
        return value


class RepositoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    url: HttpUrl
    default_branch: str
    language: str | None
    status: str
    workspace_id: str | None = None
    project_id: int
    created_at: datetime
    updated_at: datetime