import os
import sys
import unittest
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "panel"))
import claude_renk_gelistir as GE


def dunya(P, ten_isaret=-2.0, bayat=False, kat=None):
    """Sahte klip: ayarlar → ölçüler. bayat=True: kare hiç yenilenmez."""
    sabit = {}

    def olc():
        if bayat:
            if not sabit:
                sabit.update(_olc(P, ten_isaret, kat))
            return dict(sabit)
        return _olc(P, ten_isaret, kat)
    return olc


def _olc(P, ten_isaret, kat):
    k = kat or {}
    q50 = k.get("q50", 0.30) + 0.12 * P.get("pozlama", 0.0)
    iqr = k.get("iqr", 0.30) + 0.25 * P.get("kontrast", 0.0)
    return {"q50": q50, "q10": 0.1, "q90": 0.1 + iqr,
            "taban": [k.get("taban", 0.004) + 0.5 * P.get("siyah", 0.0)] * 3, "tavan": [k.get("tavan", 0.95) + 0.5 * P.get("beyaz", 0.0)] * 3,
            "ten_aci": k.get("ten", 135.0) + ten_isaret * P.get("tenk", 0.0), "sat": 0.05 * P.get("doy", 1.0),
            "n": [0.5 + 0.01 * P.get("sicaklik", 0.0), 0.5, 0.5]}


class Gelistir(unittest.TestCase):
    def kos(self, alan, yon, P=None, sabitle=None, **kw):
        P = {} if P is None else P
        yazilan = []
        self.sabitlendi = 0

        def sabitle_fn():
            self.sabitlendi += 1
            return ("tam", (1.0, 1022.0), None)
        s = GE.gelistir(alan, yon, P, dunya(P, **kw), lambda p: yazilan.append(dict(p)), sabitle_fn=sabitle_fn if sabitle is None else sabitle)
        return s, P, yazilan

    def test_isik_karanlik_bandin_icine_girer(self):
        s, P, y = self.kos("isik", "kendi")
        self.assertTrue(s["degisti"])
        self.assertGreaterEqual(_olc(P, -2.0, None)["q50"], 0.42)
        self.assertGreater(P["pozlama"], 0)
        self.assertEqual(self.sabitlendi, 1)        # değişimden sonra Parade bir kez yeniden oturtulur
        self.assertEqual(s["parade"], "tam")

    def test_isik_bandda_ise_dokunmaz(self):
        s, P, y = self.kos("isik", "kendi", {"pozlama": 1.0})
        self.assertFalse(s["degisti"])
        self.assertEqual(P["pozlama"], 1.0)
        self.assertEqual(y, [])
        self.assertEqual(self.sabitlendi, 0)         # değişim yoksa Parade'e dokunulmaz

    def test_kullanici_yonu_tek_adim(self):
        s, P, _ = self.kos("isik", "azalt", {"pozlama": 1.0})
        self.assertAlmostEqual(P["pozlama"], 1.0 - 0.35)

    def test_ters_dogal_yon_ten_iki_yone_de_calisir(self):
        for isaret in (-2.0, 2.0):
            s, P, _ = self.kos("ten", "kendi", ten_isaret=isaret)
            self.assertTrue(s["degisti"], isaret)
            self.assertLess(abs(_olc(P, isaret, None)["ten_aci"] - 123.0), abs(135.0 - 123.0))

    def test_yanlis_yon_denenip_geri_alinir(self):
        # doğal işaret yanlış çıkan ölçü: önce ters denenir, sonuçta ilerleme olur, kalan ayar yönü doğru
        s, P, y = self.kos("ten", "kendi", ten_isaret=2.0)
        self.assertLess(P["tenk"], 0)

    def test_bayat_kare_dogal_yonda_tek_adim_ve_dururum(self):
        s, P, y = self.kos("isik", "kendi", bayat=True)
        self.assertEqual(P["pozlama"], 0.35)
        self.assertIn("ölçülemedi", s["mesaj"])

    def test_oto_eksik_yoksa_dokunmaz(self):
        s, P, y = self.kos("oto", "kendi", {}, kat={"q50": 0.45, "iqr": 0.5, "taban": 0.03, "tavan": 0.95, "ten": 124.0})
        self.assertFalse(s.get("degisti"))
        self.assertEqual(y, [])
        self.assertIn("eksik yok", s["mesaj"])

    def test_oto_birden_cok_eksigi_duzeltir(self):
        kat = {"q50": 0.15, "iqr": 0.25, "ten": 124.0}
        s, P, y = self.kos("oto", "kendi", {}, kat=kat)
        self.assertTrue(s["degisti"])
        o = _olc(P, -2.0, kat)
        self.assertGreater(o["q50"], 0.27)
        self.assertGreater(o["q90"] - o["q10"], 0.371)
        self.assertEqual(self.sabitlendi, 1)
        self.assertNotIn("siyah", P)                  # uçları 11 PARLAKLIK yönetir: P'de siyah/beyaz oynamaz
        self.assertNotIn("beyaz", P)

    def test_doygunluk_yon_istemeden_karar_vermez(self):
        s, P, y = self.kos("doygunluk", "kendi")
        self.assertFalse(s["sonuclar"])
        self.assertIn("seç", s["mesaj"])
        s, P, y = self.kos("doygunluk", "artir", {"doy": 1.0})
        self.assertGreater(P["doy"], 1.0)

    def test_sinirda_durur(self):
        s, P, y = self.kos("isik", "artir", {"pozlama": 2.0})
        self.assertEqual(P["pozlama"], 2.0)
        self.assertFalse(s["degisti"])

    def test_uclar_yalniz_parade_sabitler(self):
        s, P, y = self.kos("uclar", "kendi", {"pozlama": 0.5})
        self.assertEqual(P, {"pozlama": 0.5})
        self.assertEqual(y, [])
        self.assertEqual(self.sabitlendi, 1)
        self.assertTrue(s["degisti"])

    def test_uclar_sabitleme_yoksa_dokunmaz(self):
        s = GE.gelistir("uclar", "kendi", {}, dunya({}), lambda p: None, sabitle_fn=None)
        self.assertFalse(s["degisti"])
        self.assertIn("bağlı değil", s["mesaj"])

    def test_sabitleme_hatasi_ayari_bozmaz(self):
        def boz():
            raise RuntimeError("kare okunamadı")
        s, P, y = self.kos("isik", "kendi", sabitle=boz)
        self.assertTrue(s["degisti"])
        self.assertIn("olmadı", s["parade"])

    def test_olcum_hatasi_ayari_bozmaz(self):
        P = {"pozlama": 0.5}
        s = GE.gelistir("isik", "kendi", P, lambda: None, lambda p: None, sabitle_fn=lambda: ("tam",))
        self.assertEqual(P["pozlama"], 0.5)
        self.assertFalse(s["sonuclar"][0]["adim"])


if __name__ == "__main__":
    unittest.main()
