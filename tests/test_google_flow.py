from datetime import datetime, timedelta, timezone

import pytest

from tests.pg import fresh_connection
from trsm.db import create_schema
from trsm.mobile_api import google_flow as flow
from trsm.mobile_api.users import create_google_user, decide, ensure_user, find_by_google_sub

BACK = "psikord://google"
IDENT = {"sub": "sub-1", "email": "ali@gmail.com", "ad_soyad": "Ali Veli"}
T0 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)


def _conn():
    conn = fresh_connection()
    create_schema(conn)
    return conn


def _admin(conn):
    ensure_user(conn, "admin", "Demo Admin", "admin", "x")
    return conn.execute("SELECT id FROM kullanici WHERE kullanici_adi = 'admin'").fetchone()[0]


def _register(conn, ident=IDENT, now=T0):
    s = flow.start(conn, "kayit", BACK, ad_soyad="Ali Veli", rol_talebi="doktor", now=now)
    return flow.complete(conn, s["state"], ident, now=now)


def test_only_the_production_scheme_is_accepted_by_default():
    assert flow.valid_return_url("psikord://google")
    for url in ("exp://192.168.1.5:8081/--/google", "exp://localhost:8081/--/google", "exps://abc.exp.direct/--/google"):
        assert not flow.valid_return_url(url)


@pytest.mark.parametrize("url", [
    "exp://192.168.1.5:8081/--/google",
    "exp://192.168.1.5:19000/--/google",
    "exp://localhost:8081/--/google",
    "exps://abc-xyz-8081.exp.direct/--/google",
])
def test_expo_return_urls_are_accepted_only_for_operator_listed_hosts(url):
    hosts = ("192.168.1.5", "localhost", "abc-xyz-8081.exp.direct")
    assert flow.valid_return_url(url, expo_hosts=hosts)
    assert not flow.valid_return_url(url, expo_hosts=("baska-host.example",))
    assert not flow.valid_return_url(url, expo_hosts=())


@pytest.mark.parametrize("url", [
    "https://kotu.example", "javascript:alert(1)", "psikord://x y", "psikord://x\nHost: y", "",
    "psikord://" + "a" * 400,
    "psikord://baska", "psikord://google/ek", "psikord://google?kod=1", "psikord://google#x",
    "exp://kotu.example/--/google",                 # listede olmayan sunucu
    "exp://8.8.8.8:8081/--/google",                 # listede olmayan IP
    "exp://192.168.1.5@kotu.example/--/google",     # kullanıcı bilgisi ile host gizleme
    "exp://192.168.1.5:8081/--/baska",
    "exp://192.168.1.5:8081/--/google?x=1",
    "exps://exp.direct.kotu.example/--/google",
    "exp://abc.exp.direct.evil.com/--/google",
    "exps://evil.exp.direct/--/google",             # exp.direct altında herkes alt alan alabilir: listede yoksa red
])
def test_valid_return_url_rejects(url):
    assert not flow.valid_return_url(url, expo_hosts=("192.168.1.5", "abc-xyz-8081.exp.direct"))


def test_start_returns_state_verifier_challenge_and_lookup_works():
    conn = _conn()
    s = flow.start(conn, "giris", BACK, now=T0)
    assert s["state"] and s["verifier"] and s["challenge"] and s["challenge"] != s["verifier"]
    assert s["istemci_gizli"] and s["istemci_gizli"] not in (s["state"], s["verifier"])
    found = flow.lookup(conn, s["state"], now=T0)
    assert found == {"amac": "giris", "verifier": s["verifier"], "geri_donus": BACK}
    assert flow.lookup(conn, "yok", now=T0) is None


@pytest.mark.parametrize("amac, kwargs", [
    ("sihir", {}),
    ("kayit", {}),
    ("kayit", {"ad_soyad": "A", "rol_talebi": "doktor"}),
    ("kayit", {"ad_soyad": "Ali Veli", "rol_talebi": "admin"}),
    ("bagla", {}),
])
def test_start_validates_inputs(amac, kwargs):
    with pytest.raises(ValueError):
        flow.start(_conn(), amac, BACK, now=T0, **kwargs)


def test_start_rejects_foreign_return_url():
    with pytest.raises(ValueError):
        flow.start(_conn(), "giris", "https://kotu.example", now=T0)


def test_login_unknown_google_account():
    conn = _conn()
    s = flow.start(conn, "giris", BACK, now=T0)
    out = flow.complete(conn, s["state"], IDENT, now=T0)
    assert out == {"geri_donus": BACK, "sonuc": "kayitli_degil", "kod": None}


