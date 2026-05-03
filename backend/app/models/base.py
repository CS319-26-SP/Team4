from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models.

    All SQLAlchemy ORM model classes in this project inherit from this base.
    It provides the metadata registry and the mapped-column infrastructure
    required by SQLAlchemy 2.0's ``DeclarativeBase`` pattern.
    """

    pass
