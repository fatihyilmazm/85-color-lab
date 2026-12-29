"""Resolve 20 uyumu testi (Resolve'suz; gerçek Resolve 20'de DENENMEDİ). .drx yazımının çalışan Resolve sürümüne göre uyarlanmasını sınar:
21 ve bilinmeyen sürümde çıktı eskisiyle aynı kalır, 20'de başlık, 21'e özgü alanlar, CST sürüm dizesi ve Sis (20.2+) değişir.
Önce bir paket yap, sonra testi onun panel klasörüne çalıştır:
  python3 yap.py --surum 0.0.1
  python3 testler/test_uyum20.py cikti/85_Color_Lab_0.0.1/panel
Gerekli: zstd kitaplığı (Resolve'unki ya da sistemin libzstd'si); yoksa test atlanır."""
import binascii, os, re, shutil, sys, tempfile, unittest

PANEL = os.path.abspath(sys.argv.pop(1)) if len(sys.argv) > 1 else None
if not PANEL:
    sys.exit("kullanım: python3 testler/test_uyum20.py <panel klasörü>")
sys.dont_write_bytecode = True
sys.path.insert(0, PANEL)
import claude_renk_drx as X  # noqa: E402

SABLON = os.path.join(PANEL, "sablon", "Claude_Referans_Temiz.drx")
BASLIK = re.compile(r'<!--DbAppVer="([\d.]+)" DbPrjVer="(\d+)"-->')


def oku(yol):
    with open(yol, encoding="utf-8") as fh:
        return fh.read()


def govdeler(yol):
    metin = oku(yol)
    return [X.coz(X._ac(binascii.unhexlify(h))) for h in re.findall(r"<Body>([0-9a-fA-F]+)</Body>", metin)]


def alt_alanlar(govde, ust):
    """Gövdenin 1. alanındaki `ust` numaralı alanın içindeki alan numaraları."""
    ic = X.coz(X._al(govde, 1))
    return sorted(f for f, _, _ in X.coz(X._al(ic, ust)))


