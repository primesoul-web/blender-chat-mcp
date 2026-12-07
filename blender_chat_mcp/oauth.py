"""Single-owner OAuth authorization with browser consent and S256 PKCE."""

import base64
import hashlib
import hmac
import html
import re
import secrets
import threading
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


SCOPE = "blender"
CLIENT_NAME = "blender-chat-mcp"
GOOGLE_HOSTS = {
    "oauth-redirect.googleusercontent.com",
    "oauth-redirect-sandbox.googleusercontent.com",
    "oauth-redirect-test.googleusercontent.com",
}
TOKEN_METHODS = ("none", "client_secret_post", "client_secret_basic")
URLSAFE = re.compile(r"[A-Za-z0-9_-]{43}")
VERIFIER = re.compile(r"[A-Za-z0-9_.~-]{43,128}")


class OAuthError(Exception):
    def __init__(self, error, description, status=400):
        super().__init__(description)
        self.error = error
        self.description = description
        self.status = status


def secret():
    return secrets.token_urlsafe(32)


def same(left, right):
    return isinstance(left, str) and isinstance(right, str) and hmac.compare_digest(
        left.encode("utf-8", errors="surrogatepass"), right.encode("utf-8", errors="surrogatepass")
    )


def validate_public_origin(value):
    try:
        uri = urlsplit(value)
        if (uri.scheme != "https" or not uri.hostname or "." not in uri.hostname
                or uri.username is not None or uri.password is not None or uri.query or uri.fragment
                or uri.path not in ("", "/") or uri.port not in (None, 443)
                or not re.fullmatch(r"[a-zA-Z0-9.-]+", uri.hostname)):
            raise ValueError
    except ValueError:
        raise ValueError("Use a public HTTPS origin such as https://blender.example.com without /mcp.") from None
    return f"https://{uri.hostname}"


def redirect_allowed(value, origin, extra):
    if not isinstance(value, str) or len(value) > 2000 or not value.isascii():
        return False
    if any(ord(char) <= 32 or ord(char) == 127 for char in value) or "\\" in value or "#" in value:
        return False
    try:
        uri = urlsplit(value)
        port = uri.port
        query = dict(parse_qsl(uri.query, max_num_fields=50))
    except ValueError:
        return False
    if uri.username is not None or uri.password is not None or {"code", "error", "state", "iss"} & query.keys():
        return False
    if uri.scheme == "http" and uri.hostname in ("localhost", "127.0.0.1", "::1"):
        return origin.startswith("http://127.0.0.1:") and port is not None and bool(uri.path)
    if uri.scheme != "https" or not uri.hostname or not uri.path:
        return False
    if value in extra:
        return True
    if port not in (None, 443):
        return False
    if uri.hostname in GOOGLE_HOSTS:
        return bool(re.fullmatch(r"/[ra]/[A-Za-z0-9._~-]+/?", uri.path))
    if uri.hostname == "claude.ai":
        return uri.path == "/api/mcp/auth_callback"
    if uri.hostname == "chatgpt.com":
        return uri.path == "/connector_platform_oauth_redirect" or bool(
            re.fullmatch(r"/connector/oauth/[A-Za-z0-9._~-]+/?", uri.path)
        )
    return False


def callback_url(redirect, code, state):
    parts = urlsplit(redirect)
    values = {"code": code}
    if state is not None:
        values["state"] = state
    query = "&".join(part for part in (parts.query, urlencode(values)) if part)
    return urlunsplit(parts._replace(query=query))


