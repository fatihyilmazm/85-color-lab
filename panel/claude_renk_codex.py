"""Codex CLI (codex exec) üzerinden, ChatGPT aboneliğiyle soru sorma. Resolve API'sinden bağımsız."""

import json
import os
import shutil
import subprocess
import tempfile

import claude_renk_abonelik as AB


class CodexHatasi(Exception):
    """Panel kaydında gösterilebilen Codex hatası."""


def codex_yolu():
    for yol in ("/Applications/Codex.app/Contents/Resources/codex-cli/bin/codex",
                "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex",
                os.path.expanduser("~/.local/bin/codex"), "/opt/homebrew/bin/codex", "/usr/local/bin/codex",
                shutil.which("codex")):
        if yol and os.path.isfile(yol) and os.access(yol, os.X_OK):
            return yol
    return None


ONAY_DOSYASI = None  # panel, KIT içindeki "codex_giris_onay.txt" yolunu verir: kişi bağlama penceresinde "Zaten giriş yaptım" dediyse giriş var sayılır


def _auth_json_chatgpt():
    """~/.codex/auth.json içinde ChatGPT girişinin belirteçleri var mı? Yalnız varlığına bakılır, içerik okunup başka yere yazılmaz."""
    yol = os.path.join(os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"), "auth.json")
    try:
        with open(yol, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return False
    if not isinstance(d, dict):
        return False
    t = d.get("tokens")
    if isinstance(t, dict) and (t.get("access_token") or t.get("id_token") or t.get("refresh_token")):
        return True
    return str(d.get("auth_mode") or "").lower() in ("chatgpt", "chatgptauthtokens", "chatgpt_auth_tokens")


def chatgpt_giris(yol, env, sure=15):
    """ChatGPT hesabıyla Codex girişi var mı? (var, neden). Önce yerel kanıtlar (hızlı): ~/.codex/auth.json'daki ChatGPT belirteçleri ya da kişinin
    elle onayı; yoksa `codex login status`. (30 Aralık: yalnız `login status` sayılıyordu; Resolve'un ortamında yanıt gecikince "giriş yok"
    çıkıyor, bağlama penceresi girişten sonra da tekrar tekrar açılıyordu.)"""
    if _auth_json_chatgpt():
        return True, ""
    if ONAY_DOSYASI and os.path.isfile(ONAY_DOSYASI):
        return True, ""
    try:
        c = subprocess.run([yol, "login", "status"], capture_output=True, timeout=sure, env=env)
        cikti = (c.stdout or b"") + (c.stderr or b"")
        if b"ChatGPT" in cikti:
            return True, ""
        return False, "durum: " + cikti.decode("utf-8", "replace").strip()[:120]
    except subprocess.TimeoutExpired:
        return False, f"'codex login status' {sure} sn içinde yanıt vermedi"
    except OSError as exc:
        return False, f"'codex login status' çalışmadı ({exc})"


def modeller():
    """Codex'in kendi model listesi: [(kimlik, ad)]. Codex uygulamasının önbelleğinden (~/.codex/models_cache.json) okunur,
    böylece liste hesabın gördüğüyle aynı kalır; yalnız Codex'te listelenen ve kare görebilen modeller. Önbellek yoksa boş."""
    try:
        with open(os.path.expanduser("~/.codex/models_cache.json"), encoding="utf-8") as fh:
            liste = json.load(fh).get("models") or []
        liste = sorted((m for m in liste if m.get("visibility") == "list" and "image" in (m.get("input_modalities") or [])
                        and m.get("slug")), key=lambda m: m.get("priority", 999))
        return [(m["slug"], m.get("display_name") or m["slug"]) for m in liste]
    except (OSError, ValueError, AttributeError, TypeError):
        return []


# Panel yalnız metin yanıtı ister: komut, eklenti, tarayıcı ve bilgisayar araçları kapalı.
KAPALI = ("shell_tool", "unified_exec", "plugins", "apps", "computer_use", "browser_use", "browser_use_external",
          "in_app_browser", "hooks", "memories", "multi_agent", "image_generation")


def sor(sistem, istem, png=None, sure=150, model=None, caba=None):
    """İsteği (ve varsa kareyi) Codex'e verir, yanıt metnini döndürür. model verilmezse Codex kendi varsayılanını kullanır."""
    yol = codex_yolu()
    if not yol:
        raise CodexHatasi("Codex bulunamadı. Codex ya da ChatGPT uygulaması kurulu olmalı.")
    env = AB.temiz_ortam()  # OPENAI_API_KEY aktarılmaz
    try:
        giris, neden = chatgpt_giris(yol, env, 30)
        if not giris:
            raise CodexHatasi("Codex'te ChatGPT aboneliğiyle giriş yapılmamış. Codex uygulamasında ChatGPT ile giriş yap." + (f" ({neden})" if neden else ""))
        with tempfile.TemporaryDirectory() as bos:
            yanit = os.path.join(bos, "yanit.txt")
            # ignore-user-config: config.toml'daki başka sağlayıcı (ör. Ollama) yerine ChatGPT aboneliği kullanılır.
            komut = [yol, "exec", "--ignore-user-config", "--ignore-rules", "--ephemeral", "--skip-git-repo-check",
                     "-s", "read-only", "--color", "never", "-c", 'approval_policy="never"', "-o", yanit]
            for ozellik in KAPALI:
                komut += ["--disable", ozellik]
            if model:
                komut += ["-m", model]
            if caba:  # low, medium, high, xhigh, max
                komut += ["-c", f'model_reasoning_effort="{caba}"']
            if png:
                kare = os.path.join(bos, "kare.png")
                with open(kare, "wb") as fh:
                    fh.write(png)
                komut += ["-i", kare]
            r = subprocess.run(komut + ["-"], input=(sistem + "\n\n" + istem).encode("utf-8"), capture_output=True,
                               timeout=sure, cwd=bos, env=env)
            metin = ""
            if os.path.exists(yanit):
                with open(yanit, encoding="utf-8") as fh:
                    metin = fh.read()
    except subprocess.TimeoutExpired as exc:
        raise CodexHatasi("Codex zamanında yanıt vermedi.") from exc
    except OSError as exc:
        raise CodexHatasi(f"Codex başlatılamadı ({exc}).") from exc
    if r.returncode or not metin.strip():
        satirlar = r.stderr.decode("utf-8", "replace").strip().splitlines()
        hata = next((s for s in reversed(satirlar) if s.startswith("ERROR")), satirlar[-1] if satirlar else "")
        raise CodexHatasi(f"Codex yanıt veremedi: {hata[:300] or 'bilinmeyen hata'}")
    return metin
