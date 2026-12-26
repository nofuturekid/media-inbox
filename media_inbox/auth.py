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
    return base64.b64decode(padded.encode("ascii"), altchars=b"-_", validate=True)


ID_TOKEN_ALGORITHMS = {
    "RS256": ("sha256", bytes.fromhex("3031300d060960864801650304020105000420")),
    "RS384": ("sha384", bytes.fromhex("3041300d060960864801650304020205000430")),
    "RS512": ("sha512", bytes.fromhex("3051300d060960864801650304020305000440")),
}
CLOCK_SKEW_SECONDS = 60


def _jwt_segments(token):
    parts = token.split(".") if isinstance(token, str) else []
    if len(parts) != 3 or not all(parts):
        raise ValueError("Malformed OIDC ID token.")
    try:
        header = json.loads(_b64decode(parts[0]).decode("utf-8"))
        claims = json.loads(_b64decode(parts[1]).decode("utf-8"))
        signature = _b64decode(parts[2])
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError("Malformed OIDC ID token.") from error
    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise ValueError("Malformed OIDC ID token.")
    return parts[0] + "." + parts[1], header, claims, signature


def _rsa_pkcs1_verify(modulus, exponent, signing_input, signature, algorithm):
    hash_name, prefix = ID_TOKEN_ALGORITHMS[algorithm]
    digest_info = prefix + hashlib.new(hash_name, signing_input).digest()
    if modulus <= 0 or exponent <= 0:
        return False
    size = (modulus.bit_length() + 7) // 8
    if size < len(digest_info) + 11 or len(signature) != size:
        return False
    value = int.from_bytes(signature, "big")
    if value >= modulus:
        return False
    encoded = pow(value, exponent, modulus).to_bytes(size, "big")
    expected = b"\x00\x01" + b"\xff" * (size - len(digest_info) - 3) + b"\x00" + digest_info
    return hmac.compare_digest(encoded, expected)


