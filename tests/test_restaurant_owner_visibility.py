"""식당 조회 응답의 소유자 정보가 X-User-ID를 가진 호출자에게만 나가는지 확인합니다."""

from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import app.services.user_service as user_service
from app.models.associations import restaurant_manager_association
from app.models.user import User
from app.routers.restaurants import router
from app.utils.db import get_db

OWNER = "test-user"
MANAGER = "test-manager"
OWNER_KEYS = ("owner", "owner_user_id", "owner_profile")
PATHS = ("/restaurants/", "/restaurants/1")


@pytest_asyncio.fixture
async def api(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[AsyncClient, None]:
    """Keycloak 프로필 조회만 가짜로 바꾼 HTTP 클라이언트."""

    async def fake_profile(user_id: str) -> dict[str, str | None]:
        return {
            "user_id": user_id,
            "display_name": "가짜 주인",
            "username": "fake-owner",
            "email": "owner@example.test",
        }

    monkeypatch.setattr(user_service, "get_cached_user_profile", fake_profile)

    manager = User(user_id=MANAGER)
    db.add(manager)
    await db.flush()
    await db.execute(
        restaurant_manager_association.insert().values(
            restaurant_id=1, user_id=manager.id
        )
    )
    await db.commit()

    app = FastAPI()
    app.include_router(router)

    async def override_db() -> AsyncGenerator[AsyncSession, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        yield client


def _first(body: dict) -> dict:
    data = body["data"]
    return next(r for r in data if r["id"] == 1) if isinstance(data, list) else data


@pytest.mark.asyncio
@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("headers", [{}, {"X-User-ID": ""}])
async def test_anonymous_response_has_no_owner_info(
    api: AsyncClient, path: str, headers: dict[str, str]
) -> None:
    """비로그인 응답은 소유자 값만 비고 나머지는 로그인 응답과 같다."""
    anonymous = await api.get(path, headers=headers)
    internal = await api.get(path, headers={"X-User-ID": OWNER})

    assert anonymous.status_code == 200
    assert OWNER not in anonymous.text
    assert "example.test" not in anonymous.text
    assert all(_first(anonymous.json())[key] is None for key in OWNER_KEYS)

    expected = _first(internal.json()) | dict.fromkeys(OWNER_KEYS)
    assert _first(anonymous.json()) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("path", PATHS)
async def test_internal_caller_still_gets_owner_info(
    api: AsyncClient, path: str
) -> None:
    """X-User-ID를 붙이는 학식 웹·챗봇의 응답은 그대로다."""
    response = await api.get(path, headers={"X-User-ID": OWNER})

    restaurant = _first(response.json())
    assert restaurant["owner"] == 1
    assert restaurant["owner_user_id"] == OWNER
    assert restaurant["owner_profile"]["email"] == "owner@example.test"


@pytest.mark.asyncio
@pytest.mark.parametrize("param", ["owner_user_id", "manager_user_id"])
@pytest.mark.parametrize("value", [OWNER, MANAGER, "nobody"])
async def test_user_filters_require_user_id(
    api: AsyncClient, param: str, value: str
) -> None:
    """사용자 필터는 X-User-ID가 없으면 401이다."""
    response = await api.get("/restaurants/", params={param: value})
    assert response.status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("param", "user_id", "expected"),
    [("owner_user_id", OWNER, {1, 2}), ("manager_user_id", MANAGER, {1})],
)
async def test_internal_user_filters_still_work(
    api: AsyncClient, param: str, user_id: str, expected: set[int]
) -> None:
    """챗봇의 내 식당 조회(소유자·매니저 필터)는 그대로 동작한다."""
    response = await api.get(
        "/restaurants/", params={param: user_id}, headers={"X-User-ID": user_id}
    )
    assert {item["id"] for item in response.json()["data"]} == expected


@pytest.mark.asyncio
async def test_empty_user_id_header_is_unauthenticated(
    api: AsyncClient, db: AsyncSession
) -> None:
    """빈 X-User-ID는 401이고 사용자를 만들지 않는다."""
    response = await api.get("/restaurants/requests", headers={"X-User-ID": ""})
    assert response.status_code == 401
    assert await db.scalar(select(User).where(User.user_id == "")) is None
