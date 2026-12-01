"""Access control and path validation for the project-helper MCP server."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator


class AccessDeniedError(PermissionError):
    """Raised when a requested path violates the server's read access policy."""


class AccessPolicy:
    """Restricts file discovery and reading to safe source files inside a root directory."""

    IGNORED_DIRS: frozenset[str] = frozenset(
        {
            ".git",
            ".idea",
            ".gradle",
            "build",
            "target",
            "out",
            ".mvn",
            "node_modules",
            "__pycache__",
            ".venv",
            "venv",
        }
    )

    BLOCKED_FILENAMES: frozenset[str] = frozenset(
        {
            ".env",
            "local.properties",
            "credentials.json",
            "secrets.json",
        }
    )

    BLOCKED_SUFFIXES: frozenset[str] = frozenset(
        {
            ".jks",
            ".keystore",
            ".p12",
            ".pfx",
            ".pem",
            ".key",
            ".crt",
        }
    )

    CODE_EXTENSIONS: frozenset[str] = frozenset({".kt", ".kts", ".java"})

    READABLE_EXTENSIONS: frozenset[str] = frozenset(
        {
            ".kt",
            ".kts",
            ".java",
            ".xml",
            ".gradle",
            ".properties",
            ".yml",
            ".yaml",
            ".md",
            ".txt",
        }
    )

    def __init__(self, root: str | Path, max_file_bytes: int = 1_048_576) -> None:
        resolved_root = Path(root).expanduser().resolve()
        if not resolved_root.exists() or not resolved_root.is_dir():
            raise ValueError(f"Allowed root directory does not exist: {resolved_root}")
        self.root: Path = resolved_root
        self.max_file_bytes: int = max_file_bytes

    def _is_blocked_name(self, name: str) -> bool:
        lower = name.lower()
        if lower in self.BLOCKED_FILENAMES or lower.startswith(".env."):
            return True
        if "secret" in lower:
            return True
        if any(lower.endswith(suffix) for suffix in self.BLOCKED_SUFFIXES):
            return True
        return False

    def validate_path(self, raw_path: str, *, code_only: bool = False) -> Path:
        """Resolve and validate that *raw_path* is a safe, readable file inside `self.root`."""
        if not raw_path or "\x00" in raw_path:
            raise AccessDeniedError("Invalid empty path or null byte detected.")

        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = self.root / candidate

        try:
            resolved = candidate.resolve()
        except OSError as exc:
            raise AccessDeniedError(f"Cannot resolve path '{raw_path}': {exc}") from exc

        if not resolved.is_relative_to(self.root):
            raise AccessDeniedError(
                f"Access denied: '{raw_path}' is outside the allowed root '{self.root}'."
            )

        rel_parts = resolved.relative_to(self.root).parts
        for part in rel_parts[:-1]:
            if part in self.IGNORED_DIRS:
                raise AccessDeniedError(
                    f"Access denied: directory '{part}' is excluded from reading."
                )

        if self._is_blocked_name(resolved.name):
            raise AccessDeniedError(
                f"Access denied: '{resolved.name}' is a restricted/sensitive file."
            )

        allowed_exts = self.CODE_EXTENSIONS if code_only else self.READABLE_EXTENSIONS
        if resolved.suffix.lower() not in allowed_exts:
            raise AccessDeniedError(
                f"Access denied: extension '{resolved.suffix}' is not in the allowed list "
                f"({', '.join(sorted(allowed_exts))})."
            )

        if not resolved.exists() or not resolved.is_file():
            raise FileNotFoundError(f"File not found: '{raw_path}'.")

        if resolved.stat().st_size > self.max_file_bytes:
            raise AccessDeniedError(
                f"Access denied: file '{raw_path}' exceeds max size limit ({self.max_file_bytes} bytes)."
            )

        return resolved

    def to_relative(self, path: Path) -> str:
        """Return a POSIX-style path relative to `self.root`."""
        return path.resolve().relative_to(self.root).as_posix()

    def iter_code_files(self) -> Iterator[Path]:
        """Yield all readable Kotlin/Java source files under `self.root`."""
        for dirpath, dirnames, filenames in os.walk(self.root, followlinks=False):
            # Prune ignored directories in-place so os.walk skips them.
            dirnames[:] = sorted(
                d for d in dirnames if d not in self.IGNORED_DIRS and not d.startswith(".")
            )
            for filename in sorted(filenames):
                full_path = Path(dirpath) / filename
                if full_path.suffix.lower() not in self.CODE_EXTENSIONS:
                    continue
                if self._is_blocked_name(filename):
                    continue
                try:
                    resolved = full_path.resolve()
                    if (
                        resolved.is_relative_to(self.root)
                        and resolved.is_file()
                        and resolved.stat().st_size <= self.max_file_bytes
                    ):
                        yield resolved
                except OSError:
                    continue
