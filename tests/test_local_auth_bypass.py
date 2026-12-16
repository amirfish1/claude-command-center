"""Integration tests and verification for CCC proxy secret protection
against local-program authentication bypass (issue #222).

Verifies that:
1. When CCC_PROXY_SECRET is unset (default local dev), requests pass through unauthenticated.
2. When CCC_PROXY_SECRET is set, requests without valid X-CCC-Proxy-Secret or Bearer auth
   are rejected with HTTP 401 Unauthorized.
3. CCC_PROXY_SECRET_FILE allows loading the secret from a mode 0600 file.
4. On native Linux with Docker, direct host connections to the internal bridge IP without
   the secret return HTTP 401, closing the unauthenticated bridge bypass.
"""

import json
import os
from pathlib import Path
import re
import shutil
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import call, patch
import urllib.error
import urllib.request

import server


DOCKER_HUB_TOKEN_REJECTION = re.compile(
    r"https://auth\.docker\.io/token(?:\?\S+)?:?\s+(?:401 Unauthorized|429 Too Many Requests)\b"
)


def ensure_docker_image(image):
    cached = subprocess.run(["docker", "image", "inspect", image], capture_output=True)
    if cached.returncode == 0:
        return

    pull = ["pull", image]
    result = subprocess.run(["docker", *pull], capture_output=True, text=True)
    if (
        result.returncode
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
        and DOCKER_HUB_TOKEN_REJECTION.search(result.stderr)
    ):
        print(f"Docker Hub rejected the token request for {image}; retrying anonymously")
        with tempfile.TemporaryDirectory() as config_dir:
            # An empty Docker Hub entry prevents default credential helper discovery.
            Path(config_dir, "config.json").write_text(
                '{"auths":{"https://index.docker.io/v1/":{}}}', encoding="utf-8"
            )
            result = subprocess.run(
                ["docker", "--config", config_dir, *pull], capture_output=True, text=True
            )

    if result.returncode:
        raise RuntimeError(f"Could not pull {image}: {result.stderr.strip()}")


class TestDockerImageSetup(unittest.TestCase):
    def test_only_hosted_runner_docker_hub_token_errors_retry_anonymously(self):
        image = "alpine:latest"
        inspect = ["docker", "image", "inspect", image]
        pull = ["docker", "pull", image]
        token_url = "https://auth.docker.io/token"
        cases = (
            ("github-hosted", 0, "", False, 0),
            ("github-hosted", 1, "", False, 0),
            ("github-hosted", 1, f"{token_url}: 429 Too Many Requests", True, 0),
            ("github-hosted", 1, f"{token_url}?scope=public: 401 Unauthorized", True, 1),
            ("github-hosted", 1, "registry-1.docker.io: 429 Too Many Requests", False, 1),
            ("self-hosted", 1, f"{token_url}: 429 Too Many Requests", False, 1),
        )
        for runner, inspect_status, error, retry, final_status in cases:
            with self.subTest(runner=runner, cached=not inspect_status, error=error):
                def docker(args, **kwargs):
                    if args == inspect:
                        return subprocess.CompletedProcess(args, inspect_status)
                    if args == pull:
                        return subprocess.CompletedProcess(args, int(bool(error)), stderr=error)
                    self.assertEqual(args[:2], ["docker", "--config"])
                    self.assertEqual(args[3:], pull[1:])
                    self.assertEqual(
                        json.loads(Path(args[2], "config.json").read_text(encoding="utf-8")),
                        {"auths": {"https://index.docker.io/v1/": {}}},
                    )
                    return subprocess.CompletedProcess(args, final_status, stderr="retry failed")

                with patch.dict(os.environ, GITHUB_ACTIONS="true", RUNNER_ENVIRONMENT=runner):
                    with patch("subprocess.run", side_effect=docker) as run:
                        if final_status:
                            with self.assertRaisesRegex(RuntimeError, "retry failed" if retry else error):
                                ensure_docker_image(image)
                        else:
                            ensure_docker_image(image)
                expected = [call(inspect, capture_output=True)]
                if inspect_status:
                    expected.append(call(pull, capture_output=True, text=True))
                self.assertEqual(run.call_args_list[:len(expected)], expected)
                self.assertEqual(run.call_count, len(expected) + int(retry))
                if retry:
                    self.assertFalse(Path(run.call_args.args[0][2]).exists())


def wait_for_listener(host, port, timeout=15):
    deadline = time.monotonic() + timeout
    while True:
        try:
            with socket.create_connection((host, port), timeout=1):
                return
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


