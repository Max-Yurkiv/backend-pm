from typing import List
from fastapi import FastAPI, Depends, HTTPException, Header, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from database import Base, engine, get_db, SessionLocal
from models import User, Project, UserRole, ProjectStatus
from schemas import LoginRequest, UserOut, ProjectCreate, DesignSubmit, CodeSubmit, ProjectOut
from telegram_service import send_telegram_message

# Створення таблиць у БД
Base.metadata.create_all(bind=engine)

app = FastAPI(title="IT Company Workflow API", version="1.0.0")

# Дозволяємо запити з фронтенду (CORS)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def seed_users():
    """Створює 4 базові ролі при першому запуску, якщо БД порожня."""
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            default_users = [
                User(username="boss", password="123", role=UserRole.BOSS, is_frozen=False),
                User(username="accountant", password="123", role=UserRole.ACCOUNTANT, is_frozen=True),
                User(username="designer", password="123", role=UserRole.DESIGNER, is_frozen=True),
                User(username="programmer", password="123", role=UserRole.PROGRAMMER, is_frozen=True),
            ]
            db.add_all(default_users)
            db.commit()
    finally:
        db.close()


seed_users()


def get_current_user(
    x_user_role: str = Header(..., description="Роль користувача: boss, accountant, designer, programmer"),
    db: Session = Depends(get_db)
) -> User:
    try:
        role_enum = UserRole(x_user_role.lower())
    except ValueError:
        raise HTTPException(status_code=400, detail="Невідома роль користувача")

    user = db.query(User).filter(User.role == role_enum).first()
    if not user:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    return user


def freeze_if_no_tasks(db: Session, user: User, stage_status: ProjectStatus, current_project_id: int):
    """Заморожує користувача, лише якщо на його етапі більше немає інших активних проєктів."""
    remaining = (
        db.query(Project)
        .filter(Project.status == stage_status, Project.id != current_project_id)
        .count()
    )
    if remaining == 0:
        user.is_frozen = True

        
def require_active_role(expected_role: UserRole):
    """Перевіряє, чи має користувач потрібну роль і чи НЕ заморожений його акаунт."""
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role != expected_role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Доступ заборонено. Ця дія лише для ролі: {expected_role.value}"
            )
        if user.is_frozen:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Ваш акаунт заморожено! Дочекайтеся завершення попереднього етапу."
            )
        return user
    return dependency


# --- АВТОРИЗАЦІЯ ТА КОРИСТУВАЧІ ---

@app.post("/auth/login", response_model=UserOut, tags=["Auth"])
def login(data: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == data.username, User.password == data.password).first()
    if not user:
        raise HTTPException(status_code=401, detail="Невірний логін або пароль")
    return user


@app.get("/users", response_model=List[UserOut], tags=["Users"])
def get_all_users(db: Session = Depends(get_db)):
    """Показує статус заморозки всіх 4 акаунтів."""
    return db.query(User).all()


# --- ПРОЄКТИ ТА WORKFLOW ---

@app.get("/projects", response_model=List[ProjectOut], tags=["Projects"])
def get_projects(db: Session = Depends(get_db)):
    return db.query(Project).order_by(Project.id.desc()).all()


@app.post("/projects", response_model=ProjectOut, tags=["Workflow"])
def boss_create_project(
    project_data: ProjectCreate,
    boss: User = Depends(require_active_role(UserRole.BOSS)),
    db: Session = Depends(get_db)
):
    """КРОК 1: Бос створює проєкт і розморожує Бухгалтера."""
    project = Project(
        title=project_data.title,
        description=project_data.description,
        budget=project_data.budget,
        status=ProjectStatus.PENDING_BUDGET
    )
    db.add(project)

    # Розморожуємо бухгалтера
    accountant = db.query(User).filter(User.role == UserRole.ACCOUNTANT).first()
    accountant.is_frozen = False
    db.commit()
    db.refresh(project)

    send_telegram_message(
        accountant.telegram_chat_id,
        f"💼 <b>Новий проєкт від Боса!</b>\n"
        f"Назва: {project.title}\n"
        f"Опис: {project.description}\n"
        f"Бюджет: <b>${project.budget}</b>\n\n"
        f"🔓 Ваш акаунт розморожено. Потрібно затвердити бюджет (ID проєкту: {project.id})."
    )
    return project


