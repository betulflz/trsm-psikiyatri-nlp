from contextlib import closing
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest
from flask import Flask

from tests.mobile_fixtures import build_fixture_db
from tests.pg import fresh_database_url
from trsm.db import get_connection
from trsm.mobile_api import create_mobile_blueprint
from trsm.mobile_api.google_oauth import GoogleError
from trsm.mobile_api.users import decide, ensure_user, find_by_google_sub

SECRET = "test-anahtari"
BACK = "psikord://google"
IDENT = {"sub": "sub-1", "email": "ali@gmail.com", "ad_soyad": "Ali Veli"}


class FakeGoogle:
    def __init__(self):
        self.identity = dict(IDENT)
        self.error = None
        self.exchanges = []

    def authorization_url(self, state, challenge):
        return f"https://google.example/auth?state={state}&challenge={challenge}"

    def exchange(self, code, verifier):
        self.exchanges.append((code, verifier))
        if self.error:
            raise GoogleError(self.error)
        return dict(self.identity)


@pytest.fixture
def ctx():
    path = fresh_database_url()
    build_fixture_db(path)
    google = FakeGoogle()
    app = Flask(__name__)
    app.register_blueprint(create_mobile_blueprint(path, SECRET, today=lambda: date(2026, 10, 12), google_client=google,
                                                   google_expo_hosts=("192.168.1.5",)))
    with closing(get_connection(path)) as conn:
        for role in ("doktor", "hemsire", "admin"):
            ensure_user(conn, role, f"Demo {role}", role, f"{role}-sifre")
    return app.test_client(), google, path


def _password_login(client, role):
    r = client.post("/api/m/giris", json={"kullanici_adi": role, "sifre": f"{role}-sifre"})
    return {"Authorization": f"Bearer {r.get_json()['token']}"}


def _begin(client, **body):
    body.setdefault("geri_donus", BACK)
    headers = body.pop("headers", {})
    r = client.post("/api/m/google/baslat", json=body, headers=headers)
    return r


def _state(response):
    return parse_qs(urlparse(response.get_json()["url"]).query)["state"][0]


def _callback(client, state, code="google-kodu", **extra):
    return client.get("/api/m/google/geri", query_string={"state": state, "code": code, **extra})


def _query(response):
    return {k: v[0] for k, v in parse_qs(urlparse(response.headers["Location"]).query).items()}


def _register(client, **over):
    body = {"amac": "kayit", "ad_soyad": "Ali Veli", "rol_talebi": "doktor", **over}
    return _callback(client, _state(_begin(client, **body)))


def _approve(path, sub="sub-1", rol="doktor"):
    with closing(get_connection(path)) as conn:
        admin_id = conn.execute("SELECT id FROM kullanici WHERE kullanici_adi = 'admin'").fetchone()[0]
        decide(conn, find_by_google_sub(conn, sub)["id"], admin_id, True, rol=rol)
        conn.commit()


def test_full_register_flow_ends_pending_without_token(ctx):
    client, google, path = ctx
    r = _register(client)
    assert r.status_code == 302 and r.headers["Location"].startswith(BACK)
    assert _query(r) == {"sonuc": "kayit_alindi"}
    assert google.exchanges and google.exchanges[0][0] == "google-kodu"
    with closing(get_connection(path)) as conn:
        assert find_by_google_sub(conn, "sub-1")["durum"] == "bekliyor"


