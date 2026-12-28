"""Claude Code (claude -p) üzerinden, mevcut Claude aboneliğiyle soru sorma. Resolve API'sinden bağımsız."""

import base64
import json
import os
import shutil
import subprocess
import tempfile
import time

MODEL = "claude-sonnet-5-5"        # yazılı istek, öneri, plan
GOZ_MODELI = "claude-fable-5-2"    # son bakış: görsel yorum ve son karar; en güçlü model, hem teknik hem sanatsal (kullanıcı, 19 Aralık)
GOZ_YEDEK = "claude-opus-5-5"      # GOZ_MODELI ile yapılamazsa (Otomatik seçimde)
SON_CAGRI = {}                     # son sor() çağrısının ölçümü: {"sn": süreç süresi, "api_sn": Claude'un bildirdiği API süresi, "cikti_jeton", "girdi_jeton", "maliyet"}; başarısızsa boş


class AbonelikHatasi(Exception):
    """Panel kaydında gösterilebilen Claude Code hatası."""


def claude_yolu():
    # Resolve'dan açılan script'in PATH'i kısıtlı: bilinen kurulum yerlerine de bakılır.
    for yol in (os.path.expanduser("~/.local/bin/claude"), "/opt/homebrew/bin/claude", "/usr/local/bin/claude",
                os.path.expanduser("~/.claude/local/claude"), shutil.which("claude")):
        if yol and os.path.isfile(yol) and os.access(yol, os.X_OK):
            return yol
    return None


def temiz_ortam():
    """API anahtarı ve başka oturum değişkenleri aktarılmaz; böylece yalnız abonelik girişi kullanılır."""
    env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "TMPDIR", "SHELL") if os.environ.get(k)}
    env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
    env["LANG"] = "en_US.UTF-8"
    return env


def _iptalli_calistir(komut, girdi, sure, bos, env, iptal):
    """subprocess.run(komut, input=girdi, capture_output=True, timeout=sure) gibi; iptal (threading.Event) kurulunca süreci öldürür ve
    AbonelikHatasi atar. Üst akıl ve Çalışan aynı anda bakarken Üst akıl onaylamazsa Çalışan'ın boşa beklememesi içindir."""
    p = subprocess.Popen(komut, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=bos, env=env)
    son, ilk = time.time() + sure, True
    try:
        while True:
            if iptal.is_set():
                raise AbonelikHatasi("iptal edildi")
            kalan = son - time.time()
            if kalan <= 0:
                raise subprocess.TimeoutExpired(komut, sure)
            try:
                cikti, hata = p.communicate(input=girdi if ilk else None, timeout=min(0.25, kalan))
            except subprocess.TimeoutExpired:
                ilk = False
                continue
            return subprocess.CompletedProcess(komut, p.returncode, cikti, hata)
    finally:
        if p.poll() is None:
            p.kill()
            try:
                p.communicate(timeout=5)
            except Exception:
                pass


def sor(sistem, istem, png=None, sure=120, model=None, caba=None, iptal=None):
    """İsteği (ve varsa kareyi) Claude Code'a verir, yanıt metnini döndürür. iptal (threading.Event) kurulursa çağrı kesilir."""
    global SON_CAGRI
    SON_CAGRI = {}
    yol = claude_yolu()
    if not yol:
        raise AbonelikHatasi("Claude Code bulunamadı. Terminal'de kurulu ve 'claude' ile giriş yapılmış olmalı.")
    icerik = [{"type": "text", "text": istem}]
    if png:
        icerik.insert(0, {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                      "data": base64.b64encode(png).decode("ascii")}})
    girdi = json.dumps({"type": "user", "message": {"role": "user", "content": icerik}}) + "\n"
    # safe-mode, boş araç listesi ve boş klasör: CLAUDE.md, hook, MCP ve dosya erişimi yok.
    komut = [yol, "-p", "--safe-mode", "--tools", "", "--strict-mcp-config", "--setting-sources", "",
             "--no-session-persistence", "--model", model or MODEL, "--system-prompt", sistem,
             "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
    if caba:  # low, medium, high, xhigh, max
        komut += ["--effort", caba]
    env = temiz_ortam()
    t0_ = time.time()
    try:
        with tempfile.TemporaryDirectory() as bos:
            if iptal is None:
                r = subprocess.run(komut, input=girdi.encode("utf-8"), capture_output=True, timeout=sure,
                                   cwd=bos, env=env)
            else:
                r = _iptalli_calistir(komut, girdi.encode("utf-8"), sure, bos, env, iptal)
    except subprocess.TimeoutExpired as exc:
        raise AbonelikHatasi("Claude zamanında yanıt vermedi.") from exc
    except OSError as exc:
        raise AbonelikHatasi(f"Claude Code başlatılamadı ({exc}).") from exc
    sonuc = None
    for satir in r.stdout.decode("utf-8", "replace").splitlines():
        try:
            j = json.loads(satir)
        except ValueError:
            continue
        if isinstance(j, dict) and j.get("type") == "result":
            sonuc = j
    if not sonuc or sonuc.get("is_error") or r.returncode:
        ayrinti = str((sonuc or {}).get("result") or r.stderr.decode("utf-8", "replace")).strip()[:300]
        if "log" in ayrinti.lower() and "in" in ayrinti.lower():
            ayrinti += " · Terminal'de 'claude' yazıp /login ile giriş yap."
        raise AbonelikHatasi(f"Claude Code yanıt veremedi: {ayrinti or 'bilinmeyen hata'}")
    try:  # ölçüm: yalnız kayıt, yanıtı ve davranışı etkilemez
        u_, ms_ = sonuc.get("usage") or {}, sonuc.get("duration_api_ms")
        SON_CAGRI = {"sn": round(time.time() - t0_, 2), "api_sn": round(ms_ / 1000.0, 2) if isinstance(ms_, (int, float)) else None,
                     "cikti_jeton": u_.get("output_tokens"), "girdi_jeton": u_.get("input_tokens"), "maliyet": sonuc.get("total_cost_usd")}
    except Exception:
        SON_CAGRI = {}
    return str(sonuc.get("result") or "").strip()
