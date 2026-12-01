"""MCP Server 'project-helper' for searching and reading Kotlin/Java projects."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from typing import Annotated, Any, Callable

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from project_helper import (
    AccessDeniedError,
    AccessPolicy,
    find_package_mismatches as _find_package_mismatches,
    find_usages as _find_usages,
    get_public_methods as _get_public_methods,
)

# Log strictly to stderr so stdout remains clean for MCP stdio JSON-RPC frames.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
    force=True,
)
logger = logging.getLogger("project-helper-mcp")


def _resolve_root(cli_root: str | None = None) -> str:
    return cli_root or os.environ.get("PROJECT_HELPER_ROOT") or os.getcwd()


def create_server(root_dir: str | None = None) -> MCPServer:
    """Create and configure the MCPServer instance bound to *root_dir*."""
    policy = AccessPolicy(_resolve_root(root_dir))
    logger.info("Initialized AccessPolicy with allowed_root=%s", policy.root)

    mcp = MCPServer(
        name="project-helper",
        instructions=(
            "Read-only helper for Kotlin and Java projects. "
            "Use find_usages, get_public_methods, and find_package_mismatches "
            "to inspect code safely within the configured project root."
        ),
    )

    def _execute_tool(
        tool_name: str,
        params: dict[str, Any],
        fn: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        started = time.perf_counter()
        params_json = json.dumps(params, ensure_ascii=False)
        try:
            data = fn()
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.info(
                "MCP_TOOL_CALL tool=%s params=%s status=success duration_ms=%.2f",
                tool_name,
                params_json,
                elapsed_ms,
            )
            return {
                "status": "success",
                "tool": tool_name,
                "root": str(policy.root),
                "data": data,
                "error": None,
            }
        except (AccessDeniedError, FileNotFoundError, ValueError) as exc:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.warning(
                "MCP_TOOL_CALL tool=%s params=%s status=error error_type=%s message=%s duration_ms=%.2f",
                tool_name,
                params_json,
                type(exc).__name__,
                str(exc),
                elapsed_ms,
            )
            return {
                "status": "error",
                "tool": tool_name,
                "root": str(policy.root),
                "data": None,
                "error": {
                    "type": type(exc).__name__,
                    "message": str(exc),
                },
            }
        except Exception as exc:  # pragma: no cover - defensive fallback
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.exception(
                "MCP_TOOL_CALL tool=%s params=%s status=error error_type=%s duration_ms=%.2f",
                tool_name,
                params_json,
                type(exc).__name__,
                elapsed_ms,
            )
            return {
                "status": "error",
                "tool": tool_name,
                "root": str(policy.root),
                "data": None,
                "error": {
                    "type": type(exc).__name__,
                    "message": f"Unexpected internal error: {exc}",
                },
            }

    @mcp.tool(
        name="find_usages",
        description=(
            "Search for occurrences of a given text query across Kotlin (.kt, .kts) and "
            "Java (.java) files in the allowed project root. The query can be any string — "
            "a class name, method name, variable, keyword, or arbitrary code fragment."
        ),
    )
    def find_usages(
        query: Annotated[
            str,
            Field(description="Text to search for (e.g., 'UserRepository', 'handleRequest', 'TODO')."),
        ],
        max_results: Annotated[
            int,
            Field(default=50, ge=1, le=500, description="Maximum number of matches to return (1-500)."),
        ] = 50,
        case_sensitive: Annotated[
            bool,
            Field(default=True, description="Whether the search is case-sensitive."),
        ] = True,
    ) -> dict[str, Any]:
        params = {
            "query": query,
            "max_results": max_results,
            "case_sensitive": case_sensitive,
        }
        return _execute_tool(
            "find_usages",
            params,
            lambda: _find_usages(
                policy,
                query=query,
                max_results=max_results,
                case_sensitive=case_sensitive,
            ),
        )

    @mcp.tool(
        name="get_public_methods",
        description=(
            "Show all public methods of a Kotlin or Java class, interface, object, enum, or record."
        ),
    )
    def get_public_methods(
        type_name: Annotated[
            str,
            Field(description="Exact name of the class, interface, object, enum, or record."),
        ],
        file_path: Annotated[
            str | None,
            Field(
                default=None,
                description="Optional relative path to a specific .kt/.kts/.java file to narrow the search.",
            ),
        ] = None,
    ) -> dict[str, Any]:
        params = {"type_name": type_name, "file_path": file_path}
        return _execute_tool(
            "get_public_methods",
            params,
            lambda: _get_public_methods(policy, type_name=type_name, file_path=file_path),
        )

    @mcp.tool(
        name="find_package_mismatches",
        description=(
            "Find all Kotlin (.kt) and Java (.java) files whose `package` directive "
            "does not match their directory path. Always returns a structured report, "
            "explicitly indicating when no mismatches are found."
        ),
    )
    def find_package_mismatches(
        path_prefix: Annotated[
            str | None,
            Field(
                default=None,
                description="Optional relative subdirectory inside the allowed root to limit the check.",
            ),
        ] = None,
        max_results: Annotated[
            int,
            Field(default=100, ge=1, le=500, description="Maximum number of mismatched files to return (1-500)."),
        ] = 100,
    ) -> dict[str, Any]:
        params = {
            "path_prefix": path_prefix,
            "max_results": max_results,
        }
        return _execute_tool(
            "find_package_mismatches",
            params,
            lambda: _find_package_mismatches(
                policy,
                path_prefix=path_prefix,
                max_results=max_results,
            ),
        )

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the project-helper MCP server.")
    parser.add_argument(
        "--root",
        default=None,
        help="Allowed project root directory (defaults to PROJECT_HELPER_ROOT env or cwd).",
    )
    args = parser.parse_args()

    server = create_server(root_dir=args.root)
    logger.info("Starting project-helper MCP server over stdio")
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
