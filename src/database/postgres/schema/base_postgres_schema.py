"""The metadata every ORM table registers on; migrations autogenerate from it."""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

postgres_metadata = MetaData()


class BasePostgres(DeclarativeBase):
    metadata = postgres_metadata
