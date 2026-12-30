"""Codex giriş algısı: `codex login status`, ~/.codex/auth.json ve elle onay. Sahte codex betikleriyle, ağsız."""
import json
import os
import sys
import tempfile
import time
import unittest
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "panel"))
import claude_renk_codex as CX

ENV = {"PATH": "/usr/bin:/bin"}


def betik(klasor, ad, govde):
    yol = os.path.join(klasor, ad)
    with open(yol, "w") as fh:
        fh.write("#!/bin/bash\n" + govde + "\n")
    os.chmod(yol, 0o755)
    return yol


class CodexGirisTesti(unittest.TestCase):
    def setUp(self):
        self.k = tempfile.mkdtemp()
        self.ev = os.path.join(self.k, "codex_ev")
        os.makedirs(self.ev)
        self._eski = os.environ.get("CODEX_HOME")
        os.environ["CODEX_HOME"] = self.ev
        self.onay = os.path.join(self.k, "onay.txt")
        CX.ONAY_DOSYASI = self.onay
        self.ok = betik(self.k, "ok", "echo 'Logged in using ChatGPT'")
        self.yok = betik(self.k, "yok", "echo 'Not logged in' >&2; exit 1")
        self.yavas = betik(self.k, "yavas", "sleep 6")

    def tearDown(self):
        CX.ONAY_DOSYASI = None
        if self._eski is None:
            os.environ.pop("CODEX_HOME", None)
        else:
            os.environ["CODEX_HOME"] = self._eski

    def test_status_chatgpt_diyorsa_var(self):
        self.assertTrue(CX.chatgpt_giris(self.ok, ENV, 5)[0])

    def test_girissiz_ve_neden(self):
        var, neden = CX.chatgpt_giris(self.yok, ENV, 5)
        self.assertFalse(var)
        self.assertIn("Not logged in", neden)

    def test_status_yanit_vermezse_yok_ve_nedeni_soyler(self):
        t = time.time()
        var, neden = CX.chatgpt_giris(self.yavas, ENV, 1)
        self.assertFalse(var)
        self.assertIn("yanıt vermedi", neden)
        self.assertLess(time.time() - t, 4)

    def test_auth_json_belirteci_status_beklemeden_yeter(self):
        with open(os.path.join(self.ev, "auth.json"), "w") as fh:
            json.dump({"OPENAI_API_KEY": None, "tokens": {"access_token": "x"}}, fh)
        t = time.time()
        self.assertTrue(CX.chatgpt_giris(self.yavas, ENV, 1)[0])
        self.assertLess(time.time() - t, 0.5)

    def test_yalniz_api_anahtari_chatgpt_sayilmaz(self):
        with open(os.path.join(self.ev, "auth.json"), "w") as fh:
            json.dump({"OPENAI_API_KEY": "sk-test", "tokens": None}, fh)
        self.assertFalse(CX.chatgpt_giris(self.yok, ENV, 5)[0])

    def test_elle_onay_yeter(self):
        with open(self.onay, "w") as fh:
            fh.write("onay")
        self.assertTrue(CX.chatgpt_giris(self.yavas, ENV, 1)[0])


if __name__ == "__main__":
    unittest.main()