@app.post("/projects/{project_id}/approve-budget", response_model=ProjectOut, tags=["Workflow"])
def accountant_approve_budget(
    project_id: int,
    accountant: User = Depends(require_active_role(UserRole.ACCOUNTANT)),
    db: Session = Depends(get_db)
):
    """КРОК 2: Бухгалтер затверджує бюджет -> заморожується сам, розморожує Дизайнера."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project or project.status != ProjectStatus.PENDING_BUDGET:
        raise HTTPException(status_code=400, detail="Проєкт не знайдено або бюджет вже оброблено")

    project.status = ProjectStatus.PENDING_DESIGN
    freeze_if_no_tasks(db, accountant, ProjectStatus.PENDING_BUDGET, project.id)

    designer = db.query(User).filter(User.role == UserRole.DESIGNER).first()
    designer.is_frozen = False
    db.commit()
    db.refresh(project)

    send_telegram_message(
        designer.telegram_chat_id,
        f"🎨 <b>Бюджет затверджено! Час робити дизайн.</b>\n"
        f"Проєкт: {project.title}\n"
        f"Опис: {project.description}\n\n"
        f"🔓 Ваш акаунт розморожено. Завантажте дизайн ПЗ (ID проєкту: {project.id})."
    )
    return project


@app.post("/projects/{project_id}/submit-design", response_model=ProjectOut, tags=["Workflow"])
def designer_submit_design(
    project_id: int,
    data: DesignSubmit,
    designer: User = Depends(require_active_role(UserRole.DESIGNER)),
    db: Session = Depends(get_db)
):
    """КРОК 3: Дизайнер закидає дизайн -> заморожується сам, розморожує Програміста."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project or project.status != ProjectStatus.PENDING_DESIGN:
        raise HTTPException(status_code=400, detail="Проєкт не очікує дизайн")

    project.design_url = data.design_url
    project.status = ProjectStatus.PENDING_DEVELOPMENT
    freeze_if_no_tasks(db, designer, ProjectStatus.PENDING_DESIGN, project.id)

    programmer = db.query(User).filter(User.role == UserRole.PROGRAMMER).first()
    programmer.is_frozen = False
    db.commit()
    db.refresh(project)

    send_telegram_message(
        programmer.telegram_chat_id,
        f"💻 <b>Дизайн готовий! Можна починати розробку.</b>\n"
        f"Проєкт: {project.title}\n"
        f"Дизайн: {project.design_url}\n\n"
        f"🔓 Ваш акаунт розморожено. Чекаємо на код (ID проєкту: {project.id})."
    )
    return project


@app.post("/projects/{project_id}/submit-code", response_model=ProjectOut, tags=["Workflow"])
def programmer_submit_code(
    project_id: int,
    data: CodeSubmit,
    programmer: User = Depends(require_active_role(UserRole.PROGRAMMER)),
    db: Session = Depends(get_db)
):
    """КРОК 4: Програміст здає проєкт -> заморожується сам, сповіщає Боса."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project or project.status != ProjectStatus.PENDING_DEVELOPMENT:
        raise HTTPException(status_code=400, detail="Проєкт не на етапі розробки")

    project.code_url = data.code_url
    project.status = ProjectStatus.PENDING_RELEASE
    freeze_if_no_tasks(db, programmer, ProjectStatus.PENDING_DEVELOPMENT, project.id)

    boss = db.query(User).filter(User.role == UserRole.BOSS).first()
    db.commit()
    db.refresh(project)

    send_telegram_message(
        boss.telegram_chat_id,
        f"🚀 <b>Програміст завершив розробку!</b>\n"
        f"Проєкт: {project.title}\n"
        f"Код/Реліз: {project.code_url}\n\n"
        f"Потрібне ваше фінальне затвердження релізу (ID проєкту: {project.id})."
    )
    return project


@app.post("/projects/{project_id}/approve-release", response_model=ProjectOut, tags=["Workflow"])
def boss_approve_release(
    project_id: int,
    boss: User = Depends(require_active_role(UserRole.BOSS)),
    db: Session = Depends(get_db)
):
    """КРОК 5: Бос затверджує фінальний реліз."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project or project.status != ProjectStatus.PENDING_RELEASE:
        raise HTTPException(status_code=400, detail="Проєкт ще не готовий до релізу")

    project.status = ProjectStatus.RELEASED
    db.commit()
    db.refresh(project)

    all_users = db.query(User).all()
    sent_chats = set()
    for user in all_users:
        if user.telegram_chat_id and user.telegram_chat_id not in sent_chats:
            send_telegram_message(
                user.telegram_chat_id,
                f"🎉 <b>РЕЛІЗ ЗАТВЕРДЖЕНО!</b>\n"
                f"Проєкт «{project.title}» успішно завершено та передано замовнику."
            )
            sent_chats.add(user.telegram_chat_id)

    return project