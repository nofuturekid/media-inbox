"""HTTP API."""

import asyncio
import ipaddress
import re
import shutil
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field

from . import __version__, net
from .config import Config, PackageSource
from .db import Database
from .events import EventHub
from .inbox import Inbox
from .jobs import ACTIVE, FINISHED, AlreadyLoaded, JobQueue
from .library import NO_FOLDER, Library, Plan
from .loaders.images import ImageLoader
from .loaders.options import ONLY_FOR, OPTIONS
from .loaders.video import VideoLoader
from .oidc import Identity, Oidc, OidcConfig, OidcError, Pending, safe_target
from .packages import PackageManager, check_source_url
from .sites import KINDS, Context, Item, Site, SiteRegistry
from .users import FRESH_SECONDS, Device, User, Users
from .ytdlp import YtDlp

COOKIE = "media_inbox"
OIDC_COOKIE = "media_inbox_signin"
OIDC_PATH = "/api/oidc"
COOKIE_SECONDS = 400 * 86400  # The longest time browsers accept; renewed on every start.
# The built interface, and files whose address must never change.
WEB = Path(__file__).parent / "web"
STATIC = Path(__file__).parent / "static"
CONTENT_POLICY = (
    "default-src 'self'; img-src * data:; style-src 'self' 'unsafe-inline'; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)
LOCAL_SUFFIXES = (".local", ".lan", ".home", ".internal", ".home.arpa", ".localhost")


class Services:
    """Creates and connects all parts of the app."""

    def __init__(self, config: Config):
        self.config = config
        self.db = Database(config.config_dir / "media-inbox.db")
        self.users = Users(self.db)
        self.oidc = Oidc(self.db)
        self.events = EventHub()
        self.ytdlp = YtDlp(self.db, config.config_dir)
        self.registry = SiteRegistry(self.ytdlp.is_single)
        self.packages = PackageManager(self.db, self.registry, config.config_dir)
        self.context = Context(config.allow_private_urls, self.ytdlp.read)
        self.library = Library(self.db)
        self.inbox = Inbox(self.db, self.registry, self.context, self.events)
        video = VideoLoader(self.ytdlp)
        self.queue = JobQueue(
            self.db, config, self.registry, self.context, self.events,
            {"video": video, "audio": video, "images": ImageLoader()},
        )  # fmt: skip
        self._stop = threading.Event()

    def start(self) -> None:
        """Start background work."""
        self.queue.start()
        self.inbox.start()
        threading.Thread(target=self._maintain, name="maintenance", daemon=True).start()

    def close(self) -> None:
        """Stop background work."""
        self._stop.set()
        self.inbox.close()
        self.queue.close()
        self.db.close()

    def _maintain(self) -> None:
        for error in self.packages.install_configured(self.config.package_sources):
            print(f"Package source: {error}", flush=True)
        while not self._stop.is_set():
            try:
                self.ytdlp.update_if_due()
            except ValueError as error:
                print(f"Update check: {error}", flush=True)
            self.packages.check()
            if days := self.db.setting("history_days"):
                self.queue.clean_history(days)
            self._stop.wait(3600)


class LoginGuard:
    """Slows down password guessing."""

    def __init__(self, attempts: int = 5, seconds: int = 300):
        self.attempts, self.seconds = attempts, seconds
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def check(self, client: str) -> None:
        """Raise an error if this client failed too often."""
        limit = time.monotonic() - self.seconds
        with self._lock:
            self._failures = {
                key: recent
                for key, times in self._failures.items()
                if (recent := [moment for moment in times if moment > limit])
            }
            if len(self._failures.get(client, [])) >= self.attempts:
                raise HTTPException(429, "Too many attempts. Please wait a few minutes.")

    def failed(self, client: str) -> None:
        """Remember a failed attempt."""
        with self._lock:
            self._failures.setdefault(client, []).append(time.monotonic())


@dataclass(frozen=True)
class Session:
    """Who is making a request. ``device`` is None while sign-in is turned off."""

    user: User
    device: Device | None


# Request bodies


class LoginBody(BaseModel):
    """Username and password."""

    username: str
    password: str
    device: str = "Browser"


class LoginModeBody(BaseModel):
    """Turns sign-in on or off."""

    mode: Literal["off", "password"]
    # For the account that turns it on.
    username: str | None = None
    password: str = ""


class PasswordBody(BaseModel):
    """A password change or confirmation."""

    password: str
    new_password: str = ""


class OidcBody(BaseModel):
    """An external provider. An empty secret keeps the stored one."""

    issuer: str = Field(max_length=500)
    client_id: str = Field(max_length=500)
    client_secret: str = Field("", max_length=2000)
    label: str = Field("Authentik", min_length=1, max_length=40)
    # Members get an account when they sign in for the first time.
    groups: list[str] = []
    # If set, membership decides who of the linked users is an administrator.
    admin_groups: list[str] = []


class TargetPathBody(BaseModel):
    """Where to return to after a sign-in at the provider; only paths of this app."""

    target: str = "/"


class ProfileBody(BaseModel):
    """Personal settings."""

    # Empty means the username is shown.
    display_name: str | None = None
    language: Literal["auto", "en", "de"] | None = None
    theme: Literal["auto", "light", "dark"] | None = None


class UsernameBody(BaseModel):
    """The name for signing in."""

    username: str


class UserBody(BaseModel):
    """A new user."""

    username: str
    display_name: str = ""
    password: str
    is_admin: bool = False


class UserChangeBody(BaseModel):
    """Changes to a user by an administrator."""

    username: str | None = None
    display_name: str | None = None
    is_admin: bool | None = None
    disabled: bool | None = None
    new_password: str | None = None


class TokenBody(BaseModel):
    """A new API token."""

    name: str
    scope: Literal["full", "add"] = "add"


class DeviceBody(BaseModel):
    """Changes to a device."""

    name: str | None = Field(None, min_length=1, max_length=60)
    scope: Literal["full", "add"] | None = None
    locked: bool | None = None


class PairBody(BaseModel):
    """Redeems a pairing code."""

    code: str
    name: str = "Device"
    kind: Literal["browser", "key"] = "browser"
    scope: Literal["full", "add"] = "full"


Kind = Literal["video", "audio", "images"]


class LinkBody(BaseModel):
    """A link."""

    url: str = Field(max_length=4000)


class InspectBody(LinkBody):
    """A link, and for overviews the page to read."""

    page: int = Field(1, ge=1)
    # Answer without reading if the address alone tells enough; "reading" is true then.
    quick: bool = False


class JobBody(LinkBody):
    """A new download. Without a preset or folder, the ones used last for the site apply."""

    kind: Kind
    preset: int | None = None
    folder: int | None = None
    # Only to repeat a download exactly; they replace the preset, and nothing is remembered.
    options: dict[str, str] = {}
    title: str = ""
    # Shown until the download has read the page itself.
    thumbnail: str = Field("", max_length=4000)
    again: bool = False
    # Never ask again for this site; None keeps the current choice.
    always: bool | None = None
    # The inbox entry this download comes from; it is removed.
    inbox: int | None = None


class ShareBody(LinkBody):
    """A shared link."""

    title: str = ""
    # What the page itself says; only used if the site has no faster way to tell.
    thumbnail: str = Field("", max_length=4000)


class LinksBody(BaseModel):
    """Several links at once. Each one is checked on its own."""

    urls: list[str] = Field(min_length=1, max_length=200)


class ChosenBody(BaseModel):
    """Links of the inbox to decide on together."""

    ids: list[int]


class PresetChangeBody(BaseModel):
    """Changes to a preset. An empty name follows the options."""

    name: str = ""
    options: dict[str, str] = {}


class PresetBody(PresetChangeBody):
    """A new preset."""

    kind: Kind
    shared: bool = False


class FolderChangeBody(BaseModel):
    """Changes to a folder. An empty path is made from the name."""

    name: str
    path: str = ""
    tags: list[str] = []
    # Only for a main folder; None keeps a switch.
    nfo: bool | None = None
    detailed_names: bool | None = None


class FolderBody(BaseModel):
    """A new folder."""

    name: str
    path: str = ""
    tags: list[str] = []
    parent: int | None = None
    # Only for a main folder.
    kind: Kind | None = None
    shared: bool = False
    nfo: bool = False
    detailed_names: bool = False


class SharedBody(BaseModel):
    """Whether everybody is offered a folder."""

    shared: bool


class TargetBody(BaseModel):
    """Another folder for existing downloads."""

    jobs: list[int] = Field(min_length=1)
    folder: int


class EntryBody(LinkBody):
    """One entry of a group."""

    title: str = ""
    thumbnail: str = Field("", max_length=4000)


class GroupBody(JobBody):
    """Several downloads from one playlist or overview."""

    entries: list[EntryBody] = Field(min_length=1, max_length=20_000)


class OrderBody(BaseModel):
    """Moves downloads or whole groups before another one, or to the end."""

    jobs: list[int] = []
    groups: list[int] = []
    before_job: int | None = None
    before_group: int | None = None


class SettingsBody(BaseModel):
    """Settings for everyone."""

    parallel: int | None = Field(None, ge=1, le=10)
    conversions: int | None = Field(None, ge=1, le=10)
    visibility: Literal["all", "own"] | None = None
    # Days until entries leave the history; 0 keeps them forever.
    history_days: int | None = Field(None, ge=0, le=3650)
    ytdlp_auto_update: Literal["off", "daily", "weekly"] | None = None
    ytdlp_channel: Literal["stable", "nightly"] | None = None


class SourceBody(BaseModel):
    """A package source."""

    url: str
    ref: str = ""
    token: str = ""


class EnabledBody(BaseModel):
    """Turns something on or off."""

    enabled: bool


# Security


def host_allowed(config: Config, header: str) -> bool:
    """Accept addresses and local names, plus configured names.

    Other names are refused, because a website could point its own name at this server
    (DNS rebinding) and then use the app from a visitor's browser.
    """
    try:
        host = (urlsplit(f"//{header}").hostname or "").rstrip(".")
    except ValueError:
        return False
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    own = urlsplit(config.public_url).hostname
    return (
        "." not in host
        or host.endswith(LOCAL_SUFFIXES)
        or host == own
        or host in config.allowed_hosts
    )


def from_extension(request: Request) -> bool:
    """Whether a browser extension asks. No website can claim this origin."""
    return request.headers.get("origin", "").startswith("chrome-extension://")


def origin_allowed(config: Config, request: Request) -> bool:
    """Refuse changes that another website triggers in the browser."""
    origin = request.headers.get("origin")
    if request.method in ("GET", "HEAD", "OPTIONS") or origin is None or from_extension(request):
        return True
    return origin == config.public_url or urlsplit(origin).netloc == request.headers.get("host")


def services(request: Request) -> Services:
    """Return the shared services."""
    result: Services = request.app.state.services
    return result


App = Annotated[Services, Depends(services)]


def session(request: Request, app: App) -> Session:
    """Identify the caller by device key, cookie or, without sign-in, as the main user."""
    scheme, _, key = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        if app.db.setting("login") == "off":
            return Session(app.users.main(), None)
        # Other extensions must not borrow the sign-in of the browser.
        key = "" if from_extension(request) else request.cookies.get(COOKIE, "")
    found = app.users.authenticate(key.strip()) if key else None
    if found is None:
        raise HTTPException(401, "Please sign in.")
    return Session(*found)


Adding = Annotated[Session, Depends(session)]


def full_session(request: Request, current: Adding) -> Session:
    """Refuse devices that may only add links, and browser extensions."""
    limited = current.device is not None and current.device.scope != "full"
    if limited or from_extension(request):
        raise HTTPException(403, "This device may only add links.")
    return current


Full = Annotated[Session, Depends(full_session)]


def admin_session(current: Full) -> Session:
    """Allow administrators only."""
    if not current.user.is_admin:
        raise HTTPException(403, "Only administrators can do this.")
    return current


Admin = Annotated[Session, Depends(admin_session)]


def confirmed_session(current: Full) -> Session:
    """Require sign-in and a recently entered password for sensitive changes."""
    if current.device is None:
        raise HTTPException(403, "Please turn on sign-in first.")
    if not current.device.fresh:
        raise HTTPException(403, "Please confirm your password.", {"X-Confirm": "password"})
    return current


Confirmed = Annotated[Session, Depends(confirmed_session)]


def confirmed_admin_session(current: Confirmed) -> Session:
    """Combine both checks."""
    return admin_session(current)


ConfirmedAdmin = Annotated[Session, Depends(confirmed_admin_session)]


def is_secure(app: Services, request: Request) -> bool:
    """Whether the browser reaches the app through HTTPS."""
    return request.url.scheme == "https" or app.config.public_url.startswith("https://")


def set_cookie(app: Services, request: Request, response: Response, key: str) -> None:
    """Keep the browser signed in."""
    response.set_cookie(
        COOKIE, key, max_age=COOKIE_SECONDS, httponly=True, samesite="lax",
        secure=is_secure(app, request),
    )  # fmt: skip


def profile(app: Services, current: Session) -> dict[str, Any]:
    """Describe the caller."""
    return {
        "user": asdict(current.user),
        "device": device_data(current.device) if current.device else None,
        "login": app.db.setting("login"),
        "oidc": provider.label if (provider := app.oidc.config) else None,
        "linked": is_linked(app, current.user.id),
        "version": __version__,
    }


def device_data(device: Device) -> dict[str, Any]:
    """Describe a device."""
    return {key: value for key, value in asdict(device).items() if key != "fresh_until"}


def given(body: BaseModel) -> dict[str, Any]:
    """Return only the fields that were sent."""
    return body.model_dump(exclude_none=True)


def create_app(config: Config) -> FastAPI:
    """Create the web application."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.services = Services(config)
        app.state.guard = LoginGuard()
        app.state.services.start()
        yield
        await asyncio.to_thread(app.state.services.close)

    app = FastAPI(
        title="Media Inbox", version=__version__, lifespan=lifespan,
        docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json",
    )  # fmt: skip

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if not host_allowed(config, request.headers.get("host", "")):
            return JSONResponse(
                {"detail": "Unknown host name. Add it to allowed_hosts in config.toml."}, 421
            )
        if not origin_allowed(config, request):
            return JSONResponse({"detail": "Requests from other websites are refused."}, 403)
        extension = from_extension(request) and request.url.path.startswith("/api/")
        if extension and request.method == "OPTIONS":
            response = Response(status_code=204)
            response.headers["Access-Control-Allow-Headers"] = "authorization, content-type"
        else:
            response = await call_next(request)
        if extension:
            # Without "Allow-Credentials", the browser leaves out cookies.
            response.headers["Access-Control-Allow-Origin"] = request.headers["origin"]
            response.headers["Vary"] = "Origin"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not request.url.path.startswith("/api/docs"):
            response.headers["Content-Security-Policy"] = CONTENT_POLICY
        return response

    @app.exception_handler(ValueError)
    async def invalid(_: Request, error: ValueError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 400)

    @app.exception_handler(LookupError)
    async def missing(_: Request, error: LookupError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 404)

    @app.exception_handler(PermissionError)
    async def refused(_: Request, error: PermissionError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 403)

    @app.exception_handler(OidcError)
    async def provider_failed(_: Request, error: OidcError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 502)

    @app.exception_handler(AlreadyLoaded)
    async def known(_: Request, error: AlreadyLoaded) -> JSONResponse:
        return JSONResponse(
            {
                "detail": str(error),
                "user": error.user_name,
                "created_at": error.created_at,
                "queued": error.queued,
            },
            409,
        )

    add_account_routes(app)
    add_oidc_routes(app)
    add_link_routes(app)
    add_download_routes(app)
    add_library_routes(app)
    add_admin_routes(app)
    add_web_interface(app)
    return app


def add_account_routes(app: FastAPI) -> None:
    """Sign-in, profile and devices."""

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/login")
    def login_mode(app: App) -> dict[str, str | None]:
        provider = app.oidc.config
        secure = app.config.public_url.startswith("https://")
        return {
            "mode": app.db.setting("login"),
            "oidc": provider.label if provider else None,
            # Browsers only keep the sign-in at this address, not through plain http.
            "address": app.config.public_url if secure else None,
        }

    @app.post("/api/login")
    def login(body: LoginBody, request: Request, response: Response, app: App) -> dict[str, Any]:
        client = request.client.host if request.client else ""
        request.app.state.guard.check(client)
        user = app.users.check_password(body.username, body.password)
        if user is None:
            request.app.state.guard.failed(client)
            raise HTTPException(401, "Username or password is wrong.")
        device, key = app.users.add_device(user.id, body.device, fresh=True)
        set_cookie(app, request, response, key)
        return profile(app, Session(user, device))

    @app.put("/api/login")
    def change_login(
        body: LoginModeBody, request: Request, response: Response, app: App, current: Admin
    ) -> dict[str, Any]:
        if current.device is None:
            if body.mode == "off":
                return profile(app, current)
            with app.db.transaction():
                if body.username is not None:
                    app.users.update(current.user.id, username=body.username)
                app.users.set_password(current.user.id, body.password)
            device, key = app.users.add_device(current.user.id, "Browser", fresh=True)
            set_cookie(app, request, response, key)
            current = Session(app.users.get(current.user.id), device)
        else:
            confirmed_session(current)
        app.db.save_setting("login", body.mode)
        return profile(app, current)

    @app.post("/api/logout")
    def logout(response: Response, app: App, current: Full) -> None:
        if current.device is not None:
            app.users.remove_device(current.device.id)
        response.delete_cookie(COOKIE)

    @app.post("/api/confirm")
    def confirm(body: PasswordBody, request: Request, app: App, current: Full) -> None:
        if current.device is None:
            return
        client = request.client.host if request.client else ""
        request.app.state.guard.check(client)
        if app.users.check_password(current.user.username, body.password) is None:
            request.app.state.guard.failed(client)
            raise HTTPException(403, "The password is wrong.")
        app.users.update_device(current.device.id, fresh_until=time.time() + FRESH_SECONDS)

    @app.get("/api/me")
    def me(request: Request, response: Response, app: App, current: Adding) -> dict[str, Any]:
        if current.device is not None and (key := request.cookies.get(COOKIE)):
            set_cookie(app, request, response, key)
            phone = bool(re.search("Mobi|Android|iPad", request.headers.get("user-agent", "")))
            if phone != current.device.phone:
                app.users.update_device(current.device.id, phone=phone)
        return profile(app, current)

    @app.patch("/api/me")
    def change_me(body: ProfileBody, app: App, current: Full) -> dict[str, Any]:
        return asdict(app.users.update(current.user.id, **given(body)))

    @app.put("/api/me/username")
    def change_username(body: UsernameBody, app: App, current: Confirmed) -> dict[str, Any]:
        return asdict(app.users.update(current.user.id, username=body.username))

    @app.put("/api/me/password")
    def change_password(body: PasswordBody, app: App, current: Confirmed) -> None:
        app.users.set_password(current.user.id, body.new_password)

    @app.get("/api/devices")
    def devices(app: App, current: Full) -> list[dict[str, Any]]:
        own = current.device.id if current.device else None
        return [
            {**device_data(device), "current": device.id == own}
            for device in app.users.devices(current.user.id)
        ]

    def own_device(app: Services, current: Session, device_id: int) -> Device:
        device = app.users.device(device_id)
        if device.user_id != current.user.id:
            raise LookupError("Device not found.")
        return device

    @app.post("/api/devices/tokens")
    def add_token(body: TokenBody, app: App, current: Confirmed) -> dict[str, Any]:
        device, key = app.users.add_device(current.user.id, body.name, "token", body.scope)
        return {**device_data(device), "key": key}

    @app.patch("/api/devices/{device_id}")
    def change_device(device_id: int, body: DeviceBody, app: App, current: Full) -> dict[str, Any]:
        device = own_device(app, current, device_id)
        if body.scope == "full" and device.scope != "full":
            confirmed_session(current)
        return device_data(app.users.update_device(device_id, **given(body)))

    @app.delete("/api/devices/{device_id}")
    def remove_device(device_id: int, app: App, current: Full) -> None:
        own_device(app, current, device_id)
        app.users.remove_device(device_id)

    @app.post("/api/pairings")
    def start_pairing(request: Request, app: App, current: Full) -> dict[str, Any]:
        if current.device is None:
            raise HTTPException(400, "Without sign-in, devices do not need to be connected.")
        if current.device.kind == "token":
            raise HTTPException(403, "API tokens cannot connect other devices.")
        pairing_id, code, expires = app.users.start_pairing(current.user.id)
        base = app.config.public_url or str(request.base_url).rstrip("/")
        # The part after # is never sent to a server, so the code stays out of access logs.
        return {
            "id": pairing_id, "code": code, "url": f"{base}/pair#{code}", "expires_at": expires
        }  # fmt: skip

    @app.get("/api/pairings/{pairing_id}")
    def pairing(pairing_id: int, app: App, current: Full) -> dict[str, Any]:
        device = app.users.paired_device(pairing_id, current.user.id)
        return {"device": device_data(device) if device else None}

    @app.post("/api/pair")
    def pair(body: PairBody, request: Request, response: Response, app: App) -> dict[str, Any]:
        device, key = app.users.redeem_pairing(body.code, body.name, body.kind, body.scope)
        if body.kind == "browser":
            set_cookie(app, request, response, key)
            return {"device": device_data(device)}
        return {"device": device_data(device), "key": key}


def redirect_uri(app: Services, request: Request) -> str:
    """Return the address the provider sends the browser back to."""
    base = app.config.public_url or str(request.base_url).rstrip("/")
    return f"{base}{OIDC_PATH}/callback"


def with_result(target: str, code: str) -> str:
    """Add the result of a sign-in to an internal address, for the interface to show."""
    path, mark, fragment = target.partition("#")
    return f"{path}{'&' if '?' in path else '?'}signin={code}{mark}{fragment}"


def is_linked(app: Services, user_id: int) -> bool:
    """Whether a user can sign in at the provider that is set up now."""
    config = app.oidc.config
    return config is not None and app.users.is_linked(user_id, config.issuer.rstrip("/"))


def admin_managed(app: Services, user_id: int) -> bool:
    """Whether the groups of the provider decide if this user is an administrator."""
    config = app.oidc.config
    return bool(config and config.admin_groups) and is_linked(app, user_id)


def account_changed(app: Services, user_id: int) -> None:
    """Tell the open pages of a user that their rights or names changed."""
    app.events.publish({"type": "account", "user_id": user_id, "private": True})


def follow_groups(app: Services, user: User, identity: Identity) -> User:
    """Adjust administrator rights after an answer of the provider about this user."""
    config = app.oidc.config
    if config is None or not config.admin_groups:
        return user
    if identity.groups is None:
        print(
            f"External sign-in: no groups in the answer, the rights of {user.username} stay as "
            "they are.",
            flush=True,
        )
        return user
    result = app.users.follow_provider(user.id, bool(identity.groups & set(config.admin_groups)))
    if result == "last":
        print(
            f"External sign-in: {user.username} is in no administrator group, but stays the last "
            "administrator.",
            flush=True,
        )
    elif result == "changed":
        account_changed(app, user.id)
    return app.users.get(user.id)


def user_data(app: Services, user: User) -> dict[str, Any]:
    """Describe a user for the list of users."""
    return {**asdict(user), "admin_managed": admin_managed(app, user.id)}


def linked_user(app: Services, identity: Identity) -> User:
    """Return the user of an identity, or create one for a member of an allowed group."""
    user = app.users.by_identity(identity.issuer, identity.subject)
    if user is None:
        config = app.oidc.config
        if config is None or not (identity.groups or frozenset()) & set(config.groups):
            raise OidcError("unknown")
        user = app.users.create_linked(
            identity.username, identity.name, identity.issuer, identity.subject
        )
    if user.disabled:
        raise OidcError("disabled")
    return user


def add_oidc_routes(app: FastAPI) -> None:
    """Sign-in with an external provider."""

    def begin(
        app: Services, request: Request, response: Response, purpose: Any, target: str,
        device: Device | None = None,
    ) -> str:  # fmt: skip
        url, browser = app.oidc.start(
            purpose, target, redirect_uri(app, request), device.id if device else None
        )
        response.set_cookie(
            OIDC_COOKIE, browser, max_age=600, path=OIDC_PATH, httponly=True, samesite="lax",
            secure=is_secure(app, request),
        )  # fmt: skip
        return url

    @app.get(f"{OIDC_PATH}/start")
    def start(request: Request, app: App, target: str = "/") -> Response:
        response = RedirectResponse("/", 303)
        try:
            response.headers["Location"] = begin(app, request, response, "login", target)
        except OidcError as error:
            print(f"External sign-in: {error}", flush=True)
            response.headers["Location"] = with_result(safe_target(target), error.code)
        return response

    @app.post(f"{OIDC_PATH}/link")
    def link(
        body: TargetPathBody, request: Request, response: Response, app: App, current: Confirmed
    ) -> dict[str, str]:
        return {"url": begin(app, request, response, "link", body.target, current.device)}

    @app.post(f"{OIDC_PATH}/confirm")
    def confirm(
        body: TargetPathBody, request: Request, response: Response, app: App, current: Full
    ) -> dict[str, str]:
        """Confirm a sensitive change by signing in at the provider again."""
        if not is_linked(app, current.user.id):
            raise ValueError("Your account is not linked.")
        return {"url": begin(app, request, response, "confirm", body.target, current.device)}

    @app.delete(f"{OIDC_PATH}/link")
    def unlink(app: App, current: Confirmed) -> None:
        app.users.unlink(current.user.id)

    @app.get(f"{OIDC_PATH}/callback")
    def callback(
        request: Request, app: App, state: str = "", code: str = "", error: str = ""
    ) -> Response:
        response = RedirectResponse("/", 303)
        target = "/"
        try:
            pending = app.oidc.take(state, request.cookies.get(OIDC_COOKIE, ""))
            target = pending.target
            if error or not code:
                raise OidcError("canceled", error)
            identity = app.oidc.finish(pending, code)
            result = complete(request, response, app, pending, identity)
            response.headers["Location"] = with_result(target, result) if result else target
        except OidcError as problem:
            print(f"External sign-in: {problem}", flush=True)
            response.headers["Location"] = with_result(target, problem.code)
        response.delete_cookie(OIDC_COOKIE, path=OIDC_PATH)
        return response

    def complete(
        request: Request, response: Response, app: Services, pending: Pending, identity: Identity
    ) -> str:
        if pending.purpose == "login":
            if app.db.setting("login") == "off":
                return ""
            user = follow_groups(app, linked_user(app, identity), identity)
            _, key = app.users.add_device(user.id, "Browser", fresh=identity.fresh)
            set_cookie(app, request, response, key)
            return ""
        # Linking and confirming only work for the signed-in device that asked for it.
        try:
            current = session(request, app)
        except HTTPException as error:
            raise OidcError("expired") from error
        if current.device is None or current.device.id != pending.device_id:
            raise OidcError("expired")
        if pending.purpose == "link":
            try:
                app.users.link(current.user.id, identity.issuer, identity.subject)
            except ValueError as error:
                raise OidcError("taken") from error
            follow_groups(app, current.user, identity)
            return "linked"
        owner = app.users.by_identity(identity.issuer, identity.subject)
        if owner is None or owner.id != current.user.id:
            raise OidcError("unconfirmed")
        follow_groups(app, owner, identity)
        if not identity.fresh:
            raise OidcError("unconfirmed")
        app.users.update_device(current.device.id, fresh_until=time.time() + FRESH_SECONDS)
        return "confirmed"

    @app.get(OIDC_PATH)
    def settings(request: Request, app: App, _: Admin) -> dict[str, Any]:
        config = app.oidc.config or OidcConfig()
        return {
            "issuer": config.issuer, "client_id": config.client_id, "label": config.label,
            "groups": config.groups, "admin_groups": config.admin_groups,
            "has_secret": bool(config.client_secret),
            "redirect_uri": redirect_uri(app, request),
        }  # fmt: skip

    @app.put(OIDC_PATH)
    def configure(body: OidcBody, app: App, _: ConfirmedAdmin) -> None:
        old = app.oidc.config
        secret = body.client_secret.strip()
        # The stored secret is never sent to another provider.
        if not secret and old and old.issuer == body.issuer.strip():
            secret = old.client_secret

        def names(groups: list[str]) -> tuple[str, ...]:
            return tuple(group.strip() for group in groups if group.strip())

        app.oidc.configure(
            OidcConfig(
                body.issuer.strip(), body.client_id.strip(), secret, body.label.strip(),
                names(body.groups), names(body.admin_groups),
            )
        )  # fmt: skip

    @app.delete(OIDC_PATH)
    def turn_off(app: App, _: ConfirmedAdmin) -> None:
        app.oidc.configure(None)


def plan_download(app: Services, current: Session, body: JobBody) -> Plan:
    """Combine a request with preset and folder."""
    # Choices belong to the host of the address that is loaded in the end.
    url = body.url.strip()
    url = app.registry.find(url).canonical(url)
    return app.library.plan(
        current.user, net.host(url), body.kind, body.preset, body.folder, body.options
    )


def after_download(
    app: Services, current: Session, body: JobBody, plan: Plan, always: bool | None = None
) -> None:
    """Remember the choice and clear the inbox entry."""
    if not body.options:
        app.library.remember(current.user, plan, always)
    if body.inbox is not None:
        app.inbox.remove(current.user.id, body.inbox)


def read_link(app: Services, url: str, page: int = 1) -> tuple[Site, Item]:
    """Read a link. Raises an HTTP error with a readable message."""
    site = app.registry.find(url)
    try:
        return site, site.inspect(replace(app.context, page=page), url)
    except Exception as error:  # pylint: disable=broad-exception-caught
        raise HTTPException(502, f"The link cannot be read: {error}") from error


def describe(app: Services, current: Session, url: str, site: Site, item: Item) -> dict[str, Any]:
    """Return everything the selection sheet shows."""
    addresses = [url, *(site.canonical(entry.url) for entry in item.entries)]
    by_address = app.queue.known_kinds(addresses)
    by_id = app.queue.known_media(
        site.id,
        [(item.address or url, item.id), *((entry.url, entry.id) for entry in item.entries)],
    )
    known = [
        sorted({*by_address.get(address, []), *kinds})
        for address, kinds in zip(addresses, by_id, strict=True)
    ]
    selection, host = app.library.selection(current.user), net.host(url)
    always = selection.always(host)
    return {
        "url": url, "title": item.title, "thumbnail": item.thumbnail,
        "site": site.id, "name": app.registry.name(site.id, url),
        "kinds": item.kinds, "known": known[0], "reading": False, "always": always is not None,
        **selection.offers(host, item.kinds, item.tags),
        "entries": [
            {**asdict(entry), "known": kinds}
            for entry, kinds in zip(item.entries, known[1:], strict=True)
        ],
        "pages": item.pages, "open_end": item.open_end, "single_url": item.single_url,
        # The browser extension before version 3 needs these. Without "presets", its "More ..."
        # opens the share page, which has both steps.
        "suggested_kind": selection.last_kind(host, item.kinds) or item.kinds[0],
        "categories": [], "suggested_category": None, "quick_presets": [],
    }  # fmt: skip


def describe_unread(
    app: Services, current: Session, url: str, site: Site, title: str = ""
) -> dict[str, Any]:
    """Return what is known about a single item without contacting its site."""
    item = Item(title=title, kinds=list(site.kinds))
    return {**describe(app, current, url, site, item), "reading": True}


def inbox_entries(app: Services, current: Session) -> list[dict[str, Any]]:
    """Return the links of the inbox, and which kinds of them were loaded before."""
    entries = app.inbox.list(current.user.id)
    known = app.queue.known_kinds([entry["url"] for entry in entries])
    return [{**entry, "known": sorted(set(known.get(entry["url"], [])))} for entry in entries]


def offer_together(app: Services, current: Session, ids: list[int]) -> dict[str, Any]:
    """Return what several links of the inbox have in common, one offer for each type."""
    found = {entry["id"]: entry for entry in inbox_entries(app, current) if entry["ready"]}
    chosen = [found[number] for number in sorted(set(ids)) if number in found]
    selection = app.library.selection(current.user)
    offers = []
    for kind in KINDS:
        links = [entry for entry in chosen if kind in entry["kinds"]]
        if not links:
            continue
        presets, folders, reasons = zip(
            *(selection.suggest(net.host(e["url"]), kind, e["tags"]) for e in links), strict=True
        )
        same_preset = all(preset.id == presets[0].id for preset in presets)
        same_folder = all(folder.id == folders[0].id for folder in folders)
        folder, reason = selection.usual_folder(kind)
        if same_folder:
            folder, reason = folders[0], reasons[0] if len(set(reasons)) == 1 else ""
        preset = presets[0] if same_preset else selection.big_preset("", kind)
        offer = selection.offer(kind, preset, folder, reason)
        numbers = [entry["id"] for entry in links]
        known = [entry["id"] for entry in links if kind in entry["known"]]
        offers.append({**offer, "ids": numbers, "known": known})
    return {
        "offers": offers,
        "folders": selection.public_folders([offer["kind"] for offer in offers]),
        "hosts": sorted({net.host(entry["url"]) for entry in chosen}),
        "left": [number for number in dict.fromkeys(ids) if number not in found],
    }


def add_link_routes(app: FastAPI) -> None:
    """Shared links and the inbox."""

    @app.post("/api/match")
    def match(body: LinkBody, app: App, _: Adding) -> dict[str, Any]:
        """Tell immediately which site handles a link, without contacting it."""
        site = app.registry.find(body.url)
        name = app.registry.name(site.id, body.url)
        return {"site": site.id, "name": name, "kinds": site.kinds}

    @app.post("/api/preview")
    def preview(body: LinkBody, app: App, _: Adding) -> dict[str, str]:
        """Return title and picture if the site tells them faster than a full reading."""
        url = app.registry.check(body.url, app.config.allow_private_urls)
        title, thumbnail = app.registry.find(url).preview(app.context, url)
        return {"title": title, "thumbnail": thumbnail}

    @app.post("/api/inspect")
    def inspect(body: InspectBody, app: App, current: Adding) -> dict[str, Any]:
        """Read title, kinds and entries of a link."""
        url = app.registry.check(body.url, app.config.allow_private_urls)
        site = app.registry.find(url)
        if body.quick and app.registry.is_single(url):
            return describe_unread(app, current, url, site)
        return describe(app, current, url, *read_link(app, url, body.page))

    @app.post("/api/share")
    def share(body: ShareBody, app: App, current: Adding) -> dict[str, Any]:
        """Decide what happens with a link: start it, ask, or choose entries.

        The answer has an ``action``: ``started``, ``ask`` or ``choose``.
        """
        url = app.registry.check(body.url, app.config.allow_private_urls)
        site = app.registry.find(url)
        if app.registry.is_single(url):
            details = describe_unread(app, current, url, site, body.title)
        else:
            site, item = read_link(app, url)
            item.title = item.title or body.title
            details = describe(app, current, url, site, item)
        if details["entries"]:
            return {"action": "choose", **details}
        always = app.library.selection(current.user).always(net.host(url))
        kind = always[0].kind if always else ""
        if always is None or kind not in details["kinds"] or kind in details["known"]:
            return {"action": "ask", **details}
        preset, folder = always
        title, thumbnail = details["title"], details["thumbnail"]
        if details["reading"]:
            # The download finds the title by itself, but the queue looks better with it.
            found, thumbnail = site.preview(app.context, url)
            title = found or title
        if not thumbnail and body.thumbnail.startswith(("http://", "https://")):
            thumbnail = body.thumbnail
        job = app.queue.add(
            current.user.id, url, kind, preset.options, folder.target, title, thumbnail=thumbnail
        )
        return {"action": "started", "job": job, "always": True}

    @app.get("/api/inbox")
    def inbox(app: App, current: Full) -> list[dict[str, Any]]:
        return [
            {key: value for key, value in entry.items() if key != "tags"}
            for entry in inbox_entries(app, current)
        ]

    @app.post("/api/inbox", status_code=201)
    def add_to_inbox(body: ShareBody, app: App, current: Adding) -> dict[str, int]:
        url = app.registry.check(body.url, app.config.allow_private_urls)
        return {"id": app.inbox.add(current.user.id, url, body.title)}

    @app.post("/api/inbox/many", status_code=201)
    def add_many_to_inbox(body: LinksBody, app: App, current: Adding) -> dict[str, Any]:
        """Keep several links. One that is not valid does not stop the others."""
        links: list[str] = []
        rejected: list[dict[str, str]] = []
        for url in body.urls:
            try:
                if len(url) > 4000:
                    raise ValueError("This is not a valid link.")
                links.append(app.registry.check(url, app.config.allow_private_urls))
            except Exception as error:  # pylint: disable=broad-exception-caught
                # The module of a package may fail in any way.
                rejected.append({"url": url, "reason": str(error)})
        ids = app.inbox.add_all(current.user.id, list(dict.fromkeys(links)))
        return {"ids": ids, "rejected": rejected}

    @app.post("/api/inbox/offers")
    def offers(body: ChosenBody, app: App, current: Full) -> dict[str, Any]:
        """Tell what can be decided for several links of the inbox at once."""
        return offer_together(app, current, body.ids)

    @app.delete("/api/inbox/{inbox_id}")
    def remove_from_inbox(inbox_id: int, app: App, current: Full) -> None:
        app.inbox.remove(current.user.id, inbox_id)


def add_library_routes(app: FastAPI) -> None:
    """Folders, presets and what is always used."""

    @app.get("/api/folders")
    def folders(app: App, current: Full) -> list[dict[str, Any]]:
        return [folder.public() for folder in app.library.folders(current.user)]

    @app.post("/api/folders", status_code=201)
    def add_folder(body: FolderBody, app: App, current: Full) -> dict[str, Any]:
        return app.library.add_folder(current.user, **body.model_dump()).public()

    @app.put("/api/folders/{folder_id}")
    def change_folder(
        folder_id: int, body: FolderChangeBody, app: App, current: Full
    ) -> dict[str, Any]:
        return app.library.change_folder(current.user, folder_id, **body.model_dump()).public()

    @app.put("/api/folders/{folder_id}/shared")
    def share_folder(folder_id: int, body: SharedBody, app: App, current: Admin) -> dict[str, Any]:
        return app.library.share_folder(current.user, folder_id, body.shared).public()

    @app.post("/api/folders/{folder_id}/copy", status_code=201)
    def copy_folder(folder_id: int, app: App, current: Full) -> dict[str, Any]:
        return app.library.copy_folder(current.user, folder_id).public()

    @app.delete("/api/folders/{folder_id}")
    def delete_folder(folder_id: int, app: App, current: Full) -> None:
        app.library.delete_folder(current.user, folder_id)

    @app.get("/api/presets")
    def presets(app: App, current: Full) -> dict[str, Any]:
        """Return the presets and the options a preset can have."""
        return {
            "presets": [preset.public() for preset in app.library.presets(current.user)],
            "options": OPTIONS,
            "only_for": ONLY_FOR,
        }

    @app.post("/api/presets", status_code=201)
    def add_preset(body: PresetBody, app: App, current: Full) -> dict[str, int]:
        return {"id": app.library.add_preset(current.user, **body.model_dump())}

    @app.put("/api/presets/{preset_id}")
    def change_preset(preset_id: int, body: PresetChangeBody, app: App, current: Full) -> None:
        app.library.change_preset(current.user, preset_id, **body.model_dump())

    @app.delete("/api/presets/{preset_id}")
    def delete_preset(preset_id: int, app: App, current: Full) -> None:
        app.library.delete_preset(current.user, preset_id)

    @app.get("/api/always")
    def always(app: App, current: Full) -> list[dict[str, Any]]:
        """Return the sites the user is not asked about."""
        return app.library.always(current.user)

    @app.delete("/api/always/{host}")
    def ask_again(host: str, app: App, current: Full) -> None:
        app.library.ask_again(current.user, host)


def add_download_routes(app: FastAPI) -> None:
    """Links, queue, history and live events."""

    def only_user(app: Services, current: Session) -> int | None:
        """Return the user a list is limited to, or None for everyone."""
        return current.user.id if app.db.setting("visibility") == "own" else None

    def visible_job(app: Services, current: Session, job_id: int) -> dict[str, Any]:
        job = app.queue.get(job_id)
        if only_user(app, current) not in (None, job["user_id"]):
            raise LookupError("Download not found.")
        return job

    @app.post("/api/jobs", status_code=201)
    def add_job(body: JobBody, app: App, current: Adding) -> dict[str, Any]:
        plan = plan_download(app, current, body)
        job = app.queue.add(
            current.user.id, body.url, body.kind, plan.options, plan.folder.target, body.title,
            body.again, body.thumbnail,
        )  # fmt: skip
        after_download(app, current, body, plan, body.always)
        return job

    @app.get("/api/jobs")
    def jobs(
        app: App, current: Full, view: Literal["queue", "history"] = "queue", search: str = "",
        before: int | None = None, group: int | None = None, kind: Kind | None = None,
        status: str | None = None, folder: int | None = None, user: int | None = None,
    ) -> list[dict[str, Any]]:  # fmt: skip
        """List downloads. ``group`` selects one group, 0 only downloads without one.

        ``folder`` finds everything that was loaded to the place of a folder or below it.
        """
        statuses, limit = (ACTIVE, 20_000) if view == "queue" else (FINISHED, 100)
        filters = {"kind": kind, "status": status, "user_id": user}
        given_filters = {name: value for name, value in filters.items() if value is not None}
        return app.queue.find(
            statuses, only_user(app, current), search, limit, before, group, given_filters,
            app.library.folder(current.user, folder).full_path if folder is not None else None,
        )  # fmt: skip

    @app.get("/api/jobs/{job_id}/log")
    def job_log(job_id: int, app: App, current: Full) -> dict[str, str]:
        visible_job(app, current, job_id)
        return {"log": app.queue.log(job_id)}

    @app.post("/api/jobs/{job_id}/{action}")
    def job_action(
        job_id: int,
        action: Literal["pause", "resume", "cancel", "front", "now"],
        app: App,
        current: Full,
    ) -> dict[str, Any]:
        visible_job(app, current, job_id)
        actions = {
            "pause": app.queue.pause, "resume": app.queue.resume,
            "cancel": app.queue.cancel, "front": app.queue.move_to_front,
            "now": app.queue.load_now,
        }  # fmt: skip
        return actions[action](job_id)

    @app.delete("/api/jobs/{job_id}")
    def delete_job(
        job_id: int, app: App, current: Full, files: bool = False, forget: bool = False
    ) -> None:
        visible_job(app, current, job_id)
        app.queue.delete(job_id, files, forget)

    def visible_group(app: Services, current: Session, group_id: int) -> dict[str, Any]:
        group = app.queue.group(group_id)
        if only_user(app, current) not in (None, group["user_id"]):
            raise LookupError("Group not found.")
        return group

    @app.get("/api/groups")
    def groups(app: App, current: Full) -> list[dict[str, Any]]:
        return app.queue.groups(only_user(app, current))

    @app.post("/api/groups", status_code=201)
    def add_group(body: GroupBody, app: App, current: Adding) -> dict[str, Any]:
        plan = plan_download(app, current, body)
        entries = [(entry.url, entry.title, entry.thumbnail) for entry in body.entries]
        result = app.queue.add_group(
            current.user.id, body.url, body.title, entries, body.kind, plan.options,
            plan.folder.target, body.again,
        )  # fmt: skip
        after_download(app, current, body, plan)
        return result

    @app.patch("/api/jobs/folder")
    def change_job_folder(body: TargetBody, app: App, current: Full) -> None:
        """Change the folder; files that are already there move along."""
        folder = app.library.folder(current.user, body.folder)
        # Everything is checked before the first file moves.
        for job_id in body.jobs:
            job = visible_job(app, current, job_id)
            if folder.user_id not in (None, job["user_id"]):
                raise LookupError(NO_FOLDER)
            if folder.kind != job["kind"]:
                raise ValueError("This folder is made for another type.")
        app.queue.change_folder(body.jobs, folder.target)

    @app.post("/api/groups/{group_id}/{action}")
    def group_action(
        group_id: int, action: Literal["pause", "resume", "retry", "cancel", "front"], app: App,
        current: Full,
    ) -> dict[str, Any]:  # fmt: skip
        visible_group(app, current, group_id)
        return app.queue.change_group(group_id, action)

    @app.delete("/api/groups/{group_id}")
    def delete_group(
        group_id: int, app: App, current: Full, files: bool = False, forget: bool = False
    ) -> None:
        visible_group(app, current, group_id)
        app.queue.delete_group(group_id, files, forget)

    @app.put("/api/queue/order")
    def change_order(body: OrderBody, app: App, current: Full) -> None:
        jobs = list(body.jobs)
        for group_id in body.groups:
            visible_group(app, current, group_id)
            jobs += app.queue.group_jobs(group_id)
        before = body.before_job
        if body.before_group is not None:
            visible_group(app, current, body.before_group)
            before = app.queue.first_waiting(body.before_group)
        for job_id in [*body.jobs, *([before] if before is not None else [])]:
            visible_job(app, current, job_id)
        app.queue.move(jobs, before)

    @app.post("/api/queue/{action}")
    def change_queue(action: Literal["pause", "resume"], app: App, current: Full) -> None:
        app.queue.change_all(action, only_user(app, current))

    @app.get("/api/storage")
    def storage(app: App, _: Full) -> dict[str, int]:
        usage = shutil.disk_usage(app.config.download_dir)
        return {"total": usage.total, "free": usage.free}

    @app.get("/api/stats")
    def stats(app: App, current: Full, since: str = "") -> list[dict[str, Any]]:
        """Everyone sees all amounts, whatever the visibility, but only their own sites."""
        rows = app.db.all(
            "SELECT day, user_id, CASE WHEN user_id = ? THEN site_id ELSE '' END AS site_id, kind, "
            "SUM(downloads) AS downloads, SUM(failed) AS failed, SUM(bytes) AS bytes, "
            "SUM(seconds) AS seconds FROM stats WHERE day >= ? GROUP BY 1, 2, 3, 4 ORDER BY 1",
            current.user.id, since,
        )  # fmt: skip
        return [
            {**row, "site_name": app.registry.name(row["site_id"]) if row["site_id"] else ""}
            for row in rows
        ]

    @app.get("/api/events", response_class=EventSourceResponse)
    async def events(request: Request, app: App, current: Full) -> AsyncIterator[ServerSentEvent]:
        queue, unsubscribe = app.events.subscribe()
        checked = time.monotonic()
        try:
            yield ServerSentEvent(data={"type": "ready"})
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), 15)
                except TimeoutError:
                    event = None
                if time.monotonic() - checked > 15:
                    # A device that was locked or removed must not keep listening.
                    try:
                        current = await asyncio.to_thread(session, request, app)
                    except HTTPException:
                        return
                    checked = time.monotonic()
                if event and event.get("private") and event["user_id"] != current.user.id:
                    continue
                if event and only_user(app, current) in (
                    None,
                    event.get("user_id", current.user.id),
                ):
                    yield ServerSentEvent(data=event)
        finally:
            unsubscribe()


def add_admin_routes(app: FastAPI) -> None:
    """Users, settings, yt-dlp and packages."""

    @app.get("/api/users")
    def users(app: App, _: Full) -> list[dict[str, Any]]:
        return [user_data(app, user) for user in app.users.all()]

    @app.post("/api/users", status_code=201)
    def add_user(body: UserBody, app: App, _: ConfirmedAdmin) -> dict[str, Any]:
        return asdict(
            app.users.create(body.username, body.password, body.is_admin, body.display_name)
        )

    @app.patch("/api/users/{user_id}")
    def change_user(
        user_id: int, body: UserChangeBody, app: App, _: ConfirmedAdmin
    ) -> dict[str, Any]:
        changes = given(body)
        password = changes.pop("new_password", None)
        # Rights can always be taken away, but only the provider gives them to linked users.
        gives_rights = changes.get("is_admin") and not app.users.get(user_id).is_admin
        if gives_rights and admin_managed(app, user_id):
            raise ValueError("The groups of the provider decide who is an administrator.")
        with app.db.transaction():
            user = app.users.update(user_id, **changes)
            if password is not None:
                app.users.set_password(user_id, password)
        account_changed(app, user_id)
        return user_data(app, user)

    @app.get("/api/settings")
    def settings(app: App, _: Full) -> dict[str, Any]:
        return {name: app.db.setting(name) for name in SettingsBody.model_fields}

    @app.patch("/api/settings")
    def change_settings(body: SettingsBody, app: App, _: Admin) -> dict[str, Any]:
        for name, value in given(body).items():
            app.db.save_setting(name, value)
        app.queue.wake()
        return {name: app.db.setting(name) for name in SettingsBody.model_fields}

    @app.get("/api/ytdlp")
    def ytdlp(app: App, _: Full) -> dict[str, Any]:
        return app.ytdlp.status()

    @app.post("/api/ytdlp/{action}")
    def ytdlp_action(
        action: Literal["check", "update", "rollback"], app: App, _: Admin
    ) -> dict[str, Any]:
        actions: dict[str, Callable[[], object]] = {
            "check": app.ytdlp.check, "update": app.ytdlp.update, "rollback": app.ytdlp.roll_back
        }  # fmt: skip
        actions[action]()
        return app.ytdlp.status()

    @app.get("/api/packages")
    def packages(app: App, _: Full) -> list[dict[str, Any]]:
        return app.packages.all()

    # Packages are programs that run on the server, so a new source needs a confirmed sign-in.
    @app.post("/api/packages", status_code=201)
    def add_package(body: SourceBody, app: App, _: ConfirmedAdmin) -> dict[str, str]:
        source = PackageSource(check_source_url(body.url), body.ref.strip(), body.token.strip())
        return {"id": app.packages.install(source)}

    @app.post("/api/packages/reload")
    def reload_packages(app: App, _: Admin) -> list[dict[str, Any]]:
        app.packages.check()
        return app.packages.all()

    @app.post("/api/packages/{package_id}/{action}")
    def package_action(
        package_id: str, action: Literal["update", "rollback"], app: App, _: Admin
    ) -> None:
        if action == "update":
            app.packages.update(package_id)
        else:
            app.packages.roll_back(package_id)

    @app.patch("/api/packages/{package_id}")
    def enable_package(package_id: str, body: EnabledBody, app: App, _: Admin) -> None:
        app.packages.set_enabled(package_id, body.enabled)

    @app.delete("/api/packages/{package_id}")
    def remove_package(package_id: str, app: App, _: Admin) -> None:
        app.packages.remove(package_id)


def add_web_interface(app: FastAPI) -> None:
    """Serve the built interface; it decides itself what to show for an address."""

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str) -> Response:
        if path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        for folder in (WEB, STATIC):
            file = (folder / path).resolve()
            if path and file.is_file() and file.is_relative_to(folder.resolve()):
                # Files in assets/ have a new name whenever they change.
                unchanged = path.startswith("assets/")
                cache = "public, max-age=31536000, immutable" if unchanged else "no-cache"
                return FileResponse(file, headers={"Cache-Control": cache})
        if not (WEB / "index.html").is_file():
            return Response("The web interface is not built.", 503)
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})
