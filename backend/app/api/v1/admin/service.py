from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lab import Lab, LabDirector, LabMember
from app.models.lab_request import LabRequest
from app.models.user import User
from app.utils.email import generate_verification_token, send_verification_email


async def list_lab_requests(db: AsyncSession, status: str | None = "pending") -> list[LabRequest]:
    stmt = select(LabRequest)
    if status:
        stmt = stmt.where(LabRequest.status == status)
    stmt = stmt.order_by(LabRequest.created_at.asc())
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_lab_request(db: AsyncSession, request_id) -> LabRequest | None:
    result = await db.execute(select(LabRequest).where(LabRequest.request_id == request_id))
    return result.scalar_one_or_none()


async def approve_lab_request(db: AsyncSession, req: LabRequest) -> tuple[User, Lab]:
    """Materialize the pending request into a real User + Lab + LabDirector."""
    token = generate_verification_token()
    user = User(
        email=req.email,
        password_hash=req.password_hash,
        full_name=req.full_name,
        is_email_verified=False,
        email_verification_token=token,
    )
    lab = Lab(name=req.lab_name)
    db.add_all([user, lab])
    await db.flush()

    db.add_all(
        [
            LabMember(user_id=user.user_id, lab_id=lab.lab_id),
            LabDirector(user_id=user.user_id, lab_id=lab.lab_id),
        ]
    )

    req.status = "approved"
    req.decided_at = datetime.now(UTC)

    await db.commit()
    await db.refresh(user)
    await db.refresh(lab)

    send_verification_email(to_email=user.email, name=user.full_name, token=token)
    return user, lab


async def decline_lab_request(
    db: AsyncSession, req: LabRequest, reason: str | None
) -> LabRequest:
    req.status = "declined"
    req.decline_reason = reason
    req.decided_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(req)
    return req
