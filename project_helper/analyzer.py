"""Kotlin and Java code search, public method extraction, and safe snippet reading."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .security import AccessDeniedError, AccessPolicy

_JAVA_NON_METHOD_KEYWORDS = frozenset(
    {"if", "for", "while", "switch", "catch", "synchronized", "return", "new", "throw"}
)

_KOTLIN_NON_PUBLIC = frozenset({"private", "protected", "internal"})


def _language_for(path: Path) -> str:
    return "java" if path.suffix.lower() == ".java" else "kotlin"


def _mask_comments_and_strings(source: str) -> str:
    """Replace comments and string/char literals with spaces while preserving newlines."""
    out: list[str] = []
    i = 0
    n = len(source)

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        # Line comment //
        if ch == "/" and nxt == "/":
            out.append("  ")
            i += 2
            while i < n and source[i] != "\n":
                out.append(" ")
                i += 1
            continue

        # Block comment /* ... */ (supports nesting for Kotlin)
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            depth = 1
            while i < n and depth > 0:
                if source[i] == "/" and i + 1 < n and source[i + 1] == "*":
                    depth += 1
                    out.append("  ")
                    i += 2
                elif source[i] == "*" and i + 1 < n and source[i + 1] == "/":
                    depth -= 1
                    out.append("  ")
                    i += 2
                elif source[i] == "\n":
                    out.append("\n")
                    i += 1
                else:
                    out.append(" ")
                    i += 1
            continue

        # Kotlin raw string """..."""
        if source.startswith('"""', i):
            out.append("   ")
            i += 3
            while i < n:
                if source.startswith('"""', i):
                    out.append("   ")
                    i += 3
                    break
                out.append("\n" if source[i] == "\n" else " ")
                i += 1
            continue

        # Standard string "..." or char '...'
        if ch in ('"', "'"):
            quote = ch
            out.append(" ")
            i += 1
            while i < n:
                if source[i] == "\\" and i + 1 < n:
                    out.append("  " if source[i + 1] != "\n" else " \n")
                    i += 2
                elif source[i] == quote:
                    out.append(" ")
                    i += 1
                    break
                elif source[i] == "\n":
                    out.append("\n")
                    i += 1
                    if quote == "'":
                        break
                else:
                    out.append(" ")
                    i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def _line_number_at(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _find_matching_brace(masked: str, open_brace_idx: int) -> int:
    depth = 0
    for idx in range(open_brace_idx, len(masked)):
        if masked[idx] == "{":
            depth += 1
        elif masked[idx] == "}":
            depth -= 1
            if depth == 0:
                return idx
    return len(masked) - 1


def _depth_map(masked: str, body_start: int, body_end: int) -> list[int]:
    """Compute brace depth relative to the type body for each character offset."""
    depths = [0] * (body_end - body_start + 1)
    depth = 0
    for idx in range(body_start, body_end + 1):
        ch = masked[idx]
        if ch == "{":
            depth += 1
        depths[idx - body_start] = depth
        if ch == "}":
            depth = max(0, depth - 1)
    return depths


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _extract_balanced_parens(text: str, open_paren_idx: int) -> tuple[str, int]:
    """Return content inside (...) and index right after the closing ')'."""
    depth = 0
    for idx in range(open_paren_idx, len(text)):
        if text[idx] == "(":
            depth += 1
        elif text[idx] == ")":
            depth -= 1
            if depth == 0:
                return text[open_paren_idx + 1 : idx], idx + 1
    return text[open_paren_idx + 1 :], len(text)


def _extract_kotlin_methods(
    raw_source: str, masked: str, body_start: int, body_end: int, depths: list[int]
) -> list[dict[str, Any]]:
    methods: list[dict[str, Any]] = []
    # Match optional modifiers followed by `fun` and optional type params / receiver.
    fun_pattern = re.compile(
        r"(?:^|[;\n{}])\s*"
        r"(?P<mods>(?:(?:public|private|protected|internal|open|abstract|final|override|"
        r"suspend|inline|infix|operator|tailrec|external|actual|expect)\s+)*)"
        r"fun\s+"
        r"(?:<[^>]+>\s*)?"
        r"(?:[\w.<>?]+\s*\.\s*)?"
        r"(?P<name>[A-Za-z_]\w*)\s*\(",
        re.MULTILINE,
    )

    for match in fun_pattern.finditer(masked, body_start, body_end):
        rel_idx = match.start("name") - body_start
        if rel_idx < 0 or rel_idx >= len(depths) or depths[rel_idx] != 1:
            continue

        mods = [m for m in match.group("mods").split() if m]
        if any(m in _KOTLIN_NON_PUBLIC for m in mods):
            continue

        open_paren_idx = match.end() - 1
        params_raw, after_paren_idx = _extract_balanced_parens(raw_source, open_paren_idx)
        params = _normalize_ws(params_raw)

        # Look ahead for `: ReturnType` before `{`, `=`, or newline.
        tail = masked[after_paren_idx : min(body_end, after_paren_idx + 200)]
        ret_match = re.match(r"\s*:\s*([^\n{=]+)", tail)
        return_type = _normalize_ws(ret_match.group(1)) if ret_match else "Unit"

        name = match.group("name")
        mod_prefix = f"{' '.join(mods)} " if mods else ""
        signature = f"{mod_prefix}fun {name}({params}): {return_type}"

        methods.append(
            {
                "name": name,
                "signature": signature,
                "return_type": return_type,
                "line": _line_number_at(raw_source, match.start("name")),
                "modifiers": mods if mods else ["public"],
            }
        )

    return methods


def _extract_java_methods(
    raw_source: str,
    masked: str,
    body_start: int,
    body_end: int,
    depths: list[int],
    type_kind: str,
) -> list[dict[str, Any]]:
    methods: list[dict[str, Any]] = []
    # Match Java method declarations inside a class/interface/enum/record body.
    method_pattern = re.compile(
        r"(?:^|[;\n{}])\s*"
        r"(?P<mods>(?:(?:public|private|protected|static|final|abstract|synchronized|"
        r"native|strictfp|default)\s+)*)"
        r"(?:<[^>]+>\s*)?"
        r"(?P<ret>[A-Za-z_][\w$.<>\[\],\s?]*?)\s+"
        r"(?P<name>[A-Za-z_]\w*)\s*\(",
        re.MULTILINE,
    )

    for match in method_pattern.finditer(masked, body_start, body_end):
        rel_idx = match.start("name") - body_start
        if rel_idx < 0 or rel_idx >= len(depths) or depths[rel_idx] != 1:
            continue

        name = match.group("name")
        if name in _JAVA_NON_METHOD_KEYWORDS:
            continue

        mods = [m for m in match.group("mods").split() if m]
        if "private" in mods or "protected" in mods:
            continue

        # In Java interfaces, methods without private are implicitly public.
        if type_kind != "interface" and "public" not in mods:
            continue

        open_paren_idx = match.end() - 1
        params_raw, _ = _extract_balanced_parens(raw_source, open_paren_idx)
        params = _normalize_ws(params_raw)
        return_type = _normalize_ws(match.group("ret"))
        mod_prefix = f"{' '.join(mods)} " if mods else "public "
        signature = f"{mod_prefix}{return_type} {name}({params})"

        methods.append(
            {
                "name": name,
                "signature": signature,
                "return_type": return_type,
                "line": _line_number_at(raw_source, match.start("name")),
                "modifiers": mods if mods else ["public"],
            }
        )

    return methods


def find_usages(
    policy: AccessPolicy,
    query: str,
    max_results: int = 50,
    case_sensitive: bool = True,
) -> dict[str, Any]:
    """Find all occurrences of a text query across allowed Kotlin/Java source files."""
    clean_query = query.strip()
    if not clean_query:
        raise ValueError("Parameter 'query' must be a non-empty string.")
    if max_results < 1 or max_results > 500:
        raise ValueError("Parameter 'max_results' must be between 1 and 500.")

    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = re.compile(rf"\b{re.escape(clean_query)}\b", flags)

    matches: list[dict[str, Any]] = []
    truncated = False

    for file_path in policy.iter_code_files():
        try:
            content = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        rel_path = policy.to_relative(file_path)
        language = _language_for(file_path)

        for line_idx, line in enumerate(content.splitlines(), start=1):
            for m in pattern.finditer(line):
                matches.append(
                    {
                        "file": rel_path,
                        "line": line_idx,
                        "column": m.start() + 1,
                        "language": language,
                        "snippet": line.strip(),
                    }
                )
                if len(matches) >= max_results:
                    truncated = True
                    break
            if truncated:
                break
        if truncated:
            break

    return {
        "query": clean_query,
        "total_matches": len(matches),
        "truncated": truncated,
        "matches": matches,
    }


def get_public_methods(
    policy: AccessPolicy,
    type_name: str,
    file_path: str | None = None,
) -> dict[str, Any]:
    """Extract public methods of a Kotlin/Java class, interface, object, enum, or record."""
    clean_type = type_name.strip()
    if not clean_type or not re.fullmatch(r"[A-Za-z_]\w*", clean_type):
        raise ValueError("Parameter 'type_name' must be a valid identifier (e.g., 'UserService').")

    if file_path:
        files = [policy.validate_path(file_path, code_only=True)]
    else:
        files = list(policy.iter_code_files())

    type_pattern = re.compile(
        rf"\b(?P<kind>class|interface|object|enum|record)\s+{re.escape(clean_type)}\b"
    )

    types_found: list[dict[str, Any]] = []

    for path in files:
        try:
            raw_source = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        masked = _mask_comments_and_strings(raw_source)
        language = _language_for(path)
        rel_path = policy.to_relative(path)

        for match in type_pattern.finditer(masked):
            kind = match.group("kind")
            # Locate the opening '{' of this type declaration (if it has a body).
            header_tail = masked[match.end() :]
            brace_offset = header_tail.find("{")
            semicolon_offset = header_tail.find(";")
            if brace_offset == -1 or (semicolon_offset != -1 and semicolon_offset < brace_offset):
                continue

            body_start = match.end() + brace_offset
            body_end = _find_matching_brace(masked, body_start)
            depths = _depth_map(masked, body_start, body_end)

            if language == "kotlin":
                public_methods = _extract_kotlin_methods(
                    raw_source, masked, body_start, body_end, depths
                )
            else:
                public_methods = _extract_java_methods(
                    raw_source, masked, body_start, body_end, depths, kind
                )

            types_found.append(
                {
                    "file": rel_path,
                    "language": language,
                    "kind": kind,
                    "name": clean_type,
                    "line": _line_number_at(raw_source, match.start()),
                    "method_count": len(public_methods),
                    "public_methods": public_methods,
                }
            )

    return {
        "type_name": clean_type,
        "types_found": types_found,
    }


def _expected_package_from_path(rel_path: str) -> str:
    """Infer the expected JVM package from a POSIX path relative to the project root."""
    parts = Path(rel_path).parts[:-1]  # directory components only
    # Standard Maven/Gradle layout: .../src/<sourceSet>/(kotlin|java)/<package...>
    for i in range(len(parts) - 2):
        if parts[i] == "src" and parts[i + 2] in ("kotlin", "java"):
            return ".".join(parts[i + 3 :])

    # Fallback: .../kotlin/<package...> or .../java/<package...>
    for i, part in enumerate(parts):
        if part in ("kotlin", "java"):
            return ".".join(parts[i + 1 :])

    return ".".join(parts)


def _extract_declared_package(raw_source: str) -> tuple[str | None, int | None]:
    """Extract declared package name and 1-based line number, ignoring comments/strings."""
    masked = _mask_comments_and_strings(raw_source)
    match = re.search(r"^\s*package\s+([A-Za-z_][\w.`]*)", masked, re.MULTILINE)
    if not match:
        return None, None
    pkg = match.group(1).replace("`", "").strip()
    return pkg, _line_number_at(raw_source, match.start(1))


def find_package_mismatches(
    policy: AccessPolicy,
    path_prefix: str | None = None,
    max_results: int = 100,
) -> dict[str, Any]:
    """Find Kotlin/Java files whose `package` directive does not match their directory path."""
    if max_results < 1 or max_results > 500:
        raise ValueError("Parameter 'max_results' must be between 1 and 500.")

    prefix_norm: str | None = None
    if path_prefix is not None and path_prefix.strip():
        candidate = Path(path_prefix.strip())
        if candidate.is_absolute():
            resolved_dir = candidate.resolve()
        else:
            resolved_dir = (policy.root / candidate).resolve()
        if not resolved_dir.is_relative_to(policy.root):
            raise AccessDeniedError(
                f"Access denied: '{path_prefix}' is outside the allowed root '{policy.root}'."
            )
        rel_parts = resolved_dir.relative_to(policy.root).parts
        for part in rel_parts:
            if part in policy.IGNORED_DIRS:
                raise AccessDeniedError(
                    f"Access denied: directory '{part}' is excluded from reading."
                )
        prefix_norm = resolved_dir.relative_to(policy.root).as_posix()
        if prefix_norm == ".":
            prefix_norm = None

    checked_files = 0
    mismatches: list[dict[str, Any]] = []
    truncated = False

    for file_path in policy.iter_code_files():
        # Skip .kts build/script files (e.g. build.gradle.kts) which do not require package dirs.
        if file_path.suffix.lower() == ".kts":
            continue

        rel_path = policy.to_relative(file_path)
        if prefix_norm and not (rel_path == prefix_norm or rel_path.startswith(f"{prefix_norm}/")):
            continue

        try:
            raw_source = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        checked_files += 1
        expected_pkg = _expected_package_from_path(rel_path)
        declared_pkg, line_num = _extract_declared_package(raw_source)

        if (declared_pkg or "") != expected_pkg:
            mismatches.append(
                {
                    "file": rel_path,
                    "language": _language_for(file_path),
                    "declared_package": declared_pkg,
                    "expected_package": expected_pkg,
                    "line": line_num,
                }
            )
            if len(mismatches) >= max_results:
                truncated = True
                break

    if mismatches:
        message = f"Found {len(mismatches)} file(s) where package directive does not match file path."
    else:
        message = "No package mismatches found; all checked files match their directory paths."

    return {
        "checked_files": checked_files,
        "mismatch_count": len(mismatches),
        "has_mismatches": bool(mismatches),
        "truncated": truncated,
        "message": message,
        "mismatches": mismatches,
    }
