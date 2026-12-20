from datetime import datetime
from enum import Enum
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.auth import validate_email_address
from app.schemas.hygiene import reject_nul_bytes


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
        reject_nul_bytes(value, "Project name")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Project name cannot be blank")
        return cleaned

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return reject_nul_bytes(value, "Project description")


class UpdateProjectRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        reject_nul_bytes(value, "Project name")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Project name cannot be blank")
        return cleaned

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return reject_nul_bytes(value, "Project description")

    @model_validator(mode="after")
    def validate_update_fields(self) -> "UpdateProjectRequest":
        if not self.model_fields_set:
            raise ValueError("At least one of 'name' or 'description' must be provided")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Project name cannot be null")
        return self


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
        return validate_email_address(value)


class ProjectMemberResponse(BaseModel):
    user_id: UUID
    email: str
    full_name: Optional[str] = None
    role: ProjectRole
    joined_at: datetime


class DeleteProjectResponse(BaseModel):
    status: Literal["deleted"] = "deleted"
    project_id: str


class RemoveProjectMemberResponse(BaseModel):
    status: Literal["removed"] = "removed"
    user_id: UUID
