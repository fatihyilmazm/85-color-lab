import json
import os
import sys
import tempfile
import unittest
import zipfile
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "panel"))
import claude_renk_geribildirim as GB


def yaz(yol, metin):
    with open(yol, "w", encoding="utf-8") as fh:
        fh.write(metin)


def kit_yap():
    k = tempfile.mkdtemp()
    yaz(os.path.join(k, "a.py"), "x = 1\n")
    yaz(os.path.join(k, "b.py"), "y = 2\n")
    yaz(os.path.join(k, "manifest.json"), json.dumps({"surum": "0.4.0", "dosyalar": {"a.py": GB._ozet(os.path.join(k, "a.py")), "b.py": GB._ozet(os.path.join(k, "b.py"))}}))
    yaz(os.path.join(k, "b.py"), "y = 3  # /Users/biri/gizli\n")      # elle değiştirildi
    os.makedirs(os.path.join(k, "profiller", "85"))
    yaz(os.path.join(k, "profiller", "85", "p.json"), json.dumps({"musteri": "X", "yol": "/Users/biri/film"}))
    yaz(os.path.join(k, "claude_api_key.txt"), "sk-ABCDEFGHIJKLMNOPQRSTUVWX")
    return k


class Rapor(unittest.TestCase):
    def test_varsayilan_rapor_yalniz_not_ve_sayilar(self):
        k = kit_yap()
        GB.kayit_ekle(k, {"tur": "puan", "puan": 4, "neden": "iyi ama /Users/biri/dosya sk-ABCDEFGHIJKLMNOPQRSTUVWX", "P": {"kontrast": 0.2}})
        ozet = {"P": {"kontrast": 0.2, "doy": 1.1, "yol": "/Users/biri/x"}, "stil_id": "abc", "kamera_adi": "Sony", "olcum": {"q50": 0.4}}
        z, liste = GB.rapor_hazirla(k, {"kontrast": 0.0, "doy": 1.0}, ozet, "Not /Users/biri/x", {"ayar": True, "puanlar": True, "profil": False, "kod": False})
        with zipfile.ZipFile(z) as zf:
            adlar = zf.namelist()
            tum = b"".join(zf.read(a) for a in adlar).decode("utf-8")
            ay = json.loads(zf.read("ayarlar.json"))
        self.assertEqual(sorted(adlar), ["NOT.md", "ayarlar.json", "bilgi.json", "puanlar.jsonl"])
        self.assertEqual(ay["varsayilandan_farkli"], {"kontrast": [0.0, 0.2], "doy": [1.0, 1.1]})
        self.assertNotIn("yol", ay["P"])
        self.assertNotIn("/Users/", tum)
        self.assertNotIn("sk-ABCDEFGHIJKLMNOPQRSTUVWX", tum)

    def test_kod_ve_profil_yalniz_isaretlenince(self):
        k = kit_yap()
        z, liste = GB.rapor_hazirla(k, {}, {}, "", {"ayar": False, "puanlar": False, "profil": True, "kod": True})
        with zipfile.ZipFile(z) as zf:
            adlar = zf.namelist()
            tum = b"".join(zf.read(a) for a in adlar).decode("utf-8")
        self.assertIn("degisen_dosyalar/b.py", adlar)
        self.assertNotIn("degisen_dosyalar/a.py", adlar)          # değişmeyen dosya girmez
        self.assertIn("profiller/85/p.json", adlar)
        self.assertNotIn("/Users/", tum)
        self.assertNotIn("api_key", " ".join(adlar))

    def test_puan_defteri_ve_sinir(self):
        k = kit_yap()
        for i in range(GB.PUAN_SINIRI + 20):
            GB.kayit_ekle(k, {"tur": "puan", "puan": 3, "i": i})
        k_ = GB.kayitlari_oku(k)
        self.assertEqual(len(k_), GB.PUAN_SINIRI)
        self.assertEqual(k_[-1]["i"], GB.PUAN_SINIRI + 19)

    def test_sayilari_ayikla_metin_atar(self):
        self.assertEqual(GB.sayilari_ayikla({"a": 1, "b": "yol", "c": [1.23456789, "x"], "d": True}), {"a": 1, "c": [1.2346], "d": True})

    def test_onizleme_ve_bozuk_manifest(self):
        k = tempfile.mkdtemp()
        z, liste = GB.rapor_hazirla(k, {}, None, "merhaba", {"ayar": True, "puanlar": True, "profil": True, "kod": True})
        self.assertIn("NOT.md", GB.onizleme_metni(liste, z))


if __name__ == "__main__":
    unittest.main()
