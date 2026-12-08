from datetime import datetime
from enum import Enum
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator
from schemas.auth import _validate_email


class ProjectRole(str, Enum):
    OWNER = "owner"
    COLLABORATOR = "collaborator"


ROLE_RANK: dict[ProjectRole, int] = {
    ProjectRole.COLLABORATOR: 1,
    ProjectRole.OWNER: 2,
}


class CreateProjectRequest(BaseModel):
    name: str = Field(
        ..., min_length=1, max_length=100, examples=["Customer Support Bot"]
    )
    description: Optional[str] = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Project name cannot be blank")
        return cleaned


class UpdateProjectRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Project name cannot be blank")
        return cleaned


class ProjectResponse(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    owner_id: UUID
    role: ProjectRole
    created_at: datetime
    updated_at: datetime


class AddProjectMemberRequest(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _validate_email(value)


class ProjectMemberResponse(BaseModel):
    user_id: UUID
    email: str
    full_name: Optional[str] = None
    role: ProjectRole
    joined_at: datetime


class ProjectMemberListResponse(BaseModel):
    items: List[ProjectMemberResponse]
