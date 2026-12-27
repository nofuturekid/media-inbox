"""Sign-in with an external provider such as Authentik (OpenID Connect).

The code flow with PKCE is used. The ID token comes straight from the provider over HTTPS,
which is what makes it trustworthy (OpenID Connect Core 3.1.3.7, rule 6). A user is only ever
recognized by issuer and subject.
"""

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.request
from dataclasses import asdict, dataclass
from typing import Any, Literal
from urllib.parse import quote, urlencode, urlsplit

from .db import Database

REQUEST_SECONDS = 600
# A sign-in at the provider counts as fresh for sensitive changes this long.
FRESH_AT_PROVIDER = 300
CLOCK_SKEW = 60
MAX_REQUESTS = 1000

Purpose = Literal["login", "link", "confirm"]


class OidcError(Exception):
    """A sign-in that failed. The code is shown as a translated message."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code


@dataclass(frozen=True)
class OidcConfig:
    """What the administrator entered."""

    issuer: str = ""
    client_id: str = ""
    client_secret: str = ""
    label: str = "Authentik"
    # Members of these groups get an account when they sign in for the first time.
    groups: tuple[str, ...] = ()
    # If set, these groups decide who of the linked users is an administrator.
    admin_groups: tuple[str, ...] = ()


@dataclass(frozen=True)
class Pending:
    """A sign-in that was started and has not come back yet."""

    purpose: Purpose
    target: str
    nonce: str
    verifier: str
    redirect_uri: str
    browser: str
    device_id: int | None
    expires_at: float


@dataclass(frozen=True)
class Identity:
    """Who the provider says it is."""

    issuer: str
    subject: str
    username: str
    name: str
    # None if the provider said nothing about groups, which is not the same as no groups.
    groups: frozenset[str] | None
    signed_in_at: float

    @property
    def fresh(self) -> bool:
        """Whether this person entered their credentials at the provider just now."""
        return time.time() - self.signed_in_at < FRESH_AT_PROVIDER


def safe_target(target: str) -> str:
    """Return a path inside this app, or the start page for anything else."""
    if (
        not target.startswith("/")
        or target.startswith(("//", "/api/"))
        or "\\" in target
        or any(ord(char) < 33 or ord(char) == 127 for char in target)
        or len(target) > 4000
    ):
        return "/"
    parts = urlsplit(target)
    return "/" if parts.scheme or parts.netloc else target


def _check_address(url: str) -> str:
    parts = urlsplit(url)
    local = parts.hostname in ("127.0.0.1", "::1", "localhost")
    if not parts.hostname or not (parts.scheme == "https" or (parts.scheme == "http" and local)):
        raise OidcError("provider", "The provider must be reached through https.")
    return url


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: Any) -> None:
        return None


class Oidc:
    """Talks to the provider and keeps track of sign-ins that are under way."""

    def __init__(self, db: Database):
        self.db = db
        self._pending: dict[str, Pending] = {}
        self._lock = threading.Lock()
        self._opener = urllib.request.build_opener(_NoRedirects)

    # Configuration

    @property
    def config(self) -> OidcConfig | None:
        """The configuration, or None if external sign-in is not set up."""
        stored = self.db.setting("oidc")
        if not stored:
            return None
        lists = {name: tuple(stored.get(name, ())) for name in ("groups", "admin_groups")}
        return OidcConfig(**{**stored, **lists})

    def configure(self, config: OidcConfig | None) -> None:
        """Store a configuration after the provider has confirmed its address."""
        if config is None:
            self.db.save_setting("oidc", None)
            return
        if not config.client_id.strip():
            raise ValueError("Please enter the client ID.")
        try:
            self._discover(config)
        except OidcError as error:
            raise ValueError(f"The provider cannot be used: {error}") from error
        self.db.save_setting("oidc", asdict(config))

    # Sign-in

    def start(
        self, purpose: Purpose, target: str, redirect_uri: str, device_id: int | None = None
    ) -> tuple[str, str]:
        """Return the address of the provider and a value that ties the answer to this browser."""
        config = self._require()
        metadata = self._discover(config)
        state, browser = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        pending = Pending(
            purpose, safe_target(target), secrets.token_urlsafe(24), secrets.token_urlsafe(48),
            redirect_uri, _digest(browser), device_id, time.time() + REQUEST_SECONDS,
        )  # fmt: skip
        with self._lock:
            now = time.time()
            self._pending = {k: p for k, p in self._pending.items() if p.expires_at > now}
            while len(self._pending) >= MAX_REQUESTS:
                del self._pending[next(iter(self._pending))]
            self._pending[_digest(state)] = pending
        challenge = hashlib.sha256(pending.verifier.encode()).digest()
        query = {
            "response_type": "code", "client_id": config.client_id, "redirect_uri": redirect_uri,
            "scope": "openid profile", "state": state, "nonce": pending.nonce,
            "code_challenge": base64.urlsafe_b64encode(challenge).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
        }  # fmt: skip
        if purpose == "confirm":
            # An existing session at the provider is not enough here.
            query |= {"prompt": "login", "max_age": "0"}
        address = metadata["authorization_endpoint"]
        return f"{address}{'&' if '?' in address else '?'}{urlencode(query)}", browser

    def take(self, state: str, browser: str) -> Pending:
        """Return a started sign-in once, and only to the browser that started it."""
        with self._lock:
            pending = self._pending.pop(_digest(state), None)
        if pending is None or pending.expires_at < time.time():
            raise OidcError("expired")
        if not browser or not secrets.compare_digest(pending.browser, _digest(browser)):
            raise OidcError("expired")
        return pending

    def finish(self, pending: Pending, code: str) -> Identity:
        """Exchange the code and check who signed in."""
        config = self._require()
        metadata = self._discover(config)
        form = {
            "grant_type": "authorization_code", "code": code,
            "redirect_uri": pending.redirect_uri, "code_verifier": pending.verifier,
        }  # fmt: skip
        headers = {}
        methods = metadata.get("token_endpoint_auth_methods_supported", ["client_secret_basic"])
        if config.client_secret and "client_secret_basic" in methods:
            login = f"{quote(config.client_id, '')}:{quote(config.client_secret, '')}"
            headers["Authorization"] = "Basic " + base64.b64encode(login.encode()).decode()
        else:
            form["client_id"] = config.client_id
            if config.client_secret:
                form["client_secret"] = config.client_secret
        answer = self._request(metadata["token_endpoint"], headers, form)
        claims = _claims(answer.get("id_token"))
        issuer = metadata["issuer"]
        self._check_claims(claims, issuer, config.client_id, pending.nonce)
        subject = claims["sub"]
        wants_groups = config.groups or config.admin_groups
        if "groups" not in claims and wants_groups and "userinfo_endpoint" in metadata:
            token = {"Authorization": f"Bearer {answer.get('access_token', '')}"}
            try:
                extra = self._request(metadata["userinfo_endpoint"], token)
            except OidcError as error:
                # The person is known already; only their groups stay unknown.
                print(f"External sign-in: {error}", flush=True)
                extra = {}
            if extra.get("sub") == subject:
                claims = {**extra, **claims}
        groups = claims.get("groups")
        signed_in = claims.get("auth_time")
        return Identity(
            issuer.rstrip("/"), subject,
            str(claims.get("preferred_username") or "").strip(),
            str(claims.get("name") or "").strip(),
            frozenset(map(str, groups)) if isinstance(groups, list) else None,
            signed_in if isinstance(signed_in, int | float) else 0,
        )  # fmt: skip

    @staticmethod
    def _check_claims(claims: dict[str, Any], issuer: str, client_id: str, nonce: str) -> None:
        audience = claims.get("aud")
        audiences = audience if isinstance(audience, list) else [audience]
        expires = claims.get("exp")
        valid = (
            claims.get("iss") == issuer
            and client_id in audiences
            and (len(audiences) == 1 or claims.get("azp") == client_id)
            and isinstance(expires, int | float)
            and expires > time.time() - CLOCK_SKEW
            and claims.get("nonce") == nonce
            and isinstance(claims.get("sub"), str)
            and claims["sub"] != ""
        )
        if not valid:
            raise OidcError("provider", "The answer of the provider is not valid.")

    # Provider

    def _require(self) -> OidcConfig:
        config = self.config
        if config is None:
            raise OidcError("provider", "External sign-in is not set up.")
        return config

    def _discover(self, config: OidcConfig) -> dict[str, Any]:
        issuer = _check_address(config.issuer.strip()).rstrip("/")
        metadata = self._request(f"{issuer}/.well-known/openid-configuration")
        if str(metadata.get("issuer", "")).rstrip("/") != issuer:
            raise OidcError("provider", f"The provider calls itself {metadata.get('issuer')}.")
        for name in ("authorization_endpoint", "token_endpoint"):
            _check_address(str(metadata.get(name, "")))
        return metadata

    def _request(
        self, url: str, headers: dict[str, str] | None = None, form: dict[str, str] | None = None
    ) -> dict[str, Any]:
        request = urllib.request.Request(
            _check_address(url),
            data=None if form is None else urlencode(form).encode(),
            headers={"Accept": "application/json", **(headers or {})},
        )
        try:
            with self._opener.open(request, timeout=10) as response:
                data = json.loads(response.read(1024 * 1024))
        except (OSError, ValueError) as error:
            reason = getattr(error, "reason", error)
            raise OidcError("provider", f"No usable answer from the provider: {reason}") from error
        if not isinstance(data, dict):
            raise OidcError("provider", "No usable answer from the provider.")
        return data


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _claims(token: object) -> dict[str, Any]:
    """Read the content of an ID token."""
    try:
        part = str(token).split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (IndexError, ValueError) as error:
        raise OidcError("provider", "The provider sent no ID token.") from error
    if not isinstance(data, dict):
        raise OidcError("provider", "The provider sent no ID token.")
    return data
