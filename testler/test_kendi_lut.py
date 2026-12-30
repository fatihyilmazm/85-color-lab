"""Bu bilgisayarın kendi LUT'ları: look LUT'u listelenir, dönüşüm / 1D / panelin kendi dosyaları listelenmez."""
import os
import shutil
import sys
import tempfile
import unittest
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "panel"))
import claude_renk_kendi_lut as K


def yaz(kok, rel, govde='LUT_3D_SIZE 2\n0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n'):
    yol = os.path.join(kok, rel)
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    with open(yol, "w", encoding="utf-8") as fh:
        fh.write(govde)


class KendiLut(unittest.TestCase):
    def setUp(self):
        self.k = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.k, ignore_errors=True)

    def test_donusum_adlari(self):
        for r in ("Arri/Alexa LogC to Rec709.cube", "Sony/SLog3SGamut3.CineToLC-709.cube", "DJI/DJI Air 3S D-Log M to Rec.709 V1_.cube",
                  "Panasonic/VLog_to_V709_forV35_ver100.cube", "Canon/Canon CLog3 to Rec709.cube", "Fujifilm/F-Log_BT.709_33grid_V.1.00.cube",
                  "ACES/ACEScct to Rec709.cube", "HDR/Rec709 to Rec2020 PQ.cube", "Blackmagic Design/Blackmagic Gen 5 Film to Extended Video.cube"):
            self.assertTrue(K.donusum_mu(r), r)

    def test_look_adlari_listede_kalir(self):
        for r in ("Arri/Rec 709 Luts/Arri Log C and Standard Blockbuster 06.cube", "Film Looks/Rec709 Kodak 2383 D60.cube",
                  "Benim/Teal to Orange Look.cube", "Benim/Sinematik Gece.cube", "Cinematic/Kodak Vision3 5219 Rec709.cube"):
            self.assertFalse(K.donusum_mu(r), r)

    def test_tara(self):
        yaz(self.k, "Film Looks/Rec709 Kodak 2383 D60.cube")
        yaz(self.k, "Arri/Rec 709 Luts/Arri Log C and Standard Blockbuster 06.cube")
        yaz(self.k, "Benim/Sinematik Gece.cube")
        yaz(self.k, "Sony/SLog3SGamut3.CineToLC-709.cube")        # dönüşüm
        yaz(self.k, "Benim/Tek Boyut.cube", "LUT_1D_SIZE 4\n0 0 0\n1 1 1\n")  # 1D: listeye girmez
        yaz(self.k, "Claude/look/05_KONTRAST_abc.cube")           # panelin kendi dosyası
        yaz(self.k, "Benim/.gizli.cube")
        yaz(self.k, "Benim/not.txt", "x")
        looklar, donusum = K.tara(self.k)
        adlar = sorted(a for _, a, _ in looklar)
        self.assertEqual(adlar, ["Arri Log C and Standard Blockbuster 06  (Rec 709 Luts)", "Rec709 Kodak 2383 D60  (Film Looks)", "Sinematik Gece  (Benim)"])
        self.assertEqual(donusum, 1)
        self.assertEqual(len({i for i, _, _ in looklar}), 3)
        self.assertEqual(K.tara(self.k), (looklar, donusum))  # kimlikler kararlı: profil/kayıt aynı look'u bulur

    def test_klasor_yoksa_bos(self):
        self.assertEqual(K.tara(os.path.join(self.k, "yok")), ([], 0))
        self.assertEqual(K.tara(None), ([], 0))


if __name__ == "__main__":
    unittest.main()
