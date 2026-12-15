import enum
from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, Enum, Text
from database import Base


class UserRole(str, enum.Enum):
    BOSS = "boss"
    ACCOUNTANT = "accountant"
    DESIGNER = "designer"
    PROGRAMMER = "programmer"


class ProjectStatus(str, enum.Enum):
    PENDING_BUDGET = "pending_budget"
    PENDING_DESIGN = "pending_design"
    PENDING_DEVELOPMENT = "pending_development"
    PENDING_RELEASE = "pending_release"
    RELEASED = "released"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    password = Column(String, nullable=False)  # Для навчального проєкту (у продакшені хешувати через bcrypt)
    role = Column(Enum(UserRole), unique=True, nullable=False)
    is_frozen = Column(Boolean, default=True, nullable=False)
    telegram_chat_id = Column(String, nullable=True)


class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=False)
    budget = Column(Float, nullable=False)
    design_url = Column(String, nullable=True)
    code_url = Column(String, nullable=True)
    status = Column(Enum(ProjectStatus), default=ProjectStatus.PENDING_BUDGET, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)