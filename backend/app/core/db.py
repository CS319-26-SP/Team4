from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

engine = create_async_engine(settings.database_url, future=True, echo=False)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield a transactional async database session for use as a FastAPI dependency.

    Opens a new :class:`sqlalchemy.ext.asyncio.AsyncSession` from the shared
    ``SessionLocal`` factory, yields it to the calling endpoint, and ensures
    the session is properly closed afterwards (via the async context manager).

    The session is configured with ``expire_on_commit=False`` so ORM objects
    remain accessible after ``await session.commit()`` within the same request.

    Yields:
        An :class:`~sqlalchemy.ext.asyncio.AsyncSession` bound to the
        application's async engine.

    Example:
        Use as a FastAPI dependency::

            @router.get("/items")
            async def list_items(db: AsyncSession = Depends(get_db_session)):
                result = await db.execute(select(Item))
                return result.scalars().all()
    """
    async with SessionLocal() as session:
        yield session
