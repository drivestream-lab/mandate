"""Settings for the forge identity: the pool GitHub App that authors every commit and pull request
of a work item. It is never Mandate's own App (the signer): sign-gate refuses an author that is the
decider, and the signer's authorship of a head is a signer failure."""

from typing import ClassVar

from src.configs.github_app_settings import GitHubAppSettings


class GitHubForgeSettings(GitHubAppSettings):
    """Paths of the forge App's credential files, same shape as the signer's."""

    PREFIX: ClassVar[str] = "GITHUB_FORGE"
