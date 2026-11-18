import pytest
import uuid
from unittest.mock import MagicMock
from sqlalchemy import select

from app.core.config import Settings
from app.core.database import AsyncSessionLocal
from app.core.security import verify_password
from app.models.user import User, UserRole
from app.services.seed import create_or_seed_admin


@pytest.fixture
def test_admin_credentials():
    random_id = uuid.uuid4().hex[:6]
    return {
        "email": f"fixture_admin_{random_id}@example.com",
        "password": "TestAdminPass_#99X!",
    }


@pytest.mark.asyncio
async def test_admin_seeding_fails_when_credentials_missing():
    """Verify seeding fails with a clear ValueError if ADMIN_EMAIL or ADMIN_PASSWORD is missing."""
    # Case 1: Both missing
    mock_settings_empty = MagicMock(spec=Settings)
    mock_settings_empty.ADMIN_EMAIL = None
    mock_settings_empty.ADMIN_PASSWORD = None

    with pytest.raises(ValueError) as exc_info:
        await create_or_seed_admin(mock_settings_empty)
    assert "ADMIN_EMAIL and ADMIN_PASSWORD must be set in .env" in str(exc_info.value)

    # Case 2: Email missing
    mock_settings_no_email = MagicMock(spec=Settings)
    mock_settings_no_email.ADMIN_EMAIL = ""
    mock_settings_no_email.ADMIN_PASSWORD = "SomePassword123!"

    with pytest.raises(ValueError) as exc_info:
        await create_or_seed_admin(mock_settings_no_email)
    assert "ADMIN_EMAIL and ADMIN_PASSWORD must be set in .env" in str(exc_info.value)

    # Case 3: Password missing
    mock_settings_no_pass = MagicMock(spec=Settings)
    mock_settings_no_pass.ADMIN_EMAIL = "admin@example.com"
    mock_settings_no_pass.ADMIN_PASSWORD = ""

    with pytest.raises(ValueError) as exc_info:
        await create_or_seed_admin(mock_settings_no_pass)
    assert "ADMIN_EMAIL and ADMIN_PASSWORD must be set in .env" in str(exc_info.value)


@pytest.mark.asyncio
async def test_admin_seeding_succeeds_with_env_values(test_admin_credentials):
    """Verify seeding succeeds when valid credentials are provided via settings."""
    email = test_admin_credentials["email"]
    password = test_admin_credentials["password"]

    mock_settings = MagicMock(spec=Settings)
    mock_settings.ADMIN_EMAIL = email
    mock_settings.ADMIN_PASSWORD = password

    admin_user = await create_or_seed_admin(mock_settings)
    assert admin_user is not None
    assert admin_user.email == email.lower()
    assert admin_user.role == UserRole.ADMIN
    assert admin_user.is_active is True

    # Verify user in database
    async with AsyncSessionLocal() as session:
        stmt = select(User).where(User.email == email.lower())
        result = await session.execute(stmt)
        user = result.scalar_one_or_none()
        assert user is not None
        assert user.role == UserRole.ADMIN
        assert verify_password(password, user.password_hash) is True

    # Verify idempotency: seeding again does not create a duplicate
    reseeded = await create_or_seed_admin(mock_settings)
    assert reseeded.email == email.lower()
