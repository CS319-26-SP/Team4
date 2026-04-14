from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password, verify_password
from app.models.lab import Lab, LabDirector, LabMember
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
    """Hash the password and persist a new User row.

    Callers decide the role — HTTP handlers must NOT forward a client-
    supplied role here. The public /auth/register endpoint always pins
    this to UserRole.AUTHOR; /auth/register-coordinator pins it to
    UserRole.LAB_DIRECTOR.
    """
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


async def get_lab_by_name(db: AsyncSession, name: str) -> Lab | None:
    """Fetch a single lab by its unique name."""
    result = await db.execute(select(Lab).where(Lab.name == name))
    return result.scalar_one_or_none()


async def create_coordinator_with_lab(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    full_name: str,
    lab_name: str,
) -> tuple[User, Lab]:
    """Create a lab_director user, a Lab, and the membership/director rows
    atomically. Caller is expected to have already validated email/lab-name
    uniqueness at the HTTP layer so we can 409 cleanly."""
    user = User(
        email=email,
        password_hash=hash_password(password),
        role=UserRole.LAB_DIRECTOR.value,
        full_name=full_name,
    )
    lab = Lab(name=lab_name)
    db.add_all([user, lab])
    # Flush so both rows have their primary keys before we reference them.
    await db.flush()

    db.add_all(
        [
            LabMember(user_id=user.user_id, lab_id=lab.lab_id),
            LabDirector(user_id=user.user_id, lab_id=lab.lab_id),
        ]
    )
    await db.commit()
    await db.refresh(user)
    await db.refresh(lab)
    return user, lab


async def load_user_labs(db: AsyncSession, user_id) -> list[dict]:
    """Return a list of {lab_id, name, is_director, joined_at} for every lab
    a user belongs to. Used by /auth/login, /auth/register, and /auth/me so
    the client can decide which dashboard to show without a second round-
    trip. Ordered by joined_at asc so the UI's "first lab" is deterministic."""
    member_stmt = (
        select(Lab, LabMember, LabDirector)
        .join(LabMember, LabMember.lab_id == Lab.lab_id)
        .outerjoin(
            LabDirector,
            (LabDirector.lab_id == Lab.lab_id) & (LabDirector.user_id == user_id),
        )
        .where(LabMember.user_id == user_id)
        .order_by(LabMember.joined_at.asc())
    )
    result = await db.execute(member_stmt)
    rows = result.all()
    return [
        {
            "lab_id": lab.lab_id,
            "name": lab.name,
            "is_director": director is not None,
            "joined_at": member.joined_at,
        }
        for (lab, member, director) in rows
    ]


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
