"""Google OAuth (kod akışı + PKCE): adres üretme, kod değişimi, kimlik jetonu denetimi.

Ağ çağrıları ``http`` ve ``verify`` ile enjekte edilebilir; testler gerçek Google'a gitmez.
İstemci sırrı yalnız sunucu ortam değişkenlerinde durur ve hiçbir yerde günlüğe yazılmaz.
"""
import base64
import hashlib
import json
import secrets
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = ("accounts.google.com", "https://accounts.google.com")
CALLBACK_PATH = "/api/m/google/geri"


class GoogleError(Exception):
    """``kod``: jeton_gecersiz | eposta_dogrulanmamis | alan_izinsiz | degisim_basarisiz."""

    def __init__(self, kod):
        super().__init__(kod)
        self.kod = kod


def make_pkce():
    """(verifier, S256 challenge)."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).decode().rstrip("=")


@dataclass(frozen=True)
class GoogleConfig:
    client_id: str
    client_secret: str
    redirect_uri: str
    allowed_domain: str | None

    @classmethod
    def from_env(cls, env):
        client_id = env.get("TRSM_GOOGLE_CLIENT_ID", "").strip()
        secret = env.get("TRSM_GOOGLE_CLIENT_SECRET", "").strip()
        public_url = env.get("TRSM_PUBLIC_URL", "").strip().rstrip("/")
        if not (client_id and secret and public_url):
            return None
        domain = env.get("TRSM_GOOGLE_IZINLI_ALAN", "gmail.com").strip().lower() or None
        return cls(client_id, secret, public_url + CALLBACK_PATH, domain)


def check_claims(claims, client_id, allowed_domain, now):
    """Kimlik jetonu iddialarını denetler; {"sub","email","ad_soyad"} döner."""
    if claims.get("iss") not in ISSUERS or claims.get("aud") != client_id:
        raise GoogleError("jeton_gecersiz")
    exp = claims.get("exp")
    if not isinstance(exp, (int, float)) or exp <= now:
        raise GoogleError("jeton_gecersiz")
    sub, email = claims.get("sub"), claims.get("email")
    if not isinstance(sub, str) or not sub or not isinstance(email, str) or "@" not in email:
        raise GoogleError("jeton_gecersiz")
    if claims.get("email_verified") is not True:
        raise GoogleError("eposta_dogrulanmamis")
    email = email.strip().lower()
    if allowed_domain:
        allowed = allowed_domain.lower()
        if email.rsplit("@", 1)[1] != allowed:
            raise GoogleError("alan_izinsiz")
        # gmail.com alanını Google yönetir. Başka alanda tüketici hesabı o e-postayla da açılabildiği için
        # kurumun Workspace üyeliğini gösteren `hd` iddiası şart.
        if allowed != "gmail.com" and str(claims.get("hd", "")).lower() != allowed:
            raise GoogleError("alan_izinsiz")
    name = claims.get("name")
    return {"sub": sub, "email": email, "ad_soyad": name.strip() if isinstance(name, str) and name.strip() else email}


def _post_form(url, data):
    request = urllib.request.Request(
        url, data=urllib.parse.urlencode(data).encode(), method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read())


def _verify_id_token(token, client_id):
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    return id_token.verify_oauth2_token(token, google_requests.Request(), client_id)


class GoogleClient:
    def __init__(self, config, *, http=None, verify=None, clock=time.time):
        self.config = config
        self._http = http or _post_form
        self._verify = verify or _verify_id_token
        self._clock = clock

    def authorization_url(self, state, code_challenge):
        params = {
            "client_id": self.config.client_id,
            "redirect_uri": self.config.redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        domain = self.config.allowed_domain
        if domain and domain != "gmail.com":
            params["hd"] = domain  # yalnızca ipucu; asıl denetim check_claims'te
        query = urllib.parse.urlencode(params)
        return f"{AUTH_URL}?{query}"

    def exchange(self, code, code_verifier):
        try:
            reply = self._http(TOKEN_URL, {
                "code": code, "code_verifier": code_verifier, "grant_type": "authorization_code",
                "client_id": self.config.client_id, "client_secret": self.config.client_secret,
                "redirect_uri": self.config.redirect_uri,
            })
        except (OSError, ValueError):
            raise GoogleError("degisim_basarisiz") from None
        token = reply.get("id_token") if isinstance(reply, dict) else None
        if not isinstance(token, str) or not token:
            raise GoogleError("degisim_basarisiz")
        try:
            claims = self._verify(token, self.config.client_id)
        except Exception:  # imza/biçim hatası; ayrıntı günlüğe yazılmaz
            raise GoogleError("jeton_gecersiz") from None
        return check_claims(claims, self.config.client_id, self.config.allowed_domain, self._clock())
