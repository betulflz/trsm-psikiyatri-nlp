"""Test sayfalarını elle düzeltmek için yerel ekran (yalnız bu Mac'te, 127.0.0.1).

Solda maskeli sayfa resmi, sağda Qwen 9B'nin metni (temizlenmiş). Düzeltip "Kaydet ve sonraki"
(⌘+Enter) dersiniz. Kayıt: ~/trsm_kaggle_paket/test_duzeltilmis.jsonl (her kayıtta dosyaya yazılır,
kaldığınız yerden devam edersiniz).

  uv run python spikes/modal_ocr/duzeltme_araci.py      # tarayıcı kendiliğinden açılır
"""
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAKET = Path.home() / "trsm_kaggle_paket"
KAYIT = PAKET / "test_duzeltilmis.jsonl"
PORT = 8790


def veriler():
    test = {}
    for satir in (PAKET / "test.jsonl").read_text("utf-8").splitlines():
        r = json.loads(satir)
        test[r["id"]] = r["text"]
    secim = [s for s in (PAKET / "duzeltme_secimi.txt").read_text("utf-8").split() if s in test]
    duzeltilmis = {}
    if KAYIT.exists():
        for satir in KAYIT.read_text("utf-8").splitlines():
            if satir.strip():
                r = json.loads(satir)
                duzeltilmis[r["id"]] = r
    return secim, test, duzeltilmis


SAYFA = """<!doctype html><meta charset="utf-8"><title>Test düzeltme</title>
<style>
body{margin:0;font-family:-apple-system,sans-serif;display:flex;height:100vh}
#sol{flex:1.2;overflow:auto;background:#333;text-align:center}
#sol img{width:100%;cursor:zoom-in} #sol img.buyuk{width:200%;cursor:zoom-out}
#sag{flex:1;display:flex;flex-direction:column;padding:12px;gap:8px}
textarea{flex:1;font:15px/1.5 Menlo,monospace;padding:8px}
.ust{display:flex;justify-content:space-between;align-items:center}
button{font-size:15px;padding:8px 14px;cursor:pointer} .ana{background:#2b6;color:#fff;border:0}
.not{color:#555;font-size:13px}
</style>
<div id="sol"><img id="resim" onclick="this.classList.toggle('buyuk')"></div>
<div id="sag">
 <div class="ust"><b id="durum"></b><span><button onclick="git(-1)">← Önceki</button>
 <button onclick="git(1)">Sonraki →</button></span></div>
 <div class="not">Resimde ne yazıyorsa onu yazın (yorum/düzeltme yok). Okunamayan kelime: [?] —
 kapatılmış alan: dokunmayın. Resme tıklayınca büyür. ⌘+Enter: kaydet ve sonraki.</div>
 <textarea id="metin" spellcheck="false"></textarea>
 <div class="ust"><button onclick="kaydet('okunamaz')">Sayfa okunamıyor / atla</button>
 <button class="ana" onclick="kaydet('tamam')">Kaydet ve sonraki ✓</button></div>
</div>
<script>
let liste=[], i=0;
async function yukle(){ liste=await (await fetch('/liste')).json();
  i=liste.findIndex(x=>!x.durum); if(i<0) i=0; goster(); }
function goster(){ const x=liste[i]; document.getElementById('resim').src='/resim/'+x.id;
  document.getElementById('metin').value=x.metin;
  const biten=liste.filter(y=>y.durum).length;
  document.getElementById('durum').textContent=`${i+1}/${liste.length} — biten ${biten}`+(x.durum?` (${x.durum})`:''); }
function git(d){ i=Math.max(0,Math.min(liste.length-1,i+d)); goster(); }
async function kaydet(durum){ const x=liste[i]; x.metin=document.getElementById('metin').value; x.durum=durum;
  const r=await fetch('/kaydet',{method:'POST',body:JSON.stringify({id:x.id,metin:x.metin,durum})});
  if(!r.ok){alert('Kaydedilemedi!');return;} if(i<liste.length-1) i++; goster(); }
document.addEventListener('keydown',e=>{ if(e.metaKey&&e.key==='Enter'){e.preventDefault();kaydet('tamam');} });
yukle();
</script>"""


class Isleyici(BaseHTTPRequestHandler):
    kilit = threading.Lock()

    def log_message(self, *a):
        pass

    def _gonder(self, kod, govde, tur="application/json"):
        self.send_response(kod)
        self.send_header("Content-Type", tur)
        self.end_headers()
        self.wfile.write(govde)

    def do_GET(self):
        if self.path == "/":
            return self._gonder(200, SAYFA.encode(), "text/html; charset=utf-8")
        if self.path == "/liste":
            secim, test, duz = veriler()
            liste = [{"id": s, "metin": duz[s]["metin"] if s in duz else test[s],
                      "durum": duz.get(s, {}).get("durum")} for s in secim]
            return self._gonder(200, json.dumps(liste, ensure_ascii=False).encode())
        if self.path.startswith("/resim/"):
            sid = self.path.rsplit("/", 1)[-1]
            yol = PAKET / "images" / f"{sid}.jpg"
            if sid.replace("_", "").isalnum() and yol.exists():
                return self._gonder(200, yol.read_bytes(), "image/jpeg")
        self._gonder(404, b"{}")

    def do_POST(self):
        if self.path != "/kaydet":
            return self._gonder(404, b"{}")
        r = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with self.kilit, open(KAYIT, "a", encoding="utf-8") as f:
            f.write(json.dumps({"id": r["id"], "metin": r["metin"], "durum": r["durum"]}, ensure_ascii=False) + "\n")
        self._gonder(200, b"{}")


if __name__ == "__main__":
    sunucu = ThreadingHTTPServer(("127.0.0.1", PORT), Isleyici)
    print(f"Düzeltme ekranı: http://127.0.0.1:{PORT}  (kapatmak için Ctrl+C)")
    threading.Timer(1, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    sunucu.serve_forever()
