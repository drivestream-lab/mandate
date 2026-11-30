"""Repository module for dependency injection."""

from injector import Binder, Module, singleton

from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository


class RepositoryModule(Module):
    """Bind repositories here as product features add schema tables."""

    def configure(self, binder: Binder) -> None:
        binder.bind(WorkItemRepository, to=WorkItemRepository, scope=singleton)