def test_login_flow_active_user_redeems_token_once(ctx):
    client, _, path = ctx
    _register(client)
    _approve(path)
    begun = _begin(client, amac="giris")
    secret = begun.get_json()["istemci_gizli"]
    r = _callback(client, _state(begun))
    query = _query(r)
    assert query["sonuc"] == "tamam" and query["kod"]
    first = client.post("/api/m/google/degistir", json={"kod": query["kod"], "istemci_gizli": secret})
    assert first.status_code == 200
    body = first.get_json()
    assert body["kullanici"]["rol"] == "doktor" and body["kullanici"]["google_bagli"] is True
    me = client.get("/api/m/ben", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200 and me.get_json()["google_eposta"] == "ali@gmail.com"
    second = client.post("/api/m/google/degistir", json={"kod": query["kod"], "istemci_gizli": secret})
    assert second.status_code == 401 and second.get_json()["kod"] == "kod_gecersiz"


def test_code_without_the_starting_clients_secret_is_useless(ctx):
    client, _, path = ctx
    _register(client)
    _approve(path)
    begun = _begin(client, amac="giris")
    query = _query(_callback(client, _state(begun)))
    stolen = client.post("/api/m/google/degistir", json={"kod": query["kod"], "istemci_gizli": "tahmin"})
    assert stolen.status_code == 401
    legit = client.post("/api/m/google/degistir", json={"kod": query["kod"], "istemci_gizli": begun.get_json()["istemci_gizli"]})
    assert legit.status_code == 401  # çalıntı deneme kodu yaktı


def test_login_unknown_google_redirects_kayitli_degil(ctx):
    client, _, _ = ctx
    r = _callback(client, _state(_begin(client, amac="giris")))
    assert _query(r) == {"sonuc": "kayitli_degil"}


def test_pending_login_redirects_bekliyor_without_code(ctx):
    client, _, _ = ctx
    _register(client)
    r = _callback(client, _state(_begin(client, amac="giris")))
    assert _query(r) == {"sonuc": "bekliyor"}


def test_state_replay_gets_400(ctx):
    client, _, _ = ctx
    state = _state(_begin(client, amac="giris"))
    assert _callback(client, state).status_code == 302
    replay = _callback(client, state)
    assert replay.status_code == 400 and "Location" not in replay.headers


def test_unknown_state_gets_400(ctx):
    client, google, _ = ctx
    assert _callback(client, "uydurma").status_code == 400
    assert google.exchanges == []


def test_return_url_with_foreign_scheme_rejected(ctx):
    client, _, _ = ctx
    assert _begin(client, amac="giris", geri_donus="https://kotu.example").status_code == 400
    assert _begin(client, amac="sihir").status_code == 400
    assert _begin(client, amac="kayit", ad_soyad="A", rol_talebi="doktor").status_code == 400
    assert _begin(client, amac="kayit", ad_soyad="Ali Veli", rol_talebi="admin").status_code == 400


def test_expo_go_return_url_gets_result_query(ctx):
    client, _, _ = ctx
    back = "exp://192.168.1.5:8081/--/google"
    r = _callback(client, _state(_begin(client, amac="giris", geri_donus=back)))
    assert r.headers["Location"] == back + "?sonuc=kayitli_degil"


def test_return_url_pointing_at_attacker_host_is_refused(ctx):
    client, _, _ = ctx
    for evil in ("exp://kotu.example/--/google", "exp://192.168.1.5@kotu.example/--/google", "psikord://baska",
                 "exps://saldirgan.exp.direct/--/google", "exp://192.168.1.99:8081/--/google"):
        assert _begin(client, amac="giris", geri_donus=evil).status_code == 400


def test_user_cancel_redirects_iptal(ctx):
    client, google, _ = ctx
    state = _state(_begin(client, amac="giris"))
    r = client.get("/api/m/google/geri", query_string={"state": state, "error": "access_denied"})
    assert _query(r) == {"sonuc": "iptal"} and google.exchanges == []


@pytest.mark.parametrize("error, sonuc", [
    ("alan_izinsiz", "alan_izinsiz"), ("eposta_dogrulanmamis", "alan_izinsiz"),
    ("jeton_gecersiz", "hata"), ("degisim_basarisiz", "hata"),
])
def test_google_errors_map_to_results(ctx, error, sonuc):
    client, google, _ = ctx
    google.error = error
    r = _callback(client, _state(_begin(client, amac="giris")))
    assert _query(r) == {"sonuc": sonuc}


def test_rejected_user_old_token_is_invalid(ctx):
    client, _, path = ctx
    _register(client)
    _approve(path)
    begun = _begin(client, amac="giris")
    code = _query(_callback(client, _state(begun)))["kod"]
    token = client.post("/api/m/google/degistir", json={"kod": code, "istemci_gizli": begun.get_json()["istemci_gizli"]}).get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/m/ben", headers=headers).status_code == 200
    with closing(get_connection(path)) as conn:
        conn.execute("UPDATE kullanici SET durum = 'reddedildi' WHERE google_sub = 'sub-1'")
        conn.commit()
    assert client.get("/api/m/ben", headers=headers).status_code == 401


def test_pending_user_cannot_reach_data_even_with_forged_session(ctx):
    client, _, path = ctx
    _register(client)
    from trsm.mobile_api.auth import issue_token, make_serializer
    with closing(get_connection(path)) as conn:
        user_id, version = conn.execute("SELECT id, oturum_surumu FROM kullanici WHERE google_sub = 'sub-1'").fetchone()
    token = issue_token(make_serializer(SECRET), user_id, version)
    assert client.get("/api/m/ozet", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_google_only_account_cannot_use_password_login(ctx):
    client, _, path = ctx
    _register(client)
    _approve(path)
    with closing(get_connection(path)) as conn:
        name = find_by_google_sub(conn, "sub-1")["kullanici_adi"]
    for password in ("", "x", "ali", "sub-1"):
        r = client.post("/api/m/giris", json={"kullanici_adi": name, "sifre": password})
        assert r.status_code in (400, 401)


def test_link_flow_binds_google_only_when_code_is_redeemed_with_session_and_secret(ctx):
    client, _, _ = ctx
    headers = _password_login(client, "doktor")
    assert client.get("/api/m/ben", headers=headers).get_json()["google_bagli"] is False
    begun = _begin(client, amac="bagla", headers=headers)
    query = _query(_callback(client, _state(begun)))
    assert query["sonuc"] == "baglanacak" and query["kod"]
    assert client.get("/api/m/ben", headers=headers).get_json()["google_bagli"] is False   # henüz bağlı değil
    r = client.post("/api/m/google/degistir", json={"kod": query["kod"], "istemci_gizli": begun.get_json()["istemci_gizli"]},
                    headers=headers)
    assert r.status_code == 200 and r.get_json()["baglandi"] is True and "token" not in r.get_json()
    me = client.get("/api/m/ben", headers=headers).get_json()
    assert me["google_bagli"] is True and me["google_eposta"] == "ali@gmail.com"


def test_link_csrf_victim_completing_attackers_flow_links_nothing(ctx):
    client, _, _ = ctx
    attacker = _password_login(client, "doktor")
    victim = _password_login(client, "hemsire")
    begun = _begin(client, amac="bagla", headers=attacker)          # saldırgan akışı başlatır
    query = _query(_callback(client, _state(begun)))                # kurban Google'da tamamlar
    for headers, secret in ((victim, "uydurma"), (None, "uydurma"), (victim, begun.get_json()["istemci_gizli"])):
        r = client.post("/api/m/google/degistir", json={"kod": query["kod"], "istemci_gizli": secret}, headers=headers or {})
        assert r.status_code == 401
    assert client.get("/api/m/ben", headers=attacker).get_json()["google_bagli"] is False
    assert client.get("/api/m/ben", headers=victim).get_json()["google_bagli"] is False


def test_link_requires_session(ctx):
    client, _, _ = ctx
    assert _begin(client, amac="bagla").status_code == 401


def test_google_disabled_returns_503():
    path = fresh_database_url()
    build_fixture_db(path)
    app = Flask(__name__)
    app.register_blueprint(create_mobile_blueprint(path, SECRET))
    client = app.test_client()
    assert _begin(client, amac="giris").status_code == 503
    assert _begin(client, amac="giris").get_json()["kod"] == "google_kapali"
    assert client.get("/api/m/google/geri?state=x&code=y").status_code == 503
    assert client.post("/api/m/google/degistir", json={"kod": "x"}).status_code == 503


def test_rate_limit_after_repeated_bad_codes(ctx):
    client, _, _ = ctx
    for _ in range(5):
        assert client.post("/api/m/google/degistir", json={"kod": "yanlis", "istemci_gizli": "x"}).status_code == 401
    assert client.post("/api/m/google/degistir", json={"kod": "yanlis", "istemci_gizli": "x"}).status_code == 429


def test_degistir_rejects_bad_body(ctx):
    client, _, _ = ctx
    assert client.post("/api/m/google/degistir", json={}).status_code == 400
    assert client.post("/api/m/google/degistir", json={"kod": "x"}).status_code == 400
    assert client.post("/api/m/google/degistir", data="bozuk").status_code == 400


def _bad_redeem(client, address):
    return client.post("/api/m/google/degistir", json={"kod": "yanlis", "istemci_gizli": "x"}, headers={"X-Forwarded-For": address})


def test_redeem_rate_limit_is_per_address_not_global(ctx):
    client, _, _ = ctx
    for _ in range(5):
        assert _bad_redeem(client, "1.1.1.1").status_code == 401
    assert _bad_redeem(client, "1.1.1.1").status_code == 429
    assert _bad_redeem(client, "2.2.2.2").status_code == 401      # başka adres etkilenmez
    for i in range(30):                                            # çok adresten gelen deneme herkesi kilitlemez
        _bad_redeem(client, f"10.0.0.{i}")
    assert _bad_redeem(client, "3.3.3.3").status_code == 401


def test_google_failures_do_not_lock_a_user_named_google(ctx):
    client, _, path = ctx
    with closing(get_connection(path)) as conn:
        ensure_user(conn, "google", "Google Adlı Kişi", "doktor", "google-sifre")
    for i in range(25):
        _bad_redeem(client, f"10.1.0.{i}")
    assert client.post("/api/m/giris", json={"kullanici_adi": "google", "sifre": "google-sifre"}).status_code == 200


def test_start_is_rate_limited_per_address(ctx):
    client, _, _ = ctx
    body = {"amac": "giris", "geri_donus": BACK}
    codes = [client.post("/api/m/google/baslat", json=body, headers={"X-Forwarded-For": "5.5.5.5"}).status_code for _ in range(25)]
    assert codes[:20] == [200] * 20 and 429 in codes[20:]
    assert client.post("/api/m/google/baslat", json=body, headers={"X-Forwarded-For": "6.6.6.6"}).status_code == 200


def test_register_with_already_active_account_gets_zaten_kayitli_without_code(ctx):
    client, _, path = ctx
    _register(client)
    _approve(path)
    query = _query(_register(client))
    assert query == {"sonuc": "zaten_kayitli"}


def test_callback_survives_state_consumed_between_lookup_and_failure(ctx, monkeypatch):
    client, google, _ = ctx
    from trsm.mobile_api import google_flow
    google.error = "degisim_basarisiz"
    monkeypatch.setattr(google_flow, "fail", lambda *a, **k: None)
    r = _callback(client, _state(_begin(client, amac="giris")))
    assert r.status_code == 400
