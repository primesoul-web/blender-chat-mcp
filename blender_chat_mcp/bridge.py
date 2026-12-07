"""Companion process for remote Streamable HTTP MCP. Uses only the Python standard library."""

import argparse
import base64
import binascii
import json
import os
import re
import signal
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote_plus, urlsplit

from ipc import read_json, write_json
from oauth import CLIENT_NAME, OAuth, OAuthError, consent_page, same, secret, validate_public_origin
from tools import LONG_TOOLS, PROFILES, TOOLS, check_arguments, tool_is_visible, tools_for_profile


VERSION = "2.2.1"
INSTRUCTIONS = (
    "Coordinates use Blender units, XYZ degrees and Z up. Front view looks along +Y. "
    "Names are exact and case-sensitive, including Blender suffixes like .001. Prefer batch "
    "for related edits; use dry_run to preflight and earlier-step references for assigned names. "
    "Verify with capture_views (label_objects) and objects_in_camera_view. Undo if wrong. "
    "Poll get_job_result for long jobs. Scene, deletion and file permissions are controlled in Blender. "
    "Hidden tools mean a different Tool Set. Ask the user to switch it in Blender and refresh the connector."
)
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
MAX_BODY = 512 * 1024
TOOL_TIMEOUT = 18
TUNNEL_HOST = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com\b")


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def variables(encoded):
    fields = {}
    for key, value in parse_qsl(encoded, keep_blank_values=True, max_num_fields=25, errors="strict"):
        if key in fields:
            raise ValueError(f"Duplicate parameter: {key}.")
        fields[key] = value
    return fields


def rpc_error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def tool_result(value, error=False):
    return {"content": [{"type": "text", "text": value if error else json.dumps(value, ensure_ascii=True)}],
            **({"isError": True} if error else {"structuredContent": value})}


def response_result(response):
    if "error" in response:
        return tool_result(response["error"], True)
    if "script_error" in response:
        return tool_result(json.dumps(response["script_error"]), True)
    data = response["data"]
    if "image_contents" in data:
        images = data.pop("image_contents")
        return {"content": [*images, {"type": "text", "text": json.dumps(data)}], "structuredContent": data}
    if "image_content" in data:
        content = data.pop("image_content")
        return {"content": [content, {"type": "text", "text": json.dumps(data)}], "structuredContent": data}
    return tool_result(data)


class BridgeServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, directory, port):
        super().__init__(("127.0.0.1", port), Handler)
        self.directory = directory
        self.local_origin = f"http://127.0.0.1:{self.server_port}"
        self.oauth = None
        self.local_token = secret()
        self.local_mode = False
        self.connections = threading.BoundedSemaphore(32)
        self.workers = threading.BoundedSemaphore(6)
        self.state_lock = threading.Lock()
        self.job_lock = threading.Lock()

    def process_request(self, request, client_address):
        if not self.connections.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.connections.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.connections.release()

    def state(self, status, message, oauth=None):
        with self.state_lock:
            data = {"status": status, "message": message}
            if oauth is not None:
                data.update(url=oauth.resource, pairing_code=oauth.pairing_code,
                            client_id=CLIENT_NAME, client_secret=oauth.static_secret)
                if self.local_mode:
                    data["local_token"] = self.local_token
            write_json(self.directory / "state.json", data)

    def job_result(self, job_id):
        if not re.fullmatch(r"[a-f0-9]{32}", job_id) or not (self.directory / f"job_{job_id}").exists():
            return tool_result("Unknown or expired job ID.", True)
        response = self.directory / f"jobres_{job_id}.json"
        if response.is_file():
            return response_result(read_json(response))
        if (self.directory / f"review_{job_id}").exists():
            return tool_result({"status": "awaiting_local_review", "job_id": job_id,
                                "next": "Ask the user to choose Review Python Script in Blender, then Run Reviewed "
                                        "Script or Discard. Retrieve the outcome with get_job_result."})
        progress = self.directory / f"jobprogress_{job_id}.json"
        try:
            details = read_json(progress)
        except FileNotFoundError:
            details = {}
        return tool_result({"status": "processing", "job_id": job_id, **details,
                            "next": "Call get_job_result with this job_id after a short wait."})

    def start_job(self, job_id):
        with self.job_lock:
            completed = []
            active = 0
            now = time.time()
            for marker in self.directory.glob("job_*"):
                old_id = marker.name[4:]
                result = self.directory / f"jobres_{old_id}.json"
                if result.exists():
                    completed.append((result.stat().st_mtime, marker, result))
                elif now - marker.stat().st_mtime < 3600:
                    active += 1
                else:
                    marker.unlink(missing_ok=True)
            for index, (mtime, marker, result) in enumerate(sorted(completed)):
                if now - mtime > 600 or index < len(completed) - 7:
                    marker.unlink(missing_ok=True)
                    result.unlink(missing_ok=True)
            if active >= 4:
                return False
            (self.directory / f"job_{job_id}").touch()
            return True

    def tool_profile(self):
        try:
            profile = read_json(self.directory / "profile.json").get("profile", "ALL")
        except (OSError, ValueError, AttributeError):
            return "ALL"
        return profile if profile in PROFILES else "ALL"

    def call_blender(self, name, args, principal):
        if isinstance(name, str) and name in TOOLS and not tool_is_visible(name, self.tool_profile()):
            return tool_result(f"{name} is not in the active Tool Set; ask the user to switch it in Blender.", True)
        try:
            check_arguments(name, args)
        except ValueError as exc:
            return tool_result(str(exc), True)
        if name == "get_job_result":
            job_id = args["job_id"]
            if args.get("cancel"):
                if not re.fullmatch(r"[a-f0-9]{32}", job_id) or not (self.directory / f"work_{job_id}_bake.json").is_file():
                    return tool_result("Only an active rigid-body bake can be cancelled this way.", True)
                (self.directory / f"cancel_{job_id}.json").touch()
                return tool_result({"status": "cancelling", "job_id": job_id})
            return self.job_result(job_id)
        if not self.workers.acquire(blocking=False):
            return tool_result("Blender is busy. Wait for its current requests to finish.", True)
        command_id = uuid.uuid4().hex
        request = self.directory / f"req_{command_id}.json"
        claimed = self.directory / f"work_{command_id}.json"
        response = self.directory / f"res_{command_id}.json"
        long_job = name in LONG_TOOLS
        deadline = time.monotonic() + (2 if long_job else TOOL_TIMEOUT)
        try:
            if long_job and not self.start_job(command_id):
                return tool_result("Wait for pending renders or scripts to finish.", True)
            if long_job:
                response = self.directory / f"jobres_{command_id}.json"
            write_json(request, {"tool": name, "arguments": args, "job_id": command_id if long_job else None,
                                 "deadline": time.time() + (90 if long_job else TOOL_TIMEOUT)})
            while time.monotonic() < deadline:
                if not self.authorized(principal):
                    return tool_result("The connection expired. Reauthorize your chat.", True)
                if response.exists():
                    return response_result(read_json(response))
                if long_job and (self.directory / f"review_{command_id}").exists():
                    break
                time.sleep(0.04)
            if long_job:
                return self.job_result(command_id)
            if claimed.exists() or response.exists():
                return tool_result("Blender took too long to reply. Inspect the scene before repeating an edit.", True)
            return tool_result("Blender did not accept the request in time. Check that the bridge panel is running.", True)
        except (OSError, ValueError):
            return tool_result("Communication with Blender was interrupted.", True)
        finally:
            if not long_job:
                request.unlink(missing_ok=True)
                response.unlink(missing_ok=True)
            self.workers.release()

    def authorized(self, token):
        return bool(token) and (
            (self.local_mode and same(token, self.local_token))
            or (self.oauth is not None and self.oauth.authorized(token))
        )


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "BlenderChatMCP/" + VERSION
    sys_version = ""

    def setup(self):
        self.request.settimeout(8)
        super().setup()

    def log_message(self, fmt, *args):
        # Request URLs and headers can carry OAuth credentials.
        pass

    def respond(self, status, payload=None, kind="application/json", headers=None):
        self.close_connection = True
        if payload is None:
            body = b""
        elif kind == "application/json":
            body = json.dumps(payload, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("utf-8")
        else:
            body = payload.encode("utf-8")
        self.send_response(status)
        self.send_header("Connection", "close")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                         "frame-ancestors 'none'; base-uri 'none'")
        if payload is not None:
            self.send_header("Content-Type", kind)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def body(self, expected):
        if self.headers.get_content_type() != expected:
            raise HttpError(415, f"Expected {expected}.")
        if self.headers.get("Transfer-Encoding"):
            raise HttpError(400, "Send a request with a Content-Length header.")
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,10}", lengths[0]):
            raise HttpError(411, "A valid Content-Length is required.")
        length = int(lengths[0])
        if not 0 < length <= MAX_BODY:
            raise HttpError(413, "Request must be between 1 byte and 512 KiB.")
        return self.rfile.read(length).decode("utf-8")

    def json_body(self):
        try:
            return json.loads(self.body("application/json"))
        except (UnicodeError, ValueError, RecursionError):
            raise HttpError(400, "Invalid JSON request.") from None

    def form(self):
        try:
            return variables(self.body("application/x-www-form-urlencoded"))
        except (UnicodeError, ValueError):
            raise HttpError(400, "Invalid OAuth form body.") from None

    def check_origin(self, path):
        host = self.headers.get_all("Host", [])
        oauth = self.server.oauth
        allowed = {urlsplit(self.server.local_origin).netloc}
        if oauth:
            netloc = urlsplit(oauth.origin).netloc
            allowed.add(netloc)
            if oauth.origin.startswith("https:"):
                allowed.add(netloc + ":443")
        if len(host) != 1 or host[0].lower() not in allowed:
            raise HttpError(403, "Host is outside the configured MCP endpoint.")
        origins = self.headers.get_all("Origin", [])
        if not origins:
            return
        # Browsers can submit consent from an opaque origin. A ticket and pairing code are still required.
        pairing_submission = self.command == "POST" and path == "/authorize"
        if len(origins) != 1 or oauth is None or (
            origins[0] != oauth.origin and not (pairing_submission and origins[0] == "null")
        ):
            raise HttpError(403, "Origin is outside the configured MCP endpoint.")

    def basic(self):
        auth = self.headers.get("Authorization")
        if auth is None:
            return None
        try:
            scheme, encoded = auth.split()
            if scheme.lower() != "basic":
                raise ValueError
            decoded = base64.b64decode(encoded, validate=True).decode("utf-8")
            user, password = decoded.split(":", 1)
            return unquote_plus(user), unquote_plus(password)
        except (ValueError, binascii.Error):
            raise OAuthError("invalid_client", "Invalid HTTP Basic authentication.", 401) from None

    def mcp(self):
        oauth = self.server.oauth
        auth = self.headers.get("Authorization", "").split()
        token = auth[1] if len(auth) == 2 and auth[0].lower() == "bearer" else None
        if not self.server.authorized(token):
            challenge = f'Bearer resource_metadata="{oauth.origin}/.well-known/oauth-protected-resource/mcp"'
            if token:
                challenge += ', error="invalid_token"'
            self.respond(401, {"error": "MCP authorization is required."},
                         headers={"WWW-Authenticate": challenge})
            return
        header_version = self.headers.get("MCP-Protocol-Version")
        if header_version is not None and header_version not in PROTOCOL_VERSIONS:
            raise HttpError(400, "Unsupported MCP-Protocol-Version.")
        if self.command != "POST":
            self.respond(405, headers={"Allow": "POST"})
            return
        accepts = self.headers.get("Accept", "*/*").lower()
        if not any(value in accepts for value in ("application/json", "*/*", "application/*")):
            raise HttpError(406, "Accept application/json for Streamable HTTP responses.")
        message = self.json_body()
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(
            message.get("method"), str
        ):
            self.respond(400, rpc_error(None, -32600, "Invalid JSON-RPC request."))
            return
        request_id = message.get("id")
        is_notification = "id" not in message
        if is_notification:
            self.respond(202)
            return
        if type(request_id) not in (int, str):
            self.respond(400, rpc_error(None, -32600, "Invalid JSON-RPC request ID."))
            return
        method, params = message["method"], message.get("params", {})
        if not isinstance(params, dict):
            self.respond(200, rpc_error(request_id, -32602, "params must be an object."))
            return
        if method == "initialize":
            requested = params.get("protocolVersion")
            negotiated = requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
            result = {
                "protocolVersion": negotiated,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "blender-chat-mcp", "title": "Blender Chat MCP", "version": VERSION},
                "instructions": INSTRUCTIONS,
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": tools_for_profile(self.server.tool_profile())}
        elif method == "tools/call":
            result = self.server.call_blender(params.get("name"), params.get("arguments", {}), token)
        else:
            self.respond(200, rpc_error(request_id, -32601, f"Method not found: {method}"))
            return
        self.respond(200, {"jsonrpc": "2.0", "id": request_id, "result": result})

    def dispatch(self):
        try:
            path = urlsplit(self.path)
            self.check_origin(path.path)
            oauth = self.server.oauth
            if path.path == "/health" and self.command in ("GET", "HEAD"):
                self.respond(200 if oauth else 503, {"status": "ready" if oauth else "starting"})
            elif oauth is None:
                raise HttpError(503, "The bridge is still starting.")
            elif path.path == "/mcp":
                self.mcp()
            elif path.path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"
                              ) and self.command == "GET":
                self.respond(200, oauth.protected_resource())
            elif path.path == "/.well-known/oauth-authorization-server" and self.command == "GET":
                self.respond(200, oauth.metadata())
            elif path.path == "/register" and self.command == "POST":
                data = self.json_body()
                if not isinstance(data, dict):
                    raise OAuthError("invalid_client_metadata", "Registration metadata must be a JSON object.")
                self.respond(201, oauth.register(data))
            elif path.path == "/authorize" and self.command == "GET":
                ticket, redirect = oauth.start_consent(variables(path.query))
                self.respond(200, consent_page(ticket, redirect), "text/html; charset=utf-8")
            elif path.path == "/authorize" and self.command == "POST":
                data = self.form()
                try:
                    destination = oauth.consent(data.get("ticket", ""), data.get("pairing_code", ""), data.get("allow"))
                except OAuthError as exc:
                    if exc.error == "access_denied":
                        self.respond(403, "Pairing code rejected. Go back and paste the current code from Blender.",
                                     "text/plain; charset=utf-8")
                        return
                    raise
                self.respond(303, headers={"Location": destination})
            elif path.path == "/token" and self.command == "POST":
                self.respond(200, oauth.exchange(self.form(), self.basic()))
            else:
                raise HttpError(404, "Use /mcp for the Blender MCP endpoint.")
        except OAuthError as exc:
            headers = {"WWW-Authenticate": 'Basic realm="Blender OAuth"'} if exc.status == 401 else {}
            self.respond(exc.status, {"error": exc.error, "error_description": exc.description}, headers=headers)
        except HttpError as exc:
            self.respond(exc.status, {"error": str(exc)})
        except (ValueError, RecursionError):
            self.respond(400, {"error": "Invalid request parameters."})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True

    do_GET = do_POST = do_DELETE = do_HEAD = do_OPTIONS = dispatch


