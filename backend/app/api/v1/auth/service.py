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
    """Fetch a single user by their email address.

    Args:
        db: Async database session.
        email: The email address to look up (case-sensitive, as stored).

    Returns:
        The matching User ORM instance, or None if no record is found.
    """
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
    """Create a new author user, persist it, and dispatch a verification email.

    Hashes the plain-text password with bcrypt, generates a secure
    email-verification token, inserts the User row, and fires off a
    verification email via the Resend API (no-op in dev when no API key is
    configured). Roles are derived from lab membership and
    ``is_system_admin`` — no role column is written here. Lab-director
    onboarding uses ``create_coordinator_with_lab`` instead.

    Args:
        db: Async database session.
        email: Email address for the new account. Must be unique.
        password: Plain-text password; hashed before storage.
        full_name: Optional display name for the user.
        bilkent_id: Optional institutional ID string.

    Returns:
        The newly created and committed User ORM instance.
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
    """Fetch a single lab by its unique name.

    Args:
        db: Async database session.
        name: The lab name to look up (exact, case-sensitive match).

    Returns:
        The matching Lab ORM instance, or None if no lab is found.
    """
    result = await db.execute(select(Lab).where(Lab.name == name))
    return result.scalar_one_or_none()


async def has_pending_lab_request_for_email(db: AsyncSession, email: str) -> bool:
    """Check whether an unapproved lab request already exists for an email address.

    Used during coordinator registration to prevent duplicate submissions
    from the same email while an admin review is in progress.

    Args:
        db: Async database session.
        email: Email address to check against pending LabRequest records.

    Returns:
        True if a LabRequest with status "pending" exists for the email,
        False otherwise.
    """
    result = await db.execute(
        select(LabRequest).where(LabRequest.email == email, LabRequest.status == "pending")
    )
    return result.scalar_one_or_none() is not None


async def has_pending_lab_request_for_lab_name(db: AsyncSession, lab_name: str) -> bool:
    """Check whether an unapproved lab request already exists for a lab name.

    Used during coordinator registration to prevent duplicate pending
    requests targeting the same lab name while an admin review is in
    progress.

    Args:
        db: Async database session.
        lab_name: Proposed lab name to check against pending LabRequest
            records.

    Returns:
        True if a LabRequest with status "pending" exists for the lab name,
        False otherwise.
    """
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
    """Persist a new LabRequest with status "pending" awaiting admin approval.

    The password is hashed before storage. No User or Lab row is created at
    this point — those are inserted only when a system admin approves the
    request via the /admin endpoints.

    Args:
        db: Async database session.
        email: Coordinator's email address (will become the new user's login).
        password: Plain-text password; hashed before storage.
        full_name: Coordinator's display name.
        lab_name: Desired name for the new lab.
        title: Optional academic title (e.g. "Dr.", "Prof.").
        university: Optional institution name.
        department: Optional department within the institution.
        research_area: Optional primary research focus of the lab.
        team_size: Optional free-text estimate of lab size.
        website: Optional URL for the lab's public page.
        notes: Optional free-text notes for the admin reviewer.

    Returns:
        The newly created and committed LabRequest ORM instance.
    """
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
    """Create a lab director user and a new lab in a single atomic transaction.

    Inserts the User, Lab, LabMember, and LabDirector rows in one flush/
    commit cycle so the database never holds a partially-created state.
    Dispatches a verification email after the commit. The caller is
    responsible for validating email and lab-name uniqueness before calling
    this function so that any conflicts can be surfaced as clean 409
    responses at the HTTP layer.

    Args:
        db: Async database session.
        email: Email address for the new coordinator (becomes login).
        password: Plain-text password; hashed before storage.
        full_name: Display name for the new coordinator.
        lab_name: Name for the new lab; must be unique across all labs.

    Returns:
        A (user, lab) tuple of the freshly committed ORM instances.
    """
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
    """Return metadata for every lab a user belongs to, ordered by join date.

    Performs a single joined query (Lab + LabMember + optional LabDirector)
    to retrieve membership data. Consumed by the /auth/login, and /auth/me
    endpoints so the client can decide which dashboard to render without an
    additional round-trip. Ordering by ``joined_at`` ascending ensures the
    UI's "first lab" selection is deterministic.

    Args:
        db: Async database session.
        user_id: UUID of the user whose lab memberships are being queried.

    Returns:
        A list of dicts, each containing ``lab_id`` (UUID), ``name`` (str),
        ``is_director`` (bool), and ``joined_at`` (datetime), ordered
        oldest-membership-first.
    """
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
    """Validate email/password credentials and return the matching user.

    Looks up the user by email, then uses bcrypt to verify the supplied
    plain-text password against the stored hash. Returns None on any
    failure so that callers cannot distinguish between "no such user" and
    "wrong password", preventing account enumeration.

    Args:
        db: Async database session.
        email: The email address submitted by the user.
        password: The plain-text password submitted by the user.

    Returns:
        The authenticated User ORM instance, or None if the email is not
        found or the password does not match.
    """
    user = await get_user_by_email(db, email)
    if user is None:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def create_token_for_user(user: User) -> str:
    """Build a signed JWT for the given user.

    Delegates to ``create_access_token`` in ``app.core.security``, setting
    the ``sub`` claim to the user's UUID string and embedding
    ``is_system_admin`` so the client can perform role-based rendering
    without decoding the token on the server again.

    Args:
        user: The authenticated User ORM instance whose identity is being
            encoded into the token.

    Returns:
        A signed HS256 JWT string ready to be returned in a TokenResponse.
    """
    return create_access_token(
        data={"sub": str(user.user_id), "is_system_admin": user.is_system_admin}
    )


async def verify_email(db: AsyncSession, token: str) -> User | None:
    """Mark a user's email address as verified using a single-use token.

    Looks up the user whose ``email_verification_token`` matches the
    supplied value. On a successful match, sets ``is_email_verified`` to
    True, clears the token field, commits the change, and sends a welcome
    email. The token cannot be reused after this call.

    Args:
        db: Async database session.
        token: The opaque verification token from the emailed link.

    Returns:
        The updated User ORM instance if the token was valid, or None if
        no user record carries that token (e.g., invalid or already used).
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
