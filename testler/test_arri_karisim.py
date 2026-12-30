"""ARRI karışımı (kişinin kendi LUT'larından pişirme): LUT'lar sahte, deterministik ve testte üretilir; pakette LUT yok."""
import json
import math
import os
import shutil
import sys
import tempfile
import unittest
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "panel"))
import claude_renk_arri_karisim as AR
import claude_renk_motor as M


def sahte_lut(yol, no, n=5):
    """Yumuşak, doğrusal olmayan n³ LUT ([b][g][r], r en hızlı)."""
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    satir = []
    for b in range(n):
        for g in range(n):
            for r in range(n):
                x = (r / (n - 1), g / (n - 1), b / (n - 1))
                y = [min(1.0, max(0.0, v + 0.1 * math.sin(3 * x[(i + 1) % 3] + no) * (1 - v) * v * 4)) for i, v in enumerate(x)]
                satir.append("%.6f %.6f %.6f" % tuple(y))
    with open(yol, "w", encoding="utf-8") as fh:
        fh.write('TITLE "sahte"\nLUT_3D_SIZE %d\n' % n + "\n".join(satir) + "\n")


class ArriKarisim(unittest.TestCase):
    def setUp(self):
        self.k = tempfile.mkdtemp()
        self.kit = os.path.join(self.k, "kit")
        self.lut = os.path.join(self.k, "LUT")
        os.makedirs(self.kit)
        AR._TARIF.update(mtime=None, veri=None)
        AR._BUL.clear()

    def tearDown(self):
        shutil.rmtree(self.k, ignore_errors=True)

    def tarif_yaz(self, looklar, varsayilan=None):
        d = {"looklar": looklar}
        if varsayilan:
            d["varsayilan"] = varsayilan
        with open(AR.tarif_dosyasi(self.kit), "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        AR._TARIF.update(mtime=None, veri=None)

    def luts(self, nolar, alt="Arri/Rec 709 Luts"):
        for n in nolar:
            sahte_lut(os.path.join(self.lut, alt, "Arri Log C and Standard Blockbuster %02d.cube" % n), n)

    def test_tarif_dosyasi_yoksa_hicbir_sey_olmaz(self):
        self.luts([6, 13, 19])
        self.assertEqual(AR.tarifler(self.kit), {})
        self.assertEqual(AR.varsayilan(self.kit), {})
        self.assertEqual(AR.pisir(self.kit, "Divriği", self.lut, M), (None, False, ""))
        self.assertFalse(os.path.exists(os.path.join(self.kit, AR.PISEN)))

    def test_bozuk_tarif_yok_sayilir(self):
        self.tarif_yaz({"A": {"adim": [["x", "y"]]}, "B": {"adim": []}, "C": "yok"})
        for ad in "ABC":
            self.assertIsNone(AR.tarif(self.kit, ad))

    def test_lut_yoksa_nedenini_soyler_ve_dosya_yazmaz(self):
        self.tarif_yaz({"Divriği": {"adim": [[6, .7], [13, .6], [19, .5]], "ten": None}})
        self.luts([6, 19])
        yol, saf, mesaj = AR.pisir(self.kit, "Divriği", self.lut, M)
        self.assertIsNone(yol)
        self.assertIn("13", mesaj)
        self.assertIn("araç tarifi", mesaj)
        self.assertFalse(os.path.exists(os.path.join(self.kit, AR.PISEN)))

    def test_alt_klasorlerde_bulur_709u_one_alir_claude_klasorunu_atlar(self):
        self.luts([6], "Arri/Rec 709 Luts")
        self.luts([6], "Arri/Rec 2020 Luts")
        self.luts([6], "Claude/gecici")
        bul = AR.ara([self.lut])
        self.assertEqual(sorted(bul), [6])
        self.assertIn("709", bul[6][0])
        self.assertFalse(any("Claude" in y for y in bul[6]))

    def test_saf_karisim_zincir_formulu(self):
        """ten None: yalnız zincir x + güç·(LUT(x) − x), sonda 0–1; elle hesapla karşılaştır."""
        self.tarif_yaz({"Divriği": {"adim": [[6, .7], [13, .6]], "ten": None}})
        self.luts([6, 13])
        yol, saf, mesaj = AR.pisir(self.kit, "Divriği", self.lut, M)
        self.assertTrue(saf)
        self.assertTrue(os.path.exists(yol))
        self.assertIn("06=%70, 13=%60", mesaj)
        f6 = M.cube_fn(AR.ara([self.lut])[6][0])
        f13 = M.cube_fn(AR.ara([self.lut])[13][0])
        pis = M.cube_fn(yol)
        for x in [(0.1, 0.2, 0.3), (0.5, 0.5, 0.5), (0.9, 0.4, 0.2), (0.03, 0.8, 0.6)]:
            a = [v + .7 * (o - v) for v, o in zip(x, f6(*x))]
            a = [v + .6 * (o - v) for v, o in zip(a, f13(*a))]
            beklenen = [min(1.0, max(0.0, v)) for v in a]
            self.assertTrue(all(abs(p - b) < 0.02 for p, b in zip(pis(*x), beklenen)), (x, pis(*x), beklenen))

    def test_sifir_guc_kimlik_ve_cikti_sinirda(self):
        f = AR.look_fn([[6, 0.0]], {6: M.cube_fn(self._tek(6))}, None)
        for x in [(0.2, 0.4, 0.6), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)]:
            self.assertTrue(all(abs(a - b) < 1e-9 for a, b in zip(f(*x), x)))
        g = AR.look_fn([[6, 3.0]], {6: M.cube_fn(self._tek(6))}, 0.85, 0.0, {"o": (40, -40)})
        for x in [(0.2, 0.4, 0.6), (0.9, 0.1, 0.3), (0.5, 0.5, 0.5)]:
            self.assertTrue(all(0.0 <= v <= 1.0 for v in g(*x)))

    def _tek(self, n):
        yol = os.path.join(self.k, "tek_%d.cube" % n)
        sahte_lut(yol, n)
        return yol

    def test_ikinci_kez_ayni_dosya_yeni_tarifte_yeni_dosya(self):
        self.tarif_yaz({"L": {"adim": [[6, .7]], "ten": .85, "golge_teal": 0.0, "renk": {"g": [1.0, -2.0]}}})
        self.luts([6])
        y1, saf, _ = AR.pisir(self.kit, "L", self.lut, M)
        self.assertFalse(saf)
        mt = os.path.getmtime(y1)
        y2, _, m2 = AR.pisir(self.kit, "L", self.lut, M)
        self.assertEqual((y1, mt), (y2, os.path.getmtime(y2)))
        self.assertIn("hazır", m2)
        self.tarif_yaz({"L": {"adim": [[6, .9]], "ten": .85, "golge_teal": 0.0, "renk": {"g": [1.0, -2.0]}}})
        y3, _, _ = AR.pisir(self.kit, "L", self.lut, M)
        self.assertNotEqual(y1, y3)

    def test_bozuk_lut_okunamazsa_dusme_mesaji(self):
        self.tarif_yaz({"L": {"adim": [[6, .7]], "ten": None}})
        yol = os.path.join(self.lut, "Arri", "Arri Log C and Standard Blockbuster 06.cube")
        os.makedirs(os.path.dirname(yol))
        with open(yol, "w") as fh:
            fh.write('LUT_3D_SIZE 0\n')
        y, _, mesaj = AR.pisir(self.kit, "L", self.lut, M)
        self.assertIsNone(y)
        self.assertIn("okunamadı", mesaj)

    def test_varsayilan_oneri(self):
        self.tarif_yaz({}, {"stil": "lseti_divrigi", "guc": 1.2})
        self.assertEqual(AR.varsayilan(self.kit), {"stil": "lseti_divrigi", "guc": 1.2})

    def test_on_lut_ikinci_temizligi_atlar(self):
        """Pişmiş Look Seti kendi temizliğini taşır (lut_temiz): motorun look_temizle'si üstüne bir daha binmez."""
        yol = self._tek(6)
        P = dict(M.VARSAYILAN)
        E = dict(M.NOTR, lut_yol=yol)
        f_normal = M.on_lut(E, P)
        f_temiz = M.on_lut(dict(E, lut_temiz=True), P)
        L = M.cube_fn(yol)
        x = (0.35, 0.3, 0.6)  # mavi gölge: look_temizle bunu geri çeker
        self.assertTrue(all(abs(a - b) < 1e-9 for a, b in zip(f_temiz(*x), L(*x))))
        self.assertNotEqual([round(v, 6) for v in f_normal(*x)], [round(v, 6) for v in f_temiz(*x)])

    def test_repoda_lut_verisi_yok(self):
        """Paket kuralı: bu modül ve repo ARRI .cube dosyası ya da tarif verisi taşımaz."""
        kok = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        for d, _, fl in os.walk(kok):
            if ".git" in d.split(os.sep):
                continue
            for f in fl:
                self.assertFalse(f.lower().endswith(".cube") and "blockbuster" in f.lower(), f)
        self.assertFalse(os.path.exists(os.path.join(kok, "panel", AR.TARIF_DOSYASI)))


if __name__ == "__main__":
    unittest.main()