class OAuth:
    def __init__(self, origin, changed, extra_redirects=()):
        self.origin = origin
        self.resource = origin + "/mcp"
        self.extra = tuple(extra_redirects)
        self.changed = changed
        self.lock = threading.RLock()
        self.pairing_code = secrets.token_urlsafe(18)
        self.static_secret = secret()
        self.clients = {CLIENT_NAME: {"secret": self.static_secret, "redirects": None,
                                      "method": "static", "paired": True}}
        self.consents = {}
        self.codes = {}
        self.access_tokens = {}
        self.refresh_tokens = {}

    def metadata(self):
        return {
            "issuer": self.origin,
            "authorization_endpoint": self.origin + "/authorize",
            "token_endpoint": self.origin + "/token",
            "registration_endpoint": self.origin + "/register",
            "response_types_supported": ["code"],
            "response_modes_supported": ["query"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_methods_supported": list(TOKEN_METHODS),
            "code_challenge_methods_supported": ["S256"],
            "scopes_supported": [SCOPE],
        }

    def protected_resource(self):
        return {"resource": self.resource, "authorization_servers": [self.origin],
                "bearer_methods_supported": ["header"], "scopes_supported": [SCOPE],
                "resource_name": "Blender Chat MCP"}

    def cleanup(self, timestamp):
        for collection in (self.consents, self.codes, self.access_tokens, self.refresh_tokens):
            for key, entry in list(collection.items()):
                if entry["expires"] <= timestamp:
                    del collection[key]

    def authorized(self, token):
        with self.lock:
            value = self.access_tokens.get(token)
            return value is not None and time.monotonic() < value["expires"]

    def register(self, data):
        redirects = data.get("redirect_uris")
        method = data.get("token_endpoint_auth_method", "client_secret_basic")
        if not isinstance(redirects, list) or not 1 <= len(redirects) <= 12 or not all(
            redirect_allowed(uri, self.origin, self.extra) for uri in redirects
        ):
            raise OAuthError("invalid_redirect_uri", "Register a supported or explicitly allowed OAuth callback.")
        if method not in TOKEN_METHODS:
            raise OAuthError("invalid_client_metadata", "Choose none, client_secret_post, or client_secret_basic.")
        if ("grant_types" in data and (
            not isinstance(data["grant_types"], list) or "authorization_code" not in data["grant_types"]
            or any(value not in ("authorization_code", "refresh_token") for value in data["grant_types"])
        )) or ("response_types" in data and data["response_types"] != ["code"]):
            raise OAuthError("invalid_client_metadata", "Use the authorization code grant and code response.")
        with self.lock:
            if len(self.clients) >= 256:
                unused = next((key for key, value in self.clients.items() if not value["paired"]), None)
                if unused is None:
                    raise OAuthError("temporarily_unavailable", "Restart the single-user bridge to create new clients.",
                                     503)
                del self.clients[unused]
            client_id = secret()
            client_secret = secret() if method != "none" else None
            self.clients[client_id] = {
                "secret": client_secret, "redirects": redirects, "method": method, "paired": False,
            }
        response = {
            "client_id": client_id, "client_id_issued_at": int(time.time()),
            "redirect_uris": redirects, "token_endpoint_auth_method": method,
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
        }
        if client_secret:
            response.update(client_secret=client_secret, client_secret_expires_at=0)
        return response

    def start_consent(self, params):
        client_id, redirect = params.get("client_id"), params.get("redirect_uri")
        with self.lock:
            client = self.clients.get(client_id)
            if client is None or not redirect_allowed(redirect, self.origin, self.extra) or (
                client["redirects"] is not None and redirect not in client["redirects"]
            ):
                raise OAuthError("invalid_request", "Check the OAuth Client ID and exact redirect URI.")
            if params.get("response_type") != "code" or params.get("code_challenge_method") != "S256" or (
                not URLSAFE.fullmatch(params.get("code_challenge", ""))
            ):
                raise OAuthError("invalid_request", "Use response_type=code with PKCE S256.")
            self.check_resource(params)
            if params.get("scope", SCOPE).split() != [SCOPE]:
                raise OAuthError("invalid_scope", "The supported OAuth scope is blender.")
            if len(params.get("state", "")) > 2000:
                raise OAuthError("invalid_request", "OAuth state is too long.")
            now = time.monotonic()
            self.cleanup(now)
            if len(self.consents) >= 128:
                del self.consents[next(iter(self.consents))]
            ticket = secret()
            self.consents[ticket] = {"params": params, "expires": now + 300}
            return ticket, redirect

    def consent(self, ticket, pairing_code, allow):
        with self.lock:
            now = time.monotonic()
            self.cleanup(now)
            entry = self.consents.get(ticket)
            if entry is None:
                raise OAuthError("invalid_request", "This request expired. Start the connection from your AI chat again.")
            params = entry["params"]
            if allow != "yes" or not same(pairing_code.strip(), self.pairing_code):
                raise OAuthError("access_denied", "Paste the current pairing code from Blender and choose Allow.")
            client = self.clients.get(params["client_id"])
            if client is None:
                raise OAuthError("invalid_client", "The client registration expired. Reconnect from your chat.")
            if len(self.codes) >= 64:
                raise OAuthError("temporarily_unavailable", "Too many active grants.", 503)
            del self.consents[ticket]
            client["paired"] = True
            self.pairing_code = secrets.token_urlsafe(18)
            self.changed(self)
            code = secret()
            self.codes[code] = {"client_id": params["client_id"], "redirect": params["redirect_uri"],
                                "challenge": params["code_challenge"], "expires": now + 90}
            return callback_url(params["redirect_uri"], code, params.get("state"))

    def authenticate_client(self, params, basic):
        client_id = params.get("client_id")
        password = params.get("client_secret")
        if basic is not None:
            if client_id is not None or password is not None:
                raise OAuthError("invalid_client", "Use a single OAuth client authentication method.", 401)
            client_id, password = basic
        client = self.clients.get(client_id)
        if client is None:
            raise OAuthError("invalid_client", "Unknown OAuth client.", 401)
        method = client["method"]
        if method == "none":
            if password is not None or basic is not None:
                raise OAuthError("invalid_client", "This client registered as a public OAuth client.", 401)
        elif not same(password, client["secret"]) or (method == "client_secret_basic" and basic is None) or (
            method == "client_secret_post" and basic is not None
        ):
            raise OAuthError("invalid_client", "OAuth client authentication failed.", 401)
        return client_id

    def check_resource(self, params):
        if "resource" in params and params["resource"] != self.resource:
            raise OAuthError("invalid_target", "The resource must match the exact MCP URL.")

    def exchange(self, params, basic):
        with self.lock:
            now = time.monotonic()
            self.cleanup(now)
            client_id = self.authenticate_client(params, basic)
            self.check_resource(params)
            grant_type = params.get("grant_type")
            if grant_type == "authorization_code":
                credential = params.get("code", "")
                entry = self.codes.get(credential)
                verifier = params.get("code_verifier", "")
                if not entry or entry["client_id"] != client_id or entry["redirect"] != params.get("redirect_uri") or (
                    not VERIFIER.fullmatch(verifier)
                ):
                    raise OAuthError("invalid_grant", "Authorization code, redirect URI, or verifier is invalid.")
                digest = hashlib.sha256(verifier.encode("ascii")).digest()
                challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
                if not same(challenge, entry["challenge"]):
                    raise OAuthError("invalid_grant", "PKCE verification failed.")
                del self.codes[credential]
            elif grant_type == "refresh_token":
                credential = params.get("refresh_token", "")
                entry = self.refresh_tokens.get(credential)
                if not entry or entry["client_id"] != client_id:
                    raise OAuthError("invalid_grant", "Refresh token is invalid or expired.")
                if params.get("scope", SCOPE) != SCOPE:
                    raise OAuthError("invalid_scope", "The refresh scope must match blender.")
                self.access_tokens.pop(entry["access"], None)
                del self.refresh_tokens[credential]
            else:
                raise OAuthError("unsupported_grant_type", "Use authorization_code or refresh_token.")
            access, refresh = secret(), secret()
            self.access_tokens[access] = {"expires": now + 3600}
            self.refresh_tokens[refresh] = {"expires": now + 86400 * 7, "client_id": client_id, "access": access}
            return {"access_token": access, "refresh_token": refresh, "token_type": "Bearer",
                    "expires_in": 3600, "scope": SCOPE}


def consent_page(ticket, redirect):
    escaped = html.escape(redirect)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pair Blender Chat MCP</title>
<style>
body{{font:16px/1.55 system-ui,sans-serif;background:#151922;color:#e9eef6;margin:0;padding:1.2rem}}
main{{max-width:34rem;margin:9vh auto;background:#222938;border:1px solid #3e495c;padding:2rem;border-radius:16px}}
p{{color:#cbd4e3}} code{{overflow-wrap:anywhere}}
input,button{{font:inherit;padding:.7rem;margin-top:.35rem;border-radius:8px;box-sizing:border-box}}
input{{width:100%;background:#151922;color:#fff;border:1px solid #6b7890}}button{{width:100%;margin-top:1rem;
background:#f19151;color:#1e140d;border:0;font-weight:700;cursor:pointer}}
</style></head><body><main>
<h1>Connect to Blender</h1>
<p>This chat can read your active Blender scene. It can edit the scene when you turn on scene edits in Blender.</p>
<p>After approval, your browser will return to <code>{escaped}</code>.</p>
<form method="post" action="/authorize">
<input type="hidden" name="ticket" value="{html.escape(ticket, quote=True)}">
<label for="pairing_code">Pairing code from Blender</label>
<input required id="pairing_code" name="pairing_code" type="password" maxlength="64" autocomplete="off">
<button name="allow" value="yes">Allow Blender access</button>
</form></main></body></html>"""
