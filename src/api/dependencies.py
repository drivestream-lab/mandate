"""FastAPI dependencies for mandate."""

from src.infra_services.postgres_service import PostgresService


def get_postgres_service() -> PostgresService:
    from src.di.dependency_container import provide_service

    return provide_service(PostgresService)
