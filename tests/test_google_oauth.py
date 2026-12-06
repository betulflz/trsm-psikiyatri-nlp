import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import pytest

from trsm.mobile_api.google_oauth import (
    GoogleClient, GoogleConfig, GoogleError, check_claims, make_pkce,
)

CLIENT_ID = "istemci.apps.googleusercontent.com"
NOW = 1_800_000_000


def _claims(**over):
    base = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "exp": NOW + 600, "sub": "123",
            "email": "Ayse@Gmail.com", "email_verified": True, "name": "Ayşe Yılmaz"}
    base.update(over)
    return base


def _config():
    return GoogleConfig(CLIENT_ID, "gizli", "https://sunucu.example/api/m/google/geri", "gmail.com")


def test_make_pkce_challenge_matches_verifier():
    verifier, challenge = make_pkce()
    assert 43 <= len(verifier) <= 128
    digest = hashlib.sha256(verifier.encode()).digest()
    assert challenge == base64.urlsafe_b64encode(digest).decode().rstrip("=")
    assert make_pkce()[0] != verifier


def test_authorization_url_contains_state_challenge_redirect_and_client():
    url = GoogleClient(_config()).authorization_url("durum-1", "meydan-okuma")
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert parsed.netloc == "accounts.google.com"
    assert query["state"] == ["durum-1"] and query["code_challenge"] == ["meydan-okuma"]
    assert query["code_challenge_method"] == ["S256"] and query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"] == ["https://sunucu.example/api/m/google/geri"]
    assert query["response_type"] == ["code"] and "email" in query["scope"][0]


def test_check_claims_accepts_valid_gmail():
    assert check_claims(_claims(), CLIENT_ID, "gmail.com", NOW) == {
        "sub": "123", "email": "ayse@gmail.com", "ad_soyad": "Ayşe Yılmaz"}


@pytest.mark.parametrize("over, kod", [
    ({"aud": "baska-istemci"}, "jeton_gecersiz"),
    ({"exp": NOW - 1}, "jeton_gecersiz"),
    ({"iss": "https://kotu.example"}, "jeton_gecersiz"),
    ({"email_verified": False}, "eposta_dogrulanmamis"),
    ({"email_verified": "true"}, "eposta_dogrulanmamis"),
    ({"email": "ayse@ornek.com"}, "alan_izinsiz"),
    ({"email": "ayse@gmail.com.kotu.example"}, "alan_izinsiz"),
    ({"sub": ""}, "jeton_gecersiz"),
])
def test_check_claims_rejects(over, kod):
    with pytest.raises(GoogleError) as raised:
        check_claims(_claims(**over), CLIENT_ID, "gmail.com", NOW)
    assert raised.value.kod == kod


def test_check_claims_without_domain_limit_accepts_any_verified():
    assert check_claims(_claims(email="x@ornek.com"), CLIENT_ID, None, NOW)["email"] == "x@ornek.com"


def test_exchange_uses_injected_http_and_verifier():
    seen = {}

    def http(url, data):
        seen["url"], seen["data"] = url, data
        return {"id_token": "jeton"}

    def verify(token, client_id):
        seen["verified"] = (token, client_id)
        return _claims()

    result = GoogleClient(_config(), http=http, verify=verify, clock=lambda: NOW).exchange("kod-1", "dogrulayici")
    assert result["email"] == "ayse@gmail.com"
    assert seen["url"] == "https://oauth2.googleapis.com/token"
    assert seen["data"]["code"] == "kod-1" and seen["data"]["code_verifier"] == "dogrulayici"
    assert seen["data"]["client_secret"] == "gizli" and seen["data"]["grant_type"] == "authorization_code"
    assert seen["verified"] == ("jeton", CLIENT_ID)


def test_exchange_wraps_network_error():
    def http(url, data):
        raise OSError("ağ yok")

    with pytest.raises(GoogleError) as raised:
        GoogleClient(_config(), http=http, verify=lambda t, c: _claims()).exchange("k", "v")
    assert raised.value.kod == "degisim_basarisiz"


def test_exchange_wraps_verifier_error_and_missing_token():
    with pytest.raises(GoogleError) as bad_verify:
        GoogleClient(_config(), http=lambda u, d: {"id_token": "x"},
                     verify=lambda t, c: (_ for _ in ()).throw(ValueError("imza"))).exchange("k", "v")
    assert bad_verify.value.kod == "jeton_gecersiz"
    with pytest.raises(GoogleError) as missing:
        GoogleClient(_config(), http=lambda u, d: {}, verify=lambda t, c: _claims()).exchange("k", "v")
    assert missing.value.kod == "degisim_basarisiz"


def test_config_from_env():
    assert GoogleConfig.from_env({}) is None
    assert GoogleConfig.from_env({"TRSM_GOOGLE_CLIENT_ID": "a"}) is None
    config = GoogleConfig.from_env({"TRSM_GOOGLE_CLIENT_ID": "a", "TRSM_GOOGLE_CLIENT_SECRET": "b",
                                    "TRSM_PUBLIC_URL": "https://x.example/"})
    assert config.redirect_uri == "https://x.example/api/m/google/geri" and config.allowed_domain == "gmail.com"
    open_config = GoogleConfig.from_env({"TRSM_GOOGLE_CLIENT_ID": "a", "TRSM_GOOGLE_CLIENT_SECRET": "b",
                                         "TRSM_PUBLIC_URL": "https://x.example", "TRSM_GOOGLE_IZINLI_ALAN": ""})
    assert open_config.allowed_domain is None


def test_check_claims_non_gmail_domain_requires_hd_claim():
    claims = _claims(email="dr@hastane.edu.tr")
    with pytest.raises(GoogleError) as no_hd:  # tüketici hesabı kurum e-postasıyla açılmış olabilir
        check_claims(claims, CLIENT_ID, "hastane.edu.tr", NOW)
    assert no_hd.value.kod == "alan_izinsiz"
    with pytest.raises(GoogleError):
        check_claims({**claims, "hd": "baska.edu.tr"}, CLIENT_ID, "hastane.edu.tr", NOW)
    assert check_claims({**claims, "hd": "Hastane.edu.tr"}, CLIENT_ID, "hastane.edu.tr", NOW)["email"] == "dr@hastane.edu.tr"


def test_authorization_url_hints_hd_only_for_non_gmail_domain():
    gmail = parse_qs(urlparse(GoogleClient(_config()).authorization_url("s", "c")).query)
    assert "hd" not in gmail
    other = GoogleConfig(CLIENT_ID, "gizli", "https://s.example/api/m/google/geri", "hastane.edu.tr")
    assert parse_qs(urlparse(GoogleClient(other).authorization_url("s", "c")).query)["hd"] == ["hastane.edu.tr"]