def _numeric_claim(claims, name, required):
    value = claims.get(name)
    if value is None:
        if required:
            raise ValueError(f"OIDC ID token missing {name}.")
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"OIDC ID token has invalid {name}.")
    return float(value)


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
        self._jwks = None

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

    @staticmethod
    def _parse_jwk(item):
        if not isinstance(item, dict) or item.get("kty") != "RSA":
            return None
        if item.get("use") not in (None, "sig"):
            return None
        try:
            modulus = int.from_bytes(_b64decode(str(item.get("n") or "")), "big")
            exponent = int.from_bytes(_b64decode(str(item.get("e") or "")), "big")
        except (ValueError, UnicodeDecodeError):
            return None
        if modulus <= 0 or exponent <= 0:
            return None
        return {"kid": str(item.get("kid") or ""), "n": modulus, "e": exponent}

    def _jwks_keys(self):
        """Fetch and cache RSA signing keys from the provider JWKS."""
        if self._jwks is not None:
            return self._jwks
        data = self.discovery()
        jwks_uri = str(data.get("jwks_uri") or "")
        if not jwks_uri:
            raise ValueError("OIDC provider has no JWKS endpoint.")
        try:
            request = urllib.request.Request(jwks_uri, headers={"Accept": "application/json"})
            with urllib.request.urlopen(request, timeout=15) as response:
                document = json.loads(response.read().decode("utf-8"))
        except (OSError, ValueError) as error:
            raise ValueError(f"Cannot load OIDC JWKS: {error}") from error
        if not isinstance(document, dict) or not isinstance(document.get("keys"), list):
            raise ValueError("Invalid OIDC JWKS document.")
        keys = [
            parsed for item in document["keys"] if (parsed := self._parse_jwk(item)) is not None
        ]
        if not keys:
            raise ValueError("OIDC JWKS contains no usable signing keys.")
        self._jwks = keys
        return keys

    def _validate_id_claims(self, claims, expected_nonce):
        """Validate standard ID token claims and the expected nonce."""
        issuer = claims.get("iss")
        if not isinstance(issuer, str) or issuer.rstrip("/") != self.oidc["issuer"].rstrip("/"):
            raise ValueError("OIDC issuer mismatch.")
        client_id = self.oidc["client_id"]
        raw_aud = claims.get("aud")
        if isinstance(raw_aud, str):
            audiences = [raw_aud]
        elif isinstance(raw_aud, list):
            audiences = [str(item) for item in raw_aud if isinstance(item, str)]
        else:
            audiences = []
        if client_id not in audiences:
            raise ValueError("OIDC audience mismatch.")
        azp = claims.get("azp")
        if (azp is not None and str(azp) != client_id) or (
            len(audiences) > 1 and str(azp or "") != client_id
        ):
            raise ValueError("OIDC authorized party mismatch.")
        now = time.time()
        expires = _numeric_claim(claims, "exp", True)
        issued = _numeric_claim(claims, "iat", True)
        not_before = _numeric_claim(claims, "nbf", False)
        if expires <= now - CLOCK_SKEW_SECONDS:
            raise ValueError("OIDC ID token expired.")
        if issued > now + CLOCK_SKEW_SECONDS:
            raise ValueError("OIDC ID token issued in the future.")
        if not_before is not None and not_before > now + CLOCK_SKEW_SECONDS:
            raise ValueError("OIDC ID token not valid yet.")
        nonce = claims.get("nonce")
        if (
            not expected_nonce
            or not isinstance(nonce, str)
            or not hmac.compare_digest(nonce, expected_nonce)
        ):
            raise ValueError("OIDC nonce mismatch.")
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            raise ValueError("OIDC ID token has no subject.")

    def _verify_id_token(self, token, expected_nonce):
        """Verify the ID token signature and claims, returning trusted claims."""
        signing_input, header, claims, signature = _jwt_segments(token)
        algorithm = str(header.get("alg") or "")
        if algorithm not in ID_TOKEN_ALGORITHMS:
            raise ValueError("Unsupported OIDC ID token algorithm.")
        keys = self._jwks_keys()
        kid = str(header.get("kid") or "")
        candidates = [key for key in keys if not kid or key["kid"] == kid]
        if not candidates:
            raise ValueError("No matching OIDC signing key.")
        if not any(
            _rsa_pkcs1_verify(
                key["n"], key["e"], signing_input.encode("ascii"), signature, algorithm
            )
            for key in candidates
        ):
            raise ValueError("Invalid OIDC ID token signature.")
        self._validate_id_claims(claims, expected_nonce)
        return claims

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
        text = str(value or "")
        if any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
            return "/"
        target = text.strip()
        if not target or "\\" in target:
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

    def _fetch_userinfo(self, access_token, id_claims):
        data = self.discovery()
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
        sub = str(id_claims.get("sub") or "")
        if not sub:
            raise ValueError("OIDC ID token has no subject.")
        userinfo_sub = str(userinfo.get("sub") or "")
        if userinfo_sub and userinfo_sub != sub:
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
        id_token = str(tokens.get("id_token") or "")
        if not id_token:
            raise ValueError("OIDC response has no ID token.")
        id_claims = self._verify_id_token(id_token, str(flow.get("nonce") or ""))
        userinfo, sub = self._fetch_userinfo(str(tokens.get("access_token") or ""), id_claims)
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
            "id_token": id_token,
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

    def bearer_authorized(self, headers):
        """Return True when the request carries the configured API bearer token."""
        if not self.enabled:
            return False
        auth_header = str(headers.get("Authorization") or "")
        if not auth_header.lower().startswith("bearer "):
            return False
        token = auth_header[7:].strip()
        return bool(
            token
            and self.session["api_token"]
            and hmac.compare_digest(token, self.session["api_token"])
        )

    def api_authorized(self, headers, cookie_header):
        """Return True when a request may access the API."""
        if not self.enabled:
            return True
        if self.bearer_authorized(headers):
            return True
        return self.verify_session(cookie_header) is not None

    @staticmethod
    def login_location(next_path="/"):
        """Build the local login route URL preserving a next target."""
        return "/auth/login?" + urlencode({"next": AuthManager.sanitize_next(next_path)})
