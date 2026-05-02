from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password, verify_password
from app.models.lab import Lab, LabDirector, LabMember
from app.models.lab_request import LabRequest
from app.models.user import User
from app.utils.email import (
    generate_verification_token,
    send_verification_email,
    send_welcome_email,
    send_forgot_password_email,
    send_password_changed_email,
)


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    """Fetch a single user by email address."""
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()


async def create_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    full_name: str | None = None,
    bilkent_id: str | None = None,
) -> User:
    """Hash the password, generate an email-verification token, persist the
    User row, and fire off a verification email via Resend.

    Roles are now derived from lab membership + ``is_system_admin``, so
    no role is pinned here. Lab-director onboarding goes through
    ``create_coordinator_with_lab`` which inserts the LabDirector row.
    """
    token = generate_verification_token()
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
        bilkent_id=bilkent_id,
        is_email_verified=False,
        email_verification_token=token,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    # Send verification email (non-blocking in dev when no API key)
    send_verification_email(to_email=email, name=full_name, token=token)

    return user


async def get_lab_by_name(db: AsyncSession, name: str) -> Lab | None:
    """Fetch a single lab by its unique name."""
    result = await db.execute(select(Lab).where(Lab.name == name))
    return result.scalar_one_or_none()


async def has_pending_lab_request_for_email(db: AsyncSession, email: str) -> bool:
    result = await db.execute(
        select(LabRequest).where(LabRequest.email == email, LabRequest.status == "pending")
    )
    return result.scalar_one_or_none() is not None


async def has_pending_lab_request_for_lab_name(db: AsyncSession, lab_name: str) -> bool:
    result = await db.execute(
        select(LabRequest).where(
            LabRequest.lab_name == lab_name, LabRequest.status == "pending"
        )
    )
    return result.scalar_one_or_none() is not None


async def create_lab_request(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    full_name: str,
    lab_name: str,
    title: str | None = None,
    university: str | None = None,
    department: str | None = None,
    research_area: str | None = None,
    team_size: str | None = None,
    website: str | None = None,
    notes: str | None = None,
) -> LabRequest:
    """Persist a pending LabRequest. No User or Lab is created until an
    admin approves the request via the /admin endpoints."""
    req = LabRequest(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
        title=title,
        university=university,
        department=department,
        lab_name=lab_name,
        research_area=research_area,
        team_size=team_size,
        website=website,
        notes=notes,
        status="pending",
    )
    db.add(req)
    await db.commit()
    await db.refresh(req)
    return req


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
    token = generate_verification_token()
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
        is_email_verified=False,
        email_verification_token=token,
    )
    lab = Lab(name=lab_name)
    db.add_all([user, lab])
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

    send_verification_email(to_email=email, name=full_name, token=token)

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
    return create_access_token(
        data={"sub": str(user.user_id), "is_system_admin": user.is_system_admin}
    )


async def verify_email(db: AsyncSession, token: str) -> User | None:
    """Find and verify the user matching the given verification token.

    Returns the user on success, or None if the token is invalid.
    """
    result = await db.execute(
        select(User).where(User.email_verification_token == token)
    )
    user = result.scalar_one_or_none()
    if user is None:
        return None

    user.is_email_verified = True
    user.email_verification_token = None
    await db.commit()
    await db.refresh(user)

    send_welcome_email(to_email=user.email, name=user.full_name)

    return user


async def forgot_password(db: AsyncSession, email: str) -> bool:
    """Generate a password-reset token and email it. Always returns True to prevent enumeration."""
    user = await get_user_by_email(db, email)
    if not user or not user.is_email_verified:
        return True

    token = generate_verification_token()
    user.password_reset_token = token
    user.password_reset_token_expires_at = datetime.now(UTC) + timedelta(hours=1)
    await db.commit()

    send_forgot_password_email(to_email=user.email, name=user.full_name, token=token)
    return True


async def reset_password(db: AsyncSession, token: str, new_password: str) -> bool:
    """Validate reset token, update password, clear token. Returns False on invalid/expired."""
    result = await db.execute(select(User).where(User.password_reset_token == token))
    user = result.scalar_one_or_none()
    if not user:
        return False
    if user.password_reset_token_expires_at is None:
        return False
    expires = user.password_reset_token_expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires < datetime.now(UTC):
        return False

    user.password_hash = hash_password(new_password)
    user.password_reset_token = None
    user.password_reset_token_expires_at = None
    await db.commit()

    send_password_changed_email(to_email=user.email, name=user.full_name)
    return True


async def resend_verification_email(db: AsyncSession, email: str) -> bool:
    """Re-generate a verification token and resend the email.

    Returns True if the email was sent, False if user not found or already
    verified.
    """
    user = await get_user_by_email(db, email)
    if user is None or user.is_email_verified:
        return False

    new_token = generate_verification_token()
    user.email_verification_token = new_token
    await db.commit()

    send_verification_email(to_email=user.email, name=user.full_name, token=new_token)
    return True
