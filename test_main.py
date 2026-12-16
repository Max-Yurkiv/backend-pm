from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, get_db
from main import app
from models import User, UserRole

# Окрема тестова БД у пам'яті
SQLALCHEMY_TEST_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(
    SQLALCHEMY_TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_database():
    """Перед кожним тестом створює чисту БД і додає 4 базові ролі."""
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    db.add_all([
        User(username="boss", password="123", role=UserRole.BOSS, is_frozen=False, telegram_chat_id="1001"),
        User(username="accountant", password="123", role=UserRole.ACCOUNTANT, is_frozen=True, telegram_chat_id="1002"),
        User(username="designer", password="123", role=UserRole.DESIGNER, is_frozen=True, telegram_chat_id="1003"),
        User(username="programmer", password="123", role=UserRole.PROGRAMMER, is_frozen=True, telegram_chat_id="1004"),
    ])
    db.commit()
    db.close()
    yield
    Base.metadata.drop_all(bind=engine)


def test_login_success_and_fail():
    # Успішний вхід
    res = client.post("/auth/login", json={"username": "boss", "password": "123"})
    assert res.status_code == 200
    assert res.json()["role"] == "boss"
    assert res.json()["is_frozen"] is False

    # Невірний пароль
    res_fail = client.post("/auth/login", json={"username": "boss", "password": "wrong"})
    assert res_fail.status_code == 401


def test_frozen_account_cannot_act():
    # Бухгалтер заморожений на старті — дія має бути заблокована
    res = client.post("/projects/1/approve-budget", headers={"x-user-role": "accountant"})
    assert res.status_code == 403
    assert "заморожено" in res.json()["detail"].lower()


@patch("main.send_telegram_message")
def test_full_project_workflow(mock_tg):
    # 1. Бос створює проєкт
    res = client.post(
        "/projects",
        headers={"x-user-role": "boss"},
        json={"title": "CRM система", "description": "Опис CRM системи для логістики", "budget": 10000},
    )
    assert res.status_code == 200
    project_id = res.json()["id"]
    assert res.json()["status"] == "pending_budget"
    assert mock_tg.call_count == 1  # Сповіщення бухгалтеру

    # Перевіряємо, що бухгалтер розморозився
    users = {u["role"]: u for u in client.get("/users").json()}
    assert users["accountant"]["is_frozen"] is False

    # 2. Бухгалтер затверджує бюджет
    res = client.post(f"/projects/{project_id}/approve-budget", headers={"x-user-role": "accountant"})
    assert res.status_code == 200
    assert res.json()["status"] == "pending_design"

    users = {u["role"]: u for u in client.get("/users").json()}
    assert users["accountant"]["is_frozen"] is True
    assert users["designer"]["is_frozen"] is False

    # 3. Дизайнер здає дизайн
    res = client.post(
        f"/projects/{project_id}/submit-design",
        headers={"x-user-role": "designer"},
        json={"design_url": "https://figma.com/file/crm-design"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "pending_development"

    users = {u["role"]: u for u in client.get("/users").json()}
    assert users["designer"]["is_frozen"] is True
    assert users["programmer"]["is_frozen"] is False

    # 4. Програміст здає код
    res = client.post(
        f"/projects/{project_id}/submit-code",
        headers={"x-user-role": "programmer"},
        json={"code_url": "https://github.com/company/crm"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "pending_release"

    users = {u["role"]: u for u in client.get("/users").json()}
    assert users["programmer"]["is_frozen"] is True

    # 5. Бос затверджує фінальний реліз
    res = client.post(f"/projects/{project_id}/approve-release", headers={"x-user-role": "boss"})
    assert res.status_code == 200
    assert res.json()["status"] == "released"
    # Всього 4 сповіщення по етапах + 4 фінальних усім учасникам = 8
    assert mock_tg.call_count == 8


@patch("main.send_telegram_message")
def test_bug_multiple_projects_freeze_accountant(mock_tg):
    """
    Тест спеціально відтворює Баг #1:
    якщо Бос створює 2 проєкти підряд, після затвердження першого
    Бухгалтер заморожується і не може затвердити другий.
    """
    p1 = client.post(
        "/projects",
        headers={"x-user-role": "boss"},
        json={"title": "Проєкт 1", "description": "Детальний опис першого проєкту", "budget": 5000},
    ).json()["id"]

    p2 = client.post(
        "/projects",
        headers={"x-user-role": "boss"},
        json={"title": "Проєкт 2", "description": "Детальний опис другого проєкту", "budget": 7000},
    ).json()["id"]

    # Бухгалтер затверджує перший проєкт — успішно
    res1 = client.post(f"/projects/{p1}/approve-budget", headers={"x-user-role": "accountant"})
    assert res1.status_code == 200

    # Бухгалтер намагається затвердити другий проєкт — має бути 200, але через баг буде 403
    res2 = client.post(f"/projects/{p2}/approve-budget", headers={"x-user-role": "accountant"})
    assert res2.status_code == 200