"""The API process: Mandate's HTTP service (ADR-001)."""

import uvicorn

from src.configs.app_settings import AppSettings
from src.di.dependency_container import configure_container
from src.logging.logging_setup import setup_logging


def main() -> None:
    setup_logging()
    configure_container()
    settings = AppSettings.get_instance()
    uvicorn.run(
        "src.app:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