def test_register_creates_pending_and_audits():
    conn = _conn()
    out = _register(conn)
    assert out["sonuc"] == "kayit_alindi" and out["kod"] is None
    user = find_by_google_sub(conn, "sub-1")
    assert user["durum"] == "bekliyor" and user["rol_talebi"] == "doktor" and user["ad_soyad"] == "Ali Veli"
    assert conn.execute("SELECT count(*) FROM islem_kaydi WHERE islem = 'google_kayit'").fetchone()[0] == 1


def test_register_twice_with_same_sub_does_not_duplicate():
    conn = _conn()
    _register(conn)
    out = _register(conn)
    assert out["sonuc"] == "bekliyor"
    assert conn.execute("SELECT count(*) FROM kullanici WHERE google_sub = 'sub-1'").fetchone()[0] == 1


def test_rejected_user_stays_rejected_on_register_and_login():
    conn = _conn()
    admin_id = _admin(conn)
    _register(conn)
    decide(conn, find_by_google_sub(conn, "sub-1")["id"], admin_id, False)
    assert _register(conn)["sonuc"] == "reddedildi"
    s = flow.start(conn, "giris", BACK, now=T0)
    assert flow.complete(conn, s["state"], IDENT, now=T0)["sonuc"] == "reddedildi"
    assert find_by_google_sub(conn, "sub-1")["durum"] == "reddedildi"


def test_pending_user_login_gets_bekliyor_without_code():
    conn = _conn()
    _register(conn)
    s = flow.start(conn, "giris", BACK, now=T0)
    out = flow.complete(conn, s["state"], IDENT, now=T0)
    assert out["sonuc"] == "bekliyor" and out["kod"] is None


def test_active_user_gets_single_use_code_valid_sixty_seconds():
    conn = _conn()
    admin_id = _admin(conn)
    _register(conn)
    user_id = find_by_google_sub(conn, "sub-1")["id"]
    decide(conn, user_id, admin_id, True, rol="doktor")
    s = flow.start(conn, "giris", BACK, now=T0)
    out = flow.complete(conn, s["state"], IDENT, now=T0)
    assert out["sonuc"] == "tamam" and out["kod"]
    assert flow.redeem(conn, out["kod"], s["istemci_gizli"], now=T0 + timedelta(seconds=59)) == {
        "kullanici": find_by_google_sub(conn, "sub-1"), "amac": "giris"}
    assert flow.redeem(conn, out["kod"], s["istemci_gizli"], now=T0 + timedelta(seconds=10)) is None  # ikinci kullanım

    s2 = flow.start(conn, "giris", BACK, now=T0)
    late = flow.complete(conn, s2["state"], IDENT, now=T0)
    assert flow.redeem(conn, late["kod"], s2["istemci_gizli"], now=T0 + timedelta(seconds=61)) is None
    assert flow.redeem(conn, "uydurma", "gizli", now=T0) is None


def test_redeem_refuses_user_no_longer_active():
    conn = _conn()
    admin_id = _admin(conn)
    _register(conn)
    user_id = find_by_google_sub(conn, "sub-1")["id"]
    decide(conn, user_id, admin_id, True, rol="doktor")
    s = flow.start(conn, "giris", BACK, now=T0)
    out = flow.complete(conn, s["state"], IDENT, now=T0)
    conn.execute("UPDATE kullanici SET durum = 'reddedildi' WHERE id = %s", (user_id,))
    conn.commit()
    assert flow.redeem(conn, out["kod"], s["istemci_gizli"], now=T0) is None


def test_redeem_needs_the_client_secret_that_started_the_flow_and_burns_the_code():
    conn = _conn()
    admin_id = _admin(conn)
    _register(conn)
    decide(conn, find_by_google_sub(conn, "sub-1")["id"], admin_id, True, rol="doktor")
    s = flow.start(conn, "giris", BACK, now=T0)
    other = flow.start(conn, "giris", BACK, now=T0)
    out = flow.complete(conn, s["state"], IDENT, now=T0)
    assert flow.redeem(conn, out["kod"], other["istemci_gizli"], now=T0) is None   # başka akışın gizlisi
    assert flow.redeem(conn, out["kod"], s["istemci_gizli"], now=T0) is None       # kod yanlış denemede yandı
    assert flow.redeem(conn, out["kod"], "", now=T0) is None


def test_state_is_single_use():
    conn = _conn()
    s = flow.start(conn, "giris", BACK, now=T0)
    flow.complete(conn, s["state"], IDENT, now=T0)
    with pytest.raises(ValueError):
        flow.complete(conn, s["state"], IDENT, now=T0)
    assert flow.lookup(conn, s["state"], now=T0) is None


