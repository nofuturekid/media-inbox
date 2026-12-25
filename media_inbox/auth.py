"""Optional OIDC login, long-lived session cookies and API bearer tokens."""

import base64
import hashlib
import hmac
import json
import secrets
import time
import urllib.error
import urllib.request
from http.cookies import SimpleCookie
from urllib.parse import urlencode

SESSION_COOKIE = "media_inbox_session"
FLOW_COOKIE = "media_inbox_oidc"
FLOW_MAX_AGE = 600
MAX_SESSION_DAYS = 400


def _b64encode(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(text):
    padded = text + "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _jwt_payload(token):
    parts = token.split(".")
    if len(parts) < 2:
        return {}
    try:
        data = json.loads(_b64decode(parts[1]).decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


def parse_cookies(header):
    """Parse a Cookie request header into a plain dict."""
    cookies = SimpleCookie()
    try:
        cookies.load(header or "")
    except Exception:  # pylint: disable=broad-exception-caught
        return {}
    return {key: morsel.value for key, morsel in cookies.items()}


class AuthManager:
    """Manage optional authentication based on config["auth"]."""

    def __init__(self, config):
        raw = config.get("auth") if isinstance(config.get("auth"), dict) else {}
        self.enabled = bool(raw.get("enabled"))
        try:
            days = int(raw.get("session_days", MAX_SESSION_DAYS))
        except (TypeError, ValueError):
            days = MAX_SESSION_DAYS
        self.oidc = {
            "public_url": str(raw.get("public_url") or "").strip().rstrip("/"),
            "issuer": str(raw.get("oidc_issuer") or "").strip(),
            "client_id": str(raw.get("oidc_client_id") or "").strip(),
            "client_secret": str(raw.get("oidc_client_secret") or "").strip(),
        }
        self.access = {
            "groups": [
                str(item).strip().lower()
                for item in (raw.get("oidc_allowed_groups") or [])
                if str(item).strip()
            ],
            "users": [
                str(item).strip().lower()
                for item in (raw.get("oidc_allowed_users") or [])
                if str(item).strip()
            ],
        }
        self.session = {
            "days": max(1, min(days, MAX_SESSION_DAYS)),
            "secret": str(raw.get("session_secret") or ""),
            "api_token": str(raw.get("api_token") or ""),
        }
        self._discovery = None

    @property
    def secure_cookies(self):
        """Return whether cookies should carry the Secure attribute."""
        return self.oidc["public_url"].lower().startswith("https://")

    def discovery(self):
        """Fetch and cache the OIDC discovery document."""
        if self._discovery is not None:
            return self._discovery
        issuer = self.oidc["issuer"].rstrip("/")
        url = issuer + "/.well-known/openid-configuration"
        try:
            request = urllib.request.Request(url, headers={"Accept": "application/json"})
            with urllib.request.urlopen(request, timeout=15) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (OSError, ValueError) as error:
            raise ValueError(f"Cannot load OIDC discovery: {error}") from error
        if not isinstance(data, dict) or not data.get("authorization_endpoint"):
            raise ValueError("Invalid OIDC discovery document.")
        self._discovery = data
        return data

    def _sign(self, payload):
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        encoded = _b64encode(raw)
        signature = hmac.new(
            self.session["secret"].encode("utf-8"), encoded.encode("ascii"), hashlib.sha256
        ).digest()
        return encoded + "." + _b64encode(signature)

    def _unsign(self, token):
        secret = self.session["secret"]
        if not secret or not token or "." not in token:
            return None
        encoded, signature = token.split(".", 1)
        expected = hmac.new(
            secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(signature, _b64encode(expected)):
            return None
        try:
            payload = json.loads(_b64decode(encoded).decode("utf-8"))
            if not isinstance(payload, dict):
                return None
            if float(payload.get("exp") or 0) <= time.time():
                return None
            return payload
        except (ValueError, UnicodeDecodeError, TypeError):
            return None

    def _cookie_header(self, name, value, max_age):
        parts = [
            f"{name}={value}",
            "Path=/",
            f"Max-Age={max_age}",
            "HttpOnly",
            "SameSite=Lax",
        ]
        if self.secure_cookies:
            parts.append("Secure")
        return "; ".join(parts)

    def session_cookie(self, session):
        """Build a signed session cookie with a sliding expiry."""
        payload = {
            "sub": str(session.get("sub") or ""),
            "username": str(session.get("username") or ""),
            "name": str(session.get("name") or ""),
            "id_token": str(session.get("id_token") or ""),
            "exp": int(time.time()) + self.session["days"] * 86400,
        }
        return self._cookie_header(
            SESSION_COOKIE, self._sign(payload), self.session["days"] * 86400
        )

    def clear_session_cookie(self):
        """Build a Set-Cookie header that clears the session cookie."""
        return self._cookie_header(SESSION_COOKIE, "", 0)

    def verify_session(self, cookie_header):
        """Return the session payload for a valid signed cookie, or None."""
        if not self.enabled:
            return None
        token = parse_cookies(cookie_header).get(SESSION_COOKIE)
        payload = self._unsign(token)
        if not payload or not payload.get("sub"):
            return None
        return payload

    @staticmethod
    def sanitize_next(value):
        """Allow only local absolute-path redirect targets."""
        target = str(value or "").strip()
        if not target or "\\" in target or "\r" in target or "\n" in target:
            return "/"
        if not target.startswith("/") or target.startswith("//"):
            return "/"
        return target

    def _flow_cookie(self, flow):
        payload = dict(flow)
        payload["exp"] = int(time.time()) + FLOW_MAX_AGE
        return self._cookie_header(FLOW_COOKIE, self._sign(payload), FLOW_MAX_AGE)

    def verify_flow(self, cookie_header):
        """Return the pending login flow payload, or None."""
        token = parse_cookies(cookie_header).get(FLOW_COOKIE)
        return self._unsign(token)

    def clear_flow_cookie(self):
        """Build a Set-Cookie header that clears the OIDC flow cookie."""
        return self._cookie_header(FLOW_COOKIE, "", 0)

    def login_redirect(self, next_path="/"):
        """Return the OIDC authorization URL and the flow Set-Cookie header."""
        data = self.discovery()
        state = secrets.token_urlsafe(24)
        nonce = secrets.token_urlsafe(24)
        verifier = secrets.token_urlsafe(48)
        challenge = _b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        redirect_uri = self.oidc["public_url"] + "/auth/callback"
        params = {
            "client_id": self.oidc["client_id"],
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": "openid profile email",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        endpoint = str(data["authorization_endpoint"])
        separator = "&" if "?" in endpoint else "?"
        url = endpoint + separator + urlencode(params)
        flow = {
            "state": state,
            "nonce": nonce,
            "verifier": verifier,
            "next": self.sanitize_next(next_path),
        }
        return url, self._flow_cookie(flow)

    def _fetch_userinfo(self, access_token, id_claims, expected_nonce):
        data = self.discovery()
        nonce_claim = str(id_claims.get("nonce") or "")
        if nonce_claim and expected_nonce and nonce_claim != expected_nonce:
            raise ValueError("OIDC nonce mismatch.")
        endpoint = str(data.get("userinfo_endpoint") or "")
        userinfo = {}
        if endpoint and access_token:
            request = urllib.request.Request(
                endpoint,
                headers={
                    "Authorization": "Bearer " + access_token,
                    "Accept": "application/json",
                },
            )
            try:
                with urllib.request.urlopen(request, timeout=15) as response:
                    userinfo = json.loads(response.read().decode("utf-8"))
            except (OSError, ValueError) as error:
                raise ValueError(f"OIDC userinfo failed: {error}") from error
        if not isinstance(userinfo, dict):
            userinfo = {}
        sub = str(userinfo.get("sub") or id_claims.get("sub") or "")
        if not sub:
            raise ValueError("OIDC response has no subject.")
        if id_claims.get("sub") and str(id_claims.get("sub")) != sub:
            raise ValueError("OIDC subject mismatch.")
        return userinfo, sub

    def _is_allowed(self, userinfo, id_claims, sub):
        if not self.access["groups"] and not self.access["users"]:
            return True
        raw_groups = userinfo.get("groups") or id_claims.get("groups") or []
        groups = []
        if isinstance(raw_groups, str):
            groups = [raw_groups.lower()]
        elif isinstance(raw_groups, list):
            groups = [
                str(item.get("name") if isinstance(item, dict) else item).lower()
                for item in raw_groups
                if item
            ]
        if any(group in self.access["groups"] for group in groups):
            return True
        identifiers = {
            str(value).lower()
            for value in (
                userinfo.get("preferred_username"),
                userinfo.get("email"),
                userinfo.get("name"),
                sub,
            )
            if value
        }
        return any(item in identifiers for item in self.access["users"])

    def _exchange_code(self, code, flow):
        data = self.discovery()
        token_endpoint = str(data.get("token_endpoint") or "")
        if not token_endpoint:
            raise ValueError("OIDC provider has no token endpoint.")
        body = urlencode(
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.oidc["public_url"] + "/auth/callback",
                "client_id": self.oidc["client_id"],
                "client_secret": self.oidc["client_secret"],
                "code_verifier": str(flow.get("verifier") or ""),
            }
        ).encode()
        request = urllib.request.Request(
            token_endpoint,
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                tokens = json.loads(response.read().decode("utf-8"))
        except (OSError, ValueError) as error:
            raise ValueError(f"OIDC token exchange failed: {error}") from error
        if not isinstance(tokens, dict) or not tokens.get("access_token"):
            raise ValueError("OIDC token response is invalid.")
        return tokens

    def handle_callback(self, cookie_header, query):
        """Exchange an authorization code and return (session, next_path)."""
        flow = self.verify_flow(cookie_header)
        if not flow:
            raise ValueError("Login session expired. Please try again.")
        error = (query.get("error") or [""])[0]
        if error:
            detail = (query.get("error_description") or [""])[0]
            raise ValueError(f"OIDC error: {detail or error}")
        state = (query.get("state") or [""])[0]
        code = (query.get("code") or [""])[0]
        if not code or not state or state != flow.get("state"):
            raise ValueError("Invalid OIDC state.")
        tokens = self._exchange_code(code, flow)
        id_claims = _jwt_payload(str(tokens.get("id_token") or ""))
        userinfo, sub = self._fetch_userinfo(
            str(tokens.get("access_token") or ""),
            id_claims,
            str(flow.get("nonce") or ""),
        )
        if not self._is_allowed(userinfo, id_claims, sub):
            raise ValueError("Access denied for this account.")
        session = {
            "sub": sub,
            "username": str(
                userinfo.get("preferred_username")
                or userinfo.get("email")
                or id_claims.get("preferred_username")
                or sub
            ),
            "name": str(userinfo.get("name") or id_claims.get("name") or ""),
            "id_token": str(tokens.get("id_token") or ""),
        }
        return session, self.sanitize_next(flow.get("next"))

    def logout_url(self, id_token=""):
        """Build the OIDC end-session URL, falling back to the local root."""
        try:
            data = self.discovery()
        except ValueError:
            return "/"
        endpoint = str(data.get("end_session_endpoint") or "")
        if not endpoint:
            return "/"
        params = {}
        if id_token:
            params["id_token_hint"] = id_token
            params["post_logout_redirect_uri"] = self.oidc["public_url"] + "/"
        separator = "&" if "?" in endpoint else "?"
        return endpoint + separator + urlencode(params)

    def api_authorized(self, headers, cookie_header):
        """Return True when a request may access the API."""
        if not self.enabled:
            return True
        auth_header = str(headers.get("Authorization") or "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
            if (
                token
                and self.session["api_token"]
                and hmac.compare_digest(token, self.session["api_token"])
            ):
                return True
        return self.verify_session(cookie_header) is not None

    @staticmethod
    def login_location(next_path="/"):
        """Build the local login route URL preserving a next target."""
        return "/auth/login?" + urlencode({"next": AuthManager.sanitize_next(next_path)})
