from datetime import UTC, datetime, timedelta

import bcrypt
from jose import JWTError, jwt

from app.core.config import settings

# ---------------------------------------------------------------------------
# Password hashing (bcrypt)
# ---------------------------------------------------------------------------

def hash_password(plain: str) -> str:
    """Hash a plain-text password using bcrypt with a freshly generated salt.

    A new random salt is generated for every call, so repeated invocations
    with the same ``plain`` value will produce different hashes.  Store the
    returned string directly in the database; never store the plain-text value.

    Args:
        plain: The plain-text password to hash.

    Returns:
        A bcrypt-hashed password string encoded as UTF-8, suitable for
        storage in the database and later comparison with
        :func:`verify_password`.
    """
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(plain.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plain-text password against a stored bcrypt hash.

    Encodes both inputs as UTF-8 before passing them to ``bcrypt.checkpw``.
    Returns ``False`` instead of raising when the hash is malformed or
    otherwise incompatible (e.g. wrong algorithm prefix).

    Args:
        plain: The plain-text candidate password supplied by the user.
        hashed: The bcrypt hash previously produced by :func:`hash_password`
            and retrieved from the database.

    Returns:
        ``True`` if ``plain`` matches the hash; ``False`` otherwise.
    """
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# JWT tokens
# ---------------------------------------------------------------------------
ALGORITHM = "HS256"


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    """Create a signed HS256 JWT containing the supplied claims.

    A copy of ``data`` is made before mutation so the caller's original dict
    is not modified.  An ``exp`` claim is appended automatically using either
    the provided ``expires_delta`` or the application default
    (``settings.access_token_expire_minutes``).

    Args:
        data: Arbitrary claims to embed in the token payload.  Typically
            contains at least ``{"sub": "<user_id>"}`` identifying the
            authenticated user.
        expires_delta: Optional override for the token's lifetime.  When
            ``None`` the value from :attr:`~app.core.config.Settings.access_token_expire_minutes`
            is used.

    Returns:
        A compact, URL-safe JWT string signed with the application's
        ``SECRET_KEY`` using the HS256 algorithm.
    """
    to_encode = data.copy()
    expire = datetime.now(UTC) + (
        expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    )
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.secret_key, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    """Decode and validate a signed JWT, returning its payload on success.

    Verifies the token's signature against ``settings.secret_key`` and checks
    the ``exp`` claim.  Any :class:`jose.JWTError` (expired, tampered, or
    malformed token) is caught and converted to a ``None`` return value so
    callers can treat all failure modes uniformly.

    Args:
        token: A compact JWT string, typically extracted from an
            ``Authorization: Bearer <token>`` request header.

    Returns:
        The decoded claims dictionary if the token is valid and unexpired;
        ``None`` if the token is invalid, expired, or cannot be decoded.
    """
    try:
        return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    except JWTError:
        return None
