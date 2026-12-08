"""Start a password-protected, single-origin review instance with isolated storage."""

import os
import secrets
import signal
import subprocess
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path


def wait_until_ready(children, endpoints, timeout=120):
    """Wait for the private HTTP servers before opening the public listener."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(child.poll() is not None for child in children):
            raise RuntimeError("A review service exited during startup")
        for port, path in endpoints:
            connection = HTTPConnection("127.0.0.1", port, timeout=2)
            try:
                connection.request("GET", path)
                if connection.getresponse().status != 200:
                    break
            except (OSError, HTTPException):
                break
            finally:
                connection.close()
        else:
            return
        time.sleep(0.4)
    raise RuntimeError("The review API or scan page did not become ready in time")


def main():
    password = os.environ.pop("NUTRILENS_REVIEW_PASSWORD")
    if len(password) < 16:
        raise ValueError("Set a review password of at least 16 characters")
    os.umask(0o077)
    digest = subprocess.run(
        ["openssl", "passwd", "-6", "-stdin"], input=password + "\n", capture_output=True, text=True, check=True
    ).stdout.strip()
    Path("/tmp/nutrilens-review.htpasswd").write_text("pilot:" + digest + "\n")
    port = int(os.environ.get("PORT", 8080))
    config = Path("/tmp/nutrilens-nginx.conf")
    config.write_text(Path(__file__).with_name("nginx.conf").read_text().replace("REVIEW_PORT", str(port)))
    children = []

    def stop(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        api_env = {
            **os.environ,
            "NUTRILENS_JWT_SECRET": secrets.token_urlsafe(48),
            "NUTRILENS_ADMIN_KEY": secrets.token_urlsafe(48),
        }
        children.append(
            subprocess.Popen(
                ["uvicorn", "app.main:app", "--app-dir", "apps/api", "--host", "127.0.0.1", "--port", "8000"],
                env=api_env,
            )
        )
        children.append(
            subprocess.Popen(
                ["node", "/app/ui/apps/web/server.js"], env={**os.environ, "PORT": "3000", "HOSTNAME": "127.0.0.1"}
            )
        )
        wait_until_ready(children, [(8000, "/health/ready"), (3000, "/scan")])
        children.append(subprocess.Popen(["nginx", "-c", str(config), "-g", "daemon off;"]))
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        raise RuntimeError("A review service exited")
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    main()