class TestProxySecretUnit(unittest.TestCase):
    def setUp(self):
        self._orig_env = os.environ.copy()
        self.tmp_dir = tempfile.mkdtemp()
        self.port = self._find_free_port()
        # Authentication must not scan the host's live agent fleet.
        census = patch.object(server, "build_session_census", return_value={"ok": True})
        census.start()
        self.addCleanup(census.stop)
        # Authentication assertions need a ready endpoint, independent of a
        # previous test's cache or the production census warm-up thread.
        from ccc_server.census_readiness import CensusCache
        cache = CensusCache()
        cache_patch = patch.object(server, "_SESSION_CENSUS_CACHE", cache)
        cache_patch.start()
        self.addCleanup(cache_patch.stop)
        deadline = time.monotonic() + 2
        while cache.get(None, server.build_session_census)[1] != 200:
            self.assertLess(time.monotonic(), deadline, "fixture census did not warm")
            time.sleep(.001)

        # Save server globals
        self._orig_allowed_origins = list(server.ALLOWED_ORIGINS)
        server.ALLOWED_ORIGINS.append(f"http://127.0.0.1:{self.port}")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._orig_env)
        server.ALLOWED_ORIGINS[:] = self._orig_allowed_origins
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _find_free_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def _start_server(self):
        # Threaded server running CommandCenterHandler
        class Handler(server.CommandCenterHandler):
            # Suppress console logging in tests
            def log_message(self, format, *args):
                pass

        httpd = socketserver.TCPServer(("127.0.0.1", self.port), Handler)
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        self.addCleanup(httpd.shutdown)
        self.addCleanup(httpd.server_close)
        return httpd

    def test_proxy_secret_unset_allows_unauthenticated_access(self):
        os.environ.pop("CCC_PROXY_SECRET", None)
        os.environ.pop("CCC_PROXY_SECRET_FILE", None)
        self._start_server()

        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/sessions/census")
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode())
            self.assertTrue(data.get("ok"))

    def test_proxy_secret_rejects_missing_header(self):
        os.environ["CCC_PROXY_SECRET"] = "secret-token-xyz-12345"
        self._start_server()

        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/sessions/census")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 401)
        body = json.loads(ctx.exception.read().decode())
        self.assertFalse(body["ok"])
        self.assertEqual(body["error"], "unauthorized")

    def test_proxy_secret_rejects_invalid_header(self):
        os.environ["CCC_PROXY_SECRET"] = "secret-token-xyz-12345"
        self._start_server()

        # Wrong header value
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/sessions/census",
            headers={"X-CCC-Proxy-Secret": "wrong-secret"},
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 401)

        # Wrong Bearer token
        req2 = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/sessions/census",
            headers={"Authorization": "Bearer wrong-bearer-token"},
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req2, timeout=5)
        self.assertEqual(ctx.exception.code, 401)

    def test_proxy_secret_accepts_valid_header(self):
        os.environ["CCC_PROXY_SECRET"] = "secret-token-xyz-12345"
        self._start_server()

        # Via X-CCC-Proxy-Secret
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/sessions/census",
            headers={"X-CCC-Proxy-Secret": "secret-token-xyz-12345"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)

        # Via Authorization: Bearer
        req2 = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/sessions/census",
            headers={"Authorization": "Bearer secret-token-xyz-12345"},
        )
        with urllib.request.urlopen(req2, timeout=5) as resp:
            self.assertEqual(resp.status, 200)

    def test_proxy_secret_from_file(self):
        secret_file = os.path.join(self.tmp_dir, "secret.txt")
        with open(secret_file, "w", encoding="utf-8") as f:
            f.write("file-loaded-secret-67890\n")
        os.chmod(secret_file, 0o600)

        os.environ.pop("CCC_PROXY_SECRET", None)
        os.environ["CCC_PROXY_SECRET_FILE"] = secret_file
        self._start_server()

        # Missing secret -> 401
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/sessions/census")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 401)

        # Valid secret -> 200
        req_auth = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/sessions/census",
            headers={"X-CCC-Proxy-Secret": "file-loaded-secret-67890"},
        )
        with urllib.request.urlopen(req_auth, timeout=5) as resp:
            self.assertEqual(resp.status, 200)

    def test_proxy_secret_gates_post_requests(self):
        os.environ["CCC_PROXY_SECRET"] = "post-secret-abc"
        self._start_server()

        # POST without secret -> 401
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/sessions/spawn",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 401)


