import base64
import hashlib
import json
import time
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

from media_inbox.auth import AuthManager

TEST_KEY_N = (
    "x-ub8dpG_PzO1rS3Qrhpa0rm9etpoCT0U1aOb4tha81boC14rfi0RpVLA90qgZI7VTFmn6ksvkYf6HH0fj9_"
    "SurIdCGHCGz-Dga9e3zpzxdyL_hRbelEhw_nfp4YTvcuvV22eBKtPMcuwENntkq7S13xUQmmlo8EAq7YEfk_Uym"
    "3N99F6oC7U6Ggukk_KgNvGD41J1Fcy5IoXwDc5qv8EQ7Zvu-JfSoZ5fb2vX3lbvvLlFg_WwWw4bNX3kSrcldYc"
    "WSBO0IVTTP1GI1Rwl6DBbH4zBw8xVFTHJYTKlcdmBXEkMcZu_Vi-oQgkijNXXfF8-s7zGv8r1saHsv-U_Dw7Q"
)
TEST_KEY_E = "AQAB"
TEST_KEY_D = (
    "DViOLYQLzyG1USH5Rev3paD3cB1KDNXKtbGGiq28UC0CW9wNPVfn-PpIarad-s5fRZ2poyjxAra9tI--6Zqljc"
    "PEo_QFBqv3_cm3ZoH9PcTr64XhMbwrxfRq2MoHB2Z66UtTPgrJI9CML2uQhdvRSwO3c1h4lX5wnxk69WA1OQD"
    "mjeKtNVjxejVn2Z_YVK8QS-dHTjZhvlvsFDOP8qW0vuOFBjlH8Cuku0fQ2TZMPw4DN6tqy5yBDa1iE1Gn5Wam"
    "ujmtU_ltZR59Y3_onbHAxLJekO2IWHO1O9dwyWXJmi4azzJjn4_LBNLLt_Ze16SNjaI-xQlo8wQB7HB4k3_agQ"
)


def _b64url(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _int_from_b64(value):
    return int.from_bytes(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)), "big")


