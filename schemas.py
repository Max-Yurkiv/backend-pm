from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field
from models import UserRole, ProjectStatus


class LoginRequest(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    role: UserRole
    is_frozen: bool
    telegram_chat_id: Optional[str] = None

    class Config:
        from_attributes = True


class ProjectCreate(BaseModel):
    title: str = Field(..., min_length=3, example="CRM система для логістики")
    description: str = Field(..., min_length=10, example="Веб-додаток для відстеження вантажів")
    budget: float = Field(..., gt=0, example=15000.0)


class DesignSubmit(BaseModel):
    design_url: str = Field(..., example="https://figma.com/file/example-design")


class CodeSubmit(BaseModel):
    code_url: str = Field(..., example="https://github.com/company/crm-release")


class ProjectOut(BaseModel):
    id: int
    title: str
    description: str
    budget: float
    design_url: Optional[str] = None
    code_url: Optional[str] = None
    status: ProjectStatus
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True