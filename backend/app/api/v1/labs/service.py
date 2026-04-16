import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.labs.schemas import (
    DirectorBrief,
    InvitationResponse,
    LabMemberResponse,
    LabResponse,
    MyLabResponse,
)
from app.core.config import settings
from app.models.lab import Lab, LabDirector, LabInvitation, LabMember
from app.models.user import User


# Ambiguous characters (I, O, 0, 1) intentionally excluded for user-friendly codes.
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 8
_MAX_CODE_RETRIES = 10


def _generate_code() -> str:
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))


def _generate_token() -> str:
    return secrets.token_urlsafe(24)


def _build_invite_url(token: str) -> str:
    base = settings.frontend_base_url.rstrip("/")
    return f"{base}/join?token={token}"


def _to_invitation_response(inv: LabInvitation) -> InvitationResponse:
    return InvitationResponse(
        id=inv.id,
        code=inv.code,
        token=inv.token,
        invite_url=_build_invite_url(inv.token),
        created_at=inv.created_at,
        expires_at=inv.expires_at,
        max_uses=inv.max_uses,
        uses_count=inv.uses_count,
        revoked=inv.revoked,
        is_usable=inv.is_usable,
    )


# ---------------------------------------------------------------------------
# Lab switching — list all labs a user belongs to
# ---------------------------------------------------------------------------
async def list_user_labs(
    db: AsyncSession, user_id: uuid.UUID
) -> list[MyLabResponse]:
    """Return every lab the user is a member of, with director flag.
    Used by the dashboard lab switcher."""
    stmt = (
        select(Lab, LabMember.joined_at, LabDirector.user_id)
        .join(LabMember, LabMember.lab_id == Lab.lab_id)
        .outerjoin(
            LabDirector,
            (LabDirector.lab_id == Lab.lab_id)
            & (LabDirector.user_id == user_id),
        )
        .where(LabMember.user_id == user_id)
        .order_by(LabMember.joined_at.asc())
    )
    rows = (await db.execute(stmt)).all()
    return [
        MyLabResponse(
            lab_id=lab.lab_id,
            name=lab.name,
            is_director=director_uid is not None,
            joined_at=joined_at,
        )
        for lab, joined_at, director_uid in rows
    ]


# ---------------------------------------------------------------------------
# Lab overview / members / stats
# ---------------------------------------------------------------------------
async def get_lab_overview(db: AsyncSession, lab: Lab) -> LabResponse:
    member_count = await _count_members(db, lab.lab_id)

    director_stmt = (
        select(User)
        .join(LabDirector, LabDirector.user_id == User.user_id)
        .where(LabDirector.lab_id == lab.lab_id)
    )
    director_user = (await db.execute(director_stmt)).scalar_one_or_none()
    director = (
        DirectorBrief(
            user_id=director_user.user_id,
            full_name=director_user.full_name,
            email=director_user.email,
        )
        if director_user
        else None
    )

    return LabResponse(
        lab_id=lab.lab_id,
        name=lab.name,
        created_at=lab.created_at,
        member_count=member_count,
        director=director,
    )


async def list_lab_members(db: AsyncSession, lab_id: uuid.UUID) -> list[LabMemberResponse]:
    stmt = (
        select(User, LabMember.joined_at, LabDirector.user_id)
        .join(LabMember, LabMember.user_id == User.user_id)
        .outerjoin(
            LabDirector,
            (LabDirector.lab_id == LabMember.lab_id)
            & (LabDirector.user_id == User.user_id),
        )
        .where(LabMember.lab_id == lab_id)
        .order_by(LabMember.joined_at.asc())
    )
    rows = (await db.execute(stmt)).all()
    return [
        LabMemberResponse(
            user_id=user.user_id,
            full_name=user.full_name,
            email=user.email,
            role=user.role,
            is_director=director_uid is not None,
            joined_at=joined_at,
        )
        for user, joined_at, director_uid in rows
    ]


async def get_lab_stats(db: AsyncSession, lab_id: uuid.UUID) -> dict:
    """Dashboard counters. pending_reviews / total_papers are not yet wired to
    real queries — the brief says "return 0 for now if you don't have them"."""
    member_count = await _count_members(db, lab_id)
    active_invitations = await _count_active_invitations(db, lab_id)
    return {
        "member_count": member_count,
        "pending_reviews": 0,
        "total_papers": 0,
        "active_invitations": active_invitations,
    }


async def _count_members(db: AsyncSession, lab_id: uuid.UUID) -> int:
    stmt = select(func.count()).select_from(LabMember).where(LabMember.lab_id == lab_id)
    return int((await db.execute(stmt)).scalar_one())


