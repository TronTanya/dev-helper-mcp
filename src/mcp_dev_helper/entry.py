"""
Entrypoint for Docker: supports commands "serve" and "smoke".

  docker run IMAGE serve   -> run MCP server on port 8000 (/mcp, /health)
  docker run IMAGE smoke   -> quick readiness check (exits 0 on success, 1 on failure)
"""
from __future__ import annotations

import sys
import threading
import time
import urllib.error
import urllib.request

from .server import DEFAULT_HTTP_PORT, create_streamable_http_app


def _run_serve() -> int:
    import uvicorn

    app = create_streamable_http_app(port=DEFAULT_HTTP_PORT)
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=DEFAULT_HTTP_PORT,
        log_level="info",
    )
    return 0


def _run_smoke() -> int:
    """Start server in background, GET /health, exit 0 if OK else 1."""
    import uvicorn

    app = create_streamable_http_app(port=DEFAULT_HTTP_PORT)
    config = uvicorn.Config(app, host="127.0.0.1", port=DEFAULT_HTTP_PORT, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    url = f"http://127.0.0.1:{DEFAULT_HTTP_PORT}/health"
    for _ in range(25):
        time.sleep(0.2)
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    print("smoke: OK — /health returned 200")
                    return 0
                print(f"smoke: FAIL — /health returned {resp.status}", file=sys.stderr)
                return 1
        except urllib.error.URLError as e:
            continue
        except OSError as e:
            continue

    print("smoke: FAIL — server did not respond on /health within timeout", file=sys.stderr)
    return 1


def main() -> int:
    cmd = (sys.argv[1:] or ["serve"])[0]
    if cmd == "serve":
        return _run_serve()
    if cmd == "smoke":
        return _run_smoke()
    print(f"Unknown command: {cmd!r}. Use 'serve' or 'smoke'.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
