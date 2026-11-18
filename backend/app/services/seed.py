from typing import Optional
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.database import AsyncSessionLocal
from app.core.security import hash_password
from app.models.user import User, UserRole


async def create_or_seed_admin(settings: Optional[Settings] = None) -> User:
    """
    Seed or update the system administrator account using credentials from .env.
    
    Fails with a clear ValueError if ADMIN_EMAIL or ADMIN_PASSWORD is not set.
    """
    if settings is None:
        settings = get_settings()

    email = (settings.ADMIN_EMAIL or "").strip().lower()
    password = settings.ADMIN_PASSWORD or ""

    if not email or not password:
        raise ValueError(
            "Admin seeding failed: ADMIN_EMAIL and ADMIN_PASSWORD must be set in .env. "
            "Please configure both variables before running the seed step."
        )

    async with AsyncSessionLocal() as session:
        stmt = select(User).where(User.email == email)
        result = await session.execute(stmt)
        existing_admin = result.scalar_one_or_none()

        if existing_admin:
            existing_admin.role = UserRole.ADMIN
            existing_admin.is_active = True
            await session.commit()
            await session.refresh(existing_admin)
            return existing_admin

        admin_user = User(
            name="System Administrator",
            email=email,
            password_hash=hash_password(password),
            role=UserRole.ADMIN,
            is_active=True,
        )
        session.add(admin_user)
        await session.commit()
        await session.refresh(admin_user)
        return admin_user