def run(args):
    directory = args.directory
    server = None
    web = None
    tunnel = None
    stop = threading.Event()

    def halt(signum, frame):
        stop.set()

    def attached():
        heartbeat = directory / "heartbeat"
        if stop.is_set() or (directory / "stop").exists() or not heartbeat.is_file():
            return False
        now = time.time()
        if now - heartbeat.stat().st_mtime < 120:
            return True
        for active in directory.glob("work_*.json"):
            try:
                if now - active.stat().st_mtime < 3600:
                    return True
            except FileNotFoundError:
                continue
        return False

    signal.signal(signal.SIGTERM, halt)
    signal.signal(signal.SIGINT, halt)
    try:
        server = BridgeServer(directory, args.port)
        server.local_mode = args.mode == "local"
        server.state("starting", "Starting connector…" if server.local_mode else "Waiting for the HTTPS endpoint…")
        web = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.15}, daemon=True)
        web.start()
        if server.local_mode:
            origin = server.local_origin
        elif args.mode == "external":
            origin = validate_public_origin(args.public_origin)
        else:
            log_path = directory / "cloudflared.log"
            with log_path.open("wb") as log:
                tunnel = subprocess.Popen([args.cloudflared, "tunnel", "--no-autoupdate", "--protocol", "http2",
                                           "--url", server.local_origin], stdout=log, stderr=subprocess.STDOUT,
                                          stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            origin = None
            deadline = time.monotonic() + 35
            while attached() and tunnel.poll() is None and time.monotonic() < deadline:
                output = log_path.read_text(encoding="utf-8", errors="replace")
                match = TUNNEL_HOST.search(output)
                if match and "Registered tunnel connection" in output:
                    origin = validate_public_origin(match.group())
                    break
                time.sleep(0.2)
            if not attached():
                return
            if origin is None:
                raise RuntimeError("Cloudflare Tunnel failed to connect. Open the bridge log for details.")
        oauth = OAuth(origin, lambda auth: server.state("ready", "Connector running", auth), args.redirect)
        server.oauth = oauth
        server.state("ready", "Connector running", oauth)
        while attached():
            if tunnel is not None and tunnel.poll() is not None:
                raise RuntimeError("Cloudflare Tunnel closed. Start a new web connection.")
            time.sleep(0.25)
    except (OSError, RuntimeError, ValueError) as exc:
        if server:
            server.state("error", str(exc))
        else:
            write_json(directory / "state.json", {"status": "error", "message": str(exc)})
        raise SystemExit(1)
    finally:
        if web:
            server.shutdown()
        if server:
            server.server_close()
        if tunnel and tunnel.poll() is None:
            tunnel.terminate()
            try:
                tunnel.wait(timeout=2)
            except subprocess.TimeoutExpired:
                tunnel.kill()
                tunnel.wait()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--directory", type=Path, required=True)
    cli.add_argument("--mode", choices=("local", "quick", "external"), required=True)
    cli.add_argument("--port", type=int, default=0)
    cli.add_argument("--public-origin", default="")
    cli.add_argument("--cloudflared", default="cloudflared")
    cli.add_argument("--redirect", action="append", default=[])
    run(cli.parse_args())


if __name__ == "__main__":
    main()