async def _count_active_invitations(db: AsyncSession, lab_id: uuid.UUID) -> int:
    """Counts invitations that are usable right now (not revoked, not
    expired, not exhausted)."""
    now = datetime.now(timezone.utc)
    stmt = select(LabInvitation).where(
        LabInvitation.lab_id == lab_id,
        LabInvitation.revoked.is_(False),
    )
    rows = (await db.execute(stmt)).scalars().all()
    count = 0
    for inv in rows:
        if inv.expires_at is not None and inv.expires_at <= now:
            continue
        if inv.max_uses is not None and inv.uses_count >= inv.max_uses:
            continue
        count += 1
    return count


# ---------------------------------------------------------------------------
# Invitations
# ---------------------------------------------------------------------------
async def list_invitations(
    db: AsyncSession, lab_id: uuid.UUID
) -> list[InvitationResponse]:
    stmt = (
        select(LabInvitation)
        .where(LabInvitation.lab_id == lab_id)
        .order_by(LabInvitation.created_at.desc())
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [_to_invitation_response(inv) for inv in rows]


async def create_invitation(
    db: AsyncSession,
    *,
    lab_id: uuid.UUID,
    created_by: uuid.UUID,
    max_uses: int | None,
    expires_in_days: int | None,
) -> InvitationResponse:
    expires_at: datetime | None = None
    if expires_in_days is not None:
        expires_at = datetime.now(timezone.utc) + timedelta(days=expires_in_days)

    # Retry on the (statistically very unlikely) code collision.
    for _ in range(_MAX_CODE_RETRIES):
        inv = LabInvitation(
            lab_id=lab_id,
            code=_generate_code(),
            token=_generate_token(),
            created_by=created_by,
            expires_at=expires_at,
            max_uses=max_uses,
            uses_count=0,
            revoked=False,
        )
        db.add(inv)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            continue
        await db.refresh(inv)
        return _to_invitation_response(inv)

    raise RuntimeError("Failed to allocate a unique invitation code after retries")


async def get_invitation_by_code(
    db: AsyncSession, code: str
) -> LabInvitation | None:
    stmt = select(LabInvitation).where(LabInvitation.code == code)
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_invitation_by_token(
    db: AsyncSession, token: str
) -> LabInvitation | None:
    stmt = select(LabInvitation).where(LabInvitation.token == token)
    return (await db.execute(stmt)).scalar_one_or_none()


async def is_user_member(
    db: AsyncSession, *, user_id: uuid.UUID, lab_id: uuid.UUID
) -> bool:
    stmt = select(LabMember).where(
        LabMember.user_id == user_id, LabMember.lab_id == lab_id
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def is_user_director(
    db: AsyncSession, *, user_id: uuid.UUID, lab_id: uuid.UUID
) -> bool:
    stmt = select(LabDirector).where(
        LabDirector.user_id == user_id, LabDirector.lab_id == lab_id
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def get_lab(db: AsyncSession, lab_id: uuid.UUID) -> Lab | None:
    return await db.get(Lab, lab_id)


async def get_director_user(db: AsyncSession, lab_id: uuid.UUID) -> User | None:
    stmt = (
        select(User)
        .join(LabDirector, LabDirector.user_id == User.user_id)
        .where(LabDirector.lab_id == lab_id)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def accept_invitation(
    db: AsyncSession, *, invitation: LabInvitation, user_id: uuid.UUID
) -> tuple[Lab, datetime]:
    """Add the user as a LabMember and bump uses_count. Caller must have
    already checked is_usable and "not already a member"."""
    member = LabMember(user_id=user_id, lab_id=invitation.lab_id)
    invitation.uses_count += 1
    db.add(member)
    await db.commit()
    await db.refresh(member)

    lab = await get_lab(db, invitation.lab_id)
    return lab, member.joined_at


async def remove_member(
    db: AsyncSession, *, lab_id: uuid.UUID, user_id: uuid.UUID
) -> bool:
    """Delete the LabMember row. Returns False if the user isn't in this lab.
    Caller is responsible for the self-remove / director-remove checks."""
    stmt = select(LabMember).where(
        LabMember.lab_id == lab_id, LabMember.user_id == user_id
    )
    member = (await db.execute(stmt)).scalar_one_or_none()
    if member is None:
        return False
    await db.delete(member)
    await db.commit()
    return True


async def revoke_invitation(
    db: AsyncSession, *, lab_id: uuid.UUID, invitation_id: uuid.UUID
) -> bool:
    """Soft-delete by setting revoked=True. Returns False if not found in
    this lab. Already-revoked invitations return True (idempotent)."""
    stmt = select(LabInvitation).where(
        LabInvitation.id == invitation_id,
        LabInvitation.lab_id == lab_id,
    )
    inv = (await db.execute(stmt)).scalar_one_or_none()
    if inv is None:
        return False
    if not inv.revoked:
        inv.revoked = True
        await db.commit()
    return True
