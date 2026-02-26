from __future__ import annotations

import contextlib
import json
from typing import Any

import anyio
import click
from mcp import types
from mcp.server import Server, ServerRequestContext
from mcp.server.sse import SseServerTransport
from mcp.server.stdio import stdio_server
from mcp.server.streamable_http_manager import StreamableHTTPASGIApp, StreamableHTTPSessionManager
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route

from .tools.ci_log_analyzer import analyze_ci_log
from .tools.todo_scanner import scan_tech_debt


SERVER_NAME = "mcp-dev-helper"
DEFAULT_HTTP_PORT = 8000


async def handle_list_tools(
    ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
) -> types.ListToolsResult:
    return types.ListToolsResult(
        tools=[
            types.Tool(
                name="scan_tech_debt",
                title="Tech debt scanner",
                description=(
                    "Scan a repository for TODO/FIXME/BUG/HACK markers and return a "
                    "prioritized overview of technical debt."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "root_path": {
                            "type": "string",
                            "description": "Root directory to scan (default: current working directory).",
                        },
                        "include_glob": {
                            "type": "string",
                            "description": "Optional glob pattern to include files, e.g. 'src/**/*.py'.",
                        },
                        "exclude_glob": {
                            "type": "string",
                            "description": "Optional glob pattern to exclude files, e.g. '**/venv/**'.",
                        },
                        "max_files": {
                            "type": "integer",
                            "description": "Maximum number of files to scan (default: 1000).",
                        },
                        "max_items": {
                            "type": "integer",
                            "description": "Maximum number of tech-debt items to collect (default: 500).",
                        },
                    },
                    "required": [],
                },
            ),
            types.Tool(
                name="analyze_ci_log",
                title="CI log analyzer",
                description=(
                    "Analyze CI log text or file and extract likely failure reasons, "
                    "failed tests and basic metrics."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "log_text": {
                            "type": "string",
                            "description": "Raw CI log text (preferred input).",
                        },
                        "log_path": {
                            "type": "string",
                            "description": "Path to a CI log file on disk (used if log_text is not provided).",
                        },
                        "ci_flavor": {
                            "type": "string",
                            "description": "Optional CI flavor hint: 'github', 'gitlab', 'generic', ...",
                        },
                    },
                    "required": [],
                },
            ),
        ]
    )


async def _call_scan_tech_debt(arguments: dict[str, Any]) -> list[types.ContentBlock]:
    root_path = arguments.get("root_path") or "."
    include_glob = arguments.get("include_glob")
    exclude_glob = arguments.get("exclude_glob")
    max_files = arguments.get("max_files")
    max_items = arguments.get("max_items")

    result = await anyio.to_thread.run_sync(
        scan_tech_debt,
        root_path,
        include_glob,
        exclude_glob,
        max_files,
        max_items,
    )

    summary = result.get("summary", {})
    summary_text = (
        "Tech debt scan completed. "
        f"Total items: {summary.get('total_items', 0)}, "
        f"high: {summary.get('by_priority', {}).get('high', 0)}, "
        f"medium: {summary.get('by_priority', {}).get('medium', 0)}, "
        f"low: {summary.get('by_priority', {}).get('low', 0)}."
    )

    return [
        types.TextContent(
            type="text",
            text=summary_text,
        ),
        types.TextContent(
            type="text",
            text=json.dumps(result, indent=2, ensure_ascii=False),
        ),
    ]


async def _call_analyze_ci_log(arguments: dict[str, Any]) -> list[types.ContentBlock]:
    from pathlib import Path

    log_text: str | None = arguments.get("log_text")
    log_path: str | None = arguments.get("log_path")
    ci_flavor: str | None = arguments.get("ci_flavor")

    if not log_text and not log_path:
        raise ValueError("Either 'log_text' or 'log_path' must be provided.")

    if not log_text and log_path:
        path = Path(log_path)
        try:
            log_text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            raise ValueError(f"Failed to read log file at '{log_path}': {exc}") from exc

    assert log_text is not None

    result = await anyio.to_thread.run_sync(analyze_ci_log, log_text, ci_flavor)

    summary = result.get("summary") or ""
    if not summary:
        summary = f"CI log analysis completed with status='{result.get('status', 'unknown')}'."

    return [
        types.TextContent(
            type="text",
            text=summary,
        ),
        types.TextContent(
            type="text",
            text=json.dumps(result, indent=2, ensure_ascii=False),
        ),
    ]


async def handle_call_tool(
    ctx: ServerRequestContext, params: types.CallToolRequestParams
) -> types.CallToolResult:
    name = params.name
    arguments = params.arguments or {}

    if name == "scan_tech_debt":
        content = await _call_scan_tech_debt(arguments)
    elif name == "analyze_ci_log":
        content = await _call_analyze_ci_log(arguments)
    else:
        raise ValueError(f"Unknown tool: {name}")

    return types.CallToolResult(content=content)


def create_stdio_app() -> Server:
    return Server(
        SERVER_NAME,
        on_list_tools=handle_list_tools,
        on_call_tool=handle_call_tool,
    )


async def _health_endpoint(request: Request) -> Response:
    """Lightweight health check for container/orchestrator."""
    return JSONResponse({"status": "ok", "service": SERVER_NAME})


def create_streamable_http_app(port: int = DEFAULT_HTTP_PORT) -> Starlette:
    """Create Starlette app with /mcp (Streamable HTTP) and /health."""
    mcp_server = create_stdio_app()
    session_manager = StreamableHTTPSessionManager(
        mcp_server,
        stateless=True,
        json_response=True,
    )
    mcp_asgi = StreamableHTTPASGIApp(session_manager)

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette):
        async with session_manager.run():
            yield

    return Starlette(
        debug=False,
        routes=[
            Route("/health", _health_endpoint, methods=["GET"]),
            Mount("/mcp", mcp_asgi),
        ],
        lifespan=lifespan,
    )


def create_sse_app(port: int) -> Starlette:
    server = create_stdio_app()
    sse = SseServerTransport("/messages/")

    async def handle_sse(request: Request) -> Response:
        # Internal Starlette detail (_send) is used in the official example.
        async with sse.connect_sse(  # type: ignore[arg-type]
            request.scope, request.receive, request._send  # type: ignore[attr-defined]
        ) as streams:
            await server.run(streams[0], streams[1], server.create_initialization_options())
        return Response()

    starlette_app = Starlette(
        debug=True,
        routes=[
            Route("/sse", endpoint=handle_sse, methods=["GET"]),
            Mount("/messages/", app=sse.handle_post_message),
        ],
    )
    return starlette_app


@click.command()
@click.option(
    "--transport",
    type=click.Choice(["stdio", "sse"]),
    default="stdio",
    show_default=True,
    help="Transport type to use.",
)
@click.option(
    "--port",
    type=int,
    default=8000,
    show_default=True,
    help="Port for SSE HTTP server (when --transport sse).",
)
def main(transport: str, port: int) -> int:
    """
    Entry point for the MCP Dev Helper server.

    The default mode is STDIO, suitable for MCP Inspector and IDE integrations.
    SSE mode starts a small HTTP server for experimentation.
    """
    if transport == "sse":
        import uvicorn

        starlette_app = create_sse_app(port)
        uvicorn.run(starlette_app, host="127.0.0.1", port=port)
        return 0

    async def arun() -> None:
        app = create_stdio_app()
        async with stdio_server() as streams:
            await app.run(streams[0], streams[1], app.create_initialization_options())

    anyio.run(arun)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

