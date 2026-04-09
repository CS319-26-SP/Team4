from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User, UserRole


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    """Fetch a single user by email address."""
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()


async def create_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    role: UserRole = UserRole.AUTHOR,
    full_name: str | None = None,
    bilkent_id: str | None = None,
) -> User:
    """Hash the password and persist a new User row."""
    user = User(
        email=email,
        password_hash=hash_password(password),
        role=role.value,
        full_name=full_name,
        bilkent_id=bilkent_id,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def authenticate_user(db: AsyncSession, email: str, password: str) -> User | None:
    """Return the user if credentials are valid, otherwise None."""
    user = await get_user_by_email(db, email)
    if user is None:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def create_token_for_user(user: User) -> str:
    """Build a JWT whose 'sub' claim carries the user id."""
    return create_access_token(data={"sub": str(user.user_id), "role": user.role})
