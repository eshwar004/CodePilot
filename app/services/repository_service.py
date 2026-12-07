"""Safe GitHub cloning and bounded source-file discovery."""

from __future__ import annotations

import os
from pathlib import Path
import re
from urllib.parse import unquote, urlparse

from git import Repo

from app.core.config import settings
from app.core.constants import ALLOWED_EXTENSIONS, IGNORED_DIRECTORIES, SPECIAL_FILES
from app.schemas import Document

_GITHUB_COMPONENT = re.compile(r"^[A-Za-z0-9_.-]+$")
_INVALID_BRANCH_CHARS = set(" ~^:?*[]\\")


class RepositoryInputError(ValueError):
    """Raised when a repository URL or branch is not supported."""


class RepositoryLimitError(ValueError):
    """Raised when a cloned repository exceeds configured safety limits."""


class RepositoryService:
    @staticmethod
    def normalize_github_url(url: str) -> tuple[str, str, str]:
        """Validate and canonicalize a public GitHub HTTPS URL."""
        try:
            parsed = urlparse(url.strip())
            decoded_path = unquote(parsed.path).strip("/")
            parts = decoded_path.split("/")
        except (TypeError, ValueError) as exc:
            raise RepositoryInputError("A valid public GitHub repository URL is required.") from exc

        if (
            parsed.scheme.lower() != "https"
            or parsed.netloc.lower() != "github.com"
            or parsed.query
            or parsed.fragment
            or len(parts) != 2
        ):
            raise RepositoryInputError("Use a public URL in the form https://github.com/owner/repository.")

        owner, repo = parts
        if repo.lower().endswith(".git"):
            repo = repo[:-4]
        if (
            owner in {".", ".."}
            or repo in {".", ".."}
            or not owner
            or not repo
            or not _GITHUB_COMPONENT.fullmatch(owner)
            or not _GITHUB_COMPONENT.fullmatch(repo)
        ):
            raise RepositoryInputError("The GitHub owner or repository name is invalid.")

        owner, repo = owner.lower(), repo.lower()
        return f"https://github.com/{owner}/{repo}", owner, repo

    @staticmethod
    def validate_branch(branch: str) -> str:
        branch = branch.strip()
        if (
            not branch
            or len(branch) > 255
            or branch.startswith("-")
            or branch.startswith("/")
            or branch.endswith(("/", "."))
            or ".." in branch
            or "@{" in branch
            or any(char in _INVALID_BRANCH_CHARS or ord(char) < 32 for char in branch)
            or any(part.startswith(".") or part.endswith(".lock") for part in branch.split("/"))
        ):
            raise RepositoryInputError("The requested branch name is invalid.")
        return branch

    @staticmethod
    def clone(url: str, branch: str, destination: Path, timeout_seconds: int) -> Repo:
        """Clone one branch shallowly with GitPython and a process timeout."""
        Repo.clone_from(
            url,
            destination,
            env={
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_TERMINAL_PROMPT": "0",
            },
            branch=branch,
            depth=1,
            single_branch=True,
            kill_after_timeout=timeout_seconds,
            allow_unsafe_protocols=False,
            allow_unsafe_options=False,
        )
        return Repo(destination)

    @staticmethod
    def get_repository_size(path: Path, maximum_bytes: int) -> int:
        """Measure checked-out files, excluding Git metadata; stop at the limit."""
        total = 0
        for current, dirs, files in os.walk(path, followlinks=False):
            dirs[:] = [name for name in dirs if name != ".git" and name not in IGNORED_DIRECTORIES]
            for name in files:
                file_path = Path(current) / name
                if file_path.is_symlink():
                    continue
                try:
                    total += file_path.stat().st_size
                except OSError:
                    continue
                if total > maximum_bytes:
                    raise RepositoryLimitError("Repository exceeds the configured size limit.")
        return total

    @staticmethod
    def get_source_files(path: Path) -> list[Path]:
        """List tracked files while honoring Git ignore rules and configured filters."""
        root = path.resolve(strict=True)
        repo = Repo(root)
        output = repo.git.ls_files("-co", "--exclude-standard", "-z")
        relative_paths = sorted(part for part in output.split("\0") if part)
        files: list[Path] = []
        for relative in relative_paths:
            candidate = root / relative
            try:
                resolved = candidate.resolve(strict=True)
                resolved.relative_to(root)
            except (OSError, ValueError):
                continue
            if candidate.is_symlink() or not resolved.is_file():
                continue
            if any(part in IGNORED_DIRECTORIES for part in Path(relative).parts):
                continue
            if resolved.suffix.lower() not in ALLOWED_EXTENSIONS and resolved.name not in SPECIAL_FILES:
                continue
            if resolved.stat().st_size > settings.max_file_size_mb * 1024 * 1024:
                continue
            files.append(resolved)
            if len(files) > settings.max_files:
                raise RepositoryLimitError("Repository exceeds the configured file-count limit.")
        return files

    @staticmethod
    def read_file(files: list[Path], root: Path) -> list[Document]:
        documents: list[Document] = []
        root = root.resolve(strict=True)
        for file_path in files:
            resolved = file_path.resolve(strict=True)
            try:
                relative_path = resolved.relative_to(root).as_posix()
                data = resolved.read_bytes()
            except (OSError, ValueError):
                continue
            if b"\0" in data:
                continue
            documents.append(
                Document(path=Path(relative_path), content=data.decode("utf-8", errors="replace"))
            )
        return documents