@unittest.skipUnless(X.var(), "zstd kitaplığı yok")
class Uyum(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        X.hedef_ayarla(None)

    def tearDown(self):
        X.hedef_ayarla(None)
        shutil.rmtree(self.d, ignore_errors=True)

    def agac(self, surum, ad):
        X.hedef_ayarla(surum)
        yol = os.path.join(self.d, ad)
        X.agac_kur(SABLON, yol)
        return yol

    def test_surum_okuma(self):
        self.assertEqual(X.hedef_ayarla([20, 0, 0, 49, ""]), (20, 0, 0, 49))
        self.assertEqual(X.hedef_ayarla("21.1.0.17"), (21, 1, 0, 17))
        self.assertIsNone(X.hedef_ayarla(None))
        self.assertIsNone(X.hedef_ayarla("anlamsız"))
        self.assertFalse(X.eski_mi())
        X.hedef_ayarla([20, 3, 2, 9])
        self.assertTrue(X.eski_mi())
        X.hedef_ayarla([21, 0, 0, 1])
        self.assertFalse(X.eski_mi())

    def test_21_ve_bilinmeyende_olduğu_gibi(self):
        """21 ya da bilinmeyen sürümde başlık 21'de kalır, 21'e özgü alan yazılır (eski davranış)."""
        for surum in (None, [21, 1, 0, 17], [21, 0, 4, 5]):
            yol = self.agac(surum, "a.drx")
            self.assertEqual(BASLIK.search(oku(yol)).groups(), ("21.1.0.0017", "17"))
            for g in govdeler(yol):
                self.assertIn(15, alt_alanlar(g, 3))

    def test_20de_baslik_ve_alanlar(self):
        yol = self.agac([20, 0, 0, 49, ""], "b.drx")
        self.assertEqual(BASLIK.search(oku(yol)).groups(), ("20.0.0.0049", "15"))
        g = govdeler(yol)
        self.assertEqual(len(g), 2)
        for govde in g:
            self.assertEqual(alt_alanlar(govde, 3), [1, 2, 3, 4, 5, 6, 7, 8, 9])  # gerçek 20.x kayıtlarındaki kümesi

    def test_20de_agac_ayni(self):
        """Çevrilen kayıtta node'lar ve gövdenin geri kalanı 21 çıktısıyla aynı."""
        a = self.agac([21, 1, 0, 17], "a.drx")
        b = self.agac([20, 3, 2, 9], "b.drx")
        self.assertEqual(X.nodelar(a), X.nodelar(b))
        for ga, gb in zip(govdeler(a), govdeler(b)):
            ia, ib = X.coz(X._al(ga, 1)), X.coz(X._al(gb, 1))
            self.assertEqual([x for x in ia if x[0] != 3], [x for x in ib if x[0] != 3])
            fa = [(f, w, v) for f, w, v in X.coz(X._al(ia, 3)) if f != 15]
            self.assertEqual(fa, X.coz(X._al(ib, 3)))

    def test_20de_yeniden_cevirme_ayni(self):
        yol = self.agac([20, 1, 0, 20], "b.drx")
        metin = oku(yol)
        self.assertEqual(X._metni_eskiye(metin), metin)

    def test_sis_20_2_den_once_eklenmez(self):
        yol = self.agac([21, 1, 0, 17], "a.drx")
        for surum, beklenen in (([20, 0, 0, 49], False), ([20, 1, 1, 7], False), ([20, 2, 0, 1], True), ([21, 1, 0, 17], True), (None, True)):
            X.hedef_ayarla(surum)
            self.assertEqual(X.sis_destek(), beklenen, surum)
            hedef = os.path.join(self.d, "sis.drx")
            sonuc = X.sis_ekle(yol, hedef, 0.5)
            self.assertEqual(sonuc, beklenen, surum)
            self.assertEqual(os.path.exists(hedef), beklenen, surum)
            if os.path.exists(hedef):
                self.assertTrue(X.sis_var(hedef))
                os.remove(hedef)

    def test_cst_surum_dizesi(self):
        beklenen = {(20, 0, 0, 49): "1.3", (20, 1, 1, 7): "1.3", (20, 2, 0, 1): "1.4", (20, 3, 2, 9): "1.4", (21, 1, 0, 17): "1.4"}
        for surum, dize in beklenen.items():
            X.hedef_ayarla(list(surum))
            self.assertEqual(X._cst_surum(), dize, surum)
        X.hedef_ayarla(None)
        self.assertEqual(X._cst_surum(), "1.4")

    def test_degistir_cst_20_1de_1_3_yazar(self):
        kaynak = self.agac([21, 1, 0, 17], "a.drx")
        cst = {"inputColorSpace": "SGAMUT3CINE_COLORSPACE", "inputGamma": "SONY_SLOG3_GAMMA", "outputColorSpace": "DWG_COLORSPACE",
               "outputGamma": "DAV_INTER_OETF_GAMMA", "tmType": "TM_NONE", "gmType": "GM_NONE"}
        for surum, dize in (([20, 1, 1, 7], b"1.3"), ([21, 1, 0, 17], b"1.4")):
            X.hedef_ayarla(surum)
            hedef = os.path.join(self.d, "d.drx")
            X.degistir(kaynak, hedef, {"01 CST IN": {"arac": {"cst": cst}}})
            ham = b"".join(X.yaz([x]) for x in govdeler(hedef)[0])
            self.assertIn(b"colorspacetransformv2", ham)
            i = ham.index(b"resolvefxVersion")
            self.assertIn(dize, ham[i:i + 40], surum)

    def test_uyumlu_yol(self):
        """Sablon .png + .drx çifti 20'de uyumlu kopyaya çevrilir; 21'de, bilinmeyende ve 20'den çıkmış dosyada yol aynen döner."""
        png = os.path.join(self.d, "s.png")
        drx = os.path.join(self.d, "s.drx")
        shutil.copyfile(SABLON, drx)
        with open(png, "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n")
        for surum in (None, [21, 1, 0, 17]):
            X.hedef_ayarla(surum)
            self.assertEqual(X.uyumlu(png), png)
            self.assertEqual(X.uyumlu(drx), drx)
        X.hedef_ayarla([20, 0, 0, 49])
        yeni = X.uyumlu(png)
        self.assertNotEqual(yeni, png)
        self.assertTrue(yeni.endswith("s.png") and os.path.isfile(yeni) and os.path.isfile(yeni[:-4] + ".drx"))
        self.assertEqual(BASLIK.search(oku(yeni[:-4] + ".drx")).groups(), ("20.0.0.0049", "15"))
        for g in govdeler(yeni[:-4] + ".drx"):
            self.assertNotIn(15, alt_alanlar(g, 3))
        self.assertEqual(X.uyumlu(png), yeni)             # aynı dosya için önbellek
        self.assertEqual(X.uyumlu(yeni), yeni)            # çevrilmiş dosyaya dokunulmaz
        self.assertEqual(X.uyumlu(drx), os.path.join(os.path.dirname(yeni), "s.drx"))
        self.assertEqual(X.uyumlu(os.path.join(self.d, "yok.drx")), os.path.join(self.d, "yok.drx"))  # yoksa aynen
        self.assertEqual(X.uyumlu(""), "")

    def test_bozuk_govde_olduğu_gibi_kalir(self):
        X.hedef_ayarla([20, 0, 0, 49])
        bozuk = "<!--DbAppVer=\"21.1.0.0017\" DbPrjVer=\"17\"-->\n<Body>0123abcd</Body>\n"
        self.assertEqual(X._metni_eskiye(bozuk), bozuk.replace('"21.1.0.0017" DbPrjVer="17"', '"20.0.0.0049" DbPrjVer="15"'))


if __name__ == "__main__":
    unittest.main(verbosity=1)
