"""The base of every settings class: an env prefix and one instance per class."""

from abc import ABC
from typing import ClassVar, Self

from pydantic_settings import BaseSettings as PydanticBaseSettings
from pydantic_settings import SettingsConfigDict


class BaseSettings(PydanticBaseSettings, ABC):
    """Settings read from the environment under the class's PREFIX.

    Settings are configuration bags, not services: they are never bound in the DI container
    (dependency-injection.mdc). A service reads them once in its constructor through
    get_instance().
    """

    PREFIX: ClassVar[str] = ""
    _instances: ClassVar[dict[str, "BaseSettings"]] = {}

    def __init_subclass__(cls) -> None:
        super().__init_subclass__()
        if not cls.PREFIX:
            raise ValueError(f"{cls.__name__} must define a non-empty PREFIX")
        cls.model_config = SettingsConfigDict(
            env_prefix=f"{cls.PREFIX}_",
            env_file=".env",
            env_file_encoding="utf-8",
            case_sensitive=False,
            extra="ignore",
            validate_default=True,
        )

    @classmethod
    def get_instance(cls) -> Self:
        """The one instance of this settings class, loaded on first use."""
        existing = cls._instances.get(cls.__name__)
        if isinstance(existing, cls):
            return existing
        loaded = cls()
        cls._instances[cls.__name__] = loaded
        return loaded

    @classmethod
    def clear_instances(cls) -> None:
        """Forget every loaded settings instance, so the next read loads them again."""
        cls._instances.clear()
