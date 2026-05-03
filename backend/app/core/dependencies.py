import uuid

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db_session
from app.core.security import decode_access_token
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db_session),
) -> User:
    """Decode the bearer JWT and return the corresponding active User record.

    This is the primary FastAPI authentication dependency.  It is injected
    into any route that requires an authenticated user.  The function:

    1. Extracts and decodes the JWT supplied in the ``Authorization: Bearer``
       header via the :data:`oauth2_scheme` scheme.
    2. Reads the ``sub`` claim, which must be a valid UUID string matching a
       :class:`~app.models.user.User` primary key.
    3. Fetches the user row from the database and verifies ``is_active``.

    Args:
        token: Raw JWT string injected by FastAPI's OAuth2 password-bearer
            scheme from the ``Authorization`` header.
        db: Async SQLAlchemy session injected by :func:`~app.core.db.get_db_session`.

    Returns:
        The authenticated and active :class:`~app.models.user.User` ORM
        instance.

    Raises:
        HTTPException: With status ``401 Unauthorized`` when the token is
            missing, expired, or malformed; when the ``sub`` claim is absent
            or not a valid UUID; or when the referenced user does not exist or
            has ``is_active = False``.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_access_token(token)
    if payload is None:
        raise credentials_exception

    user_id_str: str | None = payload.get("sub")
    if user_id_str is None:
        raise credentials_exception

    try:
        uid = uuid.UUID(user_id_str)
    except ValueError:
        raise credentials_exception

    result = await db.execute(select(User).where(User.user_id == uid))
    user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        raise credentials_exception

    return user
