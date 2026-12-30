"""Güncelleme motoru testi: yerel sahte sunucu ile; sunucu 127.0.0.1'de açılır, internete çıkılmaz.
Önce bir paket yap, sonra testi onun panel klasörüne çalıştır:
  python3 yap.py --surum 0.0.1
  python3 testler/test_guncelle.py cikti/85_Color_Lab_0.0.1/panel"""
import hashlib, http.server, io, json, os, shutil, subprocess, sys, tempfile, threading, time, unittest, zipfile
from unittest import mock

PANEL = os.path.abspath(sys.argv.pop(1)) if len(sys.argv) > 1 else None
if not PANEL:
    sys.exit("kullanım: python3 testler/test_guncelle.py <cikti/.../panel klasörü>  (önce python3 yap.py)")
sys.dont_write_bytecode = True   # içe aktarma paketin panel klasörüne önbellek yazmasın
sys.path.insert(0, PANEL)
import claude_renk_guncelle as G  # noqa: E402


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Sunucu:
    """Sahte güncelleme sunucusu: /guncelleme.json ve /paket.zip. Sayaç: kaç kez zip indirildi.
    /yonlen.json ve /yonlen.zip aynı dosyalara yönlendirir (GitHub Release gibi); /disari.json başka bir http adresine yönlendirir;
    /yavas.zip zip'i damla damla verir."""
    def __init__(self):
        self.bilgi, self.zip, self.zip_sayisi = b"{}", b"", 0
        s = self
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                yon = {"/yonlen.json": "/guncelleme.json", "/yonlen.zip": "/paket.zip", "/disari.json": "http://example.com/g.json"}
                if self.path in yon:
                    self.send_response(302); self.send_header("Location", yon[self.path]); self.send_header("Content-Length", "0")
                    self.end_headers(); return
                if self.path == "/yavas.zip":
                    self.send_response(200); self.send_header("Content-Length", str(len(s.zip))); self.end_headers()
                    try:
                        for i in range(0, len(s.zip), max(1, len(s.zip) // 40)):
                            self.wfile.write(s.zip[i:i + max(1, len(s.zip) // 40)]); self.wfile.flush(); time.sleep(0.1)
                    except OSError:
                        pass
                    return
                if self.path == "/guncelleme.json":
                    veri = s.bilgi
                elif self.path == "/paket.zip":
                    s.zip_sayisi += 1
                    veri = s.zip
                else:
                    self.send_error(404); return
                self.send_response(200); self.send_header("Content-Length", str(len(veri))); self.end_headers(); self.wfile.write(veri)
            def log_message(self, *a): pass
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
    def adres(self, yol="/guncelleme.json"):
        return f"http://127.0.0.1:{self.port}{yol}"
    def yayinla(self, surum, dosyalar, manifest_surum=None, ozet_bozuk=False, ek_manifest=None, on="", zip_yolu="/paket.zip"):
        """on: dosyaların zip içindeki ön eki. "" = kökte; "85_Color_Lab_X/panel/" = kurulum zip'i düzeni (yanında Kur.command vb.)."""
        man = {"surum": manifest_surum or surum, "dosyalar": {k: sha(v) for k, v in dosyalar.items()}}
        man["dosyalar"].update(ek_manifest or {})
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr(on + "manifest.json", json.dumps(man))
            for k, v in dosyalar.items():
                z.writestr(on + k, v)
            if on:
                z.writestr(on.split("/")[0] + "/Kur.command", "#!/bin/bash\n")
                z.writestr(on.split("/")[0] + "/varsayilan/profiller/85/x.json", "{}")
        self.zip = b.getvalue()
        self.bilgi = json.dumps({"surum": surum, "zip": f"http://127.0.0.1:{self.port}{zip_yolu}",
                                 "sha256": "0" * 64 if ozet_bozuk else sha(self.zip)}).encode()


def kit_kur(hedef, adres="", acik=True):
    """Paketin panel klasörünü kit gibi kopyalar (Kur'un yaptığı)."""
    shutil.copytree(PANEL, hedef)
    json.dump({"adres": adres, "acik": acik}, open(os.path.join(hedef, "guncelleme.json"), "w"))
    kisisel = {"kullanici_stiller.json": '{"stiller":["benim"]}', "tercihler.json": '{"zevk":1}', "claude_api_key.txt": "gizli",
               "secim_tercih.json": "{}", "profiller/ajans/musteri.json": '{"p":1}', "projeler/p1.json": "{}"}
    for k, v in kisisel.items():
        os.makedirs(os.path.dirname(os.path.join(hedef, k)), exist_ok=True)
        open(os.path.join(hedef, k), "w").write(v)
    return kisisel


def oku(kit, goreli):
    with open(os.path.join(kit, *goreli.split("/")), "rb") as fh:
        return fh.read()


class Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = Sunucu()

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.kit = os.path.join(self.tmp, "85 Color Lab")
        self.kisisel = kit_kur(self.kit, self.srv.adres())
        self.mevcut = G.kit_manifest(self.kit)["surum"]
        self.srv.zip_sayisi = 0
        # v99.0.0: bir dosya değişti, bir yeni, bir eskisi yok
        self.v2 = {g: oku(self.kit, g) for g in json.load(open(os.path.join(self.kit, "manifest.json")))["dosyalar"]}
        self.v2["claude_renk_yerel.py"] = self.v2["claude_renk_yerel.py"] + b"\n# v99.0.0\n"
        self.v2["claude_renk_yeni.py"] = b"X = 1\n"
        self.eski_kalkan = "claude_renk_openai.py"
        del self.v2[self.eski_kalkan]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def kisisel_ayni(self):
        for k, v in self.kisisel.items():
            self.assertEqual(oku(self.kit, k).decode(), v, k)

    def test_surum_sayilari(self):
        self.assertEqual(G.surum_sayilari("0.1.0-deneme"), (0, 1, 0))
        self.assertGreater(G.surum_sayilari("0.10.0"), G.surum_sayilari("0.9.9"))
        self.assertEqual(G.surum_sayilari("yok"), (0,))

    def test_kapali(self):
        for cfg in ({"adres": "", "acik": True}, {"adres": self.srv.adres(), "acik": False}):
            json.dump(cfg, open(os.path.join(self.kit, "guncelleme.json"), "w"))
            self.assertEqual(G.kontrol(self.kit, zorla=True), "kapali")
        os.remove(os.path.join(self.kit, "guncelleme.json"))
        self.assertEqual(G.kontrol(self.kit, zorla=True), "kapali")
        self.assertEqual(self.srv.zip_sayisi, 0)

    def test_https_zorunlu(self):
        json.dump({"adres": "http://example.com/g.json", "acik": True}, open(os.path.join(self.kit, "guncelleme.json"), "w"))
        with self.assertRaises(G.GuncellemeHatasi):
            G.kontrol(self.kit, zorla=True)

    def test_guncel_ve_geri_surum(self):
        mevcut = G.kit_manifest(self.kit)["surum"]
        for s in (mevcut, "0.0.0"):
            self.srv.yayinla(s, self.v2)
            self.assertEqual(G.kontrol(self.kit, zorla=True), "guncel")
        self.assertEqual(self.srv.zip_sayisi, 0)

    def test_indir_bekle_uygula(self):
        self.srv.yayinla("99.0.0", self.v2)
        self.assertEqual(G.kontrol(self.kit, zorla=True), "hazir:99.0.0")
        self.assertEqual(self.srv.zip_sayisi, 1)
        self.assertNotIn(b"v99.0.0", oku(self.kit, "claude_renk_yerel.py"), "indirme programa dokunmamalı")
        self.assertEqual(G.kontrol(self.kit), "bekle")                       # bekleme süresi dolmadı
        self.assertEqual(G.kontrol(self.kit, zorla=True), "hazir:99.0.0")
        self.assertEqual(self.srv.zip_sayisi, 1, "aynı sürüm ikinci kez indirilmemeli")
        # elle değiştirilmiş program dosyası
        yerel = os.path.join(self.kit, "claude_renk_yontem.py"); eski_yontem = open(yerel, "rb").read()
        open(yerel, "ab").write(b"\n# benim degisikligim\n")
        self.v2["claude_renk_yontem.py"] = eski_yontem + b"\n# resmi 99.0.0\n"
        self.srv.yayinla("99.0.0", self.v2)
        shutil.rmtree(os.path.join(self.kit, ".guncelleme", "hazir")); os.remove(os.path.join(self.kit, ".guncelleme", "hazir.json"))
        self.assertEqual(G.kontrol(self.kit, zorla=True), "hazir:99.0.0")
        n = G.uygula(self.kit)
        self.assertGreater(n, 0)
        self.assertIn(b"# v99.0.0", oku(self.kit, "claude_renk_yerel.py"))
        self.assertTrue(os.path.exists(os.path.join(self.kit, "claude_renk_yeni.py")))
        self.assertFalse(os.path.exists(os.path.join(self.kit, self.eski_kalkan)), "yeni sürümde olmayan program dosyası kalkmalı")
        self.assertEqual(json.load(open(os.path.join(self.kit, "manifest.json")))["surum"], "99.0.0")
        self.assertIn(b"# resmi 99.0.0", oku(self.kit, "claude_renk_yontem.py"))
        yedekler = [os.path.join(k, f) for k, _, fl in os.walk(os.path.join(self.kit, "kullanici_yedek")) for f in fl]
        self.assertEqual([os.path.basename(y) for y in yedekler], ["claude_renk_yontem.py"], "yalnız elle değişen dosya yedeklenir")
        self.assertIn(b"benim degisikligim", open(yedekler[0], "rb").read())
        self.kisisel_ayni()
        self.assertEqual(json.load(open(os.path.join(self.kit, "guncelleme.json")))["adres"], self.srv.adres())
        self.assertEqual(G.uygula(self.kit), 0, "ikinci uygula bir şey yapmamalı")
        self.assertFalse(os.path.exists(os.path.join(self.kit, ".guncelleme", "hazir")))

    def test_kisisel_look_ve_tarif_dosyalari_guncellemeden_sonra_durur(self):
        """30 Aralık: Divriği (ek_looklar.json) ve ARRI tarifi program dosyası değildir; Güncelle ne yazar ne siler, manifest isterse de reddedilir."""
        ozel = {"ek_looklar.json": '[{"id":"x"}]', "ARRI_tarifleri.json": '{"looklar":{}}', "ARRI_karisim/Divrigi_ab.cube": "LUT_3D_SIZE 2",
                "panel_gunlugu.txt": "günlük", "renk_koru_kapali.txt": ""}
        for k, v in ozel.items():
            os.makedirs(os.path.dirname(os.path.join(self.kit, k)), exist_ok=True)
            open(os.path.join(self.kit, k), "w", encoding="utf-8").write(v)
        self.srv.yayinla("99.0.0", self.v2)
        self.assertEqual(G.kontrol(self.kit, zorla=True), "hazir:99.0.0")
        self.assertGreater(G.uygula(self.kit), 0)
        for k, v in ozel.items():
            self.assertEqual(oku(self.kit, k).decode(), v, k)
        for k in ("ek_looklar.json", "ARRI_tarifleri.json", "ARRI_karisim/Divrigi_ab.cube", "panel_gunlugu.txt"):
            with self.assertRaises(G.GuncellemeHatasi):
                G.guvenli_yol(self.kit, k)

    def test_bozuk_ozet(self):
        self.srv.yayinla("99.0.0", self.v2, ozet_bozuk=True)
        with self.assertRaises(G.GuncellemeHatasi):
            G.kontrol(self.kit, zorla=True)
        self.assertFalse(os.path.exists(os.path.join(self.kit, ".guncelleme", "hazir.json")))
        self.assertEqual(G.uygula(self.kit), 0)

    def test_surum_uyusmazligi(self):
        self.srv.yayinla("99.0.0", self.v2, manifest_surum="9.9.9")
        with self.assertRaises(G.GuncellemeHatasi):
            G.kontrol(self.kit, zorla=True)

    def test_tehlikeli_yollar(self):
        kotu = ["../evil.py", "/etc/evil.py", "tercihler.json", "claude_api_key.txt", "profiller/x.py", "kullanici_yedek/x.py",
                "evil.json", "alt/evil.json", "manifest.json", "evil.sh", "a/../../b.py", "a\\b.py", ".guncelleme/x.py", "guncelleme.json"]
        for yol in kotu:
            self.srv.yayinla("99.0.0", self.v2, ek_manifest={yol: sha(b"x")})
            # zip'te bu yol bulunmasa bile manifest'teki yol denetlenmeli
            with self.assertRaises(G.GuncellemeHatasi, msg=yol):
                G.kontrol(self.kit, zorla=True)
            self.assertFalse(os.path.exists(os.path.join(self.kit, ".guncelleme", "hazir.json")), yol)
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.kit), "evil.py")))
        self.kisisel_ayni()

    def test_uygulama_yarida_kesilirse_geri_alinir(self):
        self.srv.yayinla("99.0.0", self.v2)
        G.kontrol(self.kit, zorla=True)
        once = {g: oku(self.kit, g) for g in json.load(open(os.path.join(self.kit, "manifest.json")))["dosyalar"]}
        gercek = shutil.copyfile; sayac = {"n": 0}
        def bozuk(src, dst, *a, **k):
            if str(dst).endswith(".yeni"):
                sayac["n"] += 1
                if sayac["n"] == 2:
                    raise OSError("disk dolu")
            return gercek(src, dst, *a, **k)
        with mock.patch.object(G.shutil, "copyfile", bozuk):
            self.assertEqual(G.uygula(self.kit), 0)
        for g, v in once.items():
            self.assertEqual(oku(self.kit, g), v, g)
        self.assertFalse(os.path.exists(os.path.join(self.kit, "claude_renk_yeni.py")))
        self.assertEqual(json.load(open(os.path.join(self.kit, "manifest.json")))["surum"], self.mevcut)
        self.assertIn("uygulanamadı", open(os.path.join(self.kit, "guncelleme_kaydi.txt"), encoding="utf-8").read())
        self.assertFalse(any(f.endswith(".yeni") for _, _, fl in os.walk(self.kit) for f in fl), "yarım dosya kalmamalı")
        self.kisisel_ayni()

    def test_hazir_dosya_bozulmussa_uygulanmaz(self):
        self.srv.yayinla("99.0.0", self.v2)
        G.kontrol(self.kit, zorla=True)
        open(os.path.join(self.kit, ".guncelleme", "hazir", "claude_renk_yerel.py"), "ab").write(b"#bozuk")
        once = oku(self.kit, "claude_renk_yerel.py")
        self.assertEqual(G.uygula(self.kit), 0)
        self.assertEqual(oku(self.kit, "claude_renk_yerel.py"), once)

    def test_arka_plan_hatasi_paneli_dusurmez(self):
        json.dump({"adres": "http://127.0.0.1:1/g.json", "acik": True}, open(os.path.join(self.kit, "guncelleme.json"), "w"))
        G.arka_kontrol(self.kit, zorla=True).join(20)
        self.assertIn("olmadı", open(os.path.join(self.kit, "guncelleme_kaydi.txt"), encoding="utf-8").read())

    def test_kurulum_zipi_guncelleme_olarak_kullanilir(self):
        """Release'e konan tek zip (85_Color_Lab_X/panel/...) hem kurulum hem güncelleme zip'idir."""
        self.srv.yayinla("99.0.0", self.v2, on="85_Color_Lab_99.0.0/panel/")
        self.assertEqual(G.kontrol(self.kit, zorla=True), "hazir:99.0.0")
        self.assertGreater(G.uygula(self.kit), 0)
        self.assertIn(b"# v99.0.0", oku(self.kit, "claude_renk_yerel.py"))
        self.assertEqual(G.kit_manifest(self.kit)["surum"], "99.0.0")
        self.assertFalse(os.path.exists(os.path.join(self.kit, "Kur.command")), "panel dışındaki dosyalar kite girmemeli")
        self.assertFalse(os.path.exists(os.path.join(self.kit, "varsayilan")))
        self.kisisel_ayni()

    def test_zipte_manifest_yoksa_ya_da_iki_taneyse_reddedilir(self):
        for on in ("a/b/panel/", "panel/"):
            self.srv.yayinla("99.0.0", self.v2, on=on)
            with self.assertRaises(G.GuncellemeHatasi, msg=on):
                G.kontrol(self.kit, zorla=True)
        self.assertEqual(G._zip_koku(["x/panel/manifest.json", "x/Kur.command"]), "x/panel/")
        with self.assertRaises(G.GuncellemeHatasi):
            G._zip_koku(["x/panel/manifest.json", "y/panel/manifest.json"])

    def test_yonlendirme_izlenir(self):
        """GitHub 'releases/latest/download/...' adresi başka adrese yönlendirir: duyuru ve zip yönlendirmeyle de gelmeli."""
        json.dump({"adres": self.srv.adres("/yonlen.json"), "acik": True}, open(os.path.join(self.kit, "guncelleme.json"), "w"))
        self.srv.yayinla("99.0.0", self.v2, zip_yolu="/yonlen.zip")
        self.assertEqual(G.kontrol(self.kit, zorla=True), "hazir:99.0.0")

    def test_guvensiz_adrese_yonlendirme_reddedilir(self):
        json.dump({"adres": self.srv.adres("/disari.json"), "acik": True}, open(os.path.join(self.kit, "guncelleme.json"), "w"))
        with self.assertRaises(G.GuncellemeHatasi):
            G.kontrol(self.kit, zorla=True)

    def test_acilista_hemen_guncelle(self):
        """hizli_kontrol: yeni sürüm varsa 'hazir', hemen uygulanabilir; kısa süre içinde ikinci kez sormaz."""
        self.srv.yayinla("99.0.0", self.v2)
        self.assertEqual(G.hizli_kontrol(self.kit), "hazir")
        self.assertEqual(G.HAZIR[0], "99.0.0")
        self.assertGreater(G.uygula(self.kit), 0)
        self.assertEqual(G.HAZIR[0], "")
        self.assertEqual(G.kit_manifest(self.kit)["surum"], "99.0.0")
        self.srv.yayinla("99.1.0", self.v2)
        self.assertEqual(G.hizli_kontrol(self.kit), "yok", "az önce bakıldı: açılışı her seferinde bekletmemeli")
        self.assertEqual(self.srv.zip_sayisi, 1)

    def test_acilis_bakisi_hata_verirse_paneli_dusurmez(self):
        json.dump({"adres": "http://127.0.0.1:1/g.json", "acik": True}, open(os.path.join(self.kit, "guncelleme.json"), "w"))
        self.assertEqual(G.hizli_kontrol(self.kit), "olmadi")
        json.dump({"adres": "", "acik": True}, open(os.path.join(self.kit, "guncelleme.json"), "w"))
        self.assertEqual(G.hizli_kontrol(self.kit), "yok")

    def test_yavas_indirme_sure_sinirinda_kesilir(self):
        self.srv.yayinla("99.0.0", self.v2)
        with self.assertRaises(G.GuncellemeHatasi):
            G._zip_indir(self.srv.adres("/yavas.zip"), os.path.join(self.tmp, "y.zip"), sure=0.5)
        G._zip_indir(self.srv.adres("/paket.zip"), os.path.join(self.tmp, "y.zip"), sure=20)
        self.assertEqual(sha(open(os.path.join(self.tmp, "y.zip"), "rb").read()), sha(self.srv.zip))

    def test_dugme_cumleleri(self):
        """simdi(): paneldeki Güncelle düğmesinin gösterdiği cümle; hata fırlatmaz."""
        self.srv.yayinla(self.mevcut, self.v2)
        self.assertIn("Güncel", G.simdi(self.kit))
        self.srv.yayinla("99.0.0", self.v2)
        self.assertIn("99.0.0 indirildi", G.simdi(self.kit))
        self.assertNotIn(b"v99.0.0", oku(self.kit, "claude_renk_yerel.py"), "düğme program dosyalarına dokunmaz; açılışta kurulur")
        json.dump({"adres": "http://127.0.0.1:1/g.json", "acik": True}, open(os.path.join(self.kit, "guncelleme.json"), "w"))
        self.assertIn("olmadı", G.simdi(self.kit))
        json.dump({"adres": self.srv.adres(), "acik": False}, open(os.path.join(self.kit, "guncelleme.json"), "w"))
        self.assertIn("kapalı", G.simdi(self.kit))
        json.dump({"adres": "", "acik": True}, open(os.path.join(self.kit, "guncelleme.json"), "w"))
        self.assertIn("adresi ayarlı değil", G.simdi(self.kit))

    def test_surekli_bakis_yeni_surumu_bulur(self):
        """Panel açıkken çıkan sürüm: sürekli arka plan bakışı indirir, HAZIR'a yazar (panel buradan haber verir)."""
        self.srv.yayinla(self.mevcut, self.v2)
        with mock.patch.object(G, "KONTROL_ARASI", 0):
            t = G.arka_kontrol(self.kit, True, True, 0.2)
            self.assertIs(G.arka_kontrol(self.kit, True, True, 0.2), t, "aynı anda tek sürekli bakış")
            time.sleep(0.5)
            self.assertEqual(G.HAZIR[0], "")
            self.srv.yayinla("99.0.0", self.v2)
            for _ in range(100):
                if G.HAZIR[0]:
                    break
                time.sleep(0.1)
            self.assertEqual(G.HAZIR[0], "99.0.0")
            shutil.rmtree(self.kit)   # kit kalkınca bakış durur
            t.join(10)
            self.assertFalse(t.is_alive())
        G.HAZIR[0] = ""

    def test_sarmalayici_acilista_kurar(self):
        """Gerçek sarmalayıcı (Claude_Renk_Paneli.py) ayrı süreçte: yeni sürümü açılışta kurar, gövdeyi YENİ dosyadan çalıştırır,
        gövdeye not bırakır. Gövde yerine küçük bir dosya konur (Resolve yok)."""
        ev = os.path.join(self.tmp, "ev")
        kit = os.path.join(ev, "Library", "Application Support", "85 Color Lab")
        os.makedirs(os.path.dirname(kit))
        shutil.move(self.kit, kit)
        govde = (b"import json, os\nopen(os.path.join(_k, 'govde_calisti.txt'), 'w').write(json.dumps("
                 b"{'not': _guncelleme_notu, 'surum': 'v99', 'motor': _g.__file__, 'surekli': _g.arka_kontrol(_k, False, True).name}))\n")
        self.v2["Claude_Renk_Paneli_govde.py"] = govde
        self.srv.yayinla("99.0.0", self.v2, on="85_Color_Lab_99.0.0/panel/")
        r = subprocess.run([sys.executable, "-B", os.path.join(kit, "Claude_Renk_Paneli.py")], env=dict(os.environ, HOME=ev),
                           capture_output=True, text=True, timeout=120)
        hata = open(os.path.join(kit, "hata.txt"), encoding="utf-8").read()
        self.assertEqual(r.returncode, 0, r.stderr + hata)
        self.assertNotIn("Traceback", hata)
        sonuc = json.load(open(os.path.join(kit, "govde_calisti.txt")))
        self.assertEqual(sonuc["not"], f"85 Color Lab güncellendi: {self.mevcut} → 99.0.0.")
        self.assertEqual(G.kit_manifest(kit)["surum"], "99.0.0")
        self.assertEqual(sonuc["surekli"], "85cl-guncelle-surekli")
        for k, v in self.kisisel.items():
            self.assertEqual(oku(kit, k).decode(), v, k)
        # ikinci açılış: yeni sürüm yok, not boş, hata yok
        r = subprocess.run([sys.executable, "-B", os.path.join(kit, "Claude_Renk_Paneli.py")], env=dict(os.environ, HOME=ev),
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.load(open(os.path.join(kit, "govde_calisti.txt")))["not"], "")

    def test_manifest_paketle_uyumlu(self):
        man = json.load(open(os.path.join(PANEL, "manifest.json")))
        for g, o in man["dosyalar"].items():
            G.guvenli_yol(PANEL, g)
            self.assertEqual(G._ozet(os.path.join(PANEL, *g.split("/"))), o, g)

    def test_sertifikasiz_python_sistem_dosyasiyla_dogrular(self):
        """python.org Python'u Mac'te kök sertifikasız gelir: Güncelle [SSL: CERTIFICATE_VERIFY_FAILED] veriyordu. Yedek yol doğrulamayı KAPATMAZ,
        başka bir sertifika dosyasıyla yapar: dosya sunucuyu tanıyorsa geçer, tanımıyorsa yine hata verir."""
        import http.server as hs, ssl as ssl_, urllib.error
        d = tempfile.mkdtemp()
        try:
            cert, key = os.path.join(d, "c.pem"), os.path.join(d, "k.pem")
            r = subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert, "-days", "2", "-subj", "/CN=127.0.0.1",
                                "-addext", "subjectAltName=IP:127.0.0.1"], capture_output=True)
            if r.returncode:
                self.skipTest("openssl yok")

            class H(hs.BaseHTTPRequestHandler):
                def do_GET(self):
                    b = b'{"surum": "9.9.9"}'
                    self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

                def log_message(self, *a): pass
            sv = hs.HTTPServer(("127.0.0.1", 0), H)
            c = ssl_.SSLContext(ssl_.PROTOCOL_TLS_SERVER); c.load_cert_chain(cert, key)
            sv.socket = c.wrap_socket(sv.socket, server_side=True)
            threading.Thread(target=sv.serve_forever, daemon=True).start()
            url = f"https://127.0.0.1:{sv.server_address[1]}/g.json"
            with mock.patch.dict(sys.modules, {"certifi": None}):
                # 1) yedek dosya sunucuyu tanımıyor: doğrulama hâlâ açık, hata sürer
                G._YEDEK.update(acici=None, kullan=False)
                with mock.patch.object(G, "SERTIFIKA_ADAYLARI", [os.devnull]):
                    with self.assertRaises(urllib.error.URLError) as e:
                        G._json_al(url, 5)
                    self.assertTrue(G._sertifika_hatasi(e.exception))
                # 2) yedek dosya sunucuyu tanıyor: geçer ve bu oturumda hatırlanır
                G._YEDEK.update(acici=None, kullan=False)
                with mock.patch.object(G, "SERTIFIKA_ADAYLARI", [cert]):
                    self.assertEqual(G._json_al(url, 5), {"surum": "9.9.9"})
                    self.assertTrue(G._YEDEK["kullan"])
                    self.assertEqual(G._json_al(url, 5), {"surum": "9.9.9"})
            sv.shutdown()
        finally:
            G._YEDEK.update(acici=None, kullan=False)
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