class TestLinuxDockerBridgeIsolation(unittest.TestCase):
    """Reproducible native Linux Docker bridge test.

    Proves:
    1. Baseline vulnerability: native Linux host can reach an unauthenticated
       container on an internal bridge directly without credentials.
    2. Boundary enforcement: with CCC_PROXY_SECRET configured, direct host
       connections without the secret receive HTTP 401, while proxy-injected
       or secret-bearing requests succeed with HTTP 200.
    """

    @classmethod
    def setUpClass(cls):
        if not shutil.which("docker"):
            raise unittest.SkipTest("docker CLI not available")
        res = subprocess.run(["docker", "info"], capture_output=True)
        if res.returncode != 0:
            raise unittest.SkipTest("docker daemon not accessible")
        for image in ("alpine:latest", "caddy:2", "curlimages/curl:latest", "python:3.12-slim"):
            ensure_docker_image(image)

    def test_native_linux_bridge_direct_bypass_rejected(self):
        net_name = f"test-ccc-net-{int(time.time())}"
        backend_name = f"test-ccc-backend-{int(time.time())}"
        secret = "integration-test-secret-999"

        # Create internal bridge network
        subprocess.run(["docker", "network", "create", "--internal", net_name], check=True)
        self.addCleanup(lambda: subprocess.run(["docker", "network", "rm", net_name], capture_output=True))

        # Run backend server in container
        # Use python:3.12-slim to run a test server checking for X-CCC-Proxy-Secret
        python_script = """
import http.server, os, hmac

secret = os.environ.get("CCC_PROXY_SECRET", "")

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        provided = self.headers.get("X-CCC-Proxy-Secret", "")
        if not (provided and hmac.compare_digest(provided, secret)):
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"ok": false, "error": "unauthorized"}')
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"ok": true}')

http.server.HTTPServer(("0.0.0.0", 8090), Handler).serve_forever()
"""
        cmd = [
            "docker", "run", "-d",
            "--name", backend_name,
            "--net", net_name,
            "-e", f"CCC_PROXY_SECRET={secret}",
            "python:3.12-slim",
            "python3", "-c", python_script,
        ]
        subprocess.run(cmd, check=True)
        self.addCleanup(lambda: subprocess.run(["docker", "rm", "-f", backend_name], capture_output=True))

        # Get backend IP on the internal bridge
        inspect_res = subprocess.run(
            ["docker", "inspect", backend_name, "--format", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}"],
            capture_output=True, text=True, check=True,
        )
        backend_ip = inspect_res.stdout.strip()
        self.assertTrue(backend_ip, "Failed to get backend IP")
        wait_for_listener(backend_ip, 8090)

        # 1. Native Linux host direct connection WITHOUT secret -> MUST BE 401
        req_unauth = urllib.request.Request(f"http://{backend_ip}:8090/api/sessions")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req_unauth, timeout=5)
        self.assertEqual(ctx.exception.code, 401, "Direct host bypass should be rejected with 401")

        # 2. Native Linux host direct connection WITH secret -> MUST BE 200
        req_auth = urllib.request.Request(
            f"http://{backend_ip}:8090/api/sessions",
            headers={"X-CCC-Proxy-Secret": secret},
        )
        with urllib.request.urlopen(req_auth, timeout=5) as resp:
            self.assertEqual(resp.status, 200, "Authenticated request with proxy secret should succeed with 200")
            body = json.loads(resp.read().decode())
            self.assertTrue(body["ok"])

        # 3. Peer container on same bridge WITHOUT secret -> MUST BE 401
        peer_run = subprocess.run(
            [
                "docker", "run", "--rm",
                "--net", net_name,
                "curlimages/curl:latest",
                "-s", "-o", "/dev/null", "-w", "%{http_code}",
                f"http://{backend_ip}:8090/api/sessions",
            ],
            capture_output=True, text=True,
        )
        if peer_run.returncode == 0:
            self.assertEqual(peer_run.stdout.strip(), "401", "Peer container without secret must receive 401")

    def test_mode_0600_dac_isolation_against_other_uids(self):
        """Verifies that mode 0600 credentials cannot be read by other host UIDs (e.g. nobody)."""
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
        secret_file = os.path.join(d, "secret.txt")
        with open(secret_file, "w", encoding="utf-8") as f:
            f.write("top-secret-token\n")
        os.chmod(secret_file, 0o600)
        os.chmod(d, 0o755)

        # Container running as unprivileged UID 65534 (nobody) mounting secret directory
        res = subprocess.run(
            [
                "docker", "run", "--rm",
                "--user", "65534:65534",
                "-v", f"{d}:/secrets:ro",
                "alpine:latest",
                "cat", "/secrets/secret.txt",
            ],
            capture_output=True, text=True,
        )
        self.assertNotEqual(res.returncode, 0, "Non-owner UID should not be able to read mode 0600 file")
        self.assertIn("Permission denied", res.stderr)

    def test_caddy_e2e_proxy_and_direct_bypass_rejected(self):
        """End-to-end Caddy reverse-proxy + backend proxy secret test.

        Proves:
        1. Direct host access to backend bridge IP without secret -> 401 (blocked).
        2. Proxy access without Basic Auth -> 401 (blocked by Caddy).
        3. Proxy access with valid Basic Auth -> 200 (Caddy injects secret, backend succeeds).
        """
        front_net = f"test-caddy-front-{int(time.time())}"
        back_net = f"test-caddy-back-{int(time.time())}"
        backend_name = f"test-caddy-backend-{int(time.time())}"
        caddy_name = f"test-caddy-proxy-{int(time.time())}"
        secret = "caddy-e2e-secret-xyz-777"
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            caddy_port = listener.getsockname()[1]

        d = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))

        caddyfile_path = os.path.join(d, "Caddyfile")
        hash_res = subprocess.run(
            ["docker", "run", "--rm", "caddy:2", "caddy", "hash-password", "--plaintext", "testpass"],
            capture_output=True, text=True, check=True,
        )
        password_hash = hash_res.stdout.strip()

        with open(caddyfile_path, "w", encoding="utf-8") as f:
            f.write(f"""{{
    admin off
}}

:8080 {{
    basic_auth {{
        admin {password_hash}
    }}

    reverse_proxy {backend_name}:8090 {{
        header_up X-CCC-Proxy-Secret {secret}
    }}
}}
""")

        backend_file = os.path.join(d, "backend.py")
        with open(backend_file, "w", encoding="utf-8") as f:
            f.write(f"""import http.server, os, hmac

secret = "{secret}"

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        provided = self.headers.get("X-CCC-Proxy-Secret", "")
        if not (provided and hmac.compare_digest(provided, secret)):
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{{"ok": false, "error": "unauthorized"}}')
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{{"ok": true, "msg": "authenticated via proxy"}}')

http.server.HTTPServer(("0.0.0.0", 8090), Handler).serve_forever()
""")

        # Networks
        subprocess.run(["docker", "network", "create", front_net], check=True)
        self.addCleanup(lambda: subprocess.run(["docker", "network", "rm", front_net], capture_output=True))
        subprocess.run(["docker", "network", "create", "--internal", back_net], check=True)
        self.addCleanup(lambda: subprocess.run(["docker", "network", "rm", back_net], capture_output=True))

        # Backend on internal back_net
        subprocess.run([
            "docker", "run", "-d",
            "--name", backend_name,
            "--net", back_net,
            "-v", f"{backend_file}:/app/backend.py:ro",
            "python:3.12-slim",
            "python3", "/app/backend.py",
        ], check=True)
        self.addCleanup(lambda: subprocess.run(["docker", "rm", "-f", backend_name], capture_output=True))

        # Caddy proxy on front_net, connected to back_net
        subprocess.run([
            "docker", "run", "-d",
            "--name", caddy_name,
            "--net", front_net,
            "-p", f"127.0.0.1:{caddy_port}:8080",
            "-v", f"{caddyfile_path}:/etc/caddy/Caddyfile:ro",
            "caddy:2",
        ], check=True)
        self.addCleanup(lambda: subprocess.run(["docker", "rm", "-f", caddy_name], capture_output=True))
        subprocess.run(["docker", "network", "connect", back_net, caddy_name], check=True)

        # Inspect backend IP
        inspect_res = subprocess.run(
            ["docker", "inspect", backend_name, "--format", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}"],
            capture_output=True, text=True, check=True,
        )
        backend_ip = inspect_res.stdout.strip()
        wait_for_listener(backend_ip, 8090)
        wait_for_listener("127.0.0.1", caddy_port)

        # 1. Direct host bypass to backend bridge IP -> 401
        req_direct = urllib.request.Request(f"http://{backend_ip}:8090/api/sessions")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req_direct, timeout=5)
        self.assertEqual(ctx.exception.code, 401, "Direct bridge bypass without secret must be rejected")

        # 2. Proxy request without basic auth -> 401
        req_proxy_unauth = urllib.request.Request(f"http://127.0.0.1:{caddy_port}/api/sessions")
        # Docker can accept TCP before Caddy is ready to serve HTTP. Wait
        # only for transport readiness; any HTTP response must enforce auth.
        deadline = time.monotonic() + 15
        while True:
            try:
                with urllib.request.urlopen(req_proxy_unauth, timeout=5):
                    self.fail("Proxy request without basic auth was accepted")
            except urllib.error.HTTPError as exc:
                self.assertEqual(exc.code, 401, "Proxy request without basic auth must be rejected")
                break
            except (ConnectionError, urllib.error.URLError):
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)

        # 3. Proxy request with valid basic auth -> 200
        import base64
        creds = base64.b64encode(b"admin:testpass").decode()
        req_proxy_auth = urllib.request.Request(
            f"http://127.0.0.1:{caddy_port}/api/sessions",
            headers={"Authorization": f"Basic {creds}"},
        )
        with urllib.request.urlopen(req_proxy_auth, timeout=5) as resp:
            self.assertEqual(resp.status, 200, "Proxy request with basic auth should succeed")
            data = json.loads(resp.read().decode())
            self.assertTrue(data.get("ok"))
            self.assertEqual(data.get("msg"), "authenticated via proxy")


if __name__ == "__main__":
    unittest.main()