def test_state_expires_after_ten_minutes():
    conn = _conn()
    s = flow.start(conn, "giris", BACK, now=T0)
    assert flow.lookup(conn, s["state"], now=T0 + timedelta(minutes=9, seconds=59)) is not None
    assert flow.lookup(conn, s["state"], now=T0 + timedelta(minutes=10, seconds=1)) is None
    with pytest.raises(ValueError):
        flow.complete(conn, s["state"], IDENT, now=T0 + timedelta(minutes=11))


def _two_users(conn):
    ensure_user(conn, "doktor", "Demo Doktor", "doktor", "x")
    ensure_user(conn, "hemsire", "Demo Hemşire", "hemsire", "x")
    return {r[0]: r[1] for r in conn.execute("SELECT kullanici_adi, id FROM kullanici")}


def test_link_is_deferred_until_redeem_with_session_and_secret():
    conn = _conn()
    ids = _two_users(conn)
    s = flow.start(conn, "bagla", BACK, kullanici_id=ids["doktor"], now=T0)
    out = flow.complete(conn, s["state"], IDENT, now=T0)
    assert out["sonuc"] == "baglanacak" and out["kod"]
    assert find_by_google_sub(conn, "sub-1") is None          # callback'te bağlanmaz
    done = flow.redeem(conn, out["kod"], s["istemci_gizli"], session_user_id=ids["doktor"], now=T0)
    assert done["amac"] == "bagla" and done["kullanici"]["id"] == ids["doktor"]
    assert find_by_google_sub(conn, "sub-1")["id"] == ids["doktor"]
    assert conn.execute("SELECT count(*) FROM islem_kaydi WHERE islem = 'google_baglandi'").fetchone()[0] == 1


@pytest.mark.parametrize("who", ["no_session", "other_user", "wrong_secret"])
def test_link_redeem_refuses_wrong_session_or_secret_and_burns_code(who):
    conn = _conn()
    ids = _two_users(conn)
    s = flow.start(conn, "bagla", BACK, kullanici_id=ids["doktor"], now=T0)
    out = flow.complete(conn, s["state"], IDENT, now=T0)
    secret = "yanlis" if who == "wrong_secret" else s["istemci_gizli"]
    session = {"no_session": None, "other_user": ids["hemsire"], "wrong_secret": ids["doktor"]}[who]
    assert flow.redeem(conn, out["kod"], secret, session_user_id=session, now=T0) is None
    assert find_by_google_sub(conn, "sub-1") is None
    assert flow.redeem(conn, out["kod"], s["istemci_gizli"], session_user_id=ids["doktor"], now=T0) is None


def test_link_conflict_is_reported_at_callback():
    conn = _conn()
    ids = _two_users(conn)
    create_google_user(conn, "ali@gmail.com", "sub-1", "Ali Veli", "doktor")
    s = flow.start(conn, "bagla", BACK, kullanici_id=ids["hemsire"], now=T0)
    out = flow.complete(conn, s["state"], IDENT, now=T0)
    assert out["sonuc"] == "baska_hesapta" and out["kod"] is None


def test_fail_consumes_state_and_returns_return_url():
    conn = _conn()
    s = flow.start(conn, "giris", BACK, now=T0)
    assert flow.fail(conn, s["state"], "iptal", now=T0) == {"geri_donus": BACK, "sonuc": "iptal"}
    assert flow.fail(conn, s["state"], "iptal", now=T0) is None
    assert flow.fail(conn, "yok", "hata", now=T0) is None


def test_register_with_already_active_account_reports_zaten_kayitli_and_issues_no_code():
    conn = _conn()
    admin_id = _admin(conn)
    _register(conn)
    decide(conn, find_by_google_sub(conn, "sub-1")["id"], admin_id, True, rol="doktor")
    conn.commit()
    out = _register(conn)
    assert out["sonuc"] == "zaten_kayitli" and out["kod"] is None


def test_closed_account_google_login_reports_kapali_and_issues_no_code():
    conn = _conn()
    admin_id = _admin(conn)
    _register(conn)
    user_id = find_by_google_sub(conn, "sub-1")["id"]
    decide(conn, user_id, admin_id, True, rol="doktor")
    conn.execute("UPDATE kullanici SET durum = 'kapali' WHERE id = %s", (user_id,))
    conn.commit()
    s = flow.start(conn, "giris", BACK, now=T0)
    out = flow.complete(conn, s["state"], IDENT, now=T0)
    assert out["sonuc"] == "kapali" and out["kod"] is None