def sign_id_token(claims, alg="RS256", kid="test-key"):
    header = {"alg": alg, "kid": kid, "typ": "JWT"}
    signing_input = (
        _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        + "."
        + _b64url(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    )
    modulus = _int_from_b64(TEST_KEY_N)
    private = _int_from_b64(TEST_KEY_D)
    size = (modulus.bit_length() + 7) // 8
    digest_info = (
        bytes.fromhex("3031300d060960864801650304020105000420")
        + hashlib.sha256(signing_input.encode("ascii")).digest()
    )
    encoded = b"\x00\x01" + b"\xff" * (size - len(digest_info) - 3) + b"\x00" + digest_info
    signature = pow(int.from_bytes(encoded, "big"), private, modulus).to_bytes(size, "big")
    return signing_input + "." + _b64url(signature)


def make_jwks(kid="test-key"):
    return {
        "keys": [
            {
                "kty": "RSA",
                "kid": kid,
                "use": "sig",
                "alg": "RS256",
                "n": TEST_KEY_N,
                "e": TEST_KEY_E,
            }
        ]
    }


def id_claims(nonce, **overrides):
    claims = {
        "iss": "https://auth.example.test/application/o/media-inbox/",
        "aud": "client-id",
        "sub": "u1",
        "exp": int(time.time()) + 300,
        "iat": int(time.time()),
        "nonce": nonce,
    }
    claims.update(overrides)
    return claims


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
        for value in (
            "/\t/evil.example",
            "/\n/evil",
            "/\r\n/evil",
            "/\x00/evil",
            "/\x1f/evil",
            "/\x7f/evil",
        ):
            self.assertEqual(AuthManager.sanitize_next(value), "/", value)
        auth = make_auth()
        auth._discovery = {  # pylint: disable=W0212
            "authorization_endpoint": "https://auth.example.test/authorize"
        }
        _target, flow_cookie = auth.login_redirect("/\t/evil.example")
        flow = auth.verify_flow(flow_cookie.split(";")[0])
        self.assertEqual(flow["next"], "/")
        self.assertEqual(AuthManager.login_location("/\t/evil.example"), "/auth/login?next=%2F")

    def test_oidc_login_and_callback_flow(self):
        auth = make_auth(oidc_allowed_groups=["media-inbox"])
        auth._discovery = {  # pylint: disable=protected-access
            "authorization_endpoint": "https://auth.example.test/application/o/authorize/",
            "token_endpoint": "https://auth.example.test/application/o/token/",
            "userinfo_endpoint": "https://auth.example.test/application/o/userinfo/",
            "jwks_uri": "https://auth.example.test/application/o/jwks/",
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
        id_token = sign_id_token(id_claims(nonce))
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
            side_effect=[
                FakeResponse(tokens),
                FakeResponse(make_jwks()),
                FakeResponse(userinfo),
            ],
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
            "jwks_uri": "https://auth.example.test/jwks",
        }
        target, flow_cookie = auth.login_redirect("/")
        query = parse_qs(urlparse(target).query)
        id_token = sign_id_token(id_claims(query["nonce"][0], sub="u2"))
        with (
            mock.patch(
                "media_inbox.auth.urllib.request.urlopen",
                side_effect=[
                    FakeResponse({"access_token": "token", "id_token": id_token}),
                    FakeResponse(make_jwks()),
                    FakeResponse({"sub": "u2", "groups": ["other"]}),
                ],
            ),
            self.assertRaisesRegex(ValueError, "Access denied"),
        ):
            auth.handle_callback(
                flow_cookie.split(";")[0],
                {"code": ["code"], "state": query["state"]},
            )

    def test_oidc_rejects_invalid_id_tokens(self):
        auth = make_auth(oidc_allowed_groups=["media-inbox"])
        auth._discovery = {  # pylint: disable=protected-access
            "authorization_endpoint": "https://auth.example.test/authorize",
            "token_endpoint": "https://auth.example.test/token",
            "userinfo_endpoint": "https://auth.example.test/userinfo",
            "jwks_uri": "https://auth.example.test/jwks",
        }
        target, flow_cookie = auth.login_redirect("/")
        flow_header = flow_cookie.split(";")[0]
        query = parse_qs(urlparse(target).query)
        nonce = query["nonce"][0]
        callback_query = {"code": ["code"], "state": query["state"]}
        good = sign_id_token(id_claims(nonce))
        head, payload, signature = good.split(".")
        raw_signature = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        bad_signature = (
            head + "." + payload + "." + _b64url(bytes([raw_signature[0] ^ 1]) + raw_signature[1:])
        )
        missing_nonce = id_claims(nonce)
        missing_nonce.pop("nonce")
        missing_iat = id_claims(nonce)
        missing_iat.pop("iat")
        now = int(time.time())
        bad_tokens = {
            "bad signature": bad_signature,
            "wrong issuer": sign_id_token(id_claims(nonce, iss="https://evil.example.test/")),
            "wrong audience": sign_id_token(id_claims(nonce, aud="other-client")),
            "expired": sign_id_token(id_claims(nonce, exp=now - 3600)),
            "future iat": sign_id_token(id_claims(nonce, iat=now + 3600)),
            "missing iat": sign_id_token(missing_iat),
            "missing nonce": sign_id_token(missing_nonce),
            "wrong nonce": sign_id_token(id_claims("different-nonce")),
            "missing subject": sign_id_token(id_claims(nonce, sub="")),
            "wrong azp": sign_id_token(id_claims(nonce, azp="other-client")),
            "unsupported alg": (
                _b64url(json.dumps({"alg": "none", "kid": "test-key"}).encode())
                + "."
                + _b64url(json.dumps(id_claims(nonce)).encode())
                + ".eA"
            ),
        }
        for label, token in bad_tokens.items():
            with self.subTest(label=label):
                responses = [
                    FakeResponse({"access_token": "token", "id_token": token}),
                    FakeResponse(make_jwks()),
                ]
                with (
                    mock.patch(
                        "media_inbox.auth.urllib.request.urlopen",
                        side_effect=responses,
                    ),
                    self.assertRaises(ValueError),
                ):
                    auth.handle_callback(flow_header, callback_query)
        with (
            mock.patch(
                "media_inbox.auth.urllib.request.urlopen",
                side_effect=[FakeResponse({"access_token": "token"})],
            ),
            self.assertRaisesRegex(ValueError, "no ID token"),
        ):
            auth.handle_callback(flow_header, callback_query)

    def test_oidc_jwks_cache_and_errors(self):
        auth = make_auth()
        auth._discovery = {"jwks_uri": "https://auth.example.test/jwks"}  # pylint: disable=W0212
        token = sign_id_token(id_claims("nonce"))
        with mock.patch(
            "media_inbox.auth.urllib.request.urlopen",
            return_value=FakeResponse(make_jwks()),
        ) as urlopen:
            self.assertEqual(
                auth._verify_id_token(token, "nonce")["sub"],  # pylint: disable=W0212
                "u1",
            )
            self.assertEqual(
                auth._verify_id_token(token, "nonce")["sub"],  # pylint: disable=W0212
                "u1",
            )
        self.assertEqual(urlopen.call_count, 1)

        missing = make_auth()
        missing._discovery = {"jwks_uri": ""}  # pylint: disable=W0212
        with self.assertRaisesRegex(ValueError, "JWKS"):
            missing._verify_id_token(token, "nonce")  # pylint: disable=W0212

        failed = make_auth()
        failed._discovery = {"jwks_uri": "https://auth.example.test/jwks"}  # pylint: disable=W0212
        with (
            mock.patch(
                "media_inbox.auth.urllib.request.urlopen",
                side_effect=OSError("offline"),
            ),
            self.assertRaisesRegex(ValueError, "Cannot load OIDC JWKS"),
        ):
            failed._verify_id_token(token, "nonce")  # pylint: disable=W0212


if __name__ == "__main__":
    unittest.main()
