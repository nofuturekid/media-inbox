import base64
import json
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

from media_inbox.auth import AuthManager


def make_auth(**overrides):
    raw = {
        "enabled": True,
        "public_url": "https://media-inbox.example.test",
        "oidc_issuer": "https://auth.example.test/application/o/media-inbox/",
        "oidc_client_id": "client-id",
        "oidc_client_secret": "client-secret",
        "oidc_allowed_groups": [],
        "oidc_allowed_users": [],
        "session_days": 30,
        "session_secret": "test-session-secret",
        "api_token": "test-api-token",
    }
    raw.update(overrides)
    return AuthManager({"auth": raw})


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


class AuthTests(unittest.TestCase):
    def test_session_cookie_roundtrip_and_tamper(self):
        auth = make_auth()
        cookie = auth.session_cookie({"sub": "u1", "username": "alice", "name": "Alice"})
        self.assertIn("HttpOnly", cookie)
        self.assertIn("Secure", cookie)
        self.assertIn("SameSite=Lax", cookie)
        header = cookie.split(";")[0]
        session = auth.verify_session(header)
        self.assertIsNotNone(session)
        self.assertEqual(session["sub"], "u1")
        self.assertEqual(session["username"], "alice")
        self.assertIsNone(auth.verify_session(header[:-1] + ("A" if header[-1] != "A" else "B")))

    def test_api_token_or_session_authorizes(self):
        auth = make_auth()
        self.assertTrue(auth.api_authorized({"Authorization": "Bearer test-api-token"}, ""))
        self.assertFalse(auth.api_authorized({"Authorization": "Bearer wrong"}, ""))
        cookie = auth.session_cookie({"sub": "u1"}).split(";")[0]
        self.assertTrue(auth.api_authorized({}, cookie))
        self.assertFalse(auth.api_authorized({}, ""))

    def test_auth_disabled_is_open(self):
        auth = AuthManager({"auth": {"enabled": False}})
        self.assertTrue(auth.api_authorized({}, ""))
        self.assertIsNone(auth.verify_session(""))

    def test_sanitize_next(self):
        self.assertEqual(AuthManager.sanitize_next("/share?url=x"), "/share?url=x")
        self.assertEqual(AuthManager.sanitize_next("https://evil.test/"), "/")
        self.assertEqual(AuthManager.sanitize_next("//evil.test/"), "/")
        self.assertEqual(AuthManager.sanitize_next(""), "/")
        self.assertEqual(AuthManager.sanitize_next("/\\evil"), "/")

    def test_oidc_login_and_callback_flow(self):
        auth = make_auth(oidc_allowed_groups=["media-inbox"])
        auth._discovery = {  # pylint: disable=protected-access
            "authorization_endpoint": "https://auth.example.test/application/o/authorize/",
            "token_endpoint": "https://auth.example.test/application/o/token/",
            "userinfo_endpoint": "https://auth.example.test/application/o/userinfo/",
            "end_session_endpoint": "https://auth.example.test/application/o/end-session/",
        }
        target, flow_cookie = auth.login_redirect("/share?url=https%3A%2F%2Fexample.test")
        parsed = urlparse(target)
        query = parse_qs(parsed.query)
        self.assertEqual(parsed.netloc, "auth.example.test")
        self.assertEqual(query["client_id"], ["client-id"])
        self.assertEqual(query["redirect_uri"], ["https://media-inbox.example.test/auth/callback"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        flow_header = flow_cookie.split(";")[0]
        nonce = query["nonce"][0]
        id_payload = (
            base64.urlsafe_b64encode(json.dumps({"sub": "u1", "nonce": nonce}).encode("utf-8"))
            .decode("ascii")
            .rstrip("=")
        )
        id_token = f"header.{id_payload}.signature"
        tokens = {
            "access_token": "access-token",
            "id_token": id_token,
        }
        userinfo = {
            "sub": "u1",
            "preferred_username": "alice",
            "name": "Alice",
            "groups": ["media-inbox"],
        }
        with mock.patch(
            "media_inbox.auth.urllib.request.urlopen",
            side_effect=[FakeResponse(tokens), FakeResponse(userinfo)],
        ):
            session, next_path = auth.handle_callback(
                flow_header, {"code": ["code123"], "state": query["state"]}
            )
        self.assertEqual(session["sub"], "u1")
        self.assertEqual(session["username"], "alice")
        self.assertEqual(session["id_token"], id_token)
        self.assertEqual(next_path, "/share?url=https%3A%2F%2Fexample.test")
        logout = urlparse(auth.logout_url(session["id_token"]))
        logout_query = parse_qs(logout.query)
        self.assertEqual(logout.path, "/application/o/end-session/")
        self.assertEqual(logout_query["id_token_hint"], [id_token])
        self.assertEqual(
            logout_query["post_logout_redirect_uri"],
            ["https://media-inbox.example.test/"],
        )

    def test_oidc_access_denied_for_wrong_group(self):
        auth = make_auth(oidc_allowed_groups=["media-inbox"])
        auth._discovery = {  # pylint: disable=protected-access
            "authorization_endpoint": "https://auth.example.test/authorize",
            "token_endpoint": "https://auth.example.test/token",
            "userinfo_endpoint": "https://auth.example.test/userinfo",
        }
        target, flow_cookie = auth.login_redirect("/")
        query = parse_qs(urlparse(target).query)
        with (
            mock.patch(
                "media_inbox.auth.urllib.request.urlopen",
                side_effect=[
                    FakeResponse({"access_token": "token"}),
                    FakeResponse({"sub": "u2", "groups": ["other"]}),
                ],
            ),
            self.assertRaisesRegex(ValueError, "Access denied"),
        ):
            auth.handle_callback(
                flow_cookie.split(";")[0],
                {"code": ["code"], "state": query["state"]},
            )


if __name__ == "__main__":
    unittest.main()
