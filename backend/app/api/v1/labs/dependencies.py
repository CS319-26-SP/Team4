import uuid

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.lab import Lab, LabDirector, LabMember
from app.models.user import User

# The app is lab-scoped: the frontend sends one active lab ID per request,
# and these dependencies turn that header into an already-authorized Lab
# object for downstream route handlers.


async def get_active_lab(
    x_lab_id: str | None = Header(default=None, alias="X-Lab-Id"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> Lab:
    """Resolve the active lab from the X-Lab-Id header.

    The frontend stores the user's selected lab in localStorage and sends it
    on every request. Membership is enforced here so downstream handlers can
    assume the caller is a member of the returned lab.
    """
    if not x_lab_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="X-Lab-Id header is required",
        )
    try:
        lab_uuid = uuid.UUID(x_lab_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="X-Lab-Id must be a valid UUID",
        )

    # Resolve and authorize in one query so all callers can trust that the
    # returned lab is one the current user already belongs to.
    stmt = (
        select(Lab)
        .join(LabMember, LabMember.lab_id == Lab.lab_id)
        .where(Lab.lab_id == lab_uuid, LabMember.user_id == user.user_id)
    )
    lab = (await db.execute(stmt)).scalar_one_or_none()
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this lab",
        )
    return lab


async def get_active_non_guest_member(
    lab: Lab = Depends(get_active_lab),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> Lab:
    """Same as get_active_lab, but rejects guests.

    Use on endpoints that guests are not allowed to perform
    (paper creation, status transitions, etc.).
    """
    stmt = select(LabMember).where(
        LabMember.lab_id == lab.lab_id,
        LabMember.user_id == user.user_id,
    )
    member = (await db.execute(stmt)).scalar_one_or_none()
    # Guest is a membership-level restriction, not a global user role.
    if member is not None and member.member_type == "guest":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Guests cannot perform this action",
        )
    return lab


async def get_current_director_lab(
    lab: Lab = Depends(get_active_lab),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> Lab:
    """Same as get_active_lab, but also asserts the caller is this lab's
    director. Use this on endpoints that mutate lab state (invitations,
    member removal, etc.)."""
    # Director authority is represented by LabDirector rows so a user can be
    # director in one lab and a normal member in another.
    stmt = select(LabDirector).where(
        LabDirector.lab_id == lab.lab_id,
        LabDirector.user_id == user.user_id,
    )
    director = (await db.execute(stmt)).scalar_one_or_none()
    if director is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the lab director can perform this action",
        )
    return lab
