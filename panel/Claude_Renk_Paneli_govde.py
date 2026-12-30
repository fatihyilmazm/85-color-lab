"""85 Color Lab Paneli (eski adı Claude Renk) — DaVinci Resolve (Workspace › Scripts › Claude_Renk).

- Kamerayı tanır, CST'yi kurar (01 CST IN / 04 DRT), bilgisini gösterir. DJI D-Log M için DJI LUT'unu kendisi bulur.
- Stil seçtirir (filmler, türler, film stokları, mimari paket, kendi stillerin), kaydırıcılarla ayarlatır.
- Yazı kutusu: Yerel yorumlayıcı, Claude API, ChatGPT API, Claude ve Codex aboneliği.
- Ten ve gökyüzü koruması.
- Sahne eşleştirme: seçili klibi mevcut ağaçta, toplu seçimleri timeline kopyasında temiz ağaçla eşle (CDL).
- Kendi stilini kaydet; stilleri Gallery'ye kur (Apply Grade → 9 node'luk ağaç gelir).
- Claude köprüsü: 'komutlar/' klasöründeki işleri uygular, 'kareler/'e kare gönderir.
"""
import array
import copy
import base64
import datetime
import glob
import hashlib
import html
import json
import math
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time

KIT = os.path.expanduser("~/Library/Application Support/85 Color Lab")
sys.path.insert(0, KIT)
import importlib  # noqa: E402
import claude_renk_motor as M  # noqa: E402
import claude_renk_komut as K  # noqa: E402
import claude_renk_look_seti as LS  # noqa: E402
import claude_renk_kendi_lut as KLU  # noqa: E402  (bu bilgisayardaki Rec.709 look LUT'ları stil olarak)
import claude_renk_arri_karisim as AR  # noqa: E402  (kişinin KENDİ ARRI LUT'larından karışım; pakette LUT yok)
import claude_renk_yerel as Y  # noqa: E402
# Resolve aynı Python'u açık tutar: panel her açılışta motorun ve yorumlayıcının en yeni sürümünü yüklesin
M = importlib.reload(M)
K = importlib.reload(K)
Y = importlib.reload(Y)
import claude_renk_openai as O  # noqa: E402
import claude_renk_drx as X  # noqa: E402
X = importlib.reload(X)
import claude_renk_yontem as YT  # noqa: E402  (çalışma tarzı profilleri)
import claude_renk_katman as KT  # noqa: E402  (Grup / Timeline tarzı: paylaşılan look katmanı)
YT = importlib.reload(YT)
O = importlib.reload(O)
import claude_renk_abonelik as AB  # noqa: E402
AB = importlib.reload(AB)
import claude_renk_codex as CX  # noqa: E402
CX = importlib.reload(CX)
CX.ONAY_DOSYASI = os.path.join(KIT, "codex_giris_onay.txt")  # "Zaten giriş yaptım" onayı (bağlama penceresi)
import claude_renk_goz as GZ  # noqa: E402
import claude_renk_uretici as UR  # noqa: E402
GZ = importlib.reload(GZ)
import claude_renk_referans as RF  # noqa: E402
RF = importlib.reload(RF)
import claude_renk_secim as SC  # noqa: E402
SC = importlib.reload(SC)
import claude_renk_ogren as OG  # noqa: E402  (Öğren: panelin bıraktığı hal ile kullanıcının düzeltmesi)
import claude_renk_ders as DR  # noqa: E402  (Öğren: düzeltmenin nedeni; aynı ve benzer klibe yorumlayarak uygulama)
DR = importlib.reload(DR)
OG = importlib.reload(OG)
import claude_renk_yerel_zeka as YZ  # noqa: E402  (LM Studio: yerel model + ders defteri)
YZ = importlib.reload(YZ)
import claude_renk_scope as SCP  # noqa: E402  (panelin kendi Parade/Waveform/Vectorscope çizimi: yapay zekâ gözüne grafik)
SCP = importlib.reload(SCP)
try:  # referans look kararları (23 Aralık): modül kitte yoksa panel eskisi gibi açılır, yeni kararlar sessizce devre dışı kalır
    import claude_renk_referans_look as RL  # noqa: E402
    RL = importlib.reload(RL)
except Exception:
    RL = None


def lut_koku():
    if sys.platform == "darwin":
        return "/Library/Application Support/Blackmagic Design/DaVinci Resolve/LUT"
    if sys.platform.startswith("win"):
        return os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "Blackmagic Design", "DaVinci Resolve", "Support", "LUT")
    return "/opt/resolve/LUT"


def util_klasoru():
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility")
    if sys.platform.startswith("win"):
        return os.path.join(os.environ.get("APPDATA", ""), "Blackmagic Design", "DaVinci Resolve", "Support", "Fusion", "Scripts", "Utility")
    return os.path.expanduser("~/.local/share/DaVinciResolve/Fusion/Scripts/Utility")


CL = os.path.join(lut_koku(), "Claude")
SABLON = os.path.join(KIT, "sablon")
REF_SABLON = "Claude_Referans_Temiz"
# Grup/Timeline tarzı kilidi (20 Aralık gece): gerçek Resolve'da ortak look .drx ile bu grafiklere yazılamadı. Kodu denemek için kit klasörüne boş `katman_acik.txt` koy.
KATMAN_ACIK = os.path.exists(os.path.join(KIT, "katman_acik.txt"))
REF_KORUMA = "Claude/Parade/Referans_Koruma_1_1022.cube"
KOMUT = os.path.join(KIT, "komutlar")
KARE = os.path.join(KIT, "kareler")
KSTIL = os.path.join(KIT, "kullanici_stiller.json")
PROFIL = os.path.join(KIT, "profiller")    # ajans/müşteri renkleri: profiller/<ajans>/<müşteri>.json
REFKART = os.path.join(KIT, "referanslar")  # yüklenen referansların renk kartları
TERCIH = os.path.join(KIT, "tercihler.json")  # öğrenilen zevk: bütün modlarda kullanılır
HAFIZA = os.path.join(KIT, "projeler")
PAYLAS = os.path.join(KIT, "paylasim")
YEDEK = os.path.join(KIT, "yedekler")      # her uygulamadan önce klibin grade'i (Geri al)
BELGE = os.path.join(KIT, "belgeler")      # senaryo, yönetmen notu, başka yapay zekâdan renk tarifi
PLAN = os.path.join(KIT, "planlar")        # sahne sahne renk planı (JSON)
RAPOR = os.path.join(KIT, "raporlar")      # proje raporu (HTML → yazdır → PDF)
for d in (CL, SABLON, KOMUT, KARE, HAFIZA, os.path.join(PAYLAS, "gelen"), YEDEK, BELGE, PLAN, RAPOR, PROFIL, REFKART):
    os.makedirs(d, exist_ok=True)

T = M.tablo_yukle(os.path.join(KIT, "stiller_tablo.json"))
K_DLOGM = len(T["kameralar"])
K_REC709 = K_DLOGM + 1
K_EK0 = K_REC709 + 1      # kamera_ek.json'daki ek kameralar buradan başlar
KAMERALAR = [k[1] for k in T["kameralar"]] + ["DJI D-Log M (DJI LUT)", "Rec709 (donusum yok)"]


def ek_yukle():
    """kit kökündeki kamera_ek.json (Resolve'da ölçülmüş ek kamera logları). Yok ya da bozuksa hiçbir şey eklenmez, ek kamera olmaz."""
    yol = os.path.join(KIT, "kamera_ek.json")
    if not os.path.exists(yol):
        return []
    try:
        with open(yol, encoding="utf-8") as fh:
            return M.ek_dogrula(json.load(fh), KAMERALAR)
    except Exception as e:
        print(f"kamera_ek.json yok sayıldı: {e}", file=sys.stderr)
        return []


EK = ek_yukle()
if EK:
    M.ek_ekle(T, EK, K_EK0)
    KAMERALAR += [s["ad"] for s in EK]


def log_kamera(k):
    """Log çeviren kamera mı (tablodaki 15 + kamera_ek.json'dakiler); D-Log M ve Rec.709 değil."""
    return k < K_DLOGM or K_EK0 <= k < len(KAMERALAR)


def mfy_stilleri():
    """MFY Special: ticari bir Blockbuster LUT paketinden karışımlar (85 Color Lab/MFY_Special.json; pakette yok)."""
    yol = os.path.join(KIT, "MFY_Special.json")
    if not os.path.exists(yol):
        return []
    out = []
    for e in json.load(open(yol, encoding="utf-8")).get("stiller", []):
        lut = os.path.join(KIT, e["lut"])
        if not os.path.exists(lut):
            lut = os.path.join(lut_koku(), "Arri", e["lut"])
        if not os.path.exists(lut):
            continue
        E = dict(M.NOTR)
        E.update(id=e["id"], ad=e["ad"], kategori="MFY Special", kaynak=e.get("kaynak", ""), tarif=e.get("tarif", ""),
                 etiket=e["ad"], notlar="", lut_yol=lut)
        out.append(E)
    return out


MFY_KATEGORI = ["Tekli", "Altın Saat", "Romantik Pastel", "Dönem Nostalji", "Belgesel Doğal", "Drama", "Sert Aksiyon",
                "Gece Gerilim", "Serin Gökyüzü", "Canlı Reklam", "85 Look Seti"]
MFY_KATLAR = ["MFY Special"] + ["MFY · " + k for k in MFY_KATEGORI]
RENK_KATLAR = ["Renk · " + r for r in UR.RENKLER]


def mfy_kutuphane_oku():
    """MFY_Kutuphane.json: ARRI look'larının tekli ve karışım kütüphanesi (araç değerleriyle birlikte)."""
    try:
        with open(os.path.join(KIT, "MFY_Kutuphane.json"), encoding="utf-8") as fh:
            return json.load(fh)["stiller"]
    except (OSError, ValueError, KeyError):
        return []


def mfy_kutuphane():
    out = []
    for e in mfy_kutuphane_oku():
        lut = os.path.join(KIT, e["lut"])
        if not os.path.exists(lut):
            continue
        E = dict(M.NOTR)
        E.update(id=e["id"], ad=e["ad"], kategori=e["kategori"], kaynak=e.get("kaynak", ""), tarif=e.get("tarif", ""),
                 etiket=e["ad"], notlar="", lut_yol=lut, kutuphane=True)
        out.append(E)
    return out


def ek_looklar():
    """Kişisel look katmanı: KIT/ek_looklar.json = [{"id", "ad", "tarif", "deger"}] (deger: 3 × 141 sayı, 85 Look Seti ile aynı biçim). Dosya program
    dosyası değildir: Güncelle'nin yazdığı ya da sildiği listede yoktur, o yüzden güncellemeden sonra da durur (30 Aralık: "güncelleye basınca güncellensin").
    Kimliği 85 Look Seti'ndekiyle çakışan ya da biçimi bozuk kayıt atlanır."""
    try:
        with open(os.path.join(KIT, "ek_looklar.json"), encoding="utf-8") as fh:
            L = json.load(fh)
    except (OSError, ValueError):
        return []
    var, out = {e["id"] for e in LS.STILLER}, []
    for e in L if isinstance(L, list) else []:
        try:
            if (isinstance(e["id"], str) and isinstance(e["ad"], str) and e["id"] not in var and len(e["deger"]) == 3
                    and all(len(v) == 141 for v in e["deger"])):
                out.append(e)
                var.add(e["id"])
        except (KeyError, TypeError):
            continue
    return out


def look_seti():
    """85 Look Seti (paket): .cube dosyası yok; look, panelin araç değerleriyle kurulur (claude_renk_look_seti.py). Kişisel ek looklar (ek_looklar.json) aynı yoldan."""
    out = []
    for e in list(LS.STILLER) + ek_looklar():
        E = dict(M.NOTR)
        E.update(id=e["id"], ad=e["ad"], kategori=LS.KATEGORI, kaynak="85 Look Seti", tarif=e.get("tarif", ""), etiket=e["ad"],
                 notlar="", lut_yol=os.path.join(KIT, "Look Seti", LS.anahtar(e)), kutuphane=True)  # yol yalnız anahtar: dosya yok
        out.append(E)
    return out


KENDI_LUT_OZET = {"look": 0, "donusum": 0}


def kendi_lutlar():
    """Bu bilgisayardaki (Resolve LUT klasörü ve alt klasörleri) Rec.709 look LUT'ları: 'Bu Mac'in LUT'ları' kategorisinde seçilir.
    Panel onları kamera dönüşümünden sonra uygular; log → Rec.709 gibi dönüşüm LUT'ları listeye girmez."""
    out = []
    try:
        looklar, donusum = KLU.tara(lut_koku())
    except Exception:
        return out
    KENDI_LUT_OZET.update(look=len(looklar), donusum=donusum)
    for id_, ad, yol in looklar:
        E = dict(M.NOTR)
        E.update(id=id_, ad=ad, kategori=KLU.KATEGORI, kaynak="bu bilgisayar", tarif="", etiket=ad, notlar="", lut_yol=yol,
                 kutuphane=True, kendi_lut=True)  # kutuphane: galeriye ve yapay zekâ istemlerine yüzlerce LUT basılmaz
        out.append(E)
    return out


def stilleri_yukle():
    # kütüphane en sonda: diğer stillerin sıra numaraları değişmez
    S = mfy_stilleri() + [dict(e) for e in T["stiller"]] + mfy_kutuphane() + look_seti() + kendi_lutlar()
    by = {e["id"]: e for e in S}
    for t in UR.hazir(KIT) + UR.oku(KIT):
        E = UR.stil(t, by, "Ürettiklerim")
        if E:
            S.append(E)
            by[E["id"]] = E
    for e in UR.dp(KIT):     # film / görüntü yönetmeni tarifleri
        S.append(e)
        by[e["id"]] = e
    if os.path.exists(KSTIL):
        for u in json.load(open(KSTIL, encoding="utf-8")).get("stiller", []):
            base = by.get(u.get("temel"))
            if not base:
                continue
            e = dict(base)
            if u.get("karistir") in by and u.get("t"):
                e = M.karistir(e, by[u["karistir"]], float(u["t"]))
            e.update(id=u["id"], ad=u["ad"], kategori="Kendi Stillerim", tarif=u.get("tarif", ""), kaynak="kendi", P=u.get("P", {}))
            S.insert(0, e)
    return S


STILLER = stilleri_yukle()

try:
    resolve  # noqa: F821  (Resolve'un Scripts menüsü verir)
except NameError:
    import DaVinciResolveScript as dvr
    resolve = dvr.scriptapp("Resolve")


def baglanti_engeli():
    """Resolve'un script kapısını (TCP) 127.0.0.1'de tutan başka programın adı. Resolve o kapıyı yine de açar ama script'ler
    Resolve yerine o programa bağlanır ve resolve None gelir (14 Aralık: Ollama, 49153)."""
    try:
        s = subprocess.run(["/usr/sbin/lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fcn"], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return ""
    ad, resolve_kapi, yerel = "", set(), {}
    for x in s.splitlines():
        if x[:1] == "c":
            ad = x[1:]
        elif x[:1] == "n":
            adres, _, kapi = x[1:].rpartition(":")
            if ad.startswith(("Resolve", "fuscript")):
                resolve_kapi.add(kapi)
            elif adres in ("127.0.0.1", "[::1]"):
                yerel[kapi] = ad
    return next((a for k, a in yerel.items() if k in resolve_kapi), "")


if resolve is None:
    _e = baglanti_engeli()
    _m = (f"85 Color Lab, Resolve'a bağlanamadı. Resolve'un script bağlantısını {_e} tutuyor. {_e} programından çık, sonra paneli yeniden aç."
          if _e else "85 Color Lab, Resolve'a bağlanamadı. Resolve'u kapatıp yeniden aç, sonra paneli tekrar dene.")
    try:
        subprocess.Popen(["osascript", "-e", "on run a", "-e", 'display dialog (item 1 of a) with title "85 Color Lab" buttons {"Tamam"} default button 1', "-e", "end run", _m])
    except OSError:
        pass
    raise RuntimeError(_m)
try:  # Resolve sürümü (29 Aralık): 20.x için .drx biçimi, Sis (20.2+) ve CST sürüm dizesi uyarlanır. 21+ ya da bilinmiyorsa hiçbir şey değişmez.
    RESOLVE_SURUM_HAM = resolve.GetVersion()
    RESOLVE_SURUM = X.hedef_ayarla(RESOLVE_SURUM_HAM)
except Exception:
    RESOLVE_SURUM_HAM = None
    RESOLVE_SURUM = X.hedef_ayarla(None)
SIS_DESTEK = X.sis_destek()
fu = resolve.Fusion()
ui = fu.UIManager
try:
    disp = bmd.UIDispatcher(ui)  # noqa: F821
except NameError:
    import DaVinciResolveScript as dvr
    disp = dvr.UIDispatcher(ui)


# ------------------------------------------------------------------ yardımcılar

def guvenli(s):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", K.ascii_tr(s)).strip("_")[:40] or "klip"


def ctx():
    proj = resolve.GetProjectManager().GetCurrentProject()
    tl = proj.GetCurrentTimeline() if proj else None
    return proj, tl


def klip_adi(item):
    mpi = item.GetMediaPoolItem() if item else None
    return (mpi.GetClipProperty("File Name") if mpi else None) or (item.GetName() if item else "")


# Fotoğraf desteği (24 Aralık): tek kareli, ekran-referanslı (sRGB/Rec.709) görüntü; log değildir. PNG/GIF/EXR/DPX burada YOK: grafik sayılır.
FOTO_UZANTI = (".jpg", ".jpeg", ".heic", ".heif", ".tif", ".tiff", ".webp", ".bmp", ".dng", ".cr2", ".cr3", ".arw", ".nef", ".raf", ".orf", ".rw2")


def foto_yolu(yol):
    """Dosya uzantısı fotoğraf mı."""
    return os.path.splitext(yol or "")[1].lower() in FOTO_UZANTI


def foto_mu(item):
    """Klip tek kareli bir fotoğraf mı: uzantı fotoğraf, Resolve türü 'Still' (ya da 'Video' ama tek kare). Numaralı TIFF/DPX dizisi (çok kare) fotoğraf değildir."""
    try:
        mpi = item.GetMediaPoolItem() if item else None
        if not mpi or not foto_yolu(mpi.GetClipProperty("File Path")):
            return False
        tur = str(mpi.GetClipProperty("Type") or "").lower()
        if tur.startswith("still"):
            return True
        if "video" in tur:
            return int(float(str(mpi.GetClipProperty("Frames") or "0").split()[0])) <= 1
        return True
    except Exception:
        return False


def kamera_tahmin(item):
    """(KAMERALAR indeksi ya da None, neden)"""
    _TAHMIN_NOTU = " (tahmin: dosyada profil yazmıyor; yanlışsa Kamera kutusundan seç)"
    mpi = item.GetMediaPoolItem() if item else None
    if not mpi:
        return None, "medya bilgisi yok"
    yol = mpi.GetClipProperty("File Path") or ""
    ad = os.path.basename(yol).upper()
    bit = str(mpi.GetClipProperty("Bit Depth") or "")
    if foto_mu(item):  # fotoğraf log değildir: üretici ipucu (Sony, Canon, Apple...) 16-bit TIFF ve RAW fotoğrafa CST bindirmesin
        return K_REC709, "Fotoğraf: sRGB/Rec.709 sayıldı, CST yok"
    xml = os.path.splitext(yol)[0] + "M01.XML"
    if os.path.exists(xml):
        t = open(xml, encoding="utf-8", errors="ignore").read().lower()
        if "s-log3" in t:
            return (0 if "cine" in t else 1), "Sony XML: S-Log3"
        return K_REC709, "Sony XML: log degil"
    if ad.endswith(".R3D"):
        return 5, "RED RAW"
    if ad.endswith(".BRAW"):
        return 6, "Blackmagic RAW"
    if re.match(r"^C\d{4}\.MP4$", ad):
        return 0, "Sony dosya adi (XML yok)" + _TAHMIN_NOTU
    if ad.startswith("DJI_"):
        model = DJI_MODELLERI.get(dji_model(item), "DJI")
        return (K_DLOGM, f"{model}, 10-bit: D-Log M" + _TAHMIN_NOTU) if bit.startswith("10") else (K_REC709, f"{model}, 8-bit: Rec.709")
    if re.match(r"^(GX|GH|GOPR|GP)\d+", ad):
        return K_REC709, "GoPro, Rec.709 sayıldı" + _TAHMIN_NOTU
    if bit.startswith("8"):
        return K_REC709, "8-bit"
    return kamera_verisiz(item)


def kamera_verisiz(item):
    """Kamera verisi olmayan klip (stok, indirilmiş, başka yerden gelen): metadata'da üretici ipucu varsa o, yoksa Rec.709 ve CST yok
    (19 Aralık, kullanıcı: kamera datası olmayan stok görüntüler CST olmadan renklensin). Eskiden None dönerdi: kamera kutusu önceki
    klibin seçiminde (çoğu zaman DJI D-Log M) takılı kalır, toplu iş de klibi atlardı."""
    try:
        md = meta(item)
    except Exception:
        md = {}
    if md.get("kamera_ipucu") is not None:
        return md["kamera_ipucu"], "metadata: " + md.get("uretici", "")
    return K_REC709, "kamera verisi yok (stok): Rec.709 sayıldı, CST yok"


def kamera_hafiza(kameralar, it):
    """Proje hafızasındaki kamera seçimi (geçerli indeks) ya da None. D-Log M yalnız DJI klibinde anlamlıdır: adında DJI geçmeyen ve
    modeli okunamayan klipte görünüyorsa, o klip açıkken kamera kutusunda takılı kalmış seçimdir (stok, bileşik klip); yok sayılır,
    kamera yeniden tanınır."""
    ad = klip_adi(it)
    k = (kameralar or {}).get(ad)
    if type(k) is not int or not 0 <= k < len(KAMERALAR):
        return None
    if k == K_DLOGM and "DJI" not in ad.upper() and not dji_model(it):
        return None
    return k


DJI_MODELLERI = {"air3s": "DJI Air 3S", "air3": "DJI Air 3", "mini5pro": "DJI Mini 5 Pro",
                  "mini4pro": "DJI Mini 4 Pro", "pocket3": "DJI Osmo Pocket 3", "action6": "DJI Osmo Action 6",
                  "action5pro": "DJI Osmo Action 5 Pro", "action4": "DJI Osmo Action 4", "avata2": "DJI Avata 2",
                  "osmo360": "DJI Osmo 360", "mavic4pro": "DJI Mavic 4 Pro", "mavic3": "DJI Mavic 3"}
# DJI'nin sitesinden indirilen resmi LUT'lar md5 ile karşılaştırıldı (19 Aralık 2026): bu modellerin resmi D-Log M → Rec.709 dosyası, değerdeki
# modelin dosyasıyla BAYT BAYT AYNI (Air 3S dosyası "Mavic 3 Pro, D-Log M, 2023-03-24"). Kendi adlı dosyaları klasörde yoksa aynı dosya kullanılır, uyarı çıkmaz.
DJI_AYNI = {"air3": "air3s", "mini4pro": "air3s", "mavic3": "air3s", "pocket3": "air3s", "avata2": "air3s", "osmo360": "air3s",
            "action4": "air3s", "action5pro": "air3s", "mavic4pro": "mini5pro"}
# Listede olmayan (tanınmayan) modelde sırayla bunlardan biri kullanılır ve "yaklaşık" uyarısı yazılır.
DJI_AILE = {}
DJI_ORTAK = ("air3s", "mavic3", "mini5pro", "action6")
_DJI_NOT = {}
_DJI_MEDYA = {}
_DJI = {}
# Paket DJI'nin LUT dosyasını taşımaz. Resmî dosya klasörde yoksa, paketle gelen araç değerlerinden (LUT_araclar.json) aynı dönüşüm
# bir kez .cube olarak yazılır (KIT/DJI_yerlesik): bu üç dosya bütün tanınan modelleri kapsar (DJI_AYNI), başka model yaklaşık kalır.
DJI_YERLESIK = {"air3s": "DJI Air 3S D-Log M to Rec.709 V1_.cube",
                "mini5pro": "DJI Mini 5 Pro D-Log M to Rec.709 LUT.cube",
                "action6": "DJI OSMO Action 6 D-LogM to Rec.709 LUT-11.17.cube"}


def yerlesik_ad(ad):
    return ad[:-5] + " (yerlesik).cube"


def dji_model_anahtari(metin):
    temiz = re.sub(r"[^a-z0-9]", "", str(metin).lower())
    return next((model for model in DJI_MODELLERI if model in temiz), None)


def dji_model(item):
    mpi = item.GetMediaPoolItem() if item else None
    if not mpi:
        return None
    yol = mpi.GetClipProperty("File Path") or ""
    if yolu_bilinen := _DJI_MEDYA.get(yol):
        return yolu_bilinen
    md = mpi.GetMetadata() or {}
    model = dji_model_anahtari(" ".join(str(md.get(k) or "") for k in ("Camera Model", "Camera Type")))
    if not model and os.path.splitext(yol)[1].lower() in (".mp4", ".mov"):
        try:
            son = os.path.getsize(yol)
            with open(yol, "rb") as dosya:
                while dosya.tell() + 8 <= son:
                    bas = dosya.tell()
                    baslik = dosya.read(8)
                    boyut, tur = int.from_bytes(baslik[:4], "big"), baslik[4:]
                    if boyut == 1:
                        boyut = int.from_bytes(dosya.read(8), "big")
                    elif boyut == 0:
                        boyut = son - bas
                    if boyut < dosya.tell() - bas or bas + boyut > son or not boyut:
                        break
                    if tur == b"moov":
                        veri = dosya.read(min(bas + boyut - dosya.tell(), 8 * 1024 * 1024))
                        isimler = re.findall(rb"(?i)DJI[ _-]*(?:Osmo[ _-]*)?(?:Air[ _-]*3s?|Mini[ _-]*[45][ _-]*Pro|Pocket[ _-]*3|Action[ _-]*(?:4|5[ _-]*Pro|6)|Avata[ _-]*2|360|Mavic[ _-]*(?:3|4[ _-]*Pro))", veri)
                        model = next((m for ad in isimler if (m := dji_model_anahtari(ad.decode("ascii")))), None)
                        break
                    dosya.seek(bas + boyut)
        except OSError:
            pass
    if model and yol:
        _DJI_MEDYA[yol] = model
    return model


def dji_lut(item=None):
    if item is None:
        _, tl = ctx()
        item = tl.GetCurrentVideoItem() if tl else None
    model = dji_model(item)
    if model in _DJI:
        return _DJI[model]
    adaylar = {}
    for kok in (os.path.join(lut_koku(), "DJI"), KIT, lut_koku()):
        for root, dirs, files in os.walk(kok):
            dirs[:] = sorted(d for d in dirs if d.lower() not in
                             ("kaynak", "testler", "veri", "mock", "test", "tests", "klipler", "yedekler", "dji_yerlesik"))
            for f in sorted(files):
                n = f.lower()
                if "fake" in n or "sahte" in n or "test" in n:
                    continue
                if n.endswith(".cube") and re.search(r"d.?log.?m", n) and ("709" in n or "rec" in n):
                    anahtar = dji_model_anahtari(f) or f.lower()
                    adaylar.setdefault(anahtar, os.path.join(root, f))
        if model in adaylar:
            _DJI[model] = adaylar[model]
            return adaylar[model]
    bulunan = dji_lut_yedek(model, adaylar)
    _DJI[model] = bulunan
    return bulunan


def dji_yerlesik(anahtar):
    """Paketle gelen araç değerlerinden o modelin D-Log M → Rec.709 dönüşümünü .cube olarak yazar (bir kez); yolu döner, olmazsa None.
    Dosya Resolve'un LUT klasörüne (LUT/Claude/DJI_yerlesik) yazılır: eski LUT'lu ağaçta node'a SetLUT ile konur ve Resolve kendi LUT
    klasörü dışındaki dosyayı node'a koymayabilir (30 Aralık: Resolve 20 beta'da KIT içindeki dosya konamadı). Orası yazılamazsa KIT'e."""
    ad = DJI_YERLESIK.get(anahtar)
    if not ad:
        return None
    lut_araclari(None)  # kayıtları yükler
    k_ = DURUM["lut_arac"].get(yerlesik_ad(ad))
    if not k_:
        return None
    hata = None
    for kok in (CL, KIT):
        yol = os.path.join(kok, "DJI_yerlesik", yerlesik_ad(ad))
        if os.path.exists(yol):
            return yol
        try:
            os.makedirs(os.path.dirname(yol), exist_ok=True)
            gecici = yol + ".yeni"
            M.yaz_3d(gecici, M.arac_fn(M.dji_araclari(k_["deger"])), 33, "85 Color Lab yerlesik: " + ad[:-5])
            os.replace(gecici, yol)
            try:
                ctx()[0].RefreshLUTList()  # Resolve yeni dosyayı tanısın
            except Exception:
                pass
            return yol
        except Exception as e:
            hata = e
    try:
        log(f"DJI yerleşik dönüşüm yazılamadı: {hata}")
    except Exception:
        pass
    return None


def dji_lut_yedek(model, adaylar):
    """Modelin kendi adlı LUT'u klasörde yoksa: resmî LUT'u başka bir modelin dosyasıyla aynıysa (DJI_AYNI) o dosya; dosya hiç yoksa paketle gelen
    değerlerden yazılan eşdeğeri (DJI_YERLESIK); tanınmayan modelde en yakını (LUT'lar modelden modele ayrışır: gri eksende en çok ≈%3, renkte daha
    fazla) ve günlüğe ve kamera bilgisine "yaklaşık" notu yazılır; hiçbiri yoksa None."""
    if DJI_AYNI.get(model) in adaylar:  # resmî LUT zaten bu dosya: yaklaşık değil, uyarı yok
        return adaylar[DJI_AYNI[model]]
    ana = DJI_AYNI.get(model, model)
    if ana in DJI_YERLESIK and (yol := dji_yerlesik(ana)):  # modelin resmî LUT'unun paketle gelen karşılığı: yaklaşık değil
        try:
            log("DJI D-Log M: resmî LUT dosyası klasörde yok, paketle gelen eşdeğer değerler kullanılıyor.")
        except Exception:
            pass
        return yol
    for anahtar in (*DJI_AILE.get(model, ()), *DJI_ORTAK, *sorted(adaylar)):
        if anahtar in adaylar:
            ad = DJI_MODELLERI.get(model) or "DJI (model okunamadı)"
            kaynak = DJI_MODELLERI.get(anahtar) or os.path.basename(adaylar[anahtar])
            _DJI_NOT[model] = f"{ad}: kendi D-Log M LUT'u klasörde yok, {kaynak} LUT'u kullanılıyor (yaklaşık; kendi LUT'unu LUT/DJI klasörüne koyup paneli yeniden aç)"
            try:
                log(_DJI_NOT[model])
            except Exception:
                pass
            return adaylar[anahtar]
    for anahtar in (*DJI_AILE.get(model, ()), *DJI_ORTAK):  # hiç LUT dosyası yok, model tanınmıyor: en yakın yerleşik dönüşüm
        if anahtar in DJI_YERLESIK and (yol := dji_yerlesik(anahtar)):
            ad = DJI_MODELLERI.get(model) or "DJI (model okunamadı)"
            kaynak = DJI_MODELLERI.get(anahtar) or anahtar
            _DJI_NOT[model] = f"{ad}: DJI'nin D-Log M LUT'u bu Mac'te yok, {kaynak} dönüşümünün paketle gelen değerleri kullanılıyor (yaklaşık; kendi LUT'unu LUT/DJI klasörüne koyup paneli yeniden aç)"
            try:
                log(_DJI_NOT[model])
            except Exception:
                pass
            return yol
    return None


def dji_lut_notu(item=None):
    """Yedek LUT kullanılıyorsa açıklama, yoksa None."""
    if item is None:
        _, tl = ctx()
        item = tl.GetCurrentVideoItem() if tl else None
    dji_lut(item)
    return _DJI_NOT.get(dji_model(item))


def resimli_stilller(klasor, onek=""):
    """Resolve görseli açar ve yanındaki DRX'ten renk ağacını okur."""
    eslesmeler = []
    for png in glob.glob(os.path.join(klasor, onek + "*.png")):
        drx = os.path.splitext(png)[0] + ".drx"
        try:
            if os.path.getsize(drx) > 0:
                with open(png, "rb") as fh:
                    if fh.read(8) == b"\x89PNG\r\n\x1a\n":
                        eslesmeler.append((os.path.getmtime(png), png))
        except OSError:
            continue
    return [png for _, png in sorted(eslesmeler)]


def sablon_yolu():
    stilller = resimli_stilller(SABLON, "Claude_9node")
    return stilller[-1] if stilller else None


GALERI_KOK = os.path.expanduser("~/Movies/.gallery")


def galeri_klasorleri():
    """Açık projenin Galeri still klasörleri (GALERI_KOK/<kimlik>; içindeki Info.txt'te "Project Name: <ad>" yazar). Bulunamazsa boş liste."""
    try:
        ad = ctx()[0].GetName()
        bul = []
        for k in os.listdir(GALERI_KOK):
            yol = os.path.join(GALERI_KOK, k)
            try:
                if f"Project Name: {ad}" in open(os.path.join(yol, "Info.txt"), encoding="utf-8", errors="replace").read().splitlines():
                    bul.append(yol)
            except OSError:
                continue
        return bul
    except Exception:
        return []


def galeri_dpx_liste():
    """Açık projenin Galeri klasörlerindeki .dpx dosya yolları (küme)."""
    sonuc = set()
    for k in galeri_klasorleri():
        try:
            sonuc.update(os.path.join(k, f) for f in os.listdir(k) if f.endswith(".dpx"))
        except OSError:
            pass
    return sonuc


def galeri_dpx_sil(once):
    """tl.GrabStill() her seferinde ~33 MB'lık bir .dpx yazar; album.DeleteStills() stili albümden çıkarır ama dosyayı bırakır (20 Aralık, gerçek
    Resolve'da ölçüldü; biriken dosyalar diski doldurup Resolve'u kapattı). still alınmadan ÖNCE galeri_dpx_liste() alınır, DeleteStills başarılı
    olunca bu işlev yeni dosyayı siler. Silinen dosya sayısını döner. Korumalar: yalnız .dpx, yalnız yeni, en çok 2, son 5 dakikada yazılmış."""
    try:
        yeni = galeri_dpx_liste() - once
        if not 1 <= len(yeni) <= 2:
            return 0
        n = 0
        for y in yeni:
            if time.time() - os.path.getmtime(y) < 300:
                os.remove(y)
                n += 1
        return n
    except Exception:
        return 0


def still_disa_aktar(tl, album, klasor, onek):
    if not album:
        return None
    once = set(resimli_stilller(klasor, onek))
    dpx_once = galeri_dpx_liste()
    still = tl.GrabStill()
    if not still:
        return None
    try:
        album.ExportStills([still], klasor, onek, "png")
    finally:
        try:
            if album.DeleteStills([still]):
                galeri_dpx_sil(dpx_once)
        except Exception:
            pass
    return next((png for png in reversed(resimli_stilller(klasor, onek)) if png not in once), None)


YUKLEYICI = ('# 85 Color Lab yukleyici: paneli her acilista "Library/Application Support/85 Color Lab" klasorundeki en yeni surumden calistirir.\n'
             'import os\np = os.path.expanduser("~/Library/Application Support/85 Color Lab/Claude_Renk_Paneli.py")\n'
             'exec(compile(open(p, encoding="utf-8").read(), p, "exec"))\n')


def kendini_guncelle():
    """Scripts/Utility'deki panel kopyasını küçük yükleyiciye çevirir: sonraki güncellemeler kendiliğinden gelir."""
    u = util_klasoru()
    for ad in ("85 Color Lab.py", "Claude_Renk.py", "Claude_Renk_Paneli.py"):
        f = os.path.join(u, ad)
        try:
            mevcut = open(f, encoding="utf-8").read() if os.path.exists(f) else ""
            if mevcut and mevcut != YUKLEYICI and "Claude Renk" in mevcut:
                open(f, "w", encoding="utf-8").write(YUKLEYICI)
        except OSError:
            pass


# ------------------------------------------------------------------ pencere

def slider(id_, ad, mn, mx):
    return ui.HGroup({"Weight": 1}, [ui.Label({"Text": ad, "MinimumSize": [92, 0], "Weight": 0}),
                                     ui.Slider({"ID": id_, "Minimum": mn, "Maximum": mx, "Value": 0, "Orientation": "Horizontal"}),
                                     ui.Label({"ID": id_ + "_v", "Text": "", "MinimumSize": [36, 0], "Weight": 0})])


def ikili(liste):
    """Kaydırıcıları iki sütunlu satırlara dizer."""
    return [ui.HGroup({"Weight": 0}, [slider(*liste[i][:4])] + ([slider(*liste[i + 1][:4])] if i + 1 < len(liste) else []))
            for i in range(0, len(liste), 2)]


# ana pencerede yalnız en çok kullanılanlar; gerisi Gelişmiş'te
SL_ANA = [("s_guc", "Look gücü", 0, 150, 100.0, "guc"), ("s_kon", "Kontrast", -100, 100, 100.0, "kontrast"),
          ("s_doy", "Doygunluk", 0, 200, 100.0, "doy"), ("s_sic", "Sıcaklık", -80, 80, 10.0, "sicaklik"),
          ("s_tkor", "Ten koruma", 0, 100, 100.0, "tenkoru")]
SL_GEL = [("s_siy", "Siyah", -50, 150, 1000.0, "siyah"), ("s_bey", "Beyaz", -250, 50, 1000.0, "beyaz"),
          ("s_gaci", "Gölge tonu °", 0, 360, 1.0, "gaci"), ("s_gmik", "Gölge miktar", 0, 150, 10.0, "gmik"),
          ("s_iaci", "Işık tonu °", 0, 360, 1.0, "iaci"), ("s_imik", "Işık miktar", 0, 150, 10.0, "imik"),
          ("s_tenk", "Ten kayma", -150, 150, 10.0, "tenk"), ("s_yesk", "Yeşil kayma", -300, 300, 10.0, "yesk"),
          ("s_mavk", "Mavi kayma", -300, 300, 10.0, "mavk"), ("s_gkor", "Gökyüzü koruma", 0, 100, 100.0, "gokkoru"),
          ("s_glow", "Glow", 0, 100, 100.0, "glow"), ("s_gren", "Gren", 0, 100, 100.0, "gren"),
          ("s_nr", "Gürültü temizleme", 0, 200, 100.0, "nr"), ("s_sis", "Sis (Haze)", 0, 100, 100.0, "sis")]
SL = SL_ANA + SL_GEL
YORUM_ABONELIK, YORUM_CODEX, YORUM_YEREL, YORUM_CLAUDE, YORUM_CHATGPT = range(5)
YORUM_LMSTUDIO = 5  # Yerel yapay zekâ: bu Mac'teki LM Studio (claude_renk_yerel_zeka)
BAGLANTI = {"durum": "yok", "not": "", "bekleyen": None, "pencere": 0.0, "terminal_t": 0.0, "izle_bitis": 0.0, "izle_son": 0.0, "kontrol": None, "tik": 0.0}
# yorumlayıcı bağlantısı: durum "claude" | "codex" | "codex_giris" (kurulu ama giriş yok) | "yok"; pencere: bağlama penceresinin açılış zamanı (0 = kapalı);
# terminal_t: Terminal betiğinin açılış zamanı; izle_bitis: giriş bitince kendiliğinden algılama bitiş zamanı


def yorumlayici_bul(sure=10):
    """Yorumlayıcıyı kurulu araca göre seçer (30 Aralık, kullanıcı: "yerel açılmasın, direkt bağlama adımı gelsin"): Claude kuruluysa Claude aboneliği,
    değilse ChatGPT ile giriş yapılmış Codex; ikisi de yoksa (YORUM_YEREL, "yok" ya da "codex_giris") ve panel bağlama adımını gösterir. (indeks, durum, not).
    Codex girişi `codex login status`, ~/.codex/auth.json ya da kişinin elle onayından (codex_giris_onay.txt) biri ile sayılır."""
    if AB.claude_yolu():
        return YORUM_ABONELIK, "claude", ""
    cx = CX.codex_yolu()
    if cx:
        giris, neden = CX.chatgpt_giris(cx, AB.temiz_ortam(), sure)
        if giris:
            return YORUM_CODEX, "codex", ""
        return YORUM_YEREL, "codex_giris", "Codex bu Mac'te kurulu ama ChatGPT hesabıyla giriş yapılmamış" + (f" ({neden})." if neden else ".")
    return YORUM_YEREL, "yok", "Bu Mac'te ne Claude ne Codex bulundu."

ARACLAR = ["Kontrol raporu (bu klip)", "Timeline'ı tara: farklı duran klipler", "Sahneleri grupla (klip rengi verir)",
           "3 versiyon oluştur (karşılaştır)", "Claude bu kareye baksın, stil önersin", "Set/monitör LUT'u dışa aktar",
           "Çıkış LUT'ları (YouTube, Instagram, sRGB)", "Teslim kontrolü (YouTube, TV, sinema)", "Stillerimi dışa aktar (paylaş)",
           "Paylaşılan stilleri içe aktar", "Test kartı (monitör kontrolü)", "Bu ayarları açıkla (ders)",
           "Güvenli deneme: timeline'ın kopyasını aç", "Proje raporu (yazdır → PDF)", "HDR versiyonu (PQ ve HLG çıkış LUT'ları)",
           "Belgeden renk planı çıkar (senaryo, yönetmen notu)", "Renk planını uygula (kopya timeline'da)",
           "Bu klibin yedeklerini göster"]

# Her açılışta pencere kimlikleri yeni: önceki bir panel kapanamadan takılı kaldıysa aynı kimlik yeni pencereyi gizliyordu.
CALISMA = str(int(time.time() * 1000) % 1000000000)
WID, WID2 = "ClaudeRenk" + CALISMA, "ClaudeRenk2_" + CALISMA
for _eski in ("ClaudeRenk", "ClaudeRenk2"):
    try:
        _w = ui.FindWindow(_eski)
        if _w:
            _w.Hide()
    except Exception:
        pass

# Tek panel (15 Aralık): pencere kimliği her açılışta yeni olduğu için eski panel kapanmıyor, zamanlayıcısı arkada
# Resolve'u sorgulayıp klibe yazmayı sürdürüyordu. Üç panel aynı anda çalışınca Resolve donup kasıyordu.
# Yeni açılan panel kilidi alır; kilidi kaybeden panel zamanlayıcıda kendini kapatır.
KILIT = os.path.join(KIT, ".panel_kilit")
try:
    with open(KILIT, "w") as _fh:
        _fh.write(f"{os.getpid()} {CALISMA}\n")
except OSError:
    pass


def kilit_bende():
    try:
        with open(KILIT) as fh:
            return fh.read().split()[1:2] == [CALISMA]
    except (OSError, IndexError):
        return True

# Sade ana pencere (13 Aralık): Referans → Kamera → Yoğunluk → Rengi oluştur. Gerisi Gelişmiş'te.
ETIKET = "color: #a8a8ad; font-size: 11px; font-weight: bold; letter-spacing: 1px;"
BASLIK_BUYUK = "color: #ececec; font-size: 17px; font-weight: bold;"
SEKME = ("QPushButton { background-color: #232326; color: #a8a8ad; border: 1px solid #333333; border-radius: 8px;"
         " padding: 7px; font-size: 13px; } QPushButton:hover { color: #ececec; }")
SEKME_SECILI = ("QPushButton { background-color: #3a3a3d; color: #ffffff; border: 1px solid #555555; border-radius: 8px;"
                " padding: 7px; font-size: 13px; font-weight: bold; }")
ALTIN = ("QPushButton { background-color: #e0a54a; color: #1a1408; border-radius: 12px; font-size: 16px; font-weight: bold;"
         " padding: 12px; } QPushButton:hover { background-color: #eab25c; } QPushButton:disabled { background-color: #5a4a30; }")
IKINCIL = ("QPushButton { background-color: transparent; color: #ececec; border: 1px solid #3a3a3d; border-radius: 10px;"
           " padding: 9px; font-size: 13px; } QPushButton:hover { border: 1px solid #666666; }")
DUZ = ("QPushButton { background-color: transparent; color: #cfcfcf; border: none; padding: 6px; font-size: 13px; }"
       " QPushButton:hover { color: #ffffff; }")


def baslik(metin):
    return ui.Label({"Text": metin, "Weight": 0, "StyleSheet": ETIKET})


CARK_BOS, CARK_DOLU = "color: #55555a; font-size: 18px;", "color: #e0a54a; font-size: 18px;"


def cark(kimlik):
    """Panelin çalıştığını gösteren yuvarlak: boşta soluk ve sabit, iş sürerken altın rengi ve döner (nabiz)."""
    return ui.Label({"ID": kimlik, "Text": "○", "Weight": 0, "MinimumSize": [22, 22], "MaximumSize": [22, 22], "StyleSheet": CARK_BOS})


REF_BOS = "Referans yok · video ya da fotoğraf yükle, ya da seçili klibi kullan"
win = disp.AddWindow({"ID": WID, "WindowTitle": "85 Color Lab", "Geometry": [40, 40, 430, 845]}, [
    ui.VGroup({"Spacing": 8}, [
        ui.HGroup({"Weight": 0}, [
            ui.VGroup({"Spacing": 1}, [ui.Label({"Text": "85 Color Lab", "Weight": 0, "StyleSheet": BASLIK_BUYUK}),
                                       ui.Label({"ID": "klip", "Text": "Klip: -", "WordWrap": True, "Weight": 0, "MinimumSize": [0, 34]})]),
            ui.Button({"MinimumSize": [24, 0], "ID": "guncelle", "Text": "Güncelle", "Weight": 0, "StyleSheet": DUZ,
                       "ToolTip": "Yeni sürüm var mı bak; varsa indirir, paneli kapatıp açınca kurulur"}),
            ui.Button({"MinimumSize": [24, 0], "ID": "kucult", "Text": "▴ Küçült", "Weight": 0, "ToolTip": "Paneli küçük bir şeride indirir (hep üstte, ekran kenarına yaslı)"}),
            ui.Button({"ID": "yenile", "Text": "↻", "Weight": 0, "MinimumSize": [24, 32], "ToolTip": "Klibi yenile"})]),
        ui.VGroup({"ID": "detay", "Weight": 0, "Spacing": 8}, [
        baslik("1 · REFERANS"),
        ui.HGroup({"Weight": 0, "Spacing": 4}, [ui.Button({"MinimumSize": [24, 0], "ID": "mod_stil", "Text": "Stil", "StyleSheet": SEKME_SECILI}),
                                                ui.Button({"MinimumSize": [24, 0], "ID": "mod_klip", "Text": "Referans", "StyleSheet": SEKME}),
                                                ui.Button({"MinimumSize": [24, 0], "ID": "mod_profil", "Text": "Ajans / müşteri", "StyleSheet": SEKME})]),
        ui.Stack({"ID": "referans_yigin", "Weight": 0}, [
            ui.HGroup({"Weight": 0}, [ui.ComboBox({"ID": "kategori", "Weight": 0, "MinimumSize": [24, 0]}),
                                      ui.ComboBox({"ID": "stil", "MinimumSize": [24, 0]}),
                                      ui.Button({"MinimumSize": [24, 0], "ID": "galeri_ac", "Text": "Stüdyo", "Weight": 0,
                                                 "ToolTip": "Stilleri bu klibin karesinde gör"})]),
            ui.HGroup({"Weight": 0}, [ui.Label({"ID": "refetiket", "Text": REF_BOS, "WordWrap": True}),
                                      ui.Button({"MinimumSize": [24, 0], "ID": "refyukle", "Text": "Dosya yükle", "Weight": 0,
                                                 "ToolTip": "Video ya da fotoğraf seç; birden çok dosya seçebilirsin"}),
                                      ui.Button({"MinimumSize": [24, 0], "ID": "refyap", "Text": "Bu klip", "Weight": 0, "ToolTip": "Seçili klibi referans yap"})]),
            ui.HGroup({"Weight": 0}, [ui.ComboBox({"ID": "ajans", "MinimumSize": [24, 0]}), ui.ComboBox({"ID": "musteri", "MinimumSize": [24, 0]}),
                                      ui.Button({"MinimumSize": [24, 0], "ID": "profil_ac", "Text": "Düzenle", "Weight": 0,
                                                 "ToolTip": "Yeni profil kaydet, notunu değiştir, sil, paylaş, yükle"})]),
        ]),
        baslik("2 · KAMERA"),
        ui.ComboBox({"MinimumSize": [24, 0], "ID": "kamera", "Weight": 0}),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Çalışma tarzı", "Weight": 0, "MinimumSize": [90, 0]}),
                                  ui.ComboBox({"ID": "tarz", "MinimumSize": [24, 0],
                                               "ToolTip": "Renk ağacının düzeni. Klasik: tam sıralı ağaç. Sade: 7 node. Grup: look klibin renk grubunun post-clip grafiğinde (gruptakiler paylaşır). Timeline: look timeline grafiğinde (bütün klipler). Grup ve Timeline deneme: gerçek Resolve'da henüz denenmedi. Yeni kurulan klipler seçili tarzda kurulur."})]),
        ui.HGroup({"Weight": 0}, [baslik("3 · YOĞUNLUK"),
                                  ui.Label({"ID": "s_guc_v", "Text": "", "Weight": 0, "Alignment": {"AlignRight": True},
                                            "StyleSheet": "color: #e0a54a; font-size: 14px; font-weight: bold;"})]),
        ui.Slider({"ID": "s_guc", "Minimum": 0, "Maximum": 150, "Value": 100, "Orientation": "Horizontal", "Weight": 0}),
        ui.CheckBox({"MinimumSize": [24, 0], "ID": "devamli", "Text": "Klipler arası devamlılık", "Checked": True, "Weight": 0,
                     "ToolTip": "Açıkken Rengi oluştur, son sıfırdan kurduğun klibin tonunu (beyaz dengesi, pozlama, arka plan parlaklığı) aynı kameradan ve aynı kurulumdan "
                                "klipte yakalar; look, ten ve Parade yine klibe özel. Klip benzemiyorsa ya da sonuç dayanaktan kötüyse tek başına kurulur. "
                                "Kapalıyken her klip tek başına kurulur."}),
        ui.Button({"ID": "olustur", "Text": "Rengi oluştur", "Weight": 0, "MinimumSize": [24, 48], "StyleSheet": ALTIN}),
        ui.HGroup({"Weight": 0, "Spacing": 4}, [
            ui.ComboBox({"MinimumSize": [24, 0], "ID": "gelistir_alan", "ToolTip": "Neyi geliştireyim? Otomatik: panel klibin şimdiki rengini ölçer, eksik bulduğunu düzeltir."}),
            ui.ComboBox({"MinimumSize": [24, 0], "ID": "gelistir_yon", "Weight": 0, "ToolTip": "Panel karar versin: ölçüye bakar. Daha fazla / daha az: yönü sen seçersin."}),
            ui.Button({"MinimumSize": [24, 0], "ID": "gelistir", "Text": "Geliştir", "Weight": 0, "StyleSheet": IKINCIL,
                       "ToolTip": "Yapılmış rengi baştan kurmadan yalnız seçtiğin yönü düzeltir (kaydırıcıyı oynatmak gibi). Beğenmezsen ↶ Geri al. Tekrar basılabilir."}),
            ui.Button({"MinimumSize": [24, 0], "ID": "rapor_ac", "Text": "Puan / Rapor", "Weight": 0, "StyleSheet": DUZ,
                       "ToolTip": "Bu renge puan ver, öneri yaz, hepsini tek dosyada topla"})]),
        ui.HGroup({"Weight": 0, "Spacing": 6}, [
            ui.Button({"MinimumSize": [24, 0], "ID": "orijinal", "Text": "Orijinale dön", "StyleSheet": IKINCIL}),
            ui.Button({"MinimumSize": [24, 0], "ID": "temizle", "Text": "Node'ları temizle", "StyleSheet": IKINCIL,
                       "ToolTip": "Klibin node'larını sıfırlar. Eski renk Galeri'ye kaydedilir, ↶ Geri al ile dönülür"}),
            ui.Button({"MinimumSize": [24, 0], "ID": "geri", "Text": "↶ Geri al", "StyleSheet": IKINCIL}),
            ui.Button({"MinimumSize": [24, 0], "ID": "ileri", "Text": "↷ İleri al", "StyleSheet": IKINCIL,
                       "ToolTip": "'↶ Geri al' ile geri aldığını geri getirir. Yeni bir değişiklikten sonra ileri alınacak bir şey kalmaz."})]),
        baslik("YA DA SADECE İSTEDİĞİNİ EKLE"),
        ui.HGroup({"Weight": 0}, [ui.CheckBox({"MinimumSize": [24, 0], "ID": "is_node", "Text": "Node + CST", "Checked": True}),
                                  ui.CheckBox({"MinimumSize": [24, 0], "ID": "is_beyaz", "Text": "Beyaz ayarı"}),
                                  ui.CheckBox({"MinimumSize": [24, 0], "ID": "is_isik", "Text": "Işık"}),
                                  ui.CheckBox({"MinimumSize": [24, 0], "ID": "is_look", "Text": "Look (stil)"})]),
        ui.HGroup({"Weight": 0, "Spacing": 6}, [
            ui.ComboBox({"ID": "is_kapsam", "MinimumSize": [24, 0]}),
            ui.Button({"MinimumSize": [24, 0], "ID": "is_uygula", "Text": "Seçilenleri ekle", "StyleSheet": IKINCIL,
                       "ToolTip": "İşaretlemediğin node'lara dokunmaz. Beyaz ve Işık 02 DENGE'yi yazar."})]),
        ]),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Yorumlayan", "Weight": 0, "MinimumSize": [80, 0]}),
                                  ui.ComboBox({"ID": "yorum", "MinimumSize": [24, 0]}),
                                  ui.Button({"ID": "baglan", "Text": "Bağla", "Weight": 0, "MinimumSize": [24, 0], "StyleSheet": IKINCIL,
                                             "ToolTip": "Claude ya da ChatGPT (Codex) aboneliğini bağlar; bağlıysa bağlantıyı yeniden denetler."})]),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Üst akıl", "Weight": 0, "MinimumSize": [80, 0]}),
                                  ui.ComboBox({"ID": "yz_ust", "MinimumSize": [24, 0], "ToolTip": "Yönlendiren ve karar veren model: son bakış ve belgeden sahne planı. "
                                               "Otomatik: son bakışta Opus, plan Sonnet."}),
                                  ui.ComboBox({"ID": "yz_ust_caba", "Weight": 0, "MinimumSize": [24, 0],
                                               "ToolTip": "Çaba: yüksek daha dikkatli ama yavaş ve daha çok kullanım. Otomatik: aracın varsayılanı."})]),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Çalışan", "Weight": 0, "MinimumSize": [80, 0]}),
                                  ui.ComboBox({"ID": "yz_calisan", "MinimumSize": [24, 0], "ToolTip": "İşi yapan model: yazdığın isteği renk ayarlarına çevirir. "
                                               "Otomatik: Sonnet. Son bakışı yalnız Üst akıl yapar."}),
                                  ui.ComboBox({"ID": "yz_calisan_caba", "Weight": 0, "MinimumSize": [24, 0],
                                               "ToolTip": "Çaba: yüksek daha dikkatli ama yavaş ve daha çok kullanım. Otomatik: aracın varsayılanı."})]),
        ui.Label({"ID": "yorum_mod", "Text": "", "WordWrap": True, "Weight": 0, "StyleSheet": "color: #8e8e93;"}),
        ui.HGroup({"Weight": 0}, [ui.LineEdit({"ID": "komut", "MinimumSize": [40, 0], "PlaceholderText": "İstersen yaz: biraz daha sıcak, ten doğal…"}),
                                  ui.Button({"MinimumSize": [24, 0], "ID": "yaz", "Text": "Gönder", "Weight": 0}),
                                  ui.Button({"MinimumSize": [24, 0], "ID": "yerel_uygula", "Text": "Öneriyi uygula", "Enabled": False, "Weight": 0})]),
        ui.HGroup({"Weight": 1, "Spacing": 8}, [  # kalan boşluğun hepsi yazının
            ui.VGroup({"Weight": 0}, [cark("donen"), ui.VGap(0, 1)]),
            ui.Label({"ID": "durum", "Text": "", "WordWrap": True, "Weight": 1, "MinimumSize": [0, 64],
                      "Alignment": {"AlignTop": True, "AlignLeft": True}, "StyleSheet": "color: #c4c4c8; font-size: 13px;"})]),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Hız", "Weight": 0, "MinimumSize": [80, 0]}),
                                  ui.ComboBox({"ID": "hiz", "MinimumSize": [24, 0], "ToolTip": "Tüm kliplere uygula için. İyi: her klip ölçülür, benzer kliplerden öğrenilir (son teslim). Hızlı: kamera ve grup rengi yapıştırılır, klip başına yalnız 11 PARLAKLIK (ön izleme)."})]),
        ui.CheckBox({"MinimumSize": [24, 0], "ID": "canli", "Text": "Canlı: Claude'la konuşurken söylenenleri hemen uygula", "Weight": 0}),
        ui.HGroup({"Weight": 0}, [ui.Button({"MinimumSize": [24, 0], "ID": "toplu", "Text": "Tüm kliplere uygula ▸", "Weight": 0, "StyleSheet": DUZ}),
                                  ui.Button({"MinimumSize": [24, 0], "ID": "ogren", "Text": "Öğren", "Weight": 0, "StyleSheet": DUZ,
                                             "ToolTip": "Panelin yaptığı klibi elle düzelttiysen bas: panelin bıraktığı node'larla senin son halini "
                                                        "ve görüntüdeki farkı karşılaştırır, ne değiştirdiğini öğrenir. Renge dokunmaz."}),
                                  ui.Button({"MinimumSize": [24, 0], "ID": "ogren_tl", "Text": "Timeline'dan öğren", "Weight": 0, "StyleSheet": DUZ,
                                             "ToolTip": "İş sonunda: panelin yaptığı bütün kliplerde senin düzeltmelerini bulur ve öğrenir. Renge dokunmaz."}),
                                  ui.HGap(0, 1),
                                  ui.Button({"MinimumSize": [24, 0], "ID": "durdur", "Text": "■ Durdur", "Checkable": True, "Weight": 0, "StyleSheet": DUZ,
                                             "ToolTip": "Çalışan işi durdurur (Rengi oluştur, Tüm kliplere uygula, Timeline'dan öğren…): şu anki adım biter, klip kabul edilmiş "
                                                        "son halinde kalır, kalanlara dokunulmaz. Düğme iş sırasında tepki vermezse 85 Color Lab klasöründeki "
                                                        "Durdur.command'ı çift tıkla."}),
                                  ui.Button({"MinimumSize": [24, 0], "ID": "gelismis", "Text": "Gelişmiş ▸", "Weight": 0, "StyleSheet": DUZ})]),
    ])])

GEL_SEKMELER = (("g_ayar", "Ayar"), ("g_sahne", "Sahne"), ("g_esleme", "Eşleme"), ("g_yz", "Yapay zekâ"), ("g_arac", "Araçlar"))


def _gel_sekme_dugmeleri():
    return [ui.Button({"ID": id_, "Text": ad, "StyleSheet": SEKME_SECILI if i == 0 else SEKME}) for i, (id_, ad) in enumerate(GEL_SEKMELER)]


# Gelişmiş (18 Aralık): ana pencerenin dili. Üstte beş sekme, ortada seçili sekmenin içeriği, altta her zaman görünen işlem kaydı.
# Bütün kimlikler eskisiyle aynı; yalnız yerleşim değişti.
win2 = disp.AddWindow({"ID": WID2, "WindowTitle": "85 Color Lab · Gelişmiş", "Geometry": [380, 40, 360, 460]}, [
    ui.VGroup({"Spacing": 8}, [
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Gelişmiş", "Weight": 0, "StyleSheet": BASLIK_BUYUK}), ui.HGap(0, 1)]),
        ui.HGroup({"Weight": 0, "Spacing": 4}, _gel_sekme_dugmeleri()),
        ui.Stack({"ID": "g_yigin", "Weight": 1}, [
            # 0 · AYAR
            ui.VGroup({"Spacing": 5}, [
                baslik("KAMERA AYRINTISI"),
                ui.HGroup({"Weight": 0}, [ui.ComboBox({"ID": "calisma", "MinimumSize": [40, 0]}), ui.ComboBox({"ID": "drt", "MinimumSize": [40, 0]})]),
                ui.Label({"ID": "kbilgi", "Text": "", "WordWrap": True, "Weight": 0, "MinimumSize": [0, 104]}),
                ui.Label({"ID": "tarif", "Text": "", "WordWrap": True, "Weight": 0}),
                baslik("İNCE AYAR"),
            ] + ikili(SL_ANA[1:] + SL_GEL) + [
                ui.VGap(0, 1)]),
            # 1 · SAHNE
            ui.VGroup({"Spacing": 6}, [
                baslik("IŞIK TİPİ VE DUYGU"),
                ui.HGroup({"Weight": 0}, [ui.ComboBox({"ID": "sahne_isik", "MinimumSize": [40, 0]}), ui.ComboBox({"ID": "sahne_duygu", "MinimumSize": [40, 0]})]),
                ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Etki", "Weight": 0, "MinimumSize": [60, 0]}),
                                          ui.Slider({"ID": "sahne_etki", "Minimum": 0, "Maximum": 150, "Value": 100, "Orientation": "Horizontal"}),
                                          ui.Label({"ID": "sahne_etki_v", "Text": "100", "MinimumSize": [36, 0], "Weight": 0,
                                                    "StyleSheet": "color: #e0a54a; font-weight: bold;"})]),
                ui.Button({"ID": "sahne_uygula", "Text": "Bu klibe uygula", "Weight": 0, "MinimumSize": [0, 40], "StyleSheet": ALTIN}),
                ui.Label({"ID": "sahne_not", "Text": "Mevcut rengin üstüne eklenir; ↶ Geri al ile dönülür.", "WordWrap": True, "Weight": 0,
                          "StyleSheet": "color: #a8a8ad;"}),
                baslik("SEÇ VE ÖNER · 5 LOOK, REVİZE, MODEL"),
                ui.Button({"ID": "basla_ac", "Text": "Başla: 6 yoldan seç ▸", "Weight": 0, "StyleSheet": SEKME_SECILI}),
                ui.Button({"ID": "secim_ac", "Text": "Seç ve öner penceresini aç ▸", "Weight": 0, "StyleSheet": IKINCIL}),
                ui.VGap(0, 1)]),
            # 2 · EŞLEME
            ui.VGroup({"Spacing": 6}, [
                baslik("REFERANSA EŞLE"),
                ui.Button({"ID": "esle", "Text": "Seçili klibi referansa eşle", "Weight": 0, "StyleSheet": IKINCIL}),
                ui.Button({"ID": "esletum", "Text": "Aynı renk etiketlileri eşle", "Weight": 0, "StyleSheet": IKINCIL}),
                ui.Button({"ID": "esle_hepsi", "Text": "Tüm klipleri sıfırdan referansa eşle · kopyada", "Weight": 0, "StyleSheet": IKINCIL}),
                baslik("KENDİ STİLİM"),
                ui.Button({"ID": "kaydet", "Text": "Kendi stilim olarak kaydet", "Weight": 0, "StyleSheet": IKINCIL}),
                ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Karıştır", "Weight": 0, "MinimumSize": [60, 0]}), ui.ComboBox({"ID": "karistir", "MinimumSize": [40, 0]}),
                                          ui.Slider({"ID": "s_kar", "Minimum": 0, "Maximum": 100, "Value": 0, "Orientation": "Horizontal",
                                                     "MinimumSize": [110, 0], "Weight": 0}),
                                          ui.Label({"ID": "s_kar_v", "Text": "%0", "MinimumSize": [36, 0], "Weight": 0})]),
                baslik("ADIM ADIM"),
                ui.HGroup({"Weight": 0, "Spacing": 4}, [ui.Button({"ID": "a_sic", "Text": "1 Sıcaklık ↻", "StyleSheet": IKINCIL}),
                                                         ui.Button({"ID": "a_isik", "Text": "2 Işık ↻", "StyleSheet": IKINCIL}),
                                                         ui.Button({"ID": "a_lut", "Text": "3 CST ↻", "StyleSheet": IKINCIL}),
                                                         ui.Button({"ID": "a_look", "Text": "4 Look ↻", "StyleSheet": IKINCIL})]),
                ui.Button({"ID": "uygula", "Text": "Bu look'u kur", "Weight": 0, "StyleSheet": IKINCIL}),
                ui.CheckBox({"ID": "oto", "Text": "Otomatik: Parade 1–1022, doğal ten", "Checked": True}),
                ui.CheckBox({"ID": "parcali", "Text": "Parçalı ışık (gerekirse)", "Checked": True, "Weight": 0,
                             "ToolTip": "Özne ve arka plan için Power Window node'ları; gerekmiyorsa eklenmez"}),
                ui.CheckBox({"ID": "sonbakis", "Text": "Son bakış", "Checked": True, "Weight": 0,
                             "ToolTip": "Renk bitince en iyi model kareye bakar, son dokunuşu yapar, tekrar bakar"}),
                ui.CheckBox({"ID": "ders", "Text": "Öğrendiklerimi uygula", "Checked": True, "Weight": 0,
                             "ToolTip": "Öğren'le öğrendiğim düzeltmelerin nedenini aynı ve benzer kliplere uygular; sonucu görüntü ve grafikle denetler, tutmazsa geri alır"}),
                ui.Button({"ID": "ogren_sifirla", "Text": "Öğrenilenleri sıfırla", "Weight": 0, "StyleSheet": IKINCIL,
                           "ToolTip": "Panelin senden öğrendiği zevk ve dersleri kenara alır; silmez (ogrenilen_yedek klasöründe durur)"}),
                ui.VGap(0, 1)]),
            # 3 · YAPAY ZEKÂ
            ui.VGroup({"Spacing": 6}, [
                baslik("API ANAHTARLARI"),
                ui.HGroup({"Weight": 0}, [ui.LineEdit({"ID": "apikey", "PlaceholderText": "Claude API anahtarı", "EchoMode": "Password"}),
                                          ui.Button({"ID": "keykaydet", "Text": "Kaydet", "Weight": 0, "StyleSheet": IKINCIL})]),
                ui.HGroup({"Weight": 0}, [ui.LineEdit({"ID": "openai_key", "PlaceholderText": "OpenAI API anahtarı", "EchoMode": "Password"}),
                                          ui.Button({"ID": "openai_key_kaydet", "Text": "Kaydet", "Weight": 0, "StyleSheet": IKINCIL})]),
                baslik("SEÇENEKLER"),
                ui.CheckBox({"ID": "acikla", "Text": "Açıkla (ders modu)"}),
                ui.Button({"ID": "claude_sor", "Text": "Claude’a sor (kare ve komut)", "Weight": 0, "StyleSheet": IKINCIL}),
                ui.VGap(0, 1)]),
            # 4 · ARAÇLAR
            ui.VGroup({"Spacing": 6}, [
                baslik("ARAÇ ÇALIŞTIR"),
                ui.HGroup({"Weight": 0}, [ui.ComboBox({"ID": "arac", "MinimumSize": [40, 0]}), ui.Button({"ID": "calistir", "Text": "Çalıştır", "Weight": 0, "StyleSheet": IKINCIL})]),
                baslik("CLAUDE İLE ALIŞVERİŞ"),
                ui.HGroup({"Weight": 0, "Spacing": 6}, [ui.Button({"ID": "kare", "Text": "Kareyi Claude'a gönder", "StyleSheet": IKINCIL}),
                                                        ui.Button({"ID": "gelen", "Text": "Claude'dan geleni uygula", "StyleSheet": IKINCIL})]),
                baslik("KURULUM"),
                ui.HGroup({"Weight": 0, "Spacing": 6}, [ui.Button({"ID": "galeri", "Text": "Stilleri Gallery'ye kur", "StyleSheet": IKINCIL}),
                                                        ui.Button({"ID": "sablon", "Text": "9 node şablonunu kaydet", "StyleSheet": IKINCIL}),
                                                        ui.Button({"ID": "kur", "Text": "DCTL kur", "StyleSheet": IKINCIL})]),
                baslik("DİĞER SCRIPTLER"),
                ui.HGroup({"Weight": 0}, [
                    ui.ComboBox({"ID": "script_grup", "Weight": 0, "MinimumSize": [86, 0]}),
                    ui.ComboBox({"ID": "script_sec", "MinimumSize": [40, 0]}),
                    ui.Button({"ID": "script_ac", "Text": "Aç", "Weight": 0, "StyleSheet": IKINCIL})]),
                ui.VGap(0, 1)]),
        ]),
        ui.HGroup({"Weight": 0, "Spacing": 8}, [
            cark("donen2"), ui.Label({"ID": "adim_durum", "Text": "Sıra: 1 Sıcaklık → 2 Işık → 3 CST → 4 Look", "WordWrap": True})]),
        ui.HGroup({"Weight": 0}, [baslik("İŞLEM KAYDI"), ui.HGap(0, 1),
                                  ui.Button({"ID": "sifirla", "Text": "Tüm ayarları sıfırla", "Weight": 0, "StyleSheet": DUZ})]),
        ui.TextEdit({"ID": "log", "ReadOnly": True, "MinimumSize": [0, 90], "MaximumSize": [100000, 130]}),
    ])])
WID3 = "ClaudeRenk3_" + CALISMA
win3 = disp.AddWindow({"ID": WID3, "WindowTitle": "85 Color Lab · Ajans ve müşteri", "Geometry": [670, 120, 470, 330]}, [
    ui.VGroup({"Spacing": 6}, [
        baslik("PROFİL"),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Ajans", "Weight": 0, "MinimumSize": [60, 0]}),
                                  ui.LineEdit({"ID": "pr_ajans", "PlaceholderText": "To the Pictures"})]),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Müşteri", "Weight": 0, "MinimumSize": [60, 0]}),
                                  ui.LineEdit({"ID": "pr_musteri", "PlaceholderText": "Turkcell"})]),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Not", "Weight": 0, "MinimumSize": [60, 0]}),
                                  ui.LineEdit({"ID": "pr_not", "PlaceholderText": "Markanın sarısı canlı kalsın, ten sıcak olmasın…"})]),
        ui.HGroup({"Weight": 0}, [ui.Button({"ID": "pr_stil", "Text": "Şu anki stil ve ayarlarla kaydet"}),
                                  ui.Button({"ID": "pr_ref", "Text": "Yüklü referansla kaydet"})]),
        ui.HGroup({"Weight": 0}, [ui.Button({"ID": "pr_not_yaz", "Text": "Notu kaydet"}), ui.Button({"ID": "pr_sil", "Text": "Sil"}),
                                  ui.Button({"ID": "pr_ver", "Text": "Paylaş"}), ui.Button({"ID": "pr_al", "Text": "Dosyadan yükle"})]),
        ui.Label({"ID": "pr_durum", "Text": "", "WordWrap": True, "Alignment": {"AlignTop": True}}),
    ])])
WID4 = "ClaudeRenk4_" + CALISMA
win4 = disp.AddWindow({"ID": WID4, "WindowTitle": "Tüm kliplere uygula", "Geometry": [120, 200, 440, 340]}, [
    ui.VGroup({"Spacing": 8}, [
        ui.Label({"Text": "Seçili stil ve yoğunluk timeline’daki bütün video kliplerine uygulanır.", "WordWrap": True, "Weight": 0,
                  "StyleSheet": "color: #a8a8ad;"}),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Hız", "Weight": 0}), ui.ComboBox({"ID": "tp_hiz"})]),
        ui.Button({"ID": "tp_kopya", "Text": "Timeline’ın kopyasında (önerilen)\nOrijinal timeline’a dokunulmaz.", "MinimumSize": [0, 64],
                   "StyleSheet": SEKME_SECILI}),
        ui.Button({"ID": "tp_orijinal", "Text": "Bu timeline’da\nKopya açmaz. Önce timeline’ın bir YEDEK kopyası alınır.", "MinimumSize": [0, 64],
                   "StyleSheet": SEKME}),
        ui.Button({"ID": "tp_vazgec", "Text": "Vazgeç", "Weight": 0, "StyleSheet": IKINCIL}),
    ])])
win4.Hide()
WID5 = "ClaudeRenk5_" + CALISMA
win5 = disp.AddWindow({"ID": WID5, "WindowTitle": "85 Color Lab · Seç ve öner", "Geometry": [700, 80, 560, 860]}, [
    ui.VGroup({"Spacing": 5}, [
        baslik("1 · NEREYE VE NASIL"),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Kapsam", "Weight": 0, "MinimumSize": [70, 0]}), ui.ComboBox({"ID": "sc_kapsam"})]),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Duygu", "Weight": 0, "MinimumSize": [70, 0]}), ui.ComboBox({"ID": "sc_duygu"}),
                                  ui.Label({"Text": "Işık", "Weight": 0, "MinimumSize": [40, 0]}), ui.ComboBox({"ID": "sc_isik"})]),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Renk türü", "Weight": 0, "MinimumSize": [70, 0]}), ui.ComboBox({"ID": "sc_renk"}),
                                  ui.Label({"Text": "Tarz", "Weight": 0, "MinimumSize": [40, 0]}), ui.ComboBox({"ID": "sc_tarz"})]),
        ui.CheckBox({"ID": "sc_koyuten", "Text": "Koyu ten koruması (yüzü yukarı çekme, siyahı kaldırma)", "Weight": 0,
                     "ToolTip": "Açıkken panel koyu yüzü açmaz, siyah seviyesini kaldırmaz. Bu projeye kaydedilir. Eşikler henüz gerçek karede ölçülmedi."}),
        ui.CheckBox({"ID": "sc_paradesahne", "Text": "Low-key gece look'u: Parade tepesi esnesin (deneme)", "Weight": 0,
                     "ToolTip": "Kapalıyken Parade her karede 1022'ye oturur (eski kural). Açıkken yalnız şu üçü birlikteyse esner: bu kutu işaretli, ölçüm low-key gece ailesinde (ortanca <= 130) ve sahne güvenle gece. "
                                "Işık kaynağı (lamba, pencere, neon) varsa tepe 900'ün altına inmez; kaynaksız gecede en çok 650'ye iner; gündüzde hiç esnemez. Siyah değişmez, röportajda yüz pozu korunur. "
                                "11 PARLAKLIK yine tek işlem (Slope/Offset). Sonraki 'Rengi oluştur'dan itibaren geçerli. Gerçek Resolve'da denenmedi: önce kopya timeline'da dene."}),
        ui.CheckBox({"ID": "sc_matsiyah", "Text": "Mat look: siyah tabanı kalksın (70–130, deneme)", "Weight": 0,
                     "ToolTip": "Kapalıyken Parade'in siyahı hep 1'e oturur. Açıkken YALNIZ ölçüm mat look'a uyuyorsa (sahne belirsiz değil, koyu yüzeyler hâlâ ayrışıyor) siyah tabanı 90'a (70–130) kalkar; "
                                "parlak uç ve 11 PARLAKLIK tek işlem (Slope/Offset) aynı kalır. Otomatik kaldırma yok: bu kutuyu sen bilerek işaretlersin. Her açılışta kapalı başlar. "
                                "Sonraki 'Rengi oluştur'dan itibaren geçerli. Gerçek Resolve'da denenmedi: önce kopya timeline'da dene."}),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Sahne", "Weight": 0, "MinimumSize": [70, 0]}),
                                  ui.ComboBox({"ID": "sc_sahne", "ToolTip": "Otomatik: ölçüm sahneyi sınıflar (gündüz, kaynaklı gece, kaynaksız gece, röportaj); güven düşükse sınıf 'belirsiz': otomatik look yok, teal kapalı, ten 123°. "
                                               "Birini seçersen güven yüksek sayılır ve ölçümün yerine geçer. Seçim panel açıkken HER klip için geçerli (kaydedilmez); karışık filmde Otomatik'te bırak. "
                                               "Sonraki 'Rengi oluştur'dan itibaren. Gerçek Resolve'da denenmedi."}),
                                  ui.CheckBox({"ID": "sc_soguk", "Text": "Soğuk ışık kaynağı var", "Weight": 0,
                                               "ToolTip": "Sahnede görünür soğuk ışık (neon, ay ışığı, yağmurlu cam, teal duvar) varsa işaretle. Yalnız teal kuralına kanıt olur (varsayılan kapalı: DURUM referans_teal) "
                                                          "ve günlükteki look önerisini etkiler; tek başına gölgeye renk eklemez. Gündüzde ve belirsiz sahnede yine teal yok. Kaydedilmez."})]),
        ui.Button({"ID": "sc_dene", "Text": "5 look öner ve bu klipte dene", "Weight": 0, "StyleSheet": SEKME_SECILI,
                   "ToolTip": "Seçimlerden 5 ayar çıkarır, sırayla seçili klipte dener, ölçer. Sonunda klip önceki haline döner."}),
        baslik("2 · ÖNERİLER (tıkla: klibe uygula)"),
        ui.Button({"ID": "sc_k0", "Text": "—", "Enabled": False, "Weight": 0}),
        ui.Button({"ID": "sc_k1", "Text": "—", "Enabled": False, "Weight": 0}),
        ui.Button({"ID": "sc_k2", "Text": "—", "Enabled": False, "Weight": 0}),
        ui.Button({"ID": "sc_k3", "Text": "—", "Enabled": False, "Weight": 0}),
        ui.Button({"ID": "sc_k4", "Text": "—", "Enabled": False, "Weight": 0}),
        ui.HGroup({"Weight": 0}, [ui.Button({"ID": "sc_ab", "Text": "Önce ⇄ Sonra", "Enabled": False}),
                                  ui.Button({"ID": "sc_yay", "Text": "Bunu tüm filme yay ▸", "Enabled": False})]),
        baslik("3 · REVİZE (müşteri notu)"),
        ui.TextEdit({"ID": "sc_rev", "PlaceholderText": "Müşterinin yazdığını yapıştır: 2. sahne daha sıcak, 3. klipte yüzler koyu…",
                     "MinimumSize": [0, 80]}),
        ui.HGroup({"Weight": 0}, [ui.Button({"ID": "sc_rev_dosya", "Text": "Dosyadan al"}),
                                  ui.Button({"ID": "sc_rev_anla", "Text": "Anla"}),
                                  ui.Button({"ID": "sc_rev_uygula", "Text": "Kopyada uygula", "Enabled": False})]),
        baslik("SENARYO"),
        ui.TextEdit({"ID": "sc_sen", "PlaceholderText": "Senaryoyu yapıştır ya da dosyadan al (1. SAHNE. İÇ. EV - GECE …)", "MinimumSize": [0, 70]}),
        ui.HGroup({"Weight": 0}, [ui.Button({"ID": "sc_sen_dosya", "Text": "Dosyadan al"}),
                                  ui.Button({"ID": "sc_sen_yorumla", "Text": "Yorumla"}),
                                  ui.ComboBox({"ID": "sc_sen_sahne"}),
                                  ui.Button({"ID": "sc_sen_sec", "Text": "Seçimlere al", "Enabled": False})]),
        baslik("4 · MODEL (bu proje)"),
        ui.HGroup({"Weight": 0}, [ui.ComboBox({"ID": "sc_model"}), ui.CheckBox({"ID": "sc_kredi", "Text": "En az kredi", "Weight": 0})]),
        ui.HGroup({"Weight": 0}, [ui.ComboBox({"ID": "sc_sag"}), ui.ComboBox({"ID": "sc_mod"})]),
        ui.Label({"ID": "sc_durum", "Text": "", "WordWrap": True, "Weight": 1, "MinimumSize": [0, 150],
                  "Alignment": {"AlignTop": True, "AlignLeft": True}, "StyleSheet": "color: #c4c4c8; font-size: 13px;"}),
    ])])
win5.Hide()
WID6 = "ClaudeRenk6_" + CALISMA
win6 = disp.AddWindow({"ID": WID6, "WindowTitle": "85 Color Lab · Başla", "Geometry": [120, 100, 470, 700]}, [
    ui.VGroup({"Spacing": 6}, [
        baslik("NASIL BAŞLAMAK İSTERSİN?"),
        ui.Label({"Text": "Hepsi aynı yere çıkar: 5 look önerisi, öncesi/sonrası ve tüm filme yayma.", "WordWrap": True, "Weight": 0,
                  "StyleSheet": "color: #a8a8ad;"}),
        ui.Button({"ID": "gr_1", "Text": "1 · Seçerek ilerle\nDuygu, ışık, renk türü, tarz seç; sistem 5 look çıkarır.", "MinimumSize": [0, 52], "StyleSheet": SEKME}),
        ui.Button({"ID": "gr_2", "Text": "2 · Hazır look'tan seç\nStüdyo: MFY, film/DP ve kendi stillerin.", "MinimumSize": [0, 52], "StyleSheet": SEKME}),
        ui.TextEdit({"ID": "gr_prompt", "PlaceholderText": "Bir cümleyle anlat: hüzünlü, soluk, belgesel gibi…", "MinimumSize": [0, 56], "MaximumSize": [4000, 70]}),
        ui.Button({"ID": "gr_3", "Text": "3 · Yazdığımı anla\nSeçimleri doldurur ve 5 look dener.", "MinimumSize": [0, 52], "StyleSheet": SEKME}),
        ui.Label({"Text": "4 · Sadece boş node ağacı (rengi sen yaparsın)", "Weight": 0, "StyleSheet": "color: #c4c4c8;"}),
        ui.HGroup({"Weight": 0}, [ui.Button({"ID": "gr_4t", "Text": "Tüm kliplere (kopyada)", "MinimumSize": [0, 40], "StyleSheet": SEKME}),
                                  ui.Button({"ID": "gr_4b", "Text": "Yalnız seçili klibe", "MinimumSize": [0, 40], "StyleSheet": SEKME})]),
        ui.Button({"ID": "gr_5", "Text": "5 · Kendi look'unu oluştur\nReferans kare ya da video yükle.", "MinimumSize": [0, 52], "StyleSheet": SEKME}),
        ui.Button({"ID": "gr_6", "Text": "6 · Sistem önersin\nKlibe bakar, seçimleri kendisi yapar, 5 look dener.", "MinimumSize": [0, 52], "StyleSheet": SEKME}),
        ui.Label({"ID": "gr_durum", "Text": "", "WordWrap": True, "Weight": 1, "MinimumSize": [0, 80],
                  "Alignment": {"AlignTop": True, "AlignLeft": True}, "StyleSheet": "color: #c4c4c8; font-size: 13px;"}),
    ])])
win6.Hide()

# Küçük şerit (22 Aralık, kullanıcı: "panel çok yer kaplıyor, çalışamıyorum"). Ana pencere her satırın alt sınırı yüzünden ~684×837'nin
# altına inemiyor (Geometry ve Resize bu sınıra takılıyor) ve eski 'Küçült' yalnız bir bölümü gizleyip çerçeveyi bırakıyordu.
# Şerit ayrı, çok küçük bir pencere: hep üstte durur, ekranın sağ (ya da sol) kenarına yaslanır.
WID7 = "ClaudeRenk7_" + CALISMA
MINI_BOY = [330, 232]  # 23 Aralık: altı kamera, stil ve yoğunlukla dolduruldu (kullanıcı: 'önemli şeyleri koyabiliriz')
MINI_ALTIN = ("QPushButton { background-color: #e0a54a; color: #1a1408; border-radius: 8px; font-size: 13px; font-weight: bold;"
              " padding: 6px; } QPushButton:hover { background-color: #eab25c; } QPushButton:disabled { background-color: #5a4a30; }")
MINI_DUGME = ("QPushButton { background-color: transparent; color: #ececec; border: 1px solid #3a3a3d; border-radius: 8px;"
              " padding: 4px; font-size: 14px; } QPushButton:hover { border: 1px solid #666666; }")


def _mini_kur(kimlik, ustte):
    oz = {"ID": kimlik, "WindowTitle": "85 Color Lab", "Geometry": [40, 90, MINI_BOY[0], MINI_BOY[1]]}
    if ustte:
        oz["WindowFlags"] = {"Window": True, "WindowStaysOnTopHint": True}
    return disp.AddWindow(oz, [
        ui.VGroup({"Spacing": 5}, [
            ui.HGroup({"Weight": 0, "Spacing": 6}, [
                cark("mn_donen"),
                ui.Label({"ID": "mn_klip", "Text": "Klip: -", "Weight": 1, "MinimumSize": [40, 0],
                          "StyleSheet": "color: #ececec; font-size: 13px; font-weight: bold;"}),
                ui.Button({"ID": "mn_kenar", "Text": "⇆", "Weight": 0, "MinimumSize": [32, 28], "MaximumSize": [32, 28],
                           "StyleSheet": MINI_DUGME, "ToolTip": "Şeridi öbür kenara al"}),
                ui.Button({"ID": "mn_ac", "Text": "Aç", "Weight": 0, "MinimumSize": [44, 28], "MaximumSize": [44, 28],
                           "StyleSheet": MINI_DUGME, "ToolTip": "Paneli tam boyutta aç"})]),
            ui.HGroup({"Weight": 0, "Spacing": 6}, [
                ui.Button({"ID": "mn_olustur", "Text": "Rengi oluştur", "Weight": 1, "MinimumSize": [40, 30], "StyleSheet": MINI_ALTIN}),
                ui.Button({"ID": "mn_geri", "Text": "↶", "Weight": 0, "MinimumSize": [38, 30], "MaximumSize": [38, 30],
                           "StyleSheet": MINI_DUGME, "ToolTip": "Geri al"}),
                ui.Button({"ID": "mn_ileri", "Text": "↷", "Weight": 0, "MinimumSize": [38, 30], "MaximumSize": [38, 30],
                           "StyleSheet": MINI_DUGME, "ToolTip": "İleri al"})]),
            ui.ComboBox({"ID": "mn_kamera", "Weight": 0, "MinimumSize": [40, 26], "ToolTip": "Kamera (ana paneldeki Kamera ile aynı)"}),
            ui.ComboBox({"ID": "mn_stil", "Weight": 0, "MinimumSize": [40, 26], "ToolTip": "Stil (ana paneldeki Stil ile aynı)"}),
            ui.HGroup({"Weight": 0, "Spacing": 6}, [
                ui.Label({"Text": "Yoğunluk", "Weight": 0, "MinimumSize": [62, 0], "StyleSheet": "color: #c4c4c8; font-size: 12px;"}),
                ui.Slider({"ID": "mn_guc", "Minimum": 0, "Maximum": 150, "Value": 100, "Orientation": "Horizontal", "Weight": 1}),
                ui.Label({"ID": "mn_guc_v", "Text": "", "Weight": 0, "MinimumSize": [30, 0], "Alignment": {"AlignRight": True},
                          "StyleSheet": "color: #e0a54a; font-size: 13px; font-weight: bold;"})]),
            ui.Label({"ID": "mn_durum", "Text": "", "Weight": 0, "MinimumSize": [40, 0], "StyleSheet": "color: #c4c4c8; font-size: 12px;"}),
        ])])


win7 = None
for _ustte in (True, False):  # önce hep üstte; bu sürümde bayrak tanınmazsa bayraksız
    try:
        WID7 = "ClaudeRenk7%s_" % ("u" if _ustte else "n") + CALISMA
        win7 = _mini_kur(WID7, _ustte)
        win7.Hide()
        break
    except Exception:
        win7 = None
# ---- 85 Color Lab · Puan ve rapor penceresi (paket yaması; GERÇEK RESOLVE'DA DENENMEDİ). Mantık: claude_renk_geribildirim.py
WID8 = "ClaudeRenk8_" + CALISMA
win8 = disp.AddWindow({"ID": WID8, "WindowTitle": "85 Color Lab · Puan ve rapor", "Geometry": [700, 100, 470, 720]}, [
    ui.VGroup({"Spacing": 6}, [
        baslik("1 · BU RENGE PUAN VER"),
        ui.Label({"Text": "Panelin yaptığı rengi notla. Puan ve nedeni yerel deftere yazılır; rapora girebilir.",
                  "WordWrap": True, "Weight": 0, "MinimumSize": [0, 40], "StyleSheet": "color: #a8a8ad;"}),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Puan", "Weight": 0, "MinimumSize": [100, 0]}), ui.ComboBox({"ID": "rp_puan"})]),
        ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Neresi olmadı?", "Weight": 0, "MinimumSize": [100, 0]}), ui.ComboBox({"ID": "rp_alan"})]),
        ui.LineEdit({"ID": "rp_neden", "PlaceholderText": "Kısa neden: yüz karanlık, gölge yeşile kaçıyor, fazla sert…"}),
        ui.Button({"ID": "rp_puanla", "Text": "Puanı kaydet", "Weight": 0, "StyleSheet": IKINCIL}),
        baslik("2 · ÖNERİ / RAPOR"),
        ui.TextEdit({"ID": "rp_not", "PlaceholderText": "Önerin, bulduğun hata, istediğin özellik, bir ayarı neden değiştirdiğin…", "MinimumSize": [0, 80]}),
        ui.Label({"Text": "Rapora girecekler (kare ve görüntü girmez, hiçbir şey kendiliğinden gitmez):", "WordWrap": True,
                  "Weight": 0, "MinimumSize": [0, 40], "StyleSheet": "color: #a8a8ad;"}),
        ui.CheckBox({"ID": "rp_ayar", "Text": "Şu anki panel ayarlarım ve klibin ölçüleri (yalnız sayılar)", "Checked": True, "Weight": 0}),
        ui.CheckBox({"ID": "rp_puanlar", "Text": "Verdiğim puanlar ve Geliştir kayıtları", "Checked": True, "Weight": 0}),
        ui.CheckBox({"ID": "rp_profil", "Text": "Kendi profil ve stillerim (adlarda müşteri adı olabilir)", "Checked": False, "Weight": 0}),
        ui.CheckBox({"ID": "rp_kod", "Text": "Elle değiştirdiğim program dosyaları", "Checked": False, "Weight": 0}),
        ui.Button({"ID": "rp_hazirla", "Text": "Raporu hazırla (göndermeden önce içini gör)", "Weight": 0, "StyleSheet": ALTIN, "MinimumSize": [24, 40]}),
        ui.TextEdit({"ID": "rp_onizle", "ReadOnly": True, "MinimumSize": [0, 90]}),
        ui.HGroup({"Weight": 0, "Spacing": 6}, [ui.Button({"ID": "rp_ac", "Text": "Dosyayı Finder'da göster", "StyleSheet": IKINCIL}),
                                                 ui.Button({"ID": "rp_kapat", "Text": "Kapat", "Weight": 0, "StyleSheet": IKINCIL})]),
    ])])
win8.Hide()

I = dict(win.GetItems())
I.update(win2.GetItems())
I.update(win3.GetItems())
I.update(win4.GetItems())
I.update(win5.GetItems())
I.update(win6.GetItems())
I.update(win8.GetItems())
if win7 is not None:
    I.update(win7.GetItems())

for k in KAMERALAR:
    I["kamera"].AddItem(k)
    if win7 is not None:
        I["mn_kamera"].AddItem(k)
TARZLAR = list(YT.profiller().values())
for p_ in TARZLAR:
    I["tarz"].AddItem(p_["ad"] + (" (deneme)" if p_["id"] == "sade" or (KATMAN_ACIK and p_["id"] in ("grup", "timeline")) else "" if p_["durum"] == "hazir" else " (yakında)"))
I["tarz"].CurrentIndex = next((i for i, p_ in enumerate(TARZLAR) if p_["id"] == YT.secili(KIT)), 0)
for c in T["calisma"]:
    I["calisma"].AddItem(c[1])
for d in T["drt_adlari"]:
    I["drt"].AddItem("DRT " + d)
# Toplu işin hızı (17 Aralık, kullanıcı onayladı): İyi varsayılan, Hızlı ön izleme için
HIZ_ADLARI = ("İyi · her klip ölçülür, benzer kliplerden öğrenir (son teslim)",
              "Hızlı · kamera ve grup rengi yapıştırılır, klip başına yalnız 11 PARLAKLIK, parçalı ışık yok (ön izleme)")
for h_ in HIZ_ADLARI:
    I["tp_hiz"].AddItem(h_)
for h_ in ("İyi (son teslim)", "Hızlı (ön izleme)"):  # ana penceredeki kısa adlar, sıra HIZ_ADLARI ile aynı
    I["hiz"].AddItem(h_)
I["drt"].CurrentIndex = 1
M.calisma_uzayi_fn = lambda: I["calisma"].CurrentIndex  # kontrast pivotu: çalışma uzayının %18 orta grisi
for y in ("Claude (abonelik)", "Codex (ChatGPT aboneliği)", "Yerel (çevrimdışı)",
          "Claude (API anahtarı · ücretli)", "ChatGPT (API anahtarı · ücretli)", "Yerel yapay zekâ (LM Studio)"):
    I["yorum"].AddItem(y)
_yb = yorumlayici_bul()
I["yorum"].CurrentIndex = _yb[0]
BAGLANTI.update(durum=_yb[1], **{"not": _yb[2]})
try:
    I["baglan"].Hidden = _yb[1] in ("claude", "codex")  # bağlıysa düğme görünmez
except Exception:
    pass
for y in ("Bu klip", "Tüm klipler (timeline kopyasında)"):
    I["is_kapsam"].AddItem(y)
for a_ in ARACLAR:
    I["arac"].AddItem(a_)

try:  # kişinin tarif dosyası (ARRI_tarifleri.json) başlangıç stil gücü önerebilir: sinematik, yüksek yoğunluk
    _ag = AR.varsayilan(KIT).get("guc")
    if isinstance(_ag, (int, float)) and 0.5 <= _ag <= 1.5:
        M.VARSAYILAN["guc"] = float(_ag)
except Exception:
    pass

DURUM = {"P": dict(M.VARSAYILAN), "arac": {}, "nr": {}, "drt": {}, "liste": [], "sync": False, "ref": None, "kar": -1, "kar_t": 0.0, "gelismis": False,
         "klip_id": None, "imza": "", "imza_t": 0.0, "uygulanan": {}, "lut_imza": {}, "kur": {},
         "golge_teal_izin": True,  # False: eski sert kural (gölgede teal/mavi hata sayılır ve silinir); varsayılan: sahne gerçekten isterse gölgede HAFİF, kontrollü teal serbest (kullanıcı, 23 Aralık)
         "parade_sahneye_gore": False,  # True: "low-key gece look'u" seçili; güvenli gece sınıfında ve low-key ölçüsünde Parade tepesi doğal yerinde kalır (kaynaksız gece >= 650, ışık kaynaklı gece >= 900), yoksa 1022; varsayılan KAPALI = her karede 1022 (kullanıcı, 23 Aralık; "Seç ve öner" penceresinde kutu)
         "son_bakis_iki_model": False,  # True: son bakışta Üst akıl + Çalışan birlikte (eski sıkı denetim); varsayılan yalnız Üst akıl (19 Aralık 18:58)
         "son_bakis_parade_atla": True}  # False: Parade oturduysa da Üst akıl'ın son bakışı yapılır (eski); varsayılan: Parade 1–1022'ye oturduysa yapay zekâ bakmaz (kullanıcı, 20 Aralık: "parade doğruysa devam etsin")


GZ.GOLGE_TEAL_AYAR = DURUM  # göz modülü DURUM["golge_teal_izin"] bayrağını buradan okur
if RL is not None:  # referans look kararları: bayraklar DURUM'da (varsayılanlar RL.VARSAYILAN: sahne ölçümü AÇIK ama yalnız öneri; ten esnemesi, teal, mat siyah KAPALI)
    RL.AYAR = DURUM
    for _k, _v in RL.VARSAYILAN.items():
        DURUM.setdefault(_k, _v)

# ------------------------------------------------------------------ çalışma yuvarlağı
CARK = {"is": 0, "kare": 0, "an": 0.0, "yer": [I["donen"], I["donen2"]] + ([I["mn_donen"]] if win7 is not None else [])}


def cark_yaz(ozellik, deger):
    for e in CARK["yer"]:
        try:
            setattr(e, ozellik, deger)
        except Exception:  # pencere kapanmış olabilir
            pass


def nabiz():
    """Yuvarlağı bir adım döndürür. Bir düğmenin işi sürerken zamanlayıcı çalışmaz; bu yüzden uzun işlerin içinden sık sık
    çağrılır. Panel boştayken hiçbir şey yapmaz."""
    simdi = time.time()
    if CARK["is"] and simdi - CARK["an"] > 0.08:
        CARK["an"], CARK["kare"] = simdi, (CARK["kare"] + 1) % 4
        cark_yaz("Text", "◐◓◑◒"[CARK["kare"]])
        if not getattr(ARKA_IPLIK, "arka", False):
            _durdur_yokla()  # ■ Durdur: basış (düğme ya da dosya) en geç ~0,25 sn içinde fark edilir ve kilitlenir


def cark_ac(acik):
    """İş başlarken True, biterken False. İç içe işlerde yuvarlak en dıştaki bitince durur."""
    CARK["is"] += 1 if acik else -1
    if CARK["is"] == (1 if acik else 0):
        cark_yaz("StyleSheet", CARK_DOLU if acik else CARK_BOS)
        if not acik:
            cark_yaz("Text", "○")
    nabiz()


# Düğme işleri iç içe sayılır; en dıştaki bitince tek klip stabilizasyon kalkanı kapanır (stab_kalkan, aşağıda).
KALKAN = {"derin": 0, "tl": {}, "km": None, "km_alindi": False, "bellek": None, "uyarildi": False}


def calisirken(fn):
    """fn çalışırken yuvarlak döner; hata olsa da iş bitince durur."""
    def sar(*a, **k):
        # Uzun iş sürerken arayüz olay işlemez; o arada basılan düğmeler iş biter bitmez sırayla çalışıp paneli
        # "kendi kendine" ikinci kez çalıştırıyordu. İşin bitiminden hemen sonra gelen basışlar yok sayılır.
        if not CARK["is"] and time.time() - CARK.get("bitti", 0.0) < 0.3:
            return None
        if not KALKAN["derin"]:
            durdurma_temizle()  # önceki işten kalan Durdur isteği (dosya, kilit, düğme) yeni işi durdurmasın
            DURDUR["yarim"] = []
            CARK["no"] = CARK.get("no", 0) + 1
        cark_ac(True)
        KALKAN["derin"] += 1
        t0 = time.time()
        try:
            return fn(*a, **k)
        finally:
            KALKAN["derin"] -= 1
            if not KALKAN["derin"]:
                stab_kalkan_bitir()
                ogren_kaydet(sure=time.time() - t0, canli=bool(k.get("canli")))
            cark_ac(False)
            if not CARK["is"] and time.time() - t0 > 1.0:
                CARK["bitti"] = time.time()
            if not KALKAN["derin"]:
                durdurma_temizle()  # iş bitti: kilit, işaret dosyası ve düğme yazısı sıfırlanır (durdur_tik kuyruktaki basışı ayırt eder)
    return sar


DURDUR_YOLU = os.path.join(KIT, "durdur.istek")
DURDUR = {"istek": False, "yoklama": 0.0, "gorulen_no": -1, "tani_no": -1, "yarim": []}
DURDUR_YAZI, DURDUR_DURUYOR = "■ Durdur", "■ Duruyor…"


class Durduruldu(Exception):
    """■ Durdur istendi: yapay zekâ cevabı beklenirken (arkada_yz) beklemeyi bırakır; çağıran kendi 'yapılamadı' yoluna düşer."""

    def __str__(self):
        return "Durdur istendi"


def durdur_tani(gorulen, **ek):
    """Durdur'a iş sürerken basılınca panel basışı iş sırasında gördü mü? (22 Aralık, kullanıcı: "durdur çalışmıyor"; Resolve'un iş sırasında düğme
    olayını iletip iletmediği gerçek Resolve'da hiç denenmemişti.) raporlar/durdur_tani.jsonl'e bir satır: cevap bir sonraki gerçek kullanımda orada durur."""
    try:
        os.makedirs(RAPOR, exist_ok=True)
        with open(os.path.join(RAPOR, "durdur_tani.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(dict({"zaman": datetime.datetime.now().isoformat(timespec="seconds"), "is_no": CARK.get("no", 0), "gorulen": gorulen}, **ek),
                                ensure_ascii=False) + "\n")
    except Exception:
        pass


def _durdur_isle(kaynak):
    """Durdur isteğini KİLİTLER: düğme basılı kalmaz (ikinci basış isteği geri almaz), yazısı 'Duruyor…' olur, günlüğe yazılır."""
    if DURDUR["istek"]:
        return
    DURDUR["istek"], DURDUR["gorulen_no"] = True, CARK.get("no", 0)
    try:
        I["durdur"].Checked = False
        I["durdur"].Text = DURDUR_DURUYOR
    except Exception:
        pass
    durdur_tani(True, kaynak=kaynak, is_suren=bool(CARK["is"]))
    log(f"Durdur istendi ({kaynak}): şu anki adım biter bitmez duracak (yapay zekâ cevabı bekleniyorsa hemen bırakılır); klip kabul edilmiş son halinde kalır.")


def _durdur_yokla(zorla=False):
    """Durdur istenmiş mi: işaret dosyası ya da düğme. Bir kez görülen istek KİLİTLENİR (iş bitene kadar durur). zorla=False ise en çok 4 kez/sn yoklar."""
    if DURDUR["istek"]:
        return True
    simdi = time.time()
    if not zorla and simdi - DURDUR["yoklama"] < 0.25:
        return False
    DURDUR["yoklama"] = simdi
    kaynak = "dosya" if os.path.exists(DURDUR_YOLU) else None
    if kaynak is None:
        try:
            kaynak = "düğme" if I["durdur"].Checked else None
        except Exception:
            kaynak = None
    if kaynak:
        _durdur_isle(kaynak)
    return DURDUR["istek"]


def durdurma_istendi():
    """Durdurma ya 'Durdur' işaret dosyasıyla (Durdur.command ya da Resolve'daki Claude_Renk_Durdur scripti yazar) ya da paneldeki ■ Durdur düğmesiyle gelir.
    Uzun iş sürerken arayüz olay işlemeyebileceği için düğme Checked olarak OKUNUR; nabiz() bunu iş sürerken sık sık yoklar ve isteği kilitler."""
    return _durdur_yokla(True)


def durdurma_temizle():
    try:
        os.remove(DURDUR_YOLU)
    except OSError:
        pass
    DURDUR["istek"] = False
    durdur_birak()


def durdur_birak():
    try:
        I["durdur"].Checked = False
        I["durdur"].Text = DURDUR_YAZI
    except Exception:
        pass


def durdur_yarim(item):
    """Durdur yüzünden bu klibin inceleme ve Parade sabitleme adımları kısaldı (toplu işin sonunda söylenir)."""
    ad = klip_adi(item)
    if ad not in DURDUR["yarim"]:
        DURDUR["yarim"].append(ad)


def durdur_tik(ev=None):
    """Durdur'un basış olayı. İş sürerken işlenirse (iç içe) basış kilitlenir. İş biter bitmez gelen olay, iş sürerken basılıp kuyrukta beklemiş basıştır:
    iş onu gördüyse (okuyup durdurduysa) sessizce geçilir; görmediyse Resolve arayüzü iş sırasında düğme olayını iletmiyor demektir, söylenir ve
    raporlar/durdur_tani.jsonl'e yazılır. Bunun dışındaki basış iş yokken yapılmıştır."""
    if CARK["is"]:
        _durdur_yokla(True)
        return
    if time.time() - CARK.get("bitti", 0.0) < 0.5:
        no = CARK.get("no", 0)
        durdur_birak()
        if DURDUR["gorulen_no"] != no and DURDUR["tani_no"] != no:
            DURDUR["tani_no"] = no
            durdur_tani(False)
            log("■ Durdur'a iş sürerken basılmış ama panel basışı ancak iş bitince aldı: Resolve bu sırada düğme olaylarını iletmiyor. "
                "Çalışan bir işi hemen durdurmak için 85 Color Lab klasöründeki Durdur.command'ı çift tıkla (Dock'a sürükleyebilirsin).")
        return
    try:
        if I["durdur"].Checked:
            durdur_birak()
            log("Durdur: şu an çalışan bir iş yok. Uzun bir iş sürerken basınca şu anki adım biter, klip kabul edilmiş son halinde kalır.")
    except Exception:
        pass


SURE_YOLU = os.path.join(KIT, "toplu_sure.json")  # toplu işin klip başına süreleri: sonraki işin ilk tahmini için


def sure_oku():
    try:
        with open(SURE_YOLU, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def sure_kaydet(hiz, gecis):
    """Bu işin klip başına süreleri (en az 3 klipten) önceki kayıtla ortalanıp saklanır."""
    S = sure_oku()
    K = S.setdefault(hiz, {})
    for a, n in (("kur", "kur_n"), ("yapistir", "yapistir_n")):
        if gecis.get(n, 0) >= 3:
            v = gecis[a] / gecis[n]
            K[a] = round(v if not K.get(a) else 0.5 * K[a] + 0.5 * v, 2)
    try:
        with open(SURE_YOLU, "w", encoding="utf-8") as fh:
            json.dump(S, fh, ensure_ascii=False, indent=1)
    except OSError:
        pass


def sure_yaz(sn, kaldi=False):
    """Süre ve bitiş saati: '≈ 14 dk (bitiş ~08:45)', kaldi ile '≈ 14 dk kaldı (bitiş ~08:45)'."""
    sn = max(0, int(sn))
    bitis = (datetime.datetime.now() + datetime.timedelta(seconds=sn)).strftime("%H:%M")
    if sn < 90:
        ne = "1 dk'dan az"
    elif sn < 3600:
        ne = f"≈ {round(sn / 60)} dk"
    else:
        ne = f"≈ {sn // 3600} sa {round(sn % 3600 / 60)} dk"
    return f"{ne}{' kaldı' if kaldi else ''} (bitiş ~{bitis})"


BEKLEME = [0.0]  # toplu işte sabit beklemelerin toplam süresi (hız kararı için)


def dinlen(sn):
    """Bekler; beklerken yuvarlak dönmeye devam eder."""
    t0_ = time.time()
    while sn > 0:
        nabiz()
        time.sleep(min(sn, 0.05))
        sn -= 0.05
    BEKLEME[0] += time.time() - t0_


ARKA_IPLIK = threading.local()  # ArkaIs'in iş parçacığında arka=True: orada arayüze ve Resolve'a dokunulmaz, günlük satırları sırada bekler
BEKLEYEN_LOG = []


def arkada(fn, *a, **k):
    """Ağ ya da alt program işini ayrı iş parçacığında çalıştırıp sonucunu bekler. fn içinde Resolve çağrısı olmamalı."""
    return _arkada_bekle(False, fn, a, k)


def arkada_yz(fn, *a, **k):
    """arkada() ama yapay zekâ çağrıları için: ■ Durdur gelirse Durduruldu atar ve beklemeyi bırakır (22 Aralık, kullanıcı: "durdur çalışmıyor"; cevap
    dakikalarca sürebilir). Çağrı arkada kendi kendine biter, cevabı atılır."""
    return _arkada_bekle(True, fn, a, k)


def _arkada_bekle(durdurulur, fn, a, k):
    if durdurulur and not getattr(ARKA_IPLIK, "arka", False) and _durdur_yokla(True):
        raise Durduruldu()
    if getattr(ARKA_IPLIK, "arka", False):  # zaten arka iş parçacığındayız (ArkaIs): doğrudan çalıştır, yuvarlak ana iş parçacığında döner
        return fn(*a, **k)
    yanit = queue.Queue(maxsize=1)

    def calis():
        try:
            yanit.put((fn(*a, **k), None))
        except Exception as e:
            yanit.put((None, e))
    threading.Thread(target=calis, daemon=True).start()
    while True:
        nabiz()
        if durdurulur and _durdur_yokla():
            raise Durduruldu()
        try:
            sonuc, hata = yanit.get(timeout=0.05)
        except queue.Empty:
            continue
        if hata:
            raise hata
        return sonuc


M.NABIZ = nabiz  # LUT ve önizleme hesapları uzun sürer


class ArkaIs:
    """arkada() gibi ama başlatmak ile beklemek ayrı: iki ağ işi (Üst akıl ve Çalışan) AYNI ANDA yürür (19 Aralık, son onay hızı).
    fn içinde Resolve ya da arayüz çağrısı olmamalı; fn'in çağırdığı arkada() orada doğrudan çalışır, log() satırı sırada bekler ve bekle() yazar."""

    def __init__(self, fn, *a, **k):
        self.yanit = queue.Queue(maxsize=1)

        def calis():
            ARKA_IPLIK.arka = True
            try:
                self.yanit.put((fn(*a, **k), None))
            except Exception as e:
                self.yanit.put((None, e))
        threading.Thread(target=calis, daemon=True).start()

    def bekle(self):
        while True:
            nabiz()
            if _durdur_yokla():
                raise Durduruldu()
            try:
                sonuc, hata = self.yanit.get(timeout=0.05)
            except queue.Empty:
                continue
            while BEKLEYEN_LOG:
                log(BEKLEYEN_LOG.pop(0))
            if hata:
                raise hata
            return sonuc


def gunluk_dosyaya(msg):
    """Günlük kutusundakinin kopyası: KIT/panel_gunlugu.txt (son ~100 KB). Sorun olunca dosya gönderilir; kutudan kopyalamak gerekmez."""
    try:
        yol = os.path.join(KIT, "panel_gunlugu.txt")
        if os.path.exists(yol) and os.path.getsize(yol) > 300000:
            with open(yol, "rb") as fh:
                fh.seek(-100000, 2)
                son = fh.read()
            with open(yol, "wb") as fh:
                fh.write(son)
        with open(yol, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%H:%M:%S ") + str(msg) + "\n")
    except Exception:
        pass


def log(msg):
    if getattr(ARKA_IPLIK, "arka", False):  # arka iş parçacığı arayüze dokunmaz; ana iş parçacığı ArkaIs.bekle'de yazar
        BEKLEYEN_LOG.append(msg)
        return
    gunluk_dosyaya(msg)
    I["log"].PlainText = (I["log"].PlainText + "\n" if I["log"].PlainText else "") + msg
    ilk = str(msg).strip().split("\n")[0]
    if ilk:
        I["durum"].Text = ilk if len(ilk) <= 400 else ilk[:397] + "…"
        if DURUM.get("kucuk"):
            mini_esitle()
    try:
        I["log"].MoveCursor("End")
    except Exception:
        pass
    nabiz()


def kategoriler():
    k = sorted({s["kategori"] for s in STILLER}, key=K.ascii_tr)
    on = [x for x in ["Kendi Stillerim", "Ürettiklerim", KLU.KATEGORI] + MFY_KATLAR + RENK_KATLAR if x in k]
    return ["Hepsi"] + on + [x for x in k if x not in on]


def kategori_doldur():
    I["kategori"].Clear()
    for k in kategoriler():
        I["kategori"].AddItem(k)


def stil_listesi_doldur(sec_i=None):
    ks = kategoriler()
    kat = ks[I["kategori"].CurrentIndex] if 0 <= I["kategori"].CurrentIndex < len(ks) else "Hepsi"
    DURUM["liste"] = [i for i, s in enumerate(STILLER) if kat == "Hepsi" or s["kategori"] == kat]
    I["stil"].Clear()
    for i in DURUM["liste"]:
        I["stil"].AddItem(f"{STILLER[i]['kategori']} - {STILLER[i]['ad']}")
    if sec_i is not None and sec_i in DURUM["liste"]:
        I["stil"].CurrentIndex = DURUM["liste"].index(sec_i)


def secili_stil():
    i = I["stil"].CurrentIndex
    return DURUM["liste"][i] if 0 <= i < len(DURUM["liste"]) else 0


def karistir_doldur():
    I["karistir"].Clear()
    I["karistir"].AddItem("- karistirma yok -")
    for s_ in STILLER:
        I["karistir"].AddItem(f"{s_['kategori']} - {s_['ad']}")


def kar_degisti(ev=None):
    DURUM["kar"] = I["karistir"].CurrentIndex - 1
    DURUM["kar_t"] = I["s_kar"].Value / 100.0
    I["s_kar_v"].Text = f"%{I['s_kar'].Value}"


def etkin_E(stil_i=None):
    """Seçili stil; karıştırma açıksa ikinci stille harmanlanmış hali."""
    stil_i = secili_stil() if stil_i is None else stil_i
    E = STILLER[stil_i]
    if 0 <= DURUM["kar"] < len(STILLER) and DURUM["kar"] != stil_i and DURUM["kar_t"] > 0:
        E = M.karistir(E, STILLER[DURUM["kar"]], DURUM["kar_t"])
    return E


def p_to_ui():
    DURUM["sync"] = True
    for id_, _, mn, mx, sc, key in SL:
        I[id_].Value = max(mn, min(mx, int(round(DURUM["P"][key] * sc))))
        I[id_ + "_v"].Text = (f"{DURUM['P'][key] * 100:.0f}" if key == "guc" else
                              f"{DURUM['P'][key]:.2f}" if sc > 1 else f"{DURUM['P'][key]:.0f}")
    try:
        I["parcali"].Checked = bool(DURUM["P"].get("parcali", 1))
    except Exception:
        pass
    DURUM["sync"] = False


def ui_to_p(ev=None):
    if DURUM["sync"]:
        return
    for id_, _, mn, mx, sc, key in SL:
        DURUM["P"][key] = I[id_].Value / sc
        I[id_ + "_v"].Text = (f"{DURUM['P'][key] * 100:.0f}" if key == "guc" else
                              f"{DURUM['P'][key]:.2f}" if sc > 1 else f"{DURUM['P'][key]:.0f}")


def stil_degisti(ev=None):
    s = STILLER[secili_stil()]
    I["tarif"].Text = f"{s.get('tarif', '')}  ({s.get('kaynak', '')})" + (f"  Not: {s['notlar']}" if s.get("notlar") else "")
    if s.get("P"):
        DURUM["P"] = dict(M.VARSAYILAN, **s["P"])
        DURUM["uretim_P"] = list(s["P"]) if s.get("kutuphane") or s.get("dp") else None
        p_to_ui()
    elif DURUM.get("uretim_P"):
        DURUM["P"].update({k: M.VARSAYILAN[k] for k in DURUM["uretim_P"] if k in M.VARSAYILAN})
        DURUM["uretim_P"] = None
        p_to_ui()


def kamera_bilgi():
    k = I["kamera"].CurrentIndex
    w = I["calisma"].CurrentIndex
    ws = T["calisma"][w]
    if log_kamera(k):
        cs, gm = T["kameralar"][k][3]
        I["kbilgi"].Text = (f"01 CST IN: {KAMERALAR[k]} → {ws[1]}  ·  04 DRT: Claude film ({T['drt_adlari'][I['drt'].CurrentIndex]})\n"
                            f"Resolve CST karsiligi: Input {cs} / {gm} → {ws[2][0]} / {ws[2][1]}")
    elif k == K_DLOGM:
        lut = dji_lut()
        I["kbilgi"].Text = ("01 CST kapali · 04 DRT: DJI'nin D-Log M → Rec.709 dönüşümü"
                            + ((" (Resolve eğrileriyle): " if lut_araclari(lut) else " (LUT): ") + os.path.basename(lut) if lut else
                               ": BULUNAMADI (DJI'nin resmi LUT'unu LUT klasorune ya da 85 Color Lab klasorune koy)"))
        if lut and (uyari := dji_lut_notu()):
            I["kbilgi"].Text += "\n" + uyari
    else:
        I["kbilgi"].Text = "Rec.709 klip: 01 CST ve 04 DRT kapali, LOOK dogrudan uygulanir."
    md = DURUM.get("meta") or {}
    parca = [x for x in (md.get("uretici"), md.get("Video Codec"), md.get("Resolution"), md.get("FPS") and f"{md['FPS']} fps",
                         md.get("Bit Depth") and f"{md['Bit Depth']}-bit", md.get("iso") and f"ISO {md['iso']}",
                         md.get("wb") and f"WB {md['wb']}") if x]
    if parca:
        I["kbilgi"].Text += "\nKamera bilgisi: " + " · ".join(parca)
    for n_ in md.get("notlar", []):
        I["kbilgi"].Text += "\n" + n_


def ref_etiketi():
    """Referansın adı ve renk şeridi."""
    r_ = DURUM["ref"]
    if not r_:
        return REF_BOS
    serit = "".join(f'<span style="background-color:{h}">&nbsp;&nbsp;&nbsp;&nbsp;</span>' for h, _ in r_.get("palet") or [])
    return f"Referans: {html.escape(r_['ad'])}" + (f"<br>{serit}" if serit else "")


def klip_bilgi(ev=None):
    proj, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    if not item:
        I["klip"].Text = "Klip: secili klip yok (Color sayfasinda bir klip sec)"
        return None
    k, neden = kamera_tahmin(item)
    hk = kamera_hafiza(hafiza_oku().get("kamera", {}), item)
    if hk is not None and (k is None or hk != k):
        k, neden = hk, "bu projede daha once secilen"
    md = meta(item)
    if k is None and md.get("kamera_ipucu") is not None:
        k, neden = md["kamera_ipucu"], "metadata: " + md.get("uretici", "")
    if k is not None:
        I["kamera"].CurrentIndex = k
    n = item.GetNodeGraph(1).GetNumNodes()
    ref = f"  ·  referans: {DURUM['ref']['ad']}" if DURUM["ref"] else ""
    I["klip"].Text = f"Klip: {klip_adi(item)}  ·  {n} node  ·  kamera: {neden}{ref}"
    I["refetiket"].Text = ref_etiketi()
    DURUM["meta"] = md
    kamera_bilgi()
    adim_goster(item)
    return item


def meta(item):
    """Kamera metadata'sı: ISO, beyaz dengesi, üretici, codec. Bulamadığını boş geçer."""
    mpi = item.GetMediaPoolItem() if item else None
    out = {}
    if not mpi:
        return out
    try:
        m = mpi.GetMetadata() or {}
    except Exception:
        m = {}
    al = lambda *ks: next((str(m[k_]) for k_ in ks if m.get(k_)), "")
    out["iso"] = al("ISO")
    out["wb"] = al("White Point (Kelvin)", "White Balance", "Color Temperature")
    out["uretici"] = al("Camera Manufacturer", "Camera Type")
    out["gamma"] = al("Gamma Notes", "Color Space Notes")
    for k_ in ("Video Codec", "Resolution", "FPS", "Bit Depth"):
        try:
            out[k_] = mpi.GetClipProperty(k_) or ""
        except Exception:
            pass
    u = (out["uretici"] + " " + out["gamma"]).lower()
    ipucu = None
    if "s-log3" in u or "slog3" in u or "sony" in u:
        ipucu = 0
    elif "logc4" in u:
        ipucu = 4
    elif "arri" in u or "logc" in u:
        ipucu = 3
    elif "canon" in u:
        ipucu = 7
    elif "panasonic" in u or "v-log" in u:
        ipucu = 9
    elif "fuji" in u:
        ipucu = 10
    elif "nikon" in u:
        ipucu = 12
    elif "apple" in u or "iphone" in u:
        ipucu = 14
    out["kamera_ipucu"] = ipucu
    notlar = []
    try:
        iso = float(re.sub(r"[^0-9.]", "", out["iso"]) or 0)
        if iso >= 3200:
            notlar.append(f"ISO {iso:.0f}: gurultu olabilir, 03 ELLE'den once Noise Reduction dusun")
    except ValueError:
        pass
    try:
        wb = float(re.sub(r"[^0-9.]", "", out["wb"]) or 0)
        if 0 < wb < 4000:
            notlar.append(f"WB {wb:.0f}K: tungsten/ic mekan cekimi, 02 DENGE'yi az kullan ki sicaklik kalsin")
        elif wb > 6500:
            notlar.append(f"WB {wb:.0f}K: golge/bulutlu, goruntu serin gelebilir")
    except ValueError:
        pass
    out["notlar"] = notlar
    return out


# ------------------------------------------------------------------ uygulama

def claude_agaci(g):
    """Panelin ağacı mı: 9–10 node'luk eski LUT ağacı ya da gerçek araçlı 11 node."""
    return bool(g) and (g.GetNumNodes() in (9, 10) or gercek(g))


def gercek(g):
    """Gerçek Resolve araçlı ağaç (CST, eğriler, Hue eğrileri, NR, Glow, Film Grain; son node 11 PARLAKLIK). Sonuna node
    eklenmiş olabilir."""
    if not (X.var() and g):
        return False
    n = len(X.AGAC)
    if g.GetNumNodes() >= n and all(X.ayir(g.GetNodeLabel(i + 1))[0] == X.AGAC[i] for i in (0, 7, 8, 9, 10)):
        return True
    for kimlik in ("sade", "grup", "timeline"):  # çalışma tarzı ağaçları: adlar profildeki sırayla eşleşir
        ad = YT.agac_nodlari(kimlik)
        if ad and g.GetNumNodes() >= len(ad) and all(X.ayir(g.GetNodeLabel(i + 1))[0] == a for i, a in enumerate(ad)):
            return True
    return False


def tarz_nodlari():
    """Seçili çalışma tarzının node adları; Klasik'te None (tam ağaç, davranış eskisi gibi)."""
    try:
        return YT.agac_nodlari(YT.secili(KIT))
    except Exception:
        return None


def ad_no(g, ad):
    """Ağaçta panel node'unun (ada göre) numarası; yoksa 0."""
    for i in range(1, (g.GetNumNodes() if g else 0) + 1):
        if X.ayir(g.GetNodeLabel(i))[0] == ad:
            return i
    return 0


def yeni_agac(item, deger=None):
    """Gerçek araçlı ağacı kurar. Kullanıcı Gelişmiş'ten kendi 11 node'luk şablonunu kaydettiyse o, yoksa panelin ürettiği.
    deger: araç değerleri, ağaçla birlikte yazılır. Klipteki renk silinir; çağıran önce yedek alır. Kurulamazsa None."""
    if not X.var():
        return None
    yol = os.path.join(tempfile.gettempdir(), f"claude_renk_agac_{os.getpid()}.drx")
    nodlar = tarz_nodlari()
    kendi = None if nodlar else resimli_stilller(SABLON, "Claude_11node")  # kısa tarzda kullanıcının tam şablonu kullanılmaz
    unut(item)
    try:
        if not kendi:
            X.agac_kur(os.path.join(SABLON, REF_SABLON + ".drx"), yol, nodlar)
            if deger:
                X.degistir(yol, yol, deger)
                if not nodlar and sis_guc_deger(deger.get(X.SIS)) > 0:
                    X.sis_ekle(yol, yol, deger[X.SIS]["guc"])  # Sis açıksa yeni ağaca da konur
        stab_kalkan(item)
        if not X.drx_uygula(item.GetNodeGraph(1), os.path.splitext(kendi[-1])[0] + ".drx" if kendi else yol, 0, log):
            log("Gerçek araçlı ağaç: Resolve .drx'i uygulamadı (ApplyGradeFromDRX False" + (f", Resolve {'.'.join(str(x) for x in (RESOLVE_SURUM or ())[:3])}" if RESOLVE_SURUM else "")
                + "); LUT'lu eski ağaç kullanılıyor (09 KORUMA'lı).")
            return None
        g = item.GetNodeGraph(1)
        if not gercek(g):
            ad_ = [g.GetNodeLabel(i + 1) for i in range(min(4, g.GetNumNodes()))] if g else []
            log(f"Gerçek araçlı ağaç: .drx uygulandı ama node adları beklenenle uyuşmuyor (node sayısı {g.GetNumNodes() if g else 0}, ilk adlar {ad_}); LUT'lu eski ağaç kullanılıyor.")
            return None
        halation_ac(item, {"ac": False})  # Halation kaldırıldı: varsa kapalı kalır
        glow_ac(item, (deger or {}).get(X.AGAC[8]))  # 09 GLOW: Glow kaydırıcısı 0 ise kapalı gelir
        sis_ac(item, (deger or {}).get(X.SIS))  # 13 SİS: ağaçta varsa Sis kaydırıcısına göre açık/kapalı
        if deger and not kendi and arac_lutlari(item, deger):
            DURUM["arac"][klip_kimlik(item)] = arac_kodu(deger)
        return g
    except Exception as e:
        log(f"Gerçek araçlı ağaç kurulamadı ({e}); LUT'lu şablon kullanılıyor.")
        return None


def yukseltilir(g):
    """Eski LUT ağacı, yalnız panelin araçlarını taşıyorsa yenisiyle değiştirilebilir. Elle eklenmiş araç varsa dokunulmaz."""
    return (X.var() and not gercek(g) and g.GetNumNodes() in (9, 10) and panel_agaci_taniniyor(g)
            and all(str(a).startswith(("Primary", "Saturation, Hue", "LUT: ")) for i in range(1, g.GetNumNodes() + 1) for a in g.GetToolsInNode(i) or []))


def yenilenecek(g):
    """Klipte panelin güncel ağacından farklı bir node düzeni mi var (eski panel ağacı ya da elle kurulmuş)."""
    return bool(X.var() and g and not gercek(g) and not bos_grade(g))


def _renk_grafigi_dolu(gg):
    """Grup ya da timeline node grafiğinde renk var mı (birden çok node ya da tek node'da LUT/araç). Okunamazsa False."""
    if not gg:
        return False
    n = int(gg.GetNumNodes() or 0)
    return n > 1 or (n == 1 and bool(gg.GetLUT(1) or gg.GetToolsInNode(1)))


def renk_grubundan_cikar(item, sessiz=False):
    """Yeni renk sıfırdan kurulurken (15 Aralık, kullanıcı: "yeni bir şey denerken sıfırlayarak başlasın"): klip, rengi dolu bir renk
    grubundaysa gruptan çıkarılır. Grubun klip öncesi ve sonrası rengi (ör. eski yeşil look) yeni rengin üstüne binmesin, ölçüm sıfır
    görüntüden alınsın. Grubun kendisine ve öbür üyelerine dokunulmaz; stabilizasyon bundan etkilenmez (ölçüldü). Grubun adı ya da ""."""
    try:
        gr = item.GetColorGroup()
        if not gr:
            return ""
        if YT.secili(KIT) == "grup" and KT.panelin_grubu(gr):
            return ""  # Grup tarzı: panelin kendi renk grubu (ortak look) yerinde kalır
        dolu = False
        for al in ("GetPreClipNodeGraph", "GetPostClipNodeGraph"):
            try:
                dolu = dolu or _renk_grafigi_dolu(getattr(gr, al)())
            except Exception:
                pass
        if not dolu or not item.RemoveFromColorGroup():
            return ""
        ad = str(gr.GetName() or "adsız grup")
    except Exception:
        return ""
    if not sessiz:
        log(f"{klip_adi(item)}: '{ad}' renk grubundan çıkarıldı, grubun eski rengi yeni rengin üstüne binmesin. Geri koymak için klibe sağ tık › Groups.")
    return ad


def timeline_rengi_uyar(tl):
    """Timeline'ın kendi node'larında renk varsa (timeline başına bir kez) uyarır: bütün kliplerin üstüne biner, ölçüm onu da görür.
    Panel onu silmez, çünkü bütün klipleri değiştirir."""
    try:
        uy = DURUM.setdefault("tl_renk_uyarildi", set())
        tid = tl.GetUniqueId()
        if tid in uy:
            return
        uy.add(tid)
        if _renk_grafigi_dolu(tl.GetNodeGraph()) and not (YT.secili(KIT) == "timeline" and KT.panelin(tl.GetNodeGraph(), katman_nodlari(), X.ayir)):
            log(f"UYARI · '{tl.GetName()}' timeline'ının kendi renk node'larında renk var: bütün kliplerin üstüne biner ve ölçüm onu da görür. "
                "Panel onu silmez; sıfırdan istiyorsan Color sayfasında Timeline node'larını sıfırla.")
    except Exception:
        pass


def eski_duzeni_sil(item, yedek=True):
    """Klibin rengini önce Galeri'ye still olarak kaydeder, sonra node'ları sıfırlar. Still alınamazsa hiçbir şey silinmez.
    Tamamsa "" döner."""
    proj, tl = ctx()
    if not tl or klip_kimlik(tl.GetCurrentVideoItem()) != klip_kimlik(item):
        return "oynatma kafası bu klibin üstünde değil, eski renk silinmedi"
    if (item.GetCurrentVersion() or {}).get("versionType") != 0:
        return "uzak renk sürümü, dokunulmadı"  # sıfırlamak aynı sürümü kullanan başka timeline'ları da bozar
    if yedek:
        yedek_al(item, "yenile")  # '↶ Geri al' için
    still = tl.GrabStill()
    if not still:
        return "still alınamadı, eski renk silinmedi"
    try:
        album = proj.GetGallery().GetCurrentStillAlbum()
        album.SetLabel(still, f"{klip_adi(item)} · eski renk · {datetime.datetime.now():%d.%m %H:%M}")
    except Exception:
        pass  # etiket yazılamasa da still Galeri'de durur
    stab_kalkan(item)
    if not item.GetNodeGraph(1).ResetAllGrades():
        return "eski node düzeni sıfırlanamadı"
    unut(item)
    kid = klip_kimlik(item)
    for ad in ("adim", "kur", "nr"):
        DURUM.get(ad, {}).pop(kid, None)
    DURUM["yenilendi"] = True
    return ""


def unut(item):
    """Klibin rengi panelin yazdığından başka bir yerden değişti (yedek, sürüm, yeni ağaç): yazılanların kaydı geçersiz."""
    kid = klip_kimlik(item)
    DURUM["arac"].pop(kid, None)
    DURUM["lut_imza"].pop(kid, None)
    DURUM.get("parade_son", {}).pop(kid, None)


def lut_araclari(yol):
    """LUT'un gerçek araçlara uydurulmuş değerleri (LUT_araclar.json). Kayıtta yoksa ya da dosya değiştiyse None: LUT kalır."""
    if DURUM.get("lut_arac") is None:
        try:
            with open(os.path.join(KIT, "LUT_araclar.json"), encoding="utf-8") as fh:
                DURUM["lut_arac"] = json.load(fh)["lutlar"]
        except (OSError, ValueError, KeyError):
            DURUM["lut_arac"] = {}
        try:  # kişisel katman: güncelleme bu dosyaya dokunmaz
            with open(os.path.join(KIT, "LUT_araclar_ek.json"), encoding="utf-8") as fh:
                DURUM["lut_arac"].update(json.load(fh)["lutlar"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        for e in mfy_kutuphane_oku():
            DURUM["lut_arac"][os.path.basename(e["lut"])] = {"md5": e["md5"], "deger": e["deger"]}
        for e in list(LS.STILLER) + ek_looklar():  # 85 Look Seti ve kişisel ek looklar: dosya yok, md5 doğrulaması yok
            DURUM["lut_arac"][LS.anahtar(e)] = {"md5": None, "deger": e["deger"]}
        for ad in DJI_YERLESIK.values():  # resmî DJI dosyası yokken yazılan eşdeğer .cube: dosya doğrulaması yok
            if ad in DURUM["lut_arac"]:
                DURUM["lut_arac"][yerlesik_ad(ad)] = {"md5": None, "deger": DURUM["lut_arac"][ad]["deger"]}
    k_ = DURUM["lut_arac"].get(os.path.basename(yol or ""))
    if not k_:
        return None
    if k_.get("md5") is not None and k_.get("yol") != yol:  # açılışta bir kez doğrulanır (Look Seti kaydında dosya yok)
        with open(yol, "rb") as fh:
            if hashlib.md5(fh.read()).hexdigest() != k_["md5"]:
                return None
        k_["yol"] = yol
    return k_["deger"]


def donusum_lut(ad, k, w, d):
    """01 ya da 04'ün LUT hali: efekt yerinde kullanıcının kendi efekti varsa ya da Resolve'un CST'si kamerayı tanımıyorsa."""
    cw = T["calisma"][w][0]
    if ad == X.AGAC[0]:
        return M.cst_lut(os.path.join(CL, "cst", f"CST_{T['kameralar'][k][0]}_{cw}.cube"), k, w, T)
    return M.drt_lut(os.path.join(CL, "cst", f"DRT_{cw}_{T['drt_adlari'][d]}.cube"), w, T, d)


def donusum_degeri(item, k, w, d, gamut=None):
    """01 CST IN ve 04 DRT: kamera dönüşümü Color Space Transform, film tonu Custom Curves. DJI D-Log M'de dönüşümün tamamı 04'te."""
    bir, dort = {}, {}
    if log_kamera(k):
        bir, dort = M.cst_araci(k, w) or {"lut": donusum_lut(X.AGAC[0], k, w, d)}, M.drt_araci(w, d, T, gamut)
    elif k == K_DLOGM:
        yol = dji_lut(item)
        v = lut_araclari(yol)
        dort = M.dji_araclari(v) if v else {"lut": yol}
    return {X.AGAC[0]: {"arac": bir, "yedek": [k, w, d]}, X.AGAC[3]: {"arac": dort, "yedek": [k, w, d]}}


def arri_coz(E):
    """Kişinin KENDİ bilgisayarında ARRI Blockbuster LUT'ları varsa, tarifi (ARRI_tarifleri.json) olan look'u onlardan pişirir:
    lut_yol pişmiş .cube olur ve look 05'te LUT olarak kurulur (araç tarifinden daha doğru). Tarif ya da LUT yoksa E aynen döner
    (panelin araç tarifi). Sonuç ve neden günlüğe bir kez yazılır."""
    ad = (E or {}).get("ad")
    if not ad:
        return E
    onb = DURUM.setdefault("arri", {})
    if E.get("kendi_lut"):  # bu bilgisayarın LUT'u: bozuksa look sessizce tarafsız kalmasın, nedeni günlüğe yazılsın
        yol = E.get("lut_yol")
        if yol not in onb:
            try:
                n_, d_ = M.cube_oku(yol)
                onb[yol] = (yol if n_ >= 2 and len(d_) == n_ ** 3 else None, False)
            except Exception:
                onb[yol] = (None, False)
            if onb[yol][0] is None:
                log(f"UYARI: {ad}: LUT dosyası okunamadı ya da bozuk ({yol}); bu look uygulanmadı.")
        return E if onb[yol][0] else dict(E, lut_yol=None)
    if ad not in onb:
        try:
            yol, saf, mesaj = AR.pisir(KIT, ad, lut_koku(), M)
        except Exception as e:  # pişirme hiçbir zaman kurulumu düşürmesin
            yol, saf, mesaj = None, False, f"ARRI karışımı pişirilemedi ({type(e).__name__}: {e}) → panelin araç tarifi kullanıldı"
        onb[ad] = (yol, saf)
        if mesaj:
            log(f"{ad}: {mesaj}")
    yol, saf = onb[ad]
    return dict(E, lut_yol=yol, lut_temiz=not saf) if yol else E


def look_lutleri(klasor, E, P, n3=25):
    return M.look_lutleri(klasor, arri_coz(E), P, n3)


def look_degeri(E, PL):
    """05–08: look katmanı. Araç değerleri hazır olmayan bir MFY Special LUT'u 05'te LUT olarak kalır."""
    E = arri_coz(E)
    if katman_nodlari():  # Grup / Timeline: look paylaşılır, klip başına ten döndürmesi taşıyamaz (ten_oto hep 0)
        PL = dict(PL or {}, ten_oto=0, uc_sabit=1)  # 05 eğrisi uçlarda sabit: ucu 11 oturtur (look 11'den sonra gelir)
    yol = E.get("lut_yol")
    mfy = lut_araclari(yol) if yol else None
    A = M.look_araclari(E, PL, mfy)
    if yol and not mfy:
        A["05"] = {"lut": look_lutleri(os.path.join(CL, "look"), E, PL, 25)["05"]}
    return {X.AGAC[int(a) - 1]: {"arac": v} for a, v in A.items()}


def cikis_degeri(c):
    """11 PARLAKLIK (DRX ile): araç YOK (Custom Curves ve Soft Clip ikisi de Curves paletinde; renk_degerleri node'daki eskilerini siler)
    ve ölçüm kaydının node adındaki görünmez işareti (cikis_kodu). Tek işlem olan seviye ayarı Primaries'e cikis_yaz'da, CDL ile yazılır
    (DRX yazımı node'un CDL'ini sildiği için ondan sonra)."""
    c = seviye(c)
    return {X.AGAC[-1]: {"arac": M.cikis_araci(c), "isaret": cikis_kodu(c)}}


HALATION_USTSINIR = 0.6
HALATION_LOOKLARI = ("2383", "kodak", "fuji", "film", "bleach", "vision", "cinestill", "kopya", "expired")


def halation_degeri(E, PL):
    """Halation kaldırıldı (19 Aralık, kullanıcı: "Olmasın Halation"): ağaçtaki eski 12 HALATION node'u (olan klipte) kapalı kalır, panelin
    hiçbir ayarı, kaydırıcısı ya da look'u onu açmaz; yeni kurulan ağaca da kapalı gelir."""
    return {"guc": 0.5, "ac": False}


GLOW_ALT = 0.25  # Glow açıksa en az bu güç: açılınca etkisi görünsün (kullanıcı: "açtığı zaman olduğunu görsün")


def glow_acik(PL):
    """09 GLOW varsayılan KAPALI (19 Aralık, kullanıcı: "kapalı gelsin, isterse açsın"; Glow'lu mu glow'suz mu onun seçeneği). Glow kaydırıcısı > 0 ise açılır.
    Kapalıyken node ağaçta durur ama devre dışıdır: Glow efekti işlenmez (parlakların tepesini ve siyahları etkileyemez)."""
    return float((PL or {}).get("glow", 0.0) or 0.0) > 0.0


def glow_guc(PL):
    g = float((PL or {}).get("glow", 0.0) or 0.0)
    return round(max(g, GLOW_ALT), 2) if g > 0 else 0.0


def glow_ac(item, deger):
    """09 GLOW node'unun açık/kapalı durumunu panelin kararına çeker (guc > 0 açık). Ağaçta yoksa dokunmaz; açık/kapalı yeni mi değişti döner (None: bilinmiyor)."""
    g = item.GetNodeGraph(1) if item else None
    if not g or deger is None:
        return None
    for i in range(1, g.GetNumNodes() + 1):
        if X.ayir(g.GetNodeLabel(i))[0] == X.AGAC[8]:
            ac = float(deger.get("guc", 0.0) or 0.0) > 0.0
            g.SetNodeEnabled(i, ac)
            onceki = DURUM.setdefault("glow_acik", {}).get(klip_kimlik(item))
            DURUM["glow_acik"][klip_kimlik(item)] = ac
            return None if onceki is None else onceki != ac
    return None


SIS_ALT = 0.1  # Sis açıksa en az bu güç: açılınca etkisi görünsün (Glow'daki GLOW_ALT gibi)


def sis_acik(PL):
    """13 SİS (Cinematic Haze) varsayılan KAPALI (22 Aralık, kullanıcı: "sis efektini açabilmeliyiz"; Glow gibi kapalı gelir). Sis kaydırıcısı > 0 ise açılır.
    Efekt ağır (her karede yapay zekâ derinlik haritası): kapalıyken node işlenmez, hiç açılmamış klipte node ağaçta bile yoktur."""
    return SIS_DESTEK and float((PL or {}).get("sis", 0.0) or 0.0) > 0.0


def sis_guc(PL):
    s = float((PL or {}).get("sis", 0.0) or 0.0)
    return round(min(1.0, max(s, SIS_ALT)), 2) if s > 0 and SIS_DESTEK else 0.0  # Cinematic Haze 20.2 ile geldi: eski Resolve'da hep 0


def sis_guc_deger(d):
    return float((d or {}).get("guc", 0.0) or 0.0)


def sis_ac(item, deger):
    """13 SİS node'unun açık/kapalı durumunu panelin kararına çeker (guc > 0 açık). Ağaçta yoksa dokunmaz; yapılırsa True döner."""
    g = item.GetNodeGraph(1) if item else None
    if not g or deger is None:
        return None
    no = ad_no(g, X.SIS)
    if not no:
        return None
    g.SetNodeEnabled(no, sis_guc_deger(deger) > 0.0)
    return True


def sis_olcum_kapat():
    """Ölçüm karesi sissiz alınır (Parade 1–1022 ve yüz/orta ton ölçümleri sisle bozulmasın, 11 PARLAKLIK sisi geri sıkıştırmasın). Sis açıksa
    13 SİS'i kısa süre kapatır ve (graf, node no) döner; sis_olcum_ac geri açar. Sis kapalıysa (varsayılan) hiçbir şey yapmaz."""
    try:
        if not sis_acik(DURUM.get("P")):
            return None
        proj_, tl_ = ctx()
        it_ = tl_.GetCurrentVideoItem() if tl_ else None
        g_ = it_.GetNodeGraph(1) if it_ else None
        no_ = ad_no(g_, X.SIS) if g_ else 0
        if no_ and g_.SetNodeEnabled(no_, False):
            dinlen(0.15)
            return (g_, no_)
    except Exception:
        pass
    return None


def sis_olcum_ac(kapanan):
    if kapanan:
        try:
            kapanan[0].SetNodeEnabled(kapanan[1], True)
        except Exception:
            pass


def halation_ac(item, deger):
    """Node'un açık/kapalı durumunu panelin kararına çeker (ağaçta yoksa dokunmaz)."""
    g = item.GetNodeGraph(1)
    for i in range(len(X.AGAC) + 1, (g.GetNumNodes() if g else 0) + 1):
        if X.ayir(g.GetNodeLabel(i))[0] == X.HALATION:
            g.SetNodeEnabled(i, bool(deger["ac"]))
            return True
    return False


def arac_degerleri(item, E, PL, k, w, d, nr=0.0, cikis=None, gamut=None):
    """Gerçek ağaçta panelin yönettiği bütün node'ların değerleri (02 ve 03 Color Wheels'tır, cdl_yaz ile yazılır)."""
    D = donusum_degeri(item, k, w, d, gamut)
    D[X.AGAC[0]]["nr"] = round(nr * PL["nr"], 1)
    D.update(look_degeri(E, PL))
    D[X.AGAC[8]], D[X.AGAC[9]] = {"guc": glow_guc(PL)}, {"guc": round(PL["gren"], 2)}
    D[X.HALATION] = halation_degeri(E, PL)
    D[X.SIS] = {"guc": sis_guc(PL)}
    D.update(cikis_degeri(cikis or CIKIS_DUZ))
    return D


def arac_kodu(deger):
    return {(ad, a): json.dumps(v, sort_keys=True) for ad, d in deger.items() for a, v in d.items()}


def arac_lutlari(item, deger, dolu=()):
    """Araçta karşılığı olmayan dönüşümü LUT olarak koyar. dolu: CST'nin yazılamadığı, kullanıcının kendi efektini taşıyan node'lar."""
    g = item.GetNodeGraph(1)
    for ad, d in deger.items():
        yol = donusum_lut(ad, *d["yedek"]) if ad in dolu else (d.get("arac") or {}).get("lut")
        no = ad_no(g, ad)
        if yol and no and not lut_koy(g, no, yol):
            return False
    if dolu:
        log(f"{', '.join(dolu)} node'unda kendi efektin var; ona dokunmadım, dönüşümü o node'a LUT olarak koydum.")
    return True


# ------------------------------------------------------------------ paylaşılan katman: Grup ve Timeline tarzı
# 19 Aralık, gerçek Resolve'da DENENMEDİ. Look (05–08) klibin değil, renk grubunun post-clip grafiğinin (Grup) ya da timeline'ın kendi
# grafiğinin (Timeline) içindedir ve .drx ile yazılır; grup/timeline grafiğinde CDL yazılamadığı için 01–04 ve 11 klipte kalır.
# Ölçüm: look'suz bakılan her yerde (kapat/aç çiftleri) paylaşılan katman da kapatılır; ağacın sonundaki 11, look açıkken ölçülür.

KATMAN_KAPALI = {"derin": 0, "graf": None, "liste": []}


def katman_nodlari():
    """Seçili tarzın paylaşılan look node'ları (05–08); Klasik ve Sade'de boş."""
    try:
        return YT.katman(YT.secili(KIT))[1]
    except Exception:
        return ()


def katman_grafigi(item, olustur=False):
    """(grafik, ad) ya da (None, neden): seçili tarzın paylaşılan katmanının grafiği. olustur: grup yoksa yaratılır, klip atanır."""
    yer = YT.katman(YT.secili(KIT))[0]
    proj, tl = ctx()
    if not yer or not tl:
        return None, "paylaşılan katman yok"
    return KT.hedef(proj, tl, item, yer, etkin_E()["ad"], olustur)


def katman_yaz(item, ortak):
    """Ortak look'u (05–08) paylaşılan grafiğe .drx ile yazar; Grup tarzında grup yoksa yaratıp klibi atar. Yazılamazsa nedeni günlüğe
    yazar ve False döner. Aynı değerler zaten yazılıysa ve grafik hâlâ panelin katmanıysa dokunmaz."""
    adlar = katman_nodlari()
    try:
        g, ad = katman_grafigi(item, True)
        if not g:
            log(f"{klip_adi(item)}: ortak look yazılamadı ({ad}).")
            return False
        kod = hashlib.md5(repr(sorted(arac_kodu(ortak).items())).encode()).hexdigest()
        K = DURUM.setdefault("katman", {})
        if K.get(ad) == kod and KT.panelin(g, adlar, X.ayir):
            return True
        d = tempfile.mkdtemp(prefix="claude_renk_katman_")
        try:
            yol = os.path.join(d, "katman.drx")
            X.agac_kur(os.path.join(SABLON, REF_SABLON + ".drx"), yol, adlar)
            X.degistir(yol, yol, ortak)
            stab_kalkan(item)
            lutlar = {a: (v.get("arac") or {}).get("lut") for a, v in ortak.items()}
            tamam, neden = KT.yaz(g, yol, adlar, X.ayir, lut_koy, lutlar)
        finally:
            shutil.rmtree(d, ignore_errors=True)
        if not tamam:
            log(f"{klip_adi(item)}: ortak look '{ad}' grafiğine yazılamadı ({neden}).")
            return False
        if ad not in K:
            log(f"Ortak look (05–08) '{ad}' grafiğine yazıldı" + (": bütün kliplerin üstüne biner." if ad == "timeline" else ": gruptaki bütün klipler paylaşır."))
        K[ad] = kod
        return True
    except Exception as e:
        log(f"{klip_adi(item)}: ortak look yazılamadı ({e}).")
        return False


def katman_kapat():
    """Look'suz ölçüm için paylaşılan katmanı kapatır. İç içe çağrılabilir; her katman_kapat için bir katman_ac gerekir."""
    K = KATMAN_KAPALI
    K["derin"] += 1
    if K["derin"] > 1 or not katman_nodlari():
        return
    try:
        tl = ctx()[1]
        item = tl.GetCurrentVideoItem() if tl else None
        g = katman_grafigi(item)[0] if item else None
        if g and KT.panelin(g, katman_nodlari(), X.ayir):
            K["graf"], K["liste"] = g, KT.kapat(g)
    except Exception as e:
        log(f"Ortak look ölçüm için kapatılamadı ({e}); ölçüm look'lu görüntüden alınabilir.")


def katman_ac():
    K = KATMAN_KAPALI
    K["derin"] = max(0, K["derin"] - 1)
    if K["derin"] == 0 and K["liste"]:
        try:
            KT.ac(K["graf"], K["liste"])
        except Exception as e:
            log(f"Ortak look yeniden açılamadı ({e}): Color sayfasında paylaşılan node'ları açık yap.")
        finally:
            K["graf"], K["liste"] = None, []


def arac_yaz(item, deger):
    """Gerçek araçları (CST, eğriler, Hue eğrileri, RGB Mixer, Soft Clip, NR, Glow, Gren) klibin şu anki rengine yazar: renk
    .drx olarak alınır, yalnız değeri değişen araçlar değişir, geri uygulanır. Elle eklenen pencere, wheels ve node'lar kalır."""
    kid, kod = klip_kimlik(item), arac_kodu(deger)
    DURUM.setdefault("sabit", {}).pop(kid, None)
    DURUM.setdefault("parade_son", {}).pop(kid, None)
    yazili = DURUM["arac"].setdefault(kid, {})
    ortak = {ad: deger[ad] for ad in katman_nodlari() if ad in deger}
    if ortak and not katman_yaz(item, ortak):  # Grup / Timeline: look paylaşılan grafiğe gider, klip ağacına yalnız klip katmanı
        return False
    yeni = {}
    for (ad, a), v in kod.items():
        if yazili.get((ad, a)) != v:
            yeni.setdefault(ad, {})[a] = deger[ad][a]
    kisa = tarz_nodlari()
    if kisa:  # kısa tarzda ağaçta olmayan node'a (Glow, Gren, Halation…) yazılmaz, Halation node'u eklenmez
        yeni = {ad: v for ad, v in yeni.items() if ad in kisa}
    if X.SIS in yeni and sis_guc_deger(yeni[X.SIS]) <= 0 and not ad_no(item.GetNodeGraph(1), X.SIS):
        yeni.pop(X.SIS)  # Sis hiç açılmadı: ağaçta node yok, kapalı kalacağı için hiçbir şey yazılmaz (varsayılan yol eskisi gibi)
    if not yeni:
        return True
    proj, tl = ctx()
    if klip_kimlik(tl.GetCurrentVideoItem()) != kid:
        log("Araç değerleri yazılamadı: oynatma kafası klibin üstünden ayrılmış.")
        return False
    d = tempfile.mkdtemp(prefix="claude_renk_")
    album = proj.GetGallery().GetCurrentStillAlbum()
    still = None
    try:
        nabiz()
        dpx_once = galeri_dpx_liste()
        still = tl.GrabStill()
        if not still or not album.ExportStills([still], d, "renk", "drx"):
            log(f"Araç değerleri yazılamadı: Galeri'ye kare alınamadı ya da .drx dışa aktarılamadı (GrabStill {'tamam' if still else 'boş döndü'}).")
            return False
        kaynak = glob.glob(os.path.join(d, "*.drx"))
        if not kaynak:
            log("Araç değerleri yazılamadı: dışa aktarılan klasörde .drx yok.")
            return False
        nabiz()
        if X.HALATION in yeni and not X.halation_var(kaynak[0]):
            X.halation_ekle(kaynak[0], kaynak[0])  # eski ağaçta 12 HALATION yoktu: eklenir
        if X.SIS in yeni and sis_guc_deger(yeni[X.SIS]) > 0 and not X.sis_var(kaynak[0]):
            X.sis_ekle(kaynak[0], kaynak[0], yeni[X.SIS]["guc"])  # Sis ilk kez açılıyor: 13 SİS node'u eklenir
        dolu = X.degistir(kaynak[0], os.path.join(d, "yeni.drx"), yeni)
        stab_kalkan(item)
        if not X.drx_uygula(item.GetNodeGraph(1), os.path.join(d, "yeni.drx"), 0, log):
            log("Araç değerleri yazılamadı: Resolve değiştirilmiş .drx'i uygulamadı (ApplyGradeFromDRX False"
                + (f", Resolve {'.'.join(str(x) for x in (RESOLVE_SURUM or ()))}" if RESOLVE_SURUM else "") + ").")
            return False
        if X.HALATION in yeni:
            halation_ac(item, {"ac": False})
        glow_degisti = glow_ac(item, deger[X.AGAC[8]]) if X.AGAC[8] in yeni else None
        if X.SIS in yeni:
            sis_ac(item, deger[X.SIS])  # sis açık/kapalı: Parade yeniden sabitlenmez (ölçüm sissiz alınır)
        if not arac_lutlari(item, {ad: deger[ad] for ad in yeni}, dolu):
            log("Araç değerleri yazılamadı: node'a LUT konamadı (üstteki satıra bak).")
            return False
        yazili.update(kod)
        if glow_degisti:  # Glow açıldı ya da kapandı: görüntü değişti, Parade'in 1–1022 sabitlemesi yenilenir
            try:
                seviye_sabitle(item)
            except Exception as e_:
                log(f"Glow değişti ama Parade yeniden sabitlenemedi ({e_}).")
        return True
    except Exception as e:
        log(f"Gerçek araç değerleri yazılamadı: {e}")
        return False
    finally:
        if still:
            if album.DeleteStills([still]):
                galeri_dpx_sil(dpx_once)
        shutil.rmtree(d, ignore_errors=True)
        nabiz()


NODE_ETIKETLERI = ("01 CST IN", "02 DENGE", "03 ELLE", "04 DRT", "05 KONTRAST", "06 DOYGUNLUK",
                   "07 RENK AYRIMI", "08 RENK TONU", "09 KORUMA")


def panel_agaci_taniniyor(g):
    sayi = g.GetNumNodes()
    if sayi < 9:
        return False
    if gercek(g):
        return True
    ana = range(1, 10)
    etiketler = tuple(g.GetNodeLabel(n) or "" for n in ana)
    if etiketler == NODE_ETIKETLERI:
        return True
    lutlar = []
    for n in range(5, 10):
        yol = g.GetLUT(n) or ""
        goreli = os.path.relpath(yol, lut_koku()) if os.path.isabs(yol) else yol
        lutlar.append(goreli.replace("\\", "/"))
    if lutlar[-1] == REF_KORUMA or all(yol.startswith(os.path.basename(CL) + "/") for yol in lutlar):
        return True
    return sayi in (9, 10) and not any(etiketler) and not any(g.GetToolsInNode(n) for n in ana)


def agac(item, g=None, deger=None):
    g = item.GetNodeGraph(1) if g is None else g
    n = g.GetNumNodes() if g else 0
    if claude_agaci(g) or (n > 10 and panel_agaci_taniniyor(g)):
        return g
    if n > 10:
        log("Mevcut node dizilimi tanınmadı. Son node'ları korumak için panel şablonunu deneme kopyasında kur.")
        return None
    if n != 1 or g.GetLUT(1) or g.GetToolsInNode(1) or g.GetNodeLabel(1):
        return None
    g2 = yeni_agac(item, deger)
    if not g2:
        s = sablon_yolu()
        if not s:
            return None  # şablon yok: tek node moduna düşülür
        stab_kalkan(item)
        if not X.drx_uygula(g, s, 0, log):
            log("Şablon uygulanamadı.")
            return None
        g2 = item.GetNodeGraph(1)
        if not claude_agaci(g2):
            log("Şablon beklenen node dizilimini oluşturmadı.")
            return None
    g = g2
    DURUM["lut_imza"].pop(klip_kimlik(item), None)
    # Şablon, kaydedildiği klibin 02 DENGE / 03 ELLE değerlerini de taşır: yeni klipte sıfırdan başlansın.
    NOTR_CDL = {"s": [1.0, 1.0, 1.0], "o": [0.0, 0.0, 0.0], "p": 1.0, "sat": 1.0}
    for n_ in (2, 3):
        try:
            cdl_yaz(item, n_, NOTR_CDL)
        except Exception:
            pass
    return g


def klip_lut_klasoru(ad):
    # Önceki sürümler ve timeline kopyaları aynı LUT yollarını kullanabilir.
    # Her uygulama yalnız kendi klasörüne yazar.
    kok = os.path.join(CL, "klipler", ad)
    os.makedirs(kok, exist_ok=True)
    tarih = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-")
    return tempfile.mkdtemp(prefix=tarih, dir=kok)


def tek_node_uygula(item, stil_i=None, P=None, kamera=None, sessiz=False, E=None, canli=False):
    """9 node'luk şablon yokken: CST + DRT + look tek bir LUT olarak klibin SON node'una konur. Hemen çalışır;
    açık node ağacı için bir kez şablon kaydetmek yeter."""
    proj, tl = ctx()
    g = item.GetNodeGraph(1)
    n = g.GetNumNodes() if g else 0
    if n < 1:
        log("Bu klipte node yok. Color sayfasında Option+S ile bir seri node ekleyip stili seç.")
        return False
    stil_i = secili_stil() if stil_i is None else stil_i
    P = dict(M.VARSAYILAN, **(DURUM["P"] if P is None else P))
    k = I["kamera"].CurrentIndex if kamera is None else kamera
    w, d = I["calisma"].CurrentIndex, I["drt"].CurrentIndex
    E = E or (etkin_E(stil_i) if not sessiz else STILLER[stil_i])
    giris = dji_lut(item) if k == K_DLOGM else None
    if k == K_DLOGM and not giris:
        log("DJI modeline uygun D-Log M → Rec.709 LUT’u bulunamadı.")
        return False
    ad = guvenli(klip_adi(item))
    yol = os.path.join(klip_lut_klasoru(ad), f"{ad}_TEK.cube")
    P["parade_araligi"] = (0.0, 1.0)
    cdl_ayri = P.get("cdl_mod", 1) and n >= 2
    if cdl_ayri:
        cdl_yaz(item, 1, M.cdl_hesapla(P, "ekran" if k == K_REC709 else "log"))
    M.tek_lut(yol, E, M.p_lut(P) if cdl_ayri else P, T, k=k if log_kamera(k) else None, w=w, d=d, giris_lut=giris, n=33)
    proj.RefreshLUTList()
    if not g.SetLUT(n, yol) or not g.SetNodeEnabled(n, True):
        log(f"LUT node {n}'e konamadı. Resolve'da Color sayfasında olduğundan emin ol.")
        return False
    DURUM["lut_imza"].pop(klip_kimlik(item), None)
    hafiza_yaz(item, E, P, k)
    try:
        DURUM["uygulanan"][klip_kimlik(item)] = imza()
    except Exception:
        pass
    if canli:
        I["durum"].Text = f"↻ {klip_adi(item)} güncellendi (tek node) · {E['ad']} · güç {P['guc']:.2f}"
        return True
    if not sessiz:
        log(f"Uygulandı (tek node {n}): {klip_adi(item)} ← {E['ad']}. Açık 9 node'luk ağaç için bir kez: "
            "bir klipte 9 seri node kur (Option+S), Gelişmiş ▸ '9 node şablonunu kaydet'.")
    return True


# ------------------------------------------------------------------ yedek ve geri al

YEDEK_SAYI = 12  # klip başına en çok bu kadar yedek


def yedek_al(item, neden="", hedef=None):
    """Klibin şu anki grade'ini görselli bir still olarak saklar; '↶ Geri al' buna döner.
    Resolve still'i oynatma kafasındaki klipten aldığı için yalnız seçili klipte çalışır."""
    if DURUM.get("esleme_toplu"):
        return False  # Kopyadaki önceki yerel sürüm geri dönüş için duruyor.
    try:
        proj, tl = ctx()
        if not tl or klip_kimlik(tl.GetCurrentVideoItem()) != klip_kimlik(item):
            return False
        album = proj.GetGallery().GetCurrentStillAlbum()
        d = hedef or os.path.join(YEDEK, guvenli(klip_adi(item)))  # hedef: '↷ İleri al' için ayrı klasör
        os.makedirs(d, exist_ok=True)
        zaman = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        png = still_disa_aktar(tl, album, d, zaman)
        if not png:
            return False
        with open(os.path.splitext(png)[0] + ".json", "w", encoding="utf-8") as fh:
            json.dump({"klip": hafiza_oku().get("klipler", {}).get(klip_adi(item)), "neden": neden, "zaman": zaman,
                       "kur": kur_oku(item), "node": item.GetNodeGraph(1).GetNumNodes()},
                      fh, ensure_ascii=False)
        if not hedef:
            orijinal_sakla(d, png)
            if neden != "ileri_al":
                ileri_temizle(item)  # yeni bir değişiklik: geri alınanlar artık ileri alınamaz
        for f in resimli_stilller(d)[:-YEDEK_SAYI]:
            for uz in (".png", ".drx", ".json"):
                try:
                    os.remove(f[:-4] + uz)
                except OSError:
                    pass
        return True
    except Exception:
        return False


def ileri_klasoru(item):
    return os.path.join(YEDEK, guvenli(klip_adi(item)), "ileri")


def ileri_temizle(item):
    """Geri alınıp ileri alınmayı bekleyen yedekleri siler (yeni bir değişiklik yapılınca ileri alınacak bir şey kalmaz)."""
    try:
        for f in glob.glob(os.path.join(ileri_klasoru(item), "*")):
            os.remove(f)
    except OSError:
        pass


def orijinal_sakla(d, png):
    """Klibin panelden önceki halini 'orijinal' klasöründe bir kez saklar; sayı sınırı onu silmez.
    Klasör yeni açılıyorsa eldeki en eski yedek (geri alınanlar dahil) orijinal sayılır."""
    orj = os.path.join(d, "orijinal")
    try:
        if resimli_stilller(orj):
            return
        adaylar = resimli_stilller(d) + resimli_stilller(os.path.join(d, "geri_alindi"))
        ilk = min(adaylar, key=os.path.basename) if adaylar else png
        os.makedirs(orj, exist_ok=True)
        for uz in (".png", ".drx", ".json"):
            if os.path.exists(ilk[:-4] + uz):
                shutil.copy2(ilk[:-4] + uz, os.path.join(orj, os.path.basename(ilk[:-4] + uz)))
    except OSError:
        pass


def yedekten_hafiza(item, meta):
    """Yedekle birlikte proje hafızasındaki klip ayarını da o hale döndürür."""
    try:
        H = hafiza_oku()
        kl = H.setdefault("klipler", {})
        if meta.get("klip"):
            kl[klip_adi(item)] = meta["klip"]
        else:
            kl.pop(klip_adi(item), None)
        DURUM["kur"].pop(klip_kimlik(item), None)
        DURUM.get("adim", {}).pop(klip_kimlik(item), None)
        if meta.get("kur"):
            H.setdefault("kur", {})[klip_kimlik(item)] = meta["kur"]
        else:
            H.get("kur", {}).pop(klip_kimlik(item), None)
        with open(hafiza_yolu(), "w", encoding="utf-8") as fh:
            json.dump(H, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass


def orijinale_don(ev=None):
    """Seçili klibi panelin ona ilk dokunduğu andan önceki haline döndürür. '↶ Geri al' bunu da geri alır."""
    proj, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    if not item:
        log("Secili klip yok.")
        return
    d = os.path.join(YEDEK, guvenli(klip_adi(item)))
    orj = resimli_stilller(os.path.join(d, "orijinal"))
    if not orj:
        eski = resimli_stilller(d) + resimli_stilller(os.path.join(d, "geri_alindi"))
        if not eski:
            log("Bu klibin orijinal hali kayıtlı değil: panel bu klibe henüz dokunmamış.")
            return
        orijinal_sakla(d, min(eski, key=os.path.basename))
        orj = resimli_stilller(os.path.join(d, "orijinal"))
        if not orj:
            log("Orijinal yedek hazırlanamadı.")
            return
    try:
        meta = json.load(open(orj[0][:-4] + ".json", encoding="utf-8"))
    except Exception:
        meta = {}
    yedek_al(item, "orijinal")
    # Eski sürüm ilk yedeği panel şablonunu kurduktan sonra alıyordu: o "orijinal" panelin kendi node'larını taşır.
    # Panel şablonu yalnız boş tek node'a kurduğu için gerçek orijinal boş node'dur.
    stab_kalkan(item)
    if meta.get("neden") in ("sicaklik", "isik", "lut") and not meta.get("klip") and "node" not in meta:
        tamam = item.GetNodeGraph(1).ResetAllGrades()
    else:
        tamam = X.drx_uygula(item.GetNodeGraph(1), orj[0], 0, log)
    if not tamam:
        log("Orijinal uygulanamadı (Resolve Color sayfasında mı?).")
        return
    yedekten_hafiza(item, meta)
    kid = klip_kimlik(item)
    unut(item)
    if meta.get("klip"):
        klibe_ait_ayar(item)
    DURUM["imza"] = imza()
    DURUM["uygulanan"][kid] = DURUM["imza"]
    cikan_ = KT.uyelikten_cik(item)
    if cikan_:
        log(f"{klip_adi(item)} '{cikan_}' renk grubundan çıkarıldı: grubun ortak look'u artık bu klibe binmez (geri koymak için klibe sağ tık › Groups).")
    elif YT.secili(KIT) == "timeline" and KT.panelin(tl.GetNodeGraph(), katman_nodlari(), X.ayir):
        log("Timeline düzeyi look film geneli: bu klibe binmeye devam eder. Kapatmak için Color sayfasında Timeline node'larını kapat.")
    log(f"⟲ {klip_adi(item)} orijinal haline döndü. Vazgeçersen '↶ Geri al'.")


def geri_al(ev=None):
    """Seçili klibi son yedeğine döndürür; tekrar basınca bir öncekine. Panel ve proje hafızası da o hale döner."""
    proj, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    if not item:
        log("Secili klip yok.")
        return
    d = os.path.join(YEDEK, guvenli(klip_adi(item)))
    stilller = resimli_stilller(d)
    if not stilller:
        log("Bu klip için PNG ve DRX çifti olan yedek yok. Yeni uygulamalar görselli yedek alır.")
        return
    son = stilller[-1]
    ileri_ok = yedek_al(item, "ileri", hedef=ileri_klasoru(item))  # şimdiki hal: '↷ İleri al' buraya döner
    DURUM.setdefault("yedeklenen", set()).discard(klip_kimlik(item))  # sonraki anlık değişiklik yeni yedek alsın (ileri yığınını da temizler)
    stab_kalkan(item)
    if not X.drx_uygula(item.GetNodeGraph(1), son, 0, log):
        log("Yedek uygulanamadı (Resolve Color sayfasında mı?).")
        return
    try:
        meta = json.load(open(son[:-4] + ".json", encoding="utf-8"))
    except Exception:
        meta = {}
    yedekten_hafiza(item, meta)
    arsiv = os.path.join(d, "geri_alindi")
    os.makedirs(arsiv, exist_ok=True)
    for uz in (".png", ".drx", ".json"):
        if os.path.exists(son[:-4] + uz):
            shutil.move(son[:-4] + uz, os.path.join(arsiv, os.path.basename(son[:-4] + uz)))
    kid = klip_kimlik(item)
    unut(item)
    if meta.get("klip"):
        klibe_ait_ayar(item)
    DURUM["imza"] = imza()
    DURUM["uygulanan"][kid] = DURUM["imza"]  # anlık mod geri alınanı hemen ezmesin
    z = meta.get("zaman", "")
    ne = {"uygula": "uygulamadan", "canli": "anlık değişiklikten", "esle": "eşleştirmeden", "orijinal": "orijinale dönüşten"}.get(meta.get("neden"), "değişiklikten")
    log(f"↶ Geri alındı: {klip_adi(item)}, {z[9:11]}:{z[11:13]}:{z[13:15]} {ne} önceki haline döndü. Kalan yedek: {len(stilller) - 1}." + (" '↷ İleri al' geri getirir." if ileri_ok else ""))


def ileri_al(ev=None):
    """'↶ Geri al'ın geri aldığını geri getirir (geri almadan hemen önceki hal); tekrar basınca bir öncekini. Geri alındıktan sonra yeni bir
    değişiklik yapılırsa ileri alınacak bir şey kalmaz."""
    proj, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    if not item:
        log("Secili klip yok.")
        return
    liste = resimli_stilller(ileri_klasoru(item))
    if not liste:
        log("İleri alınacak bir şey yok: önce '↶ Geri al' ile bir şeyi geri almış olmalısın (yeni bir değişiklikten sonra da ileri alınamaz).")
        return
    r = liste[-1]
    yedek_al(item, "ileri_al")  # şimdiki hal: '↶ Geri al' tekrar buraya döner
    stab_kalkan(item)
    if not X.drx_uygula(item.GetNodeGraph(1), r, 0, log):
        log("İleri alınacak hal uygulanamadı (Resolve Color sayfasında mı?).")
        return
    try:
        meta = json.load(open(r[:-4] + ".json", encoding="utf-8"))
    except Exception:
        meta = {}
    yedekten_hafiza(item, meta)
    for uz in (".png", ".drx", ".json"):
        try:
            os.remove(r[:-4] + uz)
        except OSError:
            pass
    kid = klip_kimlik(item)
    unut(item)
    if meta.get("klip"):
        klibe_ait_ayar(item)
    DURUM["imza"] = imza()
    DURUM["uygulanan"][kid] = DURUM["imza"]
    log(f"↷ İleri alındı: {klip_adi(item)} geri aldığın hale döndü. Kalan ileri: {len(liste) - 1}.")


def yedekleri_goster():
    proj, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    if not item:
        return
    d = os.path.join(YEDEK, guvenli(klip_adi(item)))
    stilller = resimli_stilller(d)
    log(f"{klip_adi(item)}: {len(stilller)} yedek (en çok {YEDEK_SAYI}). '↶ Geri al' en yenisine döner. Klasör: 85 Color Lab/yedekler/")
    for f in stilller[-5:]:
        try:
            m = json.load(open(f[:-4] + ".json", encoding="utf-8"))
        except Exception:
            m = {}
        st = next((s_["ad"] for s_ in STILLER if m.get("klip") and s_["id"] == m["klip"].get("stil")), "Claude yok")
        log(f"  {os.path.basename(f)}: {st}")


def look_red(neden):
    """klibe_uygula'nın False döndüğü yerlerde nedeni söyler: günlüğe yazılır, 'Rengi oluştur' durum satırına da girer (kur)."""
    DURUM["look_neden"] = neden
    try:
        log("Look yazılamadı: " + neden)
    except Exception:
        pass
    return False


def klibe_uygula(item=None, stil_i=None, P=None, kamera=None, sessiz=False, E=None, canli=False, mevcut_agac=None,
                 yedekli=False, olcum=True):
    """Look katmanını (05–08) ve panel kaydırıcılarını (03) yazar. 02 DENGE'ye ve son node'a dokunmaz:
    yoğunluk inip çıkınca görüntü aynı yere döner. Başka bir stile geçilince ölçüm kaydı yeniden alınır. olcum=False: klibin
    eski ölçüm kaydı sayılmaz (klip sıfırdan kuruluyor)."""
    proj, tl = ctx()
    item = item or (tl.GetCurrentVideoItem() if tl else None)
    if item and not canli:  # düğmeyle (Rengi oluştur, tek node, toplu) yazılan klip: kaydırıcılar bundan sonra anında yansır
        DURUM.setdefault("oturumda_yazildi", set()).add(klip_kimlik(item))
    if not item:
        log("Secili klip yok.")
        return False
    k = I["kamera"].CurrentIndex if kamera is None else kamera
    dji_drt = dji_lut(item) if k == K_DLOGM else None
    if k == K_DLOGM and not dji_drt:
        return look_red("DJI modeline uygun D-Log M → Rec.709 LUT’u bulunamadı.")
    klip_agaci = mevcut_agac if mevcut_agac is not None else item.GetNodeGraph(1)
    if not klip_agaci or klip_agaci.GetNumNodes() < 1:
        log("Bu klipte node yok. Color sayfasında Option+S ile bir seri node ekleyip stili seç.")
        return False
    # Geri al için: elle uygulamadan önce her seferinde, anlık (canlı) güncellemede klip başına bir kez yedek
    yk = klip_kimlik(item)
    yedeklenen = DURUM.setdefault("yedeklenen", set())
    if not yedekli and not DURUM.get("toplu_is") and (not canli or yk not in yedeklenen):
        if yedek_al(item, "canli" if canli else "uygula"):
            yedeklenen.add(yk)
    g = mevcut_agac if mevcut_agac is not None else agac(item, klip_agaci)
    if not g:
        g = item.GetNodeGraph(1)
        if mevcut_agac is None and yenilenecek(g) and agac_kurulabilir():
            return sifirdan_kur(item, stil_i, P, k, sessiz, E, canli)
        if not g or g.GetNumNodes() > 10:
            return False
        return tek_node_uygula(item, stil_i, P, kamera, sessiz, E, canli)
    stil_i = secili_stil() if stil_i is None else stil_i
    P = dict(M.VARSAYILAN, **(DURUM["P"] if P is None else P))
    w = I["calisma"].CurrentIndex
    d = I["drt"].CurrentIndex
    kid = klip_kimlik(item)
    PL = M.p_lut(P)
    olculen = (kur_oku(item) if olcum else None) or {}
    if E is None and canli and olculen.get("E") and olculen.get("panel") == panel_kodu():
        E = olculen["E"]  # referansla eşlenmiş klip: kaydırıcı oynayınca referans tonu kalsın
    E = E or (etkin_E(stil_i) if not sessiz else STILLER[stil_i])
    stil_imza = stil_kodu(E)
    stil_ayni = olculen.get("stil") == stil_imza and olculen.get("kamera") == k
    cikis = seviye(olculen["egri"]) if stil_ayni else CIKIS_DUZ  # eski kayıttaki orta ton eğrisi geri gelmez
    PL["ten_oto"] = olculen.get("ten", 0) if stil_ayni else 0
    nr, gamut = olcumler(kid, k, olculen)
    lut_imza = json.dumps([stil_imza, PL, k, w, d, dji_drt, cikis, nr, gamut], sort_keys=True)
    cdl = M.cdl_hesapla(P, "ekran" if k == K_REC709 else "log")
    if P.get("cdl_mod", 1) and not cdl_yaz(item, 3, cdl):
        return look_red("03 ELLE node'una CDL yazılamadı")
    if DURUM["lut_imza"].get(kid) == lut_imza:
        hafiza_yaz(item, E, P, k)
        DURUM["uygulanan"][kid] = imza()
        if canli:
            I["durum"].Text = f"↻ {klip_adi(item)}: Color Wheels güncellendi (03 ELLE) · kontrast {P['kontrast']:+.2f} · doygunluk {P['doy']:.2f}"
        return True
    cevrildi = gercek(g) and bool(g.GetLUT(son_node(g)))  # önceki sürümün LUT'lu node'ları araçlara dönüyor
    if gercek(g):
        if not arac_yaz(item, arac_degerleri(item, E, PL, k, w, d, nr, cikis, gamut)):
            return look_red("araç değerleri .drx ile yazılamadı (üstteki satırlara bak)")
        g = item.GetNodeGraph(1)
        for i in (x_ for x_ in (1, 4, 5, 6, 7) if x_ <= g.GetNumNodes()):  # 08–11'i onuncu_node açar (kısa tarzda olmayan node'a dokunulmaz)
            g.SetNodeEnabled(i, i != 4 or k != K_REC709)
    else:
        E_ = arri_coz(E)
        if E_.get("lut_yol") and not os.path.exists(E_["lut_yol"]):  # eski LUT'lu ağaç araç tarifini kuramaz: look tarafsız kalır, nedeni görünsün
            log(f"UYARI: {E_.get('ad')} bu LUT'lu ağaçta uygulanamadı: ARRI LUT'ları bulunamadı ve araç tarifi yalnız gerçek araçlı ağaçta kurulur")
        yollar = look_lutleri(os.path.join(CL, "look"), E, PL, 25)
        cst = donusum_lut(X.AGAC[0], k, w, d) if log_kamera(k) else None
        drt = donusum_lut(X.AGAC[3], k, w, d) if log_kamera(k) else dji_drt
        cikis_lut(*cikis[2:])  # dosyaların hepsi önce yazılsın ki LUT listesi en çok bir kez yenilensin
        for node, yol in ((1, cst), (4, drt)):
            ad_ = f"{node:02d} {'CST IN' if node == 1 else 'DRT'}"
            if not g.SetNodeEnabled(node, bool(yol)):
                return look_red(f"{ad_} node'u açılıp kapatılamadı (SetNodeEnabled)")
            if yol and not lut_koy(g, node, yol):
                return look_red(f"{ad_}: dönüşüm LUT'u node'a konamadı ({os.path.basename(yol)})")
            if not yol and g.GetLUT(node):
                g.SetLUT(node, "")  # şablondan ya da eski renkten kalan dönüşüm
        for i, key in zip(range(5, 9), ("05", "06", "07", "08")):
            if not g.SetNodeEnabled(i, True):
                return look_red(f"{i:02d} node'u açılamadı (SetNodeEnabled)")
            if not lut_koy(g, i, yollar[key]):
                return look_red(f"{i:02d} look LUT'u node'a konamadı ({os.path.basename(yollar[key])})")
        if not cikis_yaz(item, g, cikis):
            return look_red("son node (çıkış seviyesi) yazılamadı")
    DURUM["lut_imza"][kid] = lut_imza
    onuncu_node(g, P)
    # 12 HALATION açılıp kapanınca son node yeniden ölçülür: Film Look Creator yalnız hale eklemez, filmin ton ve renk eğrisini de
    # getirir (gerçek Resolve'da ölçüldü: ten +7..12°, gölge 1'e iner). Yalnız açık/kapalı değişince; miktar kaydırıcısı değerini oynatmaz.
    hal_ac, hal_degisti, hal_denendi = bool(halation_degeri(E, PL)["ac"]), False, DURUM.setdefault("hal_denendi", {})
    if olculen and gercek(g):
        if bool(olculen.get("halation", False)) == hal_ac:
            hal_denendi.pop(kid, None)
        elif hal_denendi.get(kid) != hal_ac:  # ölçüm başarısız olsa da her kaydırıcı adımında yeniden denenmez
            hal_denendi[kid], hal_degisti = hal_ac, True
    if not yedekli and (cevrildi or not stil_ayni or hal_degisti) and mevcut_agac is None and I["oto"].Checked:
        otomatik_duzelt(item, sessiz=True, E=E, P=P, k=k)
    hafiza_yaz(item, E, P, k)
    try:
        DURUM["uygulanan"][klip_kimlik(item)] = imza()
    except Exception:
        pass
    if canli:
        I["durum"].Text = f"↻ {klip_adi(item)} güncellendi · {E['ad']} · güç {P['guc']:.2f}"
        return True
    if not sessiz:
        log(f"Uygulandi: {klip_adi(item)} ← {E['ad']} (guc {P['guc']:.2f}, ten koruma {P['tenkoru']:.2f})")
        if P.get("cdl_mod", 1) and not DURUM.get("cdl_bilgi"):
            DURUM["cdl_bilgi"] = True
            log("  Kontrast, doygunluk, sıcaklık, siyah, beyaz ve pozlama 03 ELLE node'unda Color Wheels'ta (Gain/Offset, Saturation) görünür.")
        if I["acikla"].Checked:
            for satir in M.acikla(E, P):
                log("  " + satir)
    return True


def agac_kurulabilir():
    """Bu bilgisayarda panel ağacı kurulabiliyor mu (gerçek araçlı şablon ya da LUT'lu node şablonu). Kurulamıyorsa tek node modu kalır."""
    return bool(X.var() and (os.path.exists(os.path.join(SABLON, REF_SABLON + ".drx")) or resimli_stilller(SABLON, "Claude_11node"))) or bool(sablon_yolu())


def sifirdan_kur(item, stil_i, P, k, sessiz, E, canli):
    """Klipte panelin kurmadığı bir renk var (eski look, elle kurulmuş düzen): yeni renk onun üstüne yazılmaz (eskiden son node'a LUT
    olarak biniyordu). Canlı güncellemede hiçbir şey yazılmaz; düğmeyle gelince eski renk Galeri'ye still olarak kaydedilip silinir,
    klip sıfırdan ölçülüp kurulur."""
    kid = klip_kimlik(item)
    if canli:
        I["durum"].Text = f"{klip_adi(item)}: panelin kurmadığı bir renk var, üstüne yazılmaz. 'Rengi oluştur' eski rengi kaydedip sıfırdan kurar."
        DURUM["uygulanan"][kid] = imza()
        return False
    stil_i = secili_stil() if stil_i is None else stil_i
    E = E or (etkin_E(stil_i) if not sessiz else STILLER[stil_i])
    P = dict(M.VARSAYILAN, **(DURUM["P"] if P is None else P))
    tl = ctx()[1]
    if tl and klip_kimlik(tl.GetCurrentVideoItem()) != kid:
        hata = klibe_git_kur(tl, item, E, P, k)
    else:
        hata = kur(item, E, P, k, yedek=False, sessiz=True)
    if hata:
        log(f"{klip_adi(item)}: eski renk sıfırlanamadı ({hata}), yeni renk üstüne yazılmadı.")
        return False
    log(f"{klip_adi(item)}: eski renk Galeri'ye kaydedilip silindi, klip sıfırdan kuruldu ← {E['ad']}. '↶ Geri al' eskisine döner.")
    return True


# ------------------------------------------------------------------ klibi sıfırdan kuran motor

KUR_SURUM = 3  # klip kaydı bu motorla yazıldı (3: parçalı dal varsayılan)
SECIMLER = ("guc", "tenkoru", "gokkoru", "koruma", "cdl_mod", "parcali", "glow", "gren", "halation", "nr")  # klipten klibe kalan tercihler
NOTR_CDL = {"s": [1.0, 1.0, 1.0], "o": [0.0, 0.0, 0.0], "p": 1.0, "sat": 1.0}
TEN_BANT = (0.57, 0.66)     # yüz parlaklığının son görüntüde kalacağı aralık (10 bit: 583–675)
ORTA_BANT = (0.42, 0.56)    # yüz yoksa orta tonun aralığı (430–573)
KOYU_BANT = (0.27, 0.56)    # gece ya da çok koyu sahnede orta tonun aralığı
YUZ_JS = """ObjC.import('Vision'); ObjC.import('Foundation');
function run(a){
  var h=$.VNImageRequestHandler.alloc.initWithURLOptions($.NSURL.fileURLWithPath(a[0]),$.NSDictionary.dictionary);
  var r=$.VNDetectFaceRectanglesRequest.alloc.init; h.performRequestsError($.NSArray.arrayWithObject(r),null);
  var o=[],s=r.results; if(!s.isNil()) for(var i=0;i<s.count;i++){var f=s.objectAtIndex(i),b=f.boundingBox;
    o.push([b.origin.x,1-b.origin.y-b.size.height,b.size.width,b.size.height,f.confidence]);}
  return JSON.stringify(o); }"""


def secimler(P):
    """Yeni klibe geçerken kalanlar: yoğunluk ve koruma tercihleri. Elle ve otomatik renk ayarları taşınmaz."""
    return dict(M.VARSAYILAN, **{a: P[a] for a in SECIMLER if a in (P or {})})


def stil_kodu(E):
    return hashlib.md5(json.dumps([E.get(a) for a in ("id", "cy", "cm", "spl", "hs", "hg", "sat", "mix", "lut_yol")]).encode()).hexdigest()[:12]


def kur_oku(item):
    """Klibin ölçüm kaydı. Son node'un işareti kayıttakiyle aynı değilse renk dışarıda değişmiştir; kayıt geçersizdir."""
    kid = klip_kimlik(item)
    kayit = DURUM["kur"].get(kid) or hafiza_oku().get("kur", {}).get(kid)
    try:
        g = item.GetNodeGraph(1)
        if kayit and (g.GetNumNodes() >= 9 or gercek(g)) and isaret(g) in (kayit["cikis"], cikis_kodu(kayit["egri"])):
            return kayit
    except Exception:
        pass
    return None


def olcumler(kid, k, kayit):
    """Klibin NR eşiği ve 04'ün klibe özel renk düzeltmesi: panel açıkken ölçüldüyse o, değilse ölçüm kaydındaki."""
    return (DURUM["nr"].setdefault(kid, kayit.get("nr", 0.0)),
            DURUM["drt"].setdefault((kid, k), kayit.get("drt") if kayit.get("kamera") == k else None))


def kur_yaz(item, kayit):
    kid = klip_kimlik(item)
    DURUM["kur"][kid] = kayit
    try:
        H = hafiza_oku()
        H.setdefault("kur", {})[kid] = kayit
        with open(hafiza_yolu(), "w", encoding="utf-8") as fh:
            json.dump(H, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass


def cikis_kodu(c):
    """Çıkış eğrisinin 1–65535 arası kimliği. Gerçek ağaçta 11'in adına görünmez işaret olarak yazılır."""
    ek = [SEVIYE_SURUM] if abs(c[4] - ORTA_T) < 1e-6 else []  # düz seviye eğrisinin biçimi değişti: eski düz eğrinin işareti tutmaz
    return int(hashlib.md5(json.dumps([round(v, 5) for v in c] + ek).encode()).hexdigest()[:8], 16) % 65535 + 1


def isaret(g):
    """Son node'un kimliği: gerçek ağaçta node adındaki işaret, LUT'lu ağaçta LUT'un adı. Yoksa None."""
    son = son_node(g)
    kod = X.ayir(g.GetNodeLabel(son))[1] if gercek(g) else None
    if kod:  # 17 Aralık: gerçek ağaçta 11'de Custom Curves ve Soft Clip yok (yalnız Primaries seviye ayarı), araç listesine bakılmaz; işaret yeter
        return kod
    return os.path.basename(g.GetLUT(son) or "") or None


# Grafiğe göre parlaklık ağacın son node'undadır. Gerçek ağaçta (11) ölçülen eğri Custom Curves'e olduğu gibi yazılır. LUT'lu
# ağaçta (10, yoksa 09) iki parçadır: node'un CDL'i ölçülen siyah–beyaz aralığını LUT'un 0.05–0.95'ine taşır, LUT da siyahı,
# beyazı ve ortayı yerine oturtur. LUT'lar küçük adımlı hazır bir takımdan seçilir: Resolve'un LUT listesini yenilemek
# (binlerce dosyada 6–7 sn) her klipte gerekmez.
CIKIS_DUZ = [0.02, 0.965, 0.02, 0.965, 0.5]
# 17 Aralık (kullanıcı: "parlaklık nodunda başka renk olmasın, tende çok kötü etki yapmış, hiçbir şey yapma"): son node YALNIZ SEVİYE
# ayarıdır. Eğrinin ortası (t 0.36–0.68, çoğu klipte 0.68: 0.5 giriş 0.68 çıkar) R, G ve B'ye ayrı uygulanıyordu; bu teni soldurur
# (doygunluk −%20…30, ton +2…3°), beyazı griler, siyahı maviye çeker. Siyah ve beyaz noktalar grafiğe oturmaya devam eder, orta ton
# düz kalır (t = 0.5: üç kanalda aynı doğru, ton hiç oynamaz). Yüzü açmak ve "parlak" istekleri 02 DENGE'nin pozlamasından gider.
# Aynı akşam kullanıcı eğriyi tümden kaldırttı ("Curves kalksın oradan düzelecek"); gece "11. node son ışık ayarı olsun, orada tek işlem,
# Curves kullanma, ekstra bir şey gerekirse öncekiyle ya da sonrakiyle yap" dedi (isteğe bağlı parlatma ve Gamma da istenmedi).
# Gerçek ağaçtaki 11 PARLAKLIK bu yüzden YALNIZ Primaries seviye ayarıdır: c = [bi, wi, bo, wo, t] siyah–beyaz ölçümünden
# M.seviye_cdl Slope ve Offset'i üretir (üç kanalda aynı); Curves paletinden hiçbir şey (Soft Clip dahil) yazılmaz. Parade 1–1022
# sınırını Soft Clip yerine seviye eğiminin kısılması (ölçülen en parlak giriş, tavan) ve ölçüm döngüsü tutar.
ORTA_T = 0.5
SEVIYE_SURUM = "p1"  # 17 Aralık gece: 11'de tek işlem, Primaries seviye ayarı (d3: yalnız Soft Clip, d2: düz seviye eğrisi, d1: üstü yatay eğri)


def seviye(c):
    """Çıkış eğrisini yalnız seviyeye indirir: siyah/beyaz giriş ve çıkış aynı, orta ton eğrisi yok. Eski kayıtlar da bundan geçer."""
    return [round(v, 5) for v in (*c[:4], ORTA_T)]


BO_ADIM, WO_ADIM = (0.006, 0.02, 0.035, 0.05, 0.075, 0.10), (0.70, 0.75, 0.80, 0.85, 0.90, 0.93, 0.965)
T_ADIM = [round(0.36 + 0.01 * i, 2) for i in range(33)]
TEN_ADIM = range(-14, 15, 2)


def cikis_lut(bo, wo, t):
    yakin = lambda v, L: min(L, key=lambda a: abs(a - v))
    yol = lambda b, w, o: os.path.join(CL, "Parade", f"Cikis_S{round(b * 1000):03d}_B{round(w * 1000)}_O{round(o * 100)}.cube")
    bo, wo, t = yakin(bo, BO_ADIM), yakin(wo, WO_ADIM), yakin(t, T_ADIM)
    if not os.path.isfile(yol(bo, wo, t)):
        for w_ in (WO_ADIM[-4:] if bo == 0.02 else [wo]):
            for t_ in T_ADIM:
                if not os.path.isfile(yol(bo, w_, t_)):
                    M.yaz_1d(yol(bo, w_, t_), lambda x: M.cikis_egrisi(x, [0.05, 0.95, bo, w_, t_]), baslik="09 KORUMA 1-1022")
        if not os.path.isfile(yol(bo, wo, t)):
            M.yaz_1d(yol(bo, wo, t), lambda x: M.cikis_egrisi(x, [0.05, 0.95, bo, wo, t]), baslik="09 KORUMA 1-1022")
    return yol(bo, wo, t)


def son_node(g):
    """Parlaklığın ayarlandığı node. 10. node boşsa ya da yalnız Primaries taşıyorsa odur; Parçalı gibi bir efekt ya da
    kullanıcının kendi aracı varsa o node'a dokunulmaz, 09 kullanılır."""
    if gercek(g):
        return ad_no(g, X.AGAC[-1]) or len(X.AGAC)
    if g.GetNumNodes() == 10 and all(str(a).startswith(("Primary", "Saturation, Hue", "LUT: ")) for a in g.GetToolsInNode(10) or []):
        return 10
    return 9


def onuncu_node(g, P):
    """Son node hep açıktır. LUT'lu ağacın 10. node'u Parçalı efekti taşıyorsa Parçalı kutusunu izler."""
    if gercek(g):
        for i in range(1, g.GetNumNodes() + 1):  # 08 RENK TONU'ndan sonraki panel node'ları (adla; kısa ağaçta numaralar kayar)
            ad = X.ayir(g.GetNodeLabel(i))[0]
            if ad in X.AGAC and X.AGAC.index(ad) >= 7:
                g.SetNodeEnabled(i, glow_acik(P) if ad == X.AGAC[8] else True)  # 09 GLOW yalnız Glow seçilmişse açık
            elif ad == X.SIS:
                g.SetNodeEnabled(i, sis_acik(P))  # 13 SİS yalnız Sis seçilmişse açık
        return
    if g.GetNumNodes() == 10:
        g.SetNodeEnabled(10, son_node(g) == 10 or bool((P or {}).get("parcali", 0)))


def cikis_yaz(item, g, c, uc=(0.0, 1.0)):
    """Son node'u yazar ve açar; kimliğini döner (yazılamazsa None). Gerçek ağaçta 11'in tek işlemi son ışık ayarıdır: Primaries'te
    Slope ve Offset (M.seviye_cdl); eğri ve Soft Clip yok. DRX yazımı (işaret, eski araçların silinmesi) node'un CDL'ini sildiği için
    CDL ondan sonra yazılır. uc: node 11 kapalıyken ölçülen (en koyu, en parlak) değer (seviyeyi Parade 1–1022'ye kısar)."""
    c = seviye(c)
    son = son_node(g)
    if gercek(g):
        if not arac_yaz(item, cikis_degeri(c)) or not cdl_yaz(item, son, M.seviye_cdl(c, uc)):
            return None
        return cikis_kodu(c) if item.GetNodeGraph(1).SetNodeEnabled(son, True) else None
    for node, c_ in ((son, c),) if son != 10 else ((9, CIKIS_DUZ), (10, c)):
        yol, e = cikis_lut(*c_[2:]), 0.9 / (c_[1] - c_[0])
        if not (lut_koy(g, node, yol) and cdl_yaz(item, node, {"s": [e] * 3, "o": [0.05 - c_[0] * e] * 3, "p": 1.0, "sat": 1.0})
                and g.SetNodeEnabled(node, True)):
            return None
    return os.path.basename(yol)


def lut_koy(g, node, yol):
    """LUT'u node'a koyar. Resolve yeni yazılmış dosyayı tanımıyorsa listesini yeniler, kısa bekler ve bir kez daha dener; o da olmazsa LUT
    klasörüne göre göreli yolla dener (Resolve belgesi: mutlak ya da göreli yol). Olmazsa nedeni günlüğe yazar."""
    nabiz()
    if g.SetLUT(node, yol):
        return True
    ctx()[0].RefreshLUTList()
    dinlen(0.4)
    if g.SetLUT(node, yol):
        return True
    kok = lut_koku()
    try:
        if os.path.commonpath([os.path.abspath(yol), kok]) == kok and g.SetLUT(node, os.path.relpath(yol, kok)):
            return True
    except ValueError:
        pass
    try:
        log(f"LUT node {node}'e konamadı: {yol} ({'dosya var' if os.path.exists(yol) else 'DOSYA YOK'}, {os.path.getsize(yol) if os.path.exists(yol) else 0} bayt)")
    except Exception:
        pass
    return False


def nr_esigi(sigma):
    """Ham karede ölçülen gürültüden (0–1) Motion Effects eşiği. Temiz klipte 0: NR oynatmayı boşuna yavaşlatmasın."""
    return 0.0 if sigma < 0.003 else min(30.0, round(2500.0 * sigma, 1))


def gurultu_olc(a, w, h, kan, tam):
    """Düz yüzeylerdeki ince gürültü (yeşil kanal, standart sapma 0–1). Detaylı ve kırpılmış yerler dışarıda kalır."""
    sap = []
    for y in range(h // 40, h - h // 40, max(1, h // 60)):
        for x in range(w // 40, w - w // 40 - 34, max(34, w // 48)):
            s_ = a[(y * w + x) * kan + 1:(y * w + x + 34) * kan:kan]
            if 0.08 * tam < s_[16] < 0.9 * tam:
                f = [s_[i] - 0.5 * (s_[i - 1] + s_[i + 1]) for i in range(1, 33)]
                sap.append((sum(v * v for v in f) / 32.0 / 1.5) ** 0.5 / tam)
    sap.sort()
    return sap[len(sap) // 5] if len(sap) > 50 else 0.0


UC_YUZDELIK = 0.01    # Parade uçları: tek piksel değil, kanal başına piksellerin en uçtaki %1'i taban/tavana taşabilir (kullanıcı, 19 Aralık: "grafiğin gövdesi
# 1'e ve 1022'ye dayansın, arada boşluk kalmasın"). İlk sürüm binde bir idi: tepede yüzde birkaç piksellik ışık benekleri ucu belirleyip gövdeyi içeride bırakıyordu.
UC_SEKIL = (UC_YUZDELIK, 0.01, 0.10, 0.50, 0.90, 0.99, 1.0 - UC_YUZDELIK)  # kanal başına: uç, %1, %10, orta ton, %90, %99, uç


def uc_yuzdelik():
    """Parade ucunun kırpılabilen oranı (0.0005–0.05); DURUM["uc_yuzdelik"] ile değişir, yoksa UC_YUZDELIK."""
    try:
        return min(0.05, max(0.0005, float(DURUM.get("uc_yuzdelik", UC_YUZDELIK))))
    except (TypeError, ValueError):
        return UC_YUZDELIK


# Kullanıcı (19 Aralık): karanlık kapalı mekânda pencereden güçlü ışık girince grafikte pencere çok yukarı çıkıyor, asıl görüntü aşağıda kalıyor, 1022'yi
# pencereye göre oturtunca resmin geneli karanlık kalıyordu. "Renkleri sıkıştırmadan; küçücük simsiyah ya da çok parlak bir alan grafikte görünse bile
# gövde sıkışmasın; patlamasına izin versin ama kontrollü, abartmasın." Çözüm: ayrı küçük bir küme (komşu kırpma oranları arasında değer büyük atlar) varsa
# uç gövdenin o kümeye bakan yanından alınır, küme (en çok %6) tavana/tabana taşırılır; 11'de yine tek doğrusal Slope/Offset, Curves yok.
PENCERE_P = (0.015, 0.02, 0.03, 0.04, 0.05, 0.06)  # uç oranından sonra bakılan kırpma oranları
PENCERE_ENCOK = 0.06   # en çok bu kadar piksel kırpılabilir (GZ.hatalar'da "patlak" %7'den başlar)
PENCERE_ARALIK = 0.12  # komşu iki oran arasında değer, toplam aralığın bundan fazlasını atlarsa: gövdeden ayrı küçük küme (ilk seçim, gerçek klipte ölçülmedi)
SAT_ALT, SAT_UST = 0.0007, 0.9993  # kırpılmış sayılan değerler (0–1: yaklaşık kod 0,7 ve 1022,3)


def _uc_oranlari():
    uq = uc_yuzdelik()
    return uq, [uq] + [p for p in PENCERE_P if p > uq]


def _uc_sat(sir_, tam, uq):
    """Sıralı kanal örneğinden (alt, üst) uç, 0–1: oranı uq olan uç. Tabanda/tavanda duran (kırpılmış) piksel uq'dan fazlaysa (en çok PENCERE_ENCOK)
    uç, kırpılmış yığının hemen yanındaki gövde değeridir: kontrollü kırpılan pencere gövdeyi "uç dışında" göstermez."""
    from bisect import bisect_left, bisect_right
    n = len(sir_)
    c_lo = bisect_right(sir_, tam * SAT_ALT)
    c_hi = n - bisect_left(sir_, tam * SAT_UST)
    p_lo, p_hi = c_lo / n, c_hi / n
    if p_lo <= uq:
        lo = sir_[min(n - 1, int(uq * n))]
    else:
        lo = sir_[min(n - 1, c_lo if p_lo <= PENCERE_ENCOK else int(PENCERE_ENCOK * n))]
    if p_hi <= uq:
        hi = sir_[min(n - 1, int((1.0 - uq) * n))]
    else:
        hi = sir_[max(0, n - c_hi - 1 if p_hi <= PENCERE_ENCOK else int((1.0 - PENCERE_ENCOK) * n))]
    return lo / tam, hi / tam


def _uc_kuyruk(sir_, tam, G):
    """Kanalın G oranlarındaki alt ve üst noktaları (0–1): ([alt…], [üst…])."""
    n = len(sir_)
    return [sir_[min(n - 1, int(p * n))] / tam for p in G], [sir_[min(n - 1, int((1.0 - p) * n))] / tam for p in G]


def pencere_ucu(kuy):
    """tiff_oku'nun 7. elemanından ({"ust", "alt", "oran"}: kanallar arası en parlak ve en koyu, oran başına) (alt, üst, notlar) ya da None. Komşu iki oran arasında
    değer büyük atlıyorsa (PENCERE_ARALIK × toplam aralık) en uçtaki küçük parça gövdeden ayrı bir kümedir (pencere, lamba; simsiyah çukur): uç gövdenin o
    kümeye bakan yanıdır, küme kırpılır. Atlama yoksa ya da küme %6'dan büyükse (oran kuyruğa sığmaz) ilk oran: değişiklik yok, notlar boş."""
    try:
        E, L, G = list(kuy["ust"]), list(kuy["alt"]), list(kuy["oran"])
    except (TypeError, KeyError):
        return None
    if not (len(E) == len(L) == len(G) > 1):
        return None
    alt, ust, notlar = L[0], E[0], []
    R = E[0] - L[0]
    if R > 0.25:
        j = max(range(len(E) - 1), key=lambda i: E[i] - E[i + 1])
        if E[j] - E[j + 1] >= PENCERE_ARALIK * R and E[j + 1] > L[0] + 0.3 * R:
            ust = E[j + 1]
            notlar.append(f"üstte ayrı parlak küme (piksellerin en çok %{G[j + 1] * 100:.1f}'i); gövde sıkıştırılmadı, küme tavana taşırıldı")
        j = max(range(len(L) - 1), key=lambda i: L[i + 1] - L[i])
        if L[j + 1] - L[j] >= PENCERE_ARALIK * R and L[j + 1] < E[0] - 0.3 * R:
            alt = L[j + 1]
            notlar.append(f"altta ayrı koyu küme (piksellerin en çok %{G[j + 1] * 100:.1f}'i); gövde sıkıştırılmadı, küme tabana indirildi")
    return alt, ust, notlar


class _SiraliSayim:
    """sorted(örnek) ile aynı okunan sıralı görünüm, sıralama yapmadan (hız): tamsayı değerlerin sayımından k. en küçük değer; len, [k] ve bisect yeter.
    tiff_oku'da 700 bin örneği sıralamak kare okumanın üçte biriydi (20 Aralık, aarch64: sıralama 0,17 sn, sayım 0,09 sn); sonuç birebir aynı."""
    __slots__ = ("n", "v", "c")

    def __init__(self, orn):
        from collections import Counter
        from itertools import accumulate
        say = Counter(orn)
        self.v = sorted(say)
        self.c = list(accumulate(say[x] for x in self.v))
        self.n = len(orn)

    def __len__(self):
        return self.n

    def __getitem__(self, k):
        from bisect import bisect_right
        if not isinstance(k, int):
            raise TypeError("yalnız tek sıra numarası")
        if k < 0:
            k += self.n
        if not 0 <= k < self.n:
            raise IndexError(k)
        return self.v[bisect_right(self.c, k)]


def _klip_kutusu(data, w, h, kan, esik):
    """Karedeki klip alanı (x0, y0, x1, y1). Klip yukarı/yana kaydırılmış, kırpılmış ya da yakınlaştırılmışsa kalan tam siyah (en çok esik)
    üst, alt, sol ve sağ satır/sütunlar AYRI AYRI dışarıda kalır (22 Aralık, kullanıcı: "sadece klibi algılaması lazım": altta kalan siyah boşluk
    Parade'in koyu ucunu hep 0 yapıyor, 11 PARLAKLIK görüntüyü yukarı çekip sis yapıyordu). Boşluk gradeden geçmez, klip değildir.
    İçerik yoksa ya da kutu karenin %10'undan küçükse bütün kare (siyah geçiş karesi)."""
    tam_, sat = (0, 0, w, h), w * kan

    def satir_siyah(y):
        return all(max(data[y * sat + c:(y + 1) * sat:kan]) <= esik for c in range(3))

    y0 = next((y for y in range(h) if not satir_siyah(y)), None)
    if y0 is None:
        return tam_
    y1 = h - next(i for i in range(h) if not satir_siyah(h - 1 - i))

    def sutun_siyah(x):
        return all(max(data[(y0 * w + x) * kan + c:y1 * sat:sat]) <= esik for c in range(3))

    x0 = next((x for x in range(w) if not sutun_siyah(x)), None)
    if x0 is None:
        return tam_
    x1 = w - next(i for i in range(w) if not sutun_siyah(w - 1 - i))
    if (x1 - x0) * (y1 - y0) < 0.1 * w * h:
        return tam_
    return x0, y0, x1, y1


def tiff_oku(yol, en=640, gurultu=False, tum=False):
    """Resolve'un sıkıştırmasız TIFF karesini küçültüp okur: (genişlik, yükseklik, 8 bit RGB, (en düşük, en yüksek)).
    tum: uçlar kareden örneklenmez, her pikselden okunur (11 PARLAKLIK Parade'i 1–1022'ye sabitlerken; 4K'da yaklaşık yarım saniye fazla).
    tum ise dönen demetin 4. elemanı TEK PİKSEL ucu değil kanal başına piksellerin uc_yuzdelik() oranına göre uçlardır (en koyu = en düşük kanalın
    alt noktası, en parlak = en yüksek kanalın üst noktası; varsayılan %1, o kadarı taban ve tavana kırpılabilir), 5. eleman kanal başına şekil
    (UC_SEKIL, 0–1), 6. eleman gerçek en koyu/en parlak piksel, 7. eleman kırpma oranı kuyruğu (pencere_ucu). Önceki sürüm tek benek (lamba, gürültü) ucu belirlesin diye gövdeyi
    1–1022'nin içinde bırakıyordu (19 Aralık: uç 1–1022 ama piksellerin %1'i 56–197'de, %99'u 780–870'te)."""
    with open(yol, "rb") as fh:
        b = fh.read()
    e = "<" if b[:2] == b"II" else ">"
    o = struct.unpack(e + "I", b[4:8])[0]
    et = {}
    for i in range(struct.unpack(e + "H", b[o:o + 2])[0]):
        t, ty, c, v = struct.unpack(e + "HHI4s", b[o + 2 + 12 * i:o + 14 + 12 * i])
        tur = {1: "B", 3: "H", 4: "I"}.get(ty)
        if tur:
            boy = struct.calcsize(tur) * c
            et[t] = struct.unpack(e + tur * c, (v if boy <= 4 else b[struct.unpack(e + "I", v)[0]:][:boy])[:boy])
    w, h, bit, kan = et[256][0], et[257][0], et[258][0], et[277][0]
    if et.get(259, (1,))[0] != 1 or bit not in (8, 16) or kan < 3:
        return None
    a = array.array("H" if bit == 16 else "B")
    a.frombytes(b"".join(b[x:x + n] for x, n in zip(et[273], et[279])))
    if bit == 16 and (e == "<") != (sys.byteorder == "little"):
        a.byteswap()
    tam = float((1 << bit) - 1)
    if gurultu:
        uc = gurultu_olc(a, w, h, kan, tam)
    else:
        # HD'den büyük karede uçlar HD örneklemesiyle ölçülür (4K'da iki satır ve sütundan biri): HD timeline'daki duyarlıkla
        # aynı, çözme yaklaşık üç kat hızlı. Küçültülen görüntü değişmez.
        sek, orn, uc, sekil = 1 if tum else max(1, w // 1920), a, [], []
        uq_, gr_ = _uc_oranlari()
        sq_ = (uq_,) + UC_SEKIL[1:-1] + (1.0 - uq_,)
        kuy_, p999_ = [], []
        x0_, y0_, x1_, y1_ = _klip_kutusu(a, w, h, kan, int(tam // 255))  # siyah boşluk (klip kaydırılmış) ölçüye girmez
        bw_ = x1_ - x0_
        if sek > 1 or bw_ < w or y1_ - y0_ < h:
            orn = array.array(a.typecode)
            for y in range(y0_, y1_, sek):
                orn.extend(a[(y * w + x0_) * kan:(y * w + x1_) * kan])
        for i in range(3):
            nabiz()
            s_ = orn[i::kan * sek]
            uc.append((min(s_) / tam, max(s_) / tam))
            # yüzdelikler sıralı örnekten (tek benek ucu belirlemesin): tum 700 bin, değilse 150 bin örnek; w'yi bölmeyen adım (tek sütuna düşmez)
            ad_ = max(1, len(s_) // (700000 if tum else 150000))
            if ad_ > 1 and bw_ % ad_ == 0:
                ad_ += 1
            sir_ = _SiraliSayim(s_[::ad_])
            satir_ = [sir_[min(len(sir_) - 1, int(q_ * len(sir_)))] / tam for q_ in sq_]
            satir_[0], satir_[-1] = _uc_sat(sir_, tam, uq_)  # uçlar: kontrollü kırpılan pencere/çukur gövdeyi uç saymaktan alıkoymasın
            sekil.append(satir_)
            kuy_.append(_uc_kuyruk(sir_, tam, gr_))
            p999_.append(sir_[min(len(sir_) - 1, int(0.999 * len(sir_)))] / tam)  # sahneye göre Parade tavanı: görünür ışık kaynağı var mı (kanal başına %99,9)
    ad = max(1, w // en)
    W, H = len(range(0, w, ad)), len(range(0, h, ad))
    cikti = bytearray(W * H * 3)
    ust = slice(1 if sys.byteorder == "little" else 0, None, 2) if bit == 16 else slice(None)  # 16 bit değerin üst baytı
    for y in range(H):
        if not y % 64:
            nabiz()
        r = a[y * ad * w * kan:(y * ad + 1) * w * kan]
        for i in range(3):
            cikti[y * W * 3 + i:(y + 1) * W * 3:3] = r[i::kan * ad][:W].tobytes()[ust]
    if not gurultu and len(sekil) == 3:  # 4. eleman binde bir uçlar (her okumada aynı anlam: "Parade 1–1022 içinde" kararı hep bununla verilir)
        return (W, H, bytes(cikti), (min(s_[0] for s_ in sekil), max(s_[-1] for s_ in sekil)), sekil,
                (min(u[0] for u in uc), max(u[1] for u in uc)),
                {"ust": [max(k_[1][i] for k_ in kuy_) for i in range(len(gr_))], "alt": [min(k_[0][i] for k_ in kuy_) for i in range(len(gr_))], "oran": gr_, "p999": p999_})
    return W, H, bytes(cikti), uc if gurultu else (min(u[0] for u in uc), max(u[1] for u in uc))


OLCU = {"sayi": 0, "disa": 0.0, "oku": 0.0}  # toplu işte kare okumanın süre payı (hız kararı için)


def kare_oku(uclar=False, gurultu=False, tum=False):
    """Oynatma kafasındaki karenin kendisi (bütün node'lardan geçmiş). Okunamazsa None. tum: uçlar her pikselden (tiff_oku)."""
    yol = os.path.join(tempfile.gettempdir(), f"claude_renk_{os.getpid()}.tif")
    sis_k_ = sis_olcum_kapat()  # Sis açıksa ölçüm karesi sissiz alınır
    try:
        if os.path.exists(yol):
            os.remove(yol)
        nabiz()
        t0_ = time.time()
        ok_ = ctx()[0].ExportCurrentFrameAsStill(yol)
        t1_ = time.time()
        OLCU["sayi"] += 1
        OLCU["disa"] += t1_ - t0_
        if not ok_ or not os.path.exists(yol):
            return None
        k_ = tiff_oku(yol, gurultu=gurultu, tum=tum)
        OLCU["oku"] += time.time() - t1_
        return k_ if uclar or gurultu else (k_[:3] if k_ else None)
    except Exception:
        return None
    finally:
        sis_olcum_ac(sis_k_)
        try:
            os.remove(yol)
        except OSError:
            pass


def yuz_bul(kare):
    """macOS Vision ile yüz kutuları [(x, y, en, boy)] (0–1), büyükten küçüğe. Yüz yoksa ya da Vision yoksa []."""
    if sys.platform != "darwin":
        return []
    yol = os.path.join(tempfile.gettempdir(), f"claude_renk_yuz_{os.getpid()}.png")
    try:
        with open(yol, "wb") as fh:
            fh.write(M.png_bytes(*kare[:3]))
        c = arkada(subprocess.run, ["/usr/bin/osascript", "-l", "JavaScript", "-e", YUZ_JS, yol], capture_output=True, text=True, timeout=15)
        kutu = [k_[:4] for k_ in json.loads(c.stdout or "[]") if k_[4] >= 0.5 and k_[2] * k_[3] >= 0.0008]
        return sorted(kutu, key=lambda k_: -k_[2] * k_[3])[:4]
    except Exception:
        return []
    finally:
        try:
            os.remove(yol)
        except OSError:
            pass


KISI_JS = """ObjC.import('Vision'); ObjC.import('Foundation'); ObjC.import('CoreImage'); ObjC.import('AppKit');
function run(a){
  var h=$.VNImageRequestHandler.alloc.initWithURLOptions($.NSURL.fileURLWithPath(a[0]),$.NSDictionary.dictionary);
  var r=$.VNGeneratePersonSegmentationRequest.alloc.init; r.qualityLevel=1;
  h.performRequestsError($([r]),null);
  var R=r.results; if(R.isNil()||R.count==0) return 'null';
  var rep=$.NSBitmapImageRep.alloc.initWithCIImage($.CIImage.imageWithCVPixelBuffer(R.objectAtIndex(0).pixelBuffer));
  var W=rep.pixelsWide, H=rep.pixelsHigh, n=parseInt(a[1]), m=parseInt(a[2]), v=[];
  for(var y=0;y<m;y++) for(var x=0;x<n;x++) v.push(Math.round(rep.colorAtXY(Math.floor((x+0.5)*W/n),Math.floor((y+0.5)*H/m)).redComponent*255));
  return JSON.stringify([n,m,v]); }"""


def kisi_maskesi(kare, n=96):
    """macOS Vision ile kişi maskesi (n, m, [0–255]): parçalı pencereler kişiye göre kurulur, fon ayrı ölçülür. Yoksa None."""
    if sys.platform != "darwin" or not kare:
        return None
    yol = os.path.join(tempfile.gettempdir(), f"claude_renk_kisi_{os.getpid()}.png")
    try:
        with open(yol, "wb") as fh:
            fh.write(M.png_bytes(*kare[:3]))
        m = max(1, round(n * kare[1] / kare[0]))
        c = arkada(subprocess.run, ["/usr/bin/osascript", "-l", "JavaScript", "-e", KISI_JS, yol, str(n), str(m)], capture_output=True, text=True, timeout=20)
        v = json.loads(c.stdout or "null")
        return v if v and len(v[2]) == n * m and max(v[2]) > 128 else None
    except Exception:
        return None
    finally:
        try:
            os.remove(yol)
        except OSError:
            pass


def _renk(p):
    """(Cb, Cr, parlaklık)"""
    y = M.luma(*p)
    return (p[2] - y) / 1.8556, (p[0] - y) / 1.5748, y


def _noktalar(kare, yuzler, adet=4000):
    """Ölçülecek piksellerin yerleri: (yüz dışı sahne, yüz ortası). Siyah boşluk (bant, kaydırılmış klibin boş kenarı) dışarıda kalır."""
    w, h = kare[:2]
    x0, y0, x1, y1 = siyah_kutu(kare[:3])
    w2, h2 = x1 - x0, y1 - y0
    icinde = lambda x, y, k_: k_[0] * w <= x <= (k_[0] + k_[2]) * w and k_[1] * h <= y <= (k_[1] + k_[3]) * h
    ad = max(1, int((w2 * h2 / adet) ** 0.5))
    sahne = [(y * w + x) * 3 for y in range(y0 + ad // 2, y1, ad) for x in range(x0 + ad // 2, x1, ad)
             if not any(icinde(x, y, k_) for k_ in yuzler)]
    yuz = []
    for kx, ky, kw, kh in yuzler:
        a, b = int((kx + 0.2 * kw) * w), int((kx + 0.8 * kw) * w)
        c, d = int((ky + 0.25 * kh) * h), int((ky + 0.85 * kh) * h)
        s_ = max(1, int((max(1, (b - a) * (d - c)) / 700) ** 0.5))
        yuz += [(y * w + x) * 3 for y in range(max(0, c), min(h, d), s_) for x in range(max(0, a), min(w, b), s_)]
    return sahne, yuz


def _pikseller(kare, yer):
    raw = kare[2]
    return [(raw[i] / 255.0, raw[i + 1] / 255.0, raw[i + 2] / 255.0) for i in yer]


def ten_olc(px):
    """Yüz piksellerinden ten: {"aci", "luma", "doy"}. Pikseller ten renginde değilse (kask, maske, siluet) None."""
    ten = []
    for p in px:
        cb, cr, y = _renk(p)
        h = math.degrees(math.atan2(cr, cb)) % 360.0
        if math.hypot(cb, cr) > 0.012 and abs(h - 123.0) < 45 and y > 0.03:
            ten.append((y, cb, cr))
    if len(ten) < 20 or len(ten) < 0.3 * len(px):
        return None
    ten.sort()
    ten = ten[len(ten) // 5:len(ten) - len(ten) // 5]  # kaş/gölge ve parlama dışarıda
    n = len(ten)
    y, cb, cr = (sum(t[i] for t in ten) / n for i in range(3))
    return {"aci": math.degrees(math.atan2(cr, cb)) % 360.0, "luma": y, "doy": math.hypot(cb, cr)}


def notr_olc(px, kayik=False):
    """Gri/beyaz yüzeylerin ortalama rengi. Renkli yüzeyler (kırmızı duvar, ahşap, gökyüzü) uzaklığına göre hesaba katılmaz;
    yeterli nötr alan yoksa None. kayik=True: bütün sahne bir renge boyanmış; soluk renklerin toplandığı tonu verir."""
    R = []
    for p in px:
        cb, cr, y = _renk(p)
        if 0.12 < y < 0.92:
            z = max(y, 0.3) * 2  # aynı boya karanlıkta daha az doygun okunur
            R.append((cb / z, cr / z, p))

    def topla(mb, mr, yaricap, pay):
        A = [(a, b_, r_, p) for a, b_, r_, p in ((math.exp(-((b_ - mb) ** 2 + (r_ - mr) ** 2) / yaricap ** 2), b_, r_, p) for b_, r_, p in R)
             if a > 0.1]
        tw = sum(a[0] for a in A)
        if tw < pay * max(1, len(px)):
            return None
        return (sum(a[0] * a[1] for a in A) / tw, sum(a[0] * a[2] for a in A) / tw,
                [sum(a[0] * a[3][i] for a in A) / tw for i in range(3)])

    m = topla(0.0, 0.0, 0.13 if kayik else 0.035, 0.06)
    for q in (0.08, 0.05, 0.04, 0.04, 0.04) if kayik else ():
        m = m and topla(m[0], m[1], q, 0.2)
    return m[2] if m else None


# Nötr yüzeyde sahnenin kendi renginden bırakılan pay (kayık sahne, sıcak ışık, diğer). 30 Aralık (kullanıcı: "beyaz ayarını tam oturtmuyor",
# "beyazlar, griler doğru kalsın"): eski 0,45 / 0,65 / 0,33 idi; sıcak ışığın bir kısmı (gün batımı, tungsten) bilerek kalır.
WB_KALAN = (0.45, 0.45, 0.15)
WB_IZ = {}  # son beyaz dengesi çözümünün hedefi: {"hedef": kanal başına kalacak sapma, "sinir", "kayik"}


def beyaz_dengesi(sahne, yuz, cevir, ekran):
    """02 DENGE için kanal kaymaları. Yalnız nötr yüzeylere bakar, sınırlıdır ve teni çizgisinden uzaklaştıramaz.
    Sıcak ışık çoğunlukla sahnenin kendi ışığıdır: üçte biri, soğuk ya da yeşil sapmanın üçte ikisi düzeltilir."""
    S = {"wb": [0.0, 0.0, 0.0], "poz": 0.0}
    WB_IZ.clear()
    bak = lambda px, wb: _benzet(px, _denge_cdl(dict(S, wb=wb), ekran), cevir)
    once = ten_olc(bak(yuz, S["wb"]))
    # Gri/beyaz yüzey yok ve yüz doğal tenin iki katı doygunsa ışık bütün sahneyi boyamıştır
    kayik = bool(once and once["doy"] > 0.28 * once["luma"]) and not notr_olc(bak(sahne, S["wb"]))
    n = notr_olc(bak(sahne, S["wb"]), kayik)
    if not n:
        return (ten_dengesi(once, lambda wb: ten_olc(bak(yuz, wb)), ekran) if once else S["wb"]), False
    cb, cr, y0 = _renk(n)
    kalan = WB_KALAN[0] if kayik else WB_KALAN[1] if 115 < math.degrees(math.atan2(cr, cb)) % 360.0 < 180 else WB_KALAN[2]
    hedef = [(v - y0) / y0 * kalan for v in n]
    sinir = (0.35 if ekran else 0.03) * (2 if kayik else 1)
    WB_IZ.update(hedef=hedef, sinir=sinir, kayik=kayik)  # kur(): bitmiş karedeki ölçüm bu hedefle karşılaştırılır
    wb = [0.0, 0.0, 0.0]
    for _ in range(6):
        y = max(M.luma(*n), 1e-3)
        fark = [hedef[i] - (n[i] - y) / y for i in range(3)]
        if max(abs(v) for v in fark) < 0.004:
            break
        wb = [wb[i] + fark[i] * (1.0 if ekran else 0.6 * y) for i in range(3)]
        ort = sum(LUMA_K[i] * wb[i] for i in range(3))
        wb = [min(sinir, max(-sinir, v - ort)) for v in wb]
        n = notr_olc(bak(sahne, wb), kayik) or n
    for _ in range(3):
        sonra = ten_olc(bak(yuz, wb))
        if not once or (sonra and abs(sonra["aci"] - 123.0) <= abs(once["aci"] - 123.0) + (9.0 if kayik else 3.0)):
            return wb, True
        wb = [v / 2 for v in wb]
    return [0.0, 0.0, 0.0], True


def ten_dengesi(once, olc_, ekran):
    """Karede gri/beyaz yüzey yoksa beyaz dengesi tenden: ten çizgisinden uzak ya da soluksa (mavimsi) küçük bir sıcaklık/tint düzeltmesi."""
    puan = lambda t: 9.0 if not t else abs(t["aci"] - 123.0) / 5 + max(0.0, 0.17 - t["doy"] / max(t["luma"], 0.05)) / 0.04
    if puan(once) < 1.2:
        return [0.0, 0.0, 0.0]
    b = 0.10 if ekran else 0.010
    L = []
    for i in (-0.8, -0.4, 0.0, 0.4, 0.8, 1.2):
        for t in (-0.5, 0.0, 0.5):
            wb = [b * (i + 0.5 * t), -0.5 * b * t, b * (-i + 0.5 * t)]
            L.append((puan(olc_(wb)) + 0.5 * abs(i) + 0.6 * abs(t), wb))
    return min(L)[1]


def pozlama_bul(sahne, yuz, wb, cevir, ekran):
    """Yüz (yoksa orta ton) doğal aralığın dışındaysa 02'de düzeltir: log klipte Offset, Rec.709'da Gamma.
    Kontrast eklemez; ışıkları tavana taşımaz."""
    alan = (GZ.yuz_alt(0.50), 0.62) if yuz else (0.34, 0.52)

    def dene(v):
        S = {"wb": wb, "poz": 0.0 if ekran else v, "gam": 2.0 ** -v if ekran else 1.0}
        px = _benzet(sahne, _denge_cdl(S, ekran), cevir)
        t = ten_olc(_benzet(yuz, _denge_cdl(S, ekran), cevir)) if yuz else None
        Y = sorted(M.luma(*p) for p in px) or [0.5]
        return S, t["luma"] if t else Y[len(Y) // 2], sorted(max(p) for p in px)[int(0.99 * (len(px) - 1))] if px else 1.0, Y[len(Y) // 2]

    S, deger, tavan0, orta0 = dene(0.0)
    if alan[0] <= deger <= alan[1]:
        return S
    hedef = alan[0] if deger < alan[0] else alan[1]
    sinir = 0.45 if ekran else 0.11
    alt, ust = (0.0, sinir) if deger < hedef else (-sinir, 0.0)
    for _ in range(9):
        v = (alt + ust) / 2
        S, deger, tavan, orta = dene(v)
        if deger > hedef or (v > 0 and (tavan > max(0.975, tavan0 + 0.004) or orta > max(0.60, orta0))):
            ust = v
        else:
            alt = v
    return dene(alt if hedef == alan[0] else (alt + ust) / 2)[0]


def ton_bolge(px):
    """Gölge, orta ve ışıktaki nötre yakın yüzeylerin ortalama tonu: [(Cb, Cr) ya da None]."""
    R = [_renk(p) for p in px]
    out = []
    for a, b in ((0.02, 0.25), (0.25, 0.65), (0.65, 0.97)):
        s_ = [(cb, cr) for cb, cr, y in R if a <= y < b and math.hypot(cb, cr) < 0.07]
        out.append([sum(v[i] for v in s_) / len(s_) for i in (0, 1)] if len(s_) >= 0.02 * max(1, len(R)) else None)
    return out


def goruntu_ozeti(kare, yuzler):
    """Eşlemede kullanılan ölçüler: uçlar, orta ton, yüz ve bölge tonları."""
    sahne, yuz = _noktalar(kare, yuzler)
    px, pf = _pikseller(kare, sahne), _pikseller(kare, yuz)
    Y = sorted(M.luma(*p) for p in px + pf) or [0.0]
    q = lambda L, f: sorted(L)[int(f * (len(L) - 1))] if L else 0.0
    return {"siyah": q([min(p) for p in px + pf], 0.002), "orta": q(Y, 0.5), "beyaz": q([max(p) for p in px + pf], 0.998),
            "ten": ten_olc(pf), "bolge": ton_bolge(px)}


def isik_hedefi(px, ten, ref=None):
    """Bitmiş görüntüde yüzün (yoksa orta tonun) olması gereken parlaklık: (şimdiki, hedef). 17 Aralık'tan önce bunu son node'un
    orta ton eğrisi yapıyordu (yüz 0.57–0.66, yüz yoksa orta ton 0.42–0.56); şimdi aynı hedefi 02 DENGE'nin pozlaması taşır."""
    if ref and ref.get("ortak") and not (ten and ref.get("ten")):
        ref = None
    sinirla = lambda v, b: min(b[1], max(b[0], v))
    Y = sorted(M.luma(*p) for p in px) or [0.5]
    orta = Y[len(Y) // 2]
    if ref and ten and ref.get("ten"):
        return ten["luma"], sinirla(ref["ten"]["luma"], (0.35, 0.75)), orta
    if ref:
        return orta, ref["orta"], orta
    f_ = 2 ** (ders_isik() / 2.4)  # Öğren: kullanıcı bu kamerada sürekli aydınlatıyor ya da karartıyorsa bant o kadar kayar (1 durak ≈ 2^(1/2.4))
    if ten:
        return ten["luma"], sinirla(ten["luma"], (GZ.yuz_alt(TEN_BANT[0]) * f_, min(0.85, TEN_BANT[1] * f_))), orta
    return orta, sinirla(orta, tuple(v * f_ for v in (KOYU_BANT if orta < 0.15 else ORTA_BANT))), orta


ISIK_DURAK = (-1.5, 1.5)  # bir ölçüm adımında 02'ye eklenebilecek pozlama (durak)


def isik_durak(giris, hedef, orta, tavan):
    """Bitmiş görüntüde parlaklığı giriş'ten hedef'e götürmek için 02 DENGE'ye eklenecek pozlama (durak). Çıkış kodu gama ~2.4
    olduğundan 1 durak ≈ parlaklığın 2^(1/2.4)'ü. Açarken sahnenin ortası 0.68'i ve ışıkların %99.8'i 0.985'i geçmesin (Soft Clip yok)."""
    if abs(giris - hedef) < 0.02:
        return 0.0
    v = 0.85 * 2.4 * math.log2(max(hedef, 0.02) / max(giris, 0.02))
    if v > 0:
        v = min(v, 2.4 * math.log2(0.68 / max(orta, 0.02)), 2.4 * math.log2(0.985 / max(tavan, 0.05)))
        v = max(v, 0.0)
    return max(ISIK_DURAK[0], min(ISIK_DURAK[1], v))


def cikis_hesapla(px, ten, ref=None, duzelt=0.0, ek=0.0, pay=(0.0, 0.0)):
    """Grafiğe (RGB Parade) göre siyah–beyaz ÖLÇÜMÜ (kayıt, LUT'lu ağaç ve işaret için). Gerçek ağaçta son node'a eğri olarak yazılmaz
    (17 Aralık akşam: 11'de Custom Curves yok, ışık 02 DENGE'de). Orta ton düz kalır (ORTA_T); duzelt ve ek bakmaz ("parlak" istekleri
    02 DENGE'nin pozlamasına gider). (c, ulaşılan yüz ya da orta ton, "yüz" ya da "orta ton") döner."""
    if ref and ref.get("ortak") and not (ten and ref.get("ten")):
        ref = None  # toplu işte yüzsüz klibin ışığı referansın içeriğine değil kendi sahnesine göre oturur
    n = len(px) - 1
    Y = sorted(M.luma(*p) for p in px)
    orta = Y[n // 2]
    bi = min(0.12, sorted(min(p) for p in px)[int(0.002 * n)])
    wi = max(0.35, sorted(max(p) for p in px)[int(0.998 * n)])
    wi = min(1.0 - 1e-4, max(wi, bi + 0.25))
    bo, wo = 0.02, min(0.965, max(wi, min(0.93, 1.2 * wi)))
    if ref:
        # referansta beyaz bir şey olmayabilir: bu klibin gerçek beyazlarını (lamba, gömlek) griye indirme
        bo, wo = min(0.10, max(0.012, ref["siyah"])), min(0.97, max(0.70, ref["beyaz"], min(0.93, wi)))
    bo, wo = bo + pay[0], wo - pay[1]  # doygun bir kanal yine de sınıra değdiyse
    yuz = bool(ten and (not ref or ref.get("ten")))
    giris = ten["luma"] if yuz else orta
    hedef = min(0.999, max(0.001, bo + (wo - bo) * (giris - bi) / (wi - bi)))  # seviyeden sonra beklenen değer
    return [bi, wi, bo, wo, ORTA_T], hedef, "yüz" if yuz else "orta ton"


def referans_karar_uygula(item, kid, kare, ten, P):
    """Referans look kararları (23 Aralık 2026, ekip toplantısı; gerçek Resolve'da DENENMEDİ). Klibin karesinden sahne sınıfı + güven ölçer (yalnız ÖNERİ: günlüğe yazar,
    DURUM["referans_karar"][kid]'e koyar) ve iki kapatılabilir kararı döndürür: (ten çizgisinin hedefi, {"gaci", "gmik"} ya da {}).
    Ten hedefi 123°; DURUM["ten_sahneye_gore"] açıkken, güven yüksekken ve sahne/look sıcakken 123–133°. Gölge teal'i yalnız DURUM["referans_teal"] açıkken, gece/loş
    sahnede, soğuk kaynak kanıtıyla (DURUM["referans_etiket"] ya da gölge sapması) ve güven yüksekken; açı 240–300°, güç %2–4 (en çok %6).
    Güven eşiğin altındaysa hiçbiri uygulanmaz (123°, teal yok), sahneyi kullanıcı seçer (DURUM["referans_sahne_secim"]). DURUM["referans_sahne"] = False: hiç ölçmez.
    Bayraklar kapalıyken ve her hatada (123.0, {}) = eski davranış."""
    if RL is None or not DURUM.get("referans_sahne", True):
        return 123.0, {}
    try:
        ol_ = RL.olcum_pikselden(kare, yuz=ten["luma"] if ten else None)
        if not ol_:
            return 123.0, {}
        k_ = RL.karar_ver([ol_], etiket=DURUM.get("referans_etiket") or None, look_sicak=float(P.get("sicaklik") or 0.0) / 200.0,
                          ten_kroma=ten["doy"] if ten else None, mevcut_gmik=float(P.get("gmik") or 0.0))
        DURUM.setdefault("referans_karar", {})[kid] = k_
        iz_ = (k_["sahne"]["sinif"], round(k_["sahne"]["guven"], 1), k_["ten_aci"], k_["teal"]["izin"])
        if DURUM.setdefault("referans_not", {}).get(kid) != iz_:
            DURUM["referans_not"][kid] = iz_
            log(f"{k_['ozet']} · {klip_adi(item)}")
        return k_["ten_aci"], ({"gaci": k_["teal"]["aci"], "gmik": k_["teal"]["guc"]} if k_["teal"]["izin"] else {})
    except Exception:
        return 123.0, {}


def referans_siyah(K, d_s, d_o, kid, item):
    """Mat look (DURUM["mat_siyah"], kullanıcı kutuyu bilinçle işaretledi): klibin ölçülen karelerinden Parade siyahının gideceği kod (10 bit, 70–130) ya da None = eski kural
    (siyah ≈ 1). Sahne belirsizse ya da koyu yüzeyler ayrışmıyorsa None. Otomatik kaldırma yok: kutu kapalıyken buraya hiç gelinmez. K: node 11 deneme ayarı (d_s, d_o) altında."""
    if RL is None:
        return None
    yl_ = _parade_yuz_luma(K.get(0.5) or next(iter(K.values())), d_s, d_o)
    ol_ = []
    for k_ in K.values():
        try:
            ol_.append(RL.olcum_sekilden([[(v - d_o) / d_s for v in kanal] for kanal in k_[4]], [(v - d_o) / d_s for v in k_[6]["p999"]], yuz=yl_))
        except (TypeError, KeyError, IndexError):
            return None
    S_ = RL.sahne_sinifla(ol_, DURUM.get("referans_sahne_secim") or None)
    kod_, neden_ = RL.siyah_hedefi(S_)
    if kod_ <= RL.SIYAH_VARSAYILAN + 0.05:
        if DURUM.setdefault("parade_alt_not", {}).get(kid) != 0:
            DURUM["parade_alt_not"][kid] = 0
            log(f"Mat look · {klip_adi(item)}: {neden_}.")
        return None
    if DURUM.setdefault("parade_alt_not", {}).get(kid) != kod_:
        DURUM["parade_alt_not"][kid] = kod_
        log(f"Mat look · {klip_adi(item)}: {neden_}; Parade siyahı 1'e değil {kod_:.0f}'e oturacak (kutuyu kapatırsan 1).")
    return kod_


def ayar_adimlari_yaz(adimlar, en_iyi, geri):
    """Günlük satırı: ayar denemelerinin her adımı (ten sapması, Parade ucu taşması, ışığın hedefe uzaklığı, puan) ve hangi halin kaldığı."""
    parcalar = []
    for a in adimlar:
        o = [f"ten {a['sapma']:+.0f}°"] if a["ten_var"] else []
        o += ["uçta taşma"] if a["tasan"] else []
        o += [f"ışık {a['isik']:+.2f} durak"] if abs(a["isik"]) >= 0.02 else []
        parcalar.append(f"{a['no']}) " + (", ".join(o) if o else "tam oturdu") + f" (puan {a['puan']:.1f})")
    son = adimlar[-1]
    sonuc = (f"; son deneme ({son['no']}.) daha kötüydü, en iyi hal ({en_iyi['no']}. deneme) geri yazıldı" if geri
             else f"; son hal ({son['no']}. deneme) kaldı")
    return " · ".join(parcalar) + sonuc


def otomatik_duzelt(item=None, sessiz=False, E=None, P=None, k=None, yuzler=None, ref=None, ek=0.0, poz=None):
    """Son node: 01–08 açıkken grafiği okur, teni 123° çizgisine (08) oturtur, siyah ve beyaz çizgilerini ölçer, 11 PARLAKLIK'a TEK işlem
    olarak son ışık ayarını yazar ve sonucu ölçer. Gerçek ağaçta bu ayar Primaries'te (Slope ve Offset, seviye_cdl) yapılır; eğri ve Soft
    Clip yok (17 Aralık gece, kullanıcı). Orta ton/yüz parlaklığı 11'de değil 02 DENGE'dedir (pozlama_bul, parlak istekleri, adım adım Işık).
    poz: 02 DENGE'nin durumu (kur'dan gelir, yerinde güncellenir). Verilirse (gerçek ağaç) bitmiş görüntüde yüz ya da orta ton hedef
    aralığın dışındaysa 02'nin pozlaması ölçüyle düzeltilir (isik_hedefi, isik_durak), sonra seviye yeni görüntüye göre yeniden
    hesaplanır. Panelin elle ayarları (03) ve parçalı dal ölçüm sırasında etkisizdir; ölçümden sonra geri gelir."""
    proj, tl = ctx()
    secili_item = tl.GetCurrentVideoItem() if tl else None
    item = item or secili_item
    if not item or not secili_item or klip_kimlik(item) != klip_kimlik(secili_item):
        return False
    g = item.GetNodeGraph(1)
    n = g.GetNumNodes() if g else 0
    if (n < 9 and not gercek(g)) or isaret(g) is None:
        return False
    gt, kid = gercek(g), klip_kimlik(item)
    E, P = E or etkin_E(), dict(M.VARSAYILAN, **(P or DURUM["P"]))
    k = I["kamera"].CurrentIndex if k is None else k
    PL = M.p_lut(P)
    look = os.path.join(CL, "look")
    onceki = kur_oku(item) or {}
    nr, gamut = olcumler(kid, k, onceki)
    onceki = onceki.get("egri", CIKIS_DUZ)
    ten_oto, c, son, hedef, kaynak, duzelt = 0.0, None, None, 0.0, "", 0.0
    toplam_durak = 0.0
    pay = [0.0, 0.0]
    dal = dal_nodelari(g)
    adimlar, en_iyi, geri_yazildi = [], None, False  # ayar denemeleri: her adımın ölçümü ve puanı; deneme hakkı bitince son hal değil EN İYİ hal kalır

    def yaz_(ten_, c_, uc_, teal_):
        """Ten döndürmesi, çıkış ayarı ve NR'yi Resolve'a yazar; deneme ve en iyi hale dönüş aynı yolu kullanır. Çıkış kodu ya da None/False."""
        nonlocal g
        PT_ = dict(PL, ten_oto=ten_, **teal_)
        if gt:  # ten düzeltmesi, çıkış eğrisi ve NR tek yazımda
            tamam_ = arac_yaz(item, {X.AGAC[0]: {"nr": round(nr * PL["nr"], 1)}, **look_degeri(E, PT_), **cikis_degeri(c_)})
            g = item.GetNodeGraph(1)
        else:
            cikis_lut(*c_[2:])
            tamam_ = lut_koy(g, 8, look_lutleri(look, E, PT_)["08"])
        return tamam_ and cikis_yaz(item, g, c_, uc_)

    try:
        for i in dal.values():
            g.SetNodeEnabled(i, False)
        if P.get("cdl_mod", 1):
            cdl_yaz(item, 3, NOTR_CDL)
        if n == 10:
            g.SetNodeEnabled(10, False)
            if son_node(g) == 9 and P.get("parcali"):
                g.SetNodeEnabled(10, True)  # efekt 09'dan sonra çalışır: ölçüme girsin
        if gt:
            arac_yaz(item, look_degeri(E, PL))
            g = item.GetNodeGraph(1)
        else:
            lut_koy(g, 8, look_lutleri(look, E, PL)["08"])
        g.SetNodeEnabled(son_node(g) if gt else 9, False)
        dinlen(0.15)
        kare = kare_oku(uclar=gt) or thumb_ham(tl)
        if not kare:
            return False
        uc_ham = tuple(kare[3]) if gt and len(kare) > 3 and kare[3] else (0.0, 1.0)  # 11 kapalıyken en koyu/en parlak: seviye bunları 1–1022'de tutar
        yuzler = yuz_bul(kare) if yuzler is None else yuzler
        sahne, yuz = _noktalar(kare, yuzler)
        ham_s, ham_y = _pikseller(kare, sahne), _pikseller(kare, yuz)
        ten = ten_olc(ham_y)
        ten_h, teal_ek = referans_karar_uygula(item, kid, kare, ten, P)  # referans look kararları: bayraklar kapalıyken (123.0, {}) = eski davranış
        if ten:
            ten_oto = min(14.0, max(-14.0, ten_h - ten["aci"]))
        for _ in range(3):
            ten_oto = 2 * round(ten_oto / 2)
            dondur = lambda px: [(M.ten_dondur_hsl if gt else M.ten_dondur)(*p, ten_oto) for p in px] if ten_oto else px
            ps, py = dondur(ham_s), dondur(ham_y)
            c, hedef, kaynak = cikis_hesapla(ps + py, ten_olc(py) if ten else None, ref, duzelt, ek, pay)
            c = [round(v, 5) for v in c]
            kod = yaz_(ten_oto, c, uc_ham, teal_ek)
            if not kod:
                raise RuntimeError("son node yazılamadı")
            dinlen(0.15)
            kare = kare_oku(uclar=True) or (*thumb_ham(tl), None)
            s_, y_ = _pikseller(kare, sahne), _pikseller(kare, yuz)
            t_ = ten_olc(y_) if ten else None
            Y = sorted(M.luma(*p) for p in s_ + y_)
            son = {"ten": t_, "orta": Y[len(Y) // 2], "uc": kare[3]}
            sapma = ten_h - t_["aci"] if (t_ and not katman_nodlari()) else 0.0  # ortak look ten döndüremez: döngü boşa dönmesin
            tasan = [son["uc"][0] * 1023 < 0.5, son["uc"][1] * 1023 > 1022.5] if son["uc"] else [False, False]
            acildi = False
            dur_ = 0.0  # bu halde ışığın hedefe uzaklığı (durak); son turda yalnız puana girer, yazılmaz
            if gt and poz is not None:
                try:
                    gi_, he_, or_ = isik_hedefi(s_ + y_, t_, ref)
                    tv_ = sorted(max(p_) for p_ in s_ + y_)[int(0.998 * (len(s_ + y_) - 1))] if s_ + y_ else 1.0
                    dur_ = isik_durak(gi_, he_, or_, tv_)
                except Exception:
                    if _ < 2:
                        raise
                    dur_ = 0.0
            # Bu denemenin puanı (düşük iyi): ten sapması (3° = 1), Parade ucu taşması (her uç 1), ışığın hedefe uzaklığı (0,12 durak = 1).
            # Sonradan yapılan ayar ölçüyü kötüleştirirse deneme hakkı bitince SON hal değil bu puanı en düşük EN İYİ hal kalır (kullanıcı, 30 Aralık).
            adim_ = {"no": _ + 1, "puan": abs(sapma) / 3.0 + sum(1 for t__ in tasan if t__) + abs(dur_) / 0.12, "ten_var": bool(t_),
                     "sapma": sapma, "tasan": any(tasan), "isik": dur_, "ten": ten_oto, "c": list(c), "uc": uc_ham, "teal": dict(teal_ek),
                     "poz": copy.deepcopy(poz) if poz is not None else None, "durak": toplam_durak}
            adimlar.append(adim_)
            if en_iyi is None or adim_["puan"] < en_iyi["puan"] - 1e-9:
                en_iyi = adim_
            if dur_ and gt and poz is not None and _ < 2:  # son tur ölçülmeden yazılmasın
                poz.update(_poz_ekle(poz, dur_, k == K_REC709))
                if not _denge_yaz(item, poz, k == K_REC709):
                    raise RuntimeError("02 DENGE yazılamadı")
                toplam_durak += dur_
                acildi = True
                g.SetNodeEnabled(son_node(g), False)  # seviye yeni görüntüye göre: 11 kapalıyken yeniden ölç
                dinlen(0.15)
                kare_ = kare_oku(uclar=True)
                if kare_:
                    kare = kare_
                    ham_s, ham_y = _pikseller(kare, sahne), _pikseller(kare, yuz)
                    uc_ham = tuple(kare[3]) if kare[3] else (0.0, 1.0)
            if abs(sapma) < 3 and not any(tasan) and not acildi:
                break
            pay = [p_ + 0.012 * t__ for p_, t__ in zip(pay, tasan)]
            if abs(sapma) >= 3:
                ten_oto = min(14.0, max(-14.0, ten_oto + sapma))
        son_adim = adimlar[-1] if adimlar else None
        if son_adim is not None:
            ten_oto, c = son_adim["ten"], son_adim["c"]  # kayıt Resolve'a gerçekten yazılan hali söylesin (deneme sonu ayarı değil)
        if en_iyi is not None and son_adim is not en_iyi and en_iyi["puan"] < son_adim["puan"] - 0.15:
            # Son deneme ölçüyü kötüleştirmişti: en iyi deneme hali geri yazılır (02 DENGE pozlaması dahil) ve yeniden ölçülür
            if poz is not None and en_iyi["poz"] is not None:
                poz.clear()
                poz.update(en_iyi["poz"])
                if not _denge_yaz(item, poz, k == K_REC709):
                    raise RuntimeError("02 DENGE yazılamadı")
                toplam_durak = en_iyi["durak"]
            kod = yaz_(en_iyi["ten"], en_iyi["c"], en_iyi["uc"], en_iyi["teal"])
            if not kod:
                raise RuntimeError("son node yazılamadı")
            ten_oto, c = en_iyi["ten"], en_iyi["c"]
            dinlen(0.15)
            kare = kare_oku(uclar=True) or (*thumb_ham(tl), None)
            s_, y_ = _pikseller(kare, sahne), _pikseller(kare, yuz)
            t_ = ten_olc(y_) if ten else None
            Y = sorted(M.luma(*p) for p in s_ + y_)
            son = {"ten": t_, "orta": Y[len(Y) // 2], "uc": kare[3]}
            geri_yazildi = True
    except Exception as e:
        cikis_yaz(item, g, onceki)
        log(f"Son node ölçülemedi ({e}); önceki çıkış eğrisi duruyor.")
        return False
    finally:
        if P.get("cdl_mod", 1):
            cdl_yaz(item, 3, M.cdl_hesapla(P, "ekran" if k == K_REC709 else "log"))
        if g.GetNumNodes() >= 9:
            g.SetNodeEnabled(9, True)
        onuncu_node(g, P)
        for i in dal.values() if P.get("parcali", 1) else ():
            g.SetNodeEnabled(i, True)
    kayit = {"stil": stil_kodu(E), "kamera": k, "ten": ten_oto, "cikis": kod, "panel": panel_kodu(), "egri": c, "nr": nr, "drt": gamut,
             "halation": bool(halation_degeri(E, PL)["ac"])}
    if ref:
        kayit["E"] = E
    kur_yaz(item, kayit)
    DURUM["lut_imza"].pop(kid, None)
    if adimlar and (len(adimlar) > 1 or geri_yazildi) and (not sessiz or geri_yazildi):
        log(f"Ayar denemeleri · {klip_adi(item)}: " + ayar_adimlari_yaz(adimlar, en_iyi, geri_yazildi) + ".")
    if not sessiz:
        uc = f"Parade {son['uc'][0] * 1023:.0f}–{son['uc'][1] * 1023:.0f}, " if son["uc"] else ""
        ten_ = f"yüz {son['ten']['luma'] * 1023:.0f} ve {son['ten']['aci']:.0f}°, " if son["ten"] else ""
        if gt:
            poz_ = f" 02 DENGE pozlaması {toplam_durak:+.1f} durak ayarlandı (yüz ya da orta ton hedef aralığa)," if toplam_durak else ""
            log(f"Son node yalnız Primaries seviye ayarı (siyah/beyaz çizgileri; eğri ve Soft Clip yok);{poz_} {uc}{ten_}orta ton {son['orta'] * 1023:.0f}.")
        else:
            log(f"Son node grafiğe göre yalnız seviye ayarlandı (orta ton itilmedi, renk oynamaz; {kaynak} {hedef * 1023:.0f} bekleniyordu): {uc}{ten_}orta ton {son['orta'] * 1023:.0f}.")
    return True


SEVIYE_DENEME = {"s": [0.5] * 3, "o": [0.0625] * 3, "p": 1.0, "sat": 1.0}  # geniş aralıklı deneme ayarı: -0,125 … +1,875 → 0…1
SEVIYE_DENEME_GENIS = {"s": [0.2] * 3, "o": [0.4] * 3, "p": 1.0, "sat": 1.0}  # daha geniş: -2 … +3 → 0…1 (ölçüm payı ±5 kod)


SEVIYE_KARELER = (0.5, 0.25, 0.75)  # İyi: klibin ortası ve iki yanı (kullanıcı, 19 Aralık: "çok noktalı tarama"); Hızlı yalnız orta


def _seviye_kareler(item, coklu):
    """Parade sabitlemede ölçülecek kareler (klip süresinin oranı), orta kare ilk. Hızlıda ve çok kısa klipte yalnız orta."""
    try:
        return SEVIYE_KARELER if coklu and int(item.GetDuration()) >= 48 and not foto_mu(item) else (0.5,)  # fotoğrafta tüm kareler aynı
    except Exception:
        return (0.5,)


def _orta_kare(oku, orta_k, uc):
    """Dönen ölçüm karesi klibin ORTA karesidir (yüz kutuları ona göre bulundu); 4. eleman (uç) ölçülen bütün karelerin birleşimidir."""
    k_ = orta_k or oku(0.5)
    if not k_:
        return None
    return (*k_[:3], (uc[0] / 1023.0, uc[1] / 1023.0), *k_[4:])


def _parade_yuz_luma(k, d_s, d_o):
    """Sahneye göre Parade tavanı: ortadaki karenin yüzünün node 11 öncesi gerçek parlaklığı (0–1); yüz ya da ten bulunamazsa None."""
    try:
        yz_ = yuz_bul(k)
        if not yz_:
            return None
        _, yuz_ = _noktalar(k, yz_)
        ten_ = ten_olc(_pikseller(k, yuz_))
        return (ten_["luma"] - d_o) / d_s if ten_ else None
    except Exception:
        return None


def parade_sahne_hedef(K, d_s, d_o, uc0):
    """DURUM["parade_sahneye_gore"] açıkken ("low-key gece look'u" kutusu): ölçülen karelerden sahne sınıfı (güvenle ve hepsi aynı: kaynaksız gece ya da ışık kaynaklı gece; gündüz esnemez)
    ve low-key ölçüsü (kaynaksız gecede p50 <= 130) sağlanıyorsa Parade tepesinin kodu (doğal tepe, sınıfın tabanından aşağı inmez).
    K: {oran: kare_oku(tum=True) sonucu}, node 11 deneme ayarı (d_s eğim, d_o kayma) altında; gerçek değer = (ölçülen - d_o) / d_s.
    Dönen: (tavan kodu, açıklama, sınıf). Koşullardan biri yoksa ya da tavan 1022 çıktıysa (1022, None, None): eski kural."""
    olc_ = []
    for k_ in K.values():
        try:
            olc_.append(([[(v - d_o) / d_s for v in kanal] for kanal in k_[4]], [(v - d_o) / d_s for v in k_[6]["p999"]]))
        except (TypeError, KeyError, IndexError):
            return GZ.PARADE_TAVAN_KOD, None, None
    tip_, orta_ = GZ.sahne_tipi(olc_)
    if tip_ not in GZ.PARADE_ESNEK_TABAN:
        return GZ.PARADE_TAVAN_KOD, None, None
    yl_ = _parade_yuz_luma(K.get(0.5) or next(iter(K.values())), d_s, d_o)
    h_ = GZ.parade_tavan_sec(tip_, orta_, uc0[1] - uc0[0], (yl_, uc0[0]) if yl_ is not None else None)
    if h_ >= GZ.PARADE_TAVAN_KOD:
        return GZ.PARADE_TAVAN_KOD, None, None
    return h_, f"{GZ.SAHNE_AD[tip_]} (low-key gece look'u seçili): Parade tepesi {h_:.0f}, 1022'ye çekilmedi (taban {GZ.PARADE_ESNEK_TABAN[tip_]:.0f}){', yüz var (yüz pozu korunur)' if yl_ is not None else ''}", tip_


def _seviye_sabitle(item, en_cok=5, coklu=False):
    """11 PARLAKLIK'ın görevi: bitmiş karede Parade'i 1–1022'ye sabitlemek (Primaries, üç kanalda aynı Slope ve Offset: renk oynamaz).
    Resolve kareyi dışa verirken 0'ın altını 0'a, 1'in üstünü 1'e keser; node 11 kapalıyken ölçülen en koyu 0 çıkarsa gerçek değer eksi olabilir
    ve Offset ona göre ayarlanamaz (18 Aralık: 20 klipte en koyu kod 0'da kaldı). Bu yüzden önce node 11'e geniş aralıklı DENEME ayarı yazılır
    (Slope 0,5, Offset +0,0625: -0,125…+1,875 aralığı 0…1'e sığar), karenin her pikseli okunup uçlar geri hesaplanır; M.seviye_sabit_cdl
    en koyuyu koda 1'e, en parlağı koda 1022'ye oturtur.
    UÇ = uc_yuzdelik() (19 Aralık, kullanıcı; varsayılan %1): tek en koyu/en parlak piksel değil, piksellerin alt ve üst ucundaki o oran (tiff_oku). Tek benek
    ya da yüzde birkaç piksellik ışık (lamba, pencere) gövdeyi 1–1022'nin içinde bırakmasın; o oran 0 ya da 1023'e kırpılabilir.
    coklu=True (İyi): klibin 3 karesi (SEVIYE_KARELER) ölçülür; ayar EN GENİŞ kareye göre yapılır (hiçbir kare binde birden fazla kırpılmasın),
    doğrulama yalnız sınırı belirleyen kareleri okur. Dönen kare her zaman ORTA karedir, 4. elemanı birleşik uçlardır.
    Yazılan değer ölçülüp doğrulanır, tutmadıysa en çok en_cok kez düzeltilir. Dönen: (durum, (en koyu, en parlak) kod, kare ya da None) — durum:
    "tam", "kisitli" (Slope sınırına dayandı), "tutmadi", "durduruldu" (Durdur istendi, 11 nötr bırakıldı), "olculemedi", "secilemedi"
    (oynatma kafasındaki klip bu değil), "yazilamadi"; gerçek ağaç değilse None. Çağıran oynatma_klibe ile klibe gelmiş olmalı."""
    g = item.GetNodeGraph(1)
    if not gercek(g):
        return None
    kid, no = klip_kimlik(item), son_node(g)
    try:
        tl_ = ctx()[1]
        if klip_kimlik(tl_.GetCurrentVideoItem()) != kid:
            return "secilemedi", None, None
    except Exception:
        return "secilemedi", None, None
    konum = [0.5]
    try:
        return _seviye_sabitle_ic(item, g, kid, no, tl_, en_cok, _seviye_kareler(item, coklu), konum)
    finally:
        if konum[0] != 0.5:  # oynatma kafası klibin ortasına dönsün: öteki işler orada okur
            try:
                oynatma_klibe(tl_, item, 0.5)
            except Exception:
                pass


def _seviye_sabitle_ic(item, g, kid, no, tl_, en_cok, oranlar, konum):
    def oku(oran):
        """Klibin oran'ındaki karenin tam ölçümü; klip o karede değilse (geçiş, üst kanal) ya da okunamazsa None."""
        if oran != konum[0]:
            try:
                oynatma_klibe(tl_, item, oran)
                konum[0] = oran
                if klip_kimlik(tl_.GetCurrentVideoItem()) != kid:
                    return None
            except Exception:
                return None
        return kare_oku(uclar=True, tum=True)

    notr = {"s": [1.0] * 3, "o": [0.0] * 3, "p": 1.0, "sat": 1.0}

    yazdi_ = [False]

    def durdur_():
        """Durdur istendi (22 Aralık, kullanıcı: "durdur çalışmıyor"): klibin ortasında da durur. Bir şey yazılmadıysa 11'e dokunulmaz (önceki ayar kalır),
        deneme ayarı yazıldıysa kalmasın diye 11 nötr bırakılır. Geri alma gibi yarım kalmaması gereken işte DURUM["durdur_yoksay"] bunu kapatır."""
        if DURUM.get("durdur_yoksay") or not durdurma_istendi():
            return False
        if yazdi_[0]:
            cdl_yaz(item, no, notr)
        return True

    if durdur_():
        return "durduruldu", None, None
    g.SetNodeEnabled(no, True)
    uc0 = None
    for deneme in (SEVIYE_DENEME, SEVIYE_DENEME_GENIS):  # önce dar, uçlar kırpılırsa geniş aralıklı deneme ayarı (-2…+3)
        if durdur_():
            return "durduruldu", None, None
        if not cdl_yaz(item, no, deneme):
            return "yazilamadi", None, None
        yazdi_[0] = True
        dinlen(0.15)
        K = {}
        for oran in oranlar:
            if durdur_():
                return "durduruldu", None, None
            k0 = oku(oran)
            if oran == 0.5 and (not k0 or not k0[3]):
                cdl_yaz(item, no, notr)  # deneme ayarı kalmasın
                return "olculemedi", None, None
            if k0 and k0[3]:  # siyah boşluk (kaydırılmış klip) tiff_oku'da ölçü dışı: bantlı klibe de 11 yazılır
                K[oran] = k0
        d_s, d_o = deneme["s"][0], deneme["o"][0]
        U, PN = {}, {}
        for o_, k_ in K.items():  # deneme ayarından önceki gerçek uçlar (eksi ya da 1'den büyük olabilir); ayrı küçük pencere/çukur kümesi varsa uç gövdeden
            u_ = tuple((v - d_o) / d_s for v in k_[3])
            if len(k_) > 6 and k_[6]:
                try:
                    p_ = pencere_ucu({"ust": [(v - d_o) / d_s for v in k_[6]["ust"]], "alt": [(v - d_o) / d_s for v in k_[6]["alt"]], "oran": k_[6]["oran"]})
                except Exception:
                    p_ = None
                if p_ and p_[2]:
                    u_, PN[o_] = (p_[0], p_[1]), p_[2]
            U[o_] = u_
        f_lo, f_hi = min(U, key=lambda o_: U[o_][0]), max(U, key=lambda o_: U[o_][1])
        uc0 = (U[f_lo][0], U[f_hi][1])  # en geniş kare: en koyu ve en parlak ayrı karelerden gelebilir
        DURUM.setdefault("pencere", {})[kid] = sorted({n_ for o_ in dict.fromkeys((f_lo, f_hi)) for n_ in PN.get(o_, [])})
        if all(k_[3][0] > 0.0005 and k_[3][1] < 0.9995 for k_ in K.values()):
            break
    H_, T_h = 1022.0, None  # Parade tepesinin kodu: varsayılan 1022 (eski kural); sahneye göre seçim yalnız DURUM["parade_sahneye_gore"] açıkken (varsayılan kapalı)
    if DURUM.get("parade_sahneye_gore"):
        try:
            H_, sahne_, sinif_ = parade_sahne_hedef(K, d_s, d_o, uc0)
        except Exception:
            H_, sahne_, sinif_ = 1022.0, None, None
        T_h = (H_ - 0.2) / 1023.0 if H_ < 1022.0 else None
        DURUM.setdefault("parade_hedef", {})[kid] = H_
        DURUM.setdefault("parade_sinif", {})[kid] = sinif_
        if sahne_ and DURUM.setdefault("parade_hedef_not", {}).get(kid) != H_:
            DURUM["parade_hedef_not"][kid] = H_
            log(f"Parade tavanı sahneye göre · {klip_adi(item)}: {sahne_}.")
    else:
        (DURUM.get("parade_hedef") or {}).pop(kid, None)
    A_h, alt_kod = None, M.SEVIYE_SABIT_ALT * 1023.0  # siyah tabanı: varsayılan 1,2 (≈ 1); yalnız mat look kutusu işaretliyken ve ölçüm uygunsa 70–130 (referans look kararları, 23 Aralık)
    if DURUM.get("mat_siyah") and RL is not None:
        try:
            a_ = referans_siyah(K, d_s, d_o, kid, item)
        except Exception:
            a_ = None
        if a_:
            A_h, alt_kod = a_ / 1023.0, a_
            DURUM.setdefault("parade_alt", {})[kid] = a_
        else:
            (DURUM.get("parade_alt") or {}).pop(kid, None)
    else:
        (DURUM.get("parade_alt") or {}).pop(kid, None)
    alt_lo_, alt_hi_, alt_yk_ = (0.5, 1.5, 3.5) if not A_h else (alt_kod - 0.7, alt_kod + 0.3, alt_kod + 2.3)
    cdl, durum = M.seviye_sabit_cdl(uc0, T_h, A_h)
    if not cdl:
        cdl_yaz(item, no, notr)
        return "olculemedi", None, None
    # İlk yazım uçlara ~11 kod PAYLI yazılır (en koyu ~12, en parlak ~1011): Resolve'un gerçek tepkisi deneme ölçümünden birkaç on kod
    # sapabiliyor (akgun8212: 10–13 kod); tam hedefe yazılırsa uç 0'a ya da tavana kırpılır ve ölçülemez. Payla yazılınca iki uç da
    # ölçülür, ikinci yazım doğrusal düzeltmeyle tam 1–1022'ye oturtur.
    pay_, A_, T_ = 10.8 / 1023.0, (A_h if A_h else M.SEVIYE_SABIT_ALT), (T_h if T_h else M.SEVIYE_SABIT_TAVAN)
    s0 = min(M.SEVIYE_S_TAVAN, (T_ - A_ - 2 * pay_) / max(uc0[1] - uc0[0], 1e-4)) if durum != "kisitli" else cdl["s"][0]
    cdl = {"s": [round(s0, 5)] * 3, "o": [round(A_ + pay_ - s0 * uc0[0], 5)] * 3, "p": 1.0, "sat": 1.0}
    s_, o_, uc = cdl["s"][0], cdl["o"][0], None
    iz = DURUM["sabit_iz"] = [("gercek", [round(v * 1023, 2) for v in uc0], durum, sorted(K))]  # hata ayıklama izi: yazılan Slope/Offset ve ölçülen uçlar
    okunacak = list(dict.fromkeys((f_lo, f_hi)))  # doğrulama yalnız sınırı belirleyen kareleri okur
    adim = 3.0  # en koyu 0'a kırpılıyorsa Offset'i bu kadar kod artır, her seferinde iki katı
    n_tur = en_cok  # en çok bu kadar yazım (Hızlı modda 3, kullanıcı: "max 3 kez")
    orta_k = None
    en_iyi_ = None  # (hata, tur, yazılan cdl, uçlar): deneme hakkı bitince son yazım değil hedefe EN YAKIN yazım kalır (kullanıcı, 30 Aralık)
    for tur_ in range(n_tur):
        if durdur_():
            return "durduruldu", None, None
        if not cdl_yaz(item, no, cdl):
            return "yazilamadi", None, None
        dinlen(0.15)
        olc_ = {}
        for oran in sorted(okunacak, key=lambda o_: o_ != konum[0]):  # oynatma kafası zaten bir karedeyse önce o okunur: gereksiz kare değişimi (0,3 sn bekleme) olmaz; ölçülen kareler aynı
            if durdur_():
                return "durduruldu", None, None
            k_ = oku(oran)
            if k_ and k_[3]:
                olc_[oran] = k_
        olc = {o_: olc_[o_] for o_ in okunacak if o_ in olc_}  # sıra eskisi gibi (aşağıda ilk eleman yedek olarak kullanılıyor)
        if not olc:
            return "olculemedi", None, None
        ilk = next(iter(olc.values()))
        uc = ((olc.get(f_lo) or ilk)[3][0] * 1023, (olc.get(f_hi) or ilk)[3][1] * 1023)
        orta_k = olc.get(0.5)
        iz.append((tur_, round(s_, 4), round(o_ * 1023, 2), round(uc[0], 2), round(uc[1], 2)))
        tam_ = alt_lo_ <= uc[0] < alt_hi_ and uc[1] <= H_ + 0.5 and (uc[1] > H_ - 0.5 or durum == "kisitli")
        yakin_ = alt_lo_ <= uc[0] <= alt_yk_ and H_ - 3.0 <= uc[1] <= H_ + 0.5  # Resolve'un ucu birkaç kod oynatabildiği klipler: Parade yine 1–1022 içinde
        hata_ = (max(0.0, alt_lo_ - uc[0]) + max(0.0, uc[0] - alt_hi_) + max(0.0, uc[1] - H_ - 0.5)
                 + (0.0 if durum == "kisitli" else max(0.0, H_ - 0.5 - uc[1])) + (3.0 if uc[0] < 0.5 else 0.0))  # hedef aralığın dışında kalan kod; 0'a kırpılan uç ölçülemez, cezalı
        if en_iyi_ is None or hata_ < en_iyi_[0] - 1e-9:
            en_iyi_ = (hata_, tur_, dict(cdl), uc, orta_k)
        if tam_ or (tur_ == n_tur - 1 and yakin_):
            DURUM.setdefault("sabit", {})[kid] = True
            return durum, uc, _orta_kare(oku, orta_k, uc)
        if tur_ == n_tur - 1:
            break
        if uc[0] < 0.5:  # en koyu 0'a kırpılıyor: gerçek değer ölçülemez, Offset'i artan adımla yükselt (en parlak hedefin altında kalırsa aşağıdaki düzeltme alır)
            o_ = round(o_ + adim / 1023.0, 5)
            adim *= 2
        else:  # 11 açık karesini hedefe oturtan ek ayar, şimdiki ayarla birleşir (Slope sınırında kalır, Offset ona göre)
            c2, d2 = M.seviye_sabit_cdl((uc[0] / 1023.0, uc[1] / 1023.0), T_h, A_h)
            if not c2:
                break
            s2 = min(c2["s"][0], M.SEVIYE_S_TAVAN / s_)
            o2 = A_ - s2 * (uc[0] / 1023.0)
            s_, o_ = round(s2 * s_, 5), round(s2 * o_ + o2, 5)
        cdl = {"s": [s_] * 3, "o": [o_] * 3, "p": 1.0, "sat": 1.0}
    if en_iyi_ is not None and en_iyi_[1] != tur_ and en_iyi_[0] + 0.5 < hata_:
        # Son yazım ölçüyü kötüleştirmişti: hedefe en yakın deneme geri yazılır ve yeniden ölçülür (iz: "geri")
        iz.append(("geri", en_iyi_[1], round(en_iyi_[3][0], 2), round(en_iyi_[3][1], 2), round(uc[0], 2), round(uc[1], 2)))
        if durdur_():
            return "durduruldu", None, None
        if cdl_yaz(item, no, en_iyi_[2]):
            dinlen(0.15)
            olc2 = {}
            for oran in sorted(okunacak, key=lambda o_: o_ != konum[0]):
                k_ = oku(oran)
                if k_ and k_[3]:
                    olc2[oran] = k_
            if olc2:
                ilk2 = next(iter(olc2.values()))
                uc2 = ((olc2.get(f_lo) or ilk2)[3][0] * 1023, (olc2.get(f_hi) or ilk2)[3][1] * 1023)
                orta2 = olc2.get(0.5) or orta_k
                iz.append(("geri_olcum", round(uc2[0], 2), round(uc2[1], 2)))
                tam2 = alt_lo_ <= uc2[0] < alt_hi_ and uc2[1] <= H_ + 0.5 and (uc2[1] > H_ - 0.5 or durum == "kisitli")
                yakin2 = alt_lo_ <= uc2[0] <= alt_yk_ and H_ - 3.0 <= uc2[1] <= H_ + 0.5
                if tam2 or yakin2:
                    DURUM.setdefault("sabit", {})[kid] = True
                    return durum, uc2, _orta_kare(oku, orta2, uc2)
                return "tutmadi", uc2, _orta_kare(oku, orta2, uc2)
    return "tutmadi", uc, _orta_kare(oku, orta_k, uc) if uc else None


def seviye_sabitle(item, en_cok=5, coklu=None):
    """Kullanıcı (18 Aralık): her modda son bakış grafiğe. Parade 1–1022'ye oturtulur (_seviye_sabitle, en çok en_cok yazım) ve klibin
    son durumu DURUM["parade_son"]'a yazılır: toplu iş sonunda oturmayanlar listelenir; renk değişmedikçe sonda yeniden denenmez
    (cdl_yaz, arac_yaz ve unut kaydı siler). coklu None ise: İyi'de (en_cok 5) klibin 3 karesi ölçülür, Hızlı'da (3) ve bitir'in ara
    turlarında (DURUM["bitir_ara"] bu klibin kimliği) yalnız orta kare; DURUM["parade_coklu"] = False hepsini tek kareye çeker.
    parade_son kaydının 4. elemanı: çok kareli mi. Dönen _seviye_sabitle'ninki."""
    if coklu is None:
        try:
            coklu = en_cok >= 5 and DURUM.get("bitir_ara") != klip_kimlik(item) and DURUM.get("parade_coklu", True)
        except Exception:
            coklu = False
    DURUM["sabit_iz"] = []
    r_ = _seviye_sabitle(item, en_cok, bool(coklu))
    try:  # ayar denemelerinin adımları günlüğe (kullanıcı, 30 Aralık): ikiden çok yazım gerektiyse ya da en iyi hal geri yazıldıysa
        iz_ = DURUM.get("sabit_iz") or []
        ad_ = [x for x in iz_[1:] if isinstance(x[0], int)]
        gr_ = [x for x in iz_ if x and x[0] == "geri"]
        if r_ and (gr_ or len(ad_) >= 3):
            gm_ = [x for x in iz_ if x and x[0] == "geri_olcum"]
            log(f"Parade sabitleme · {klip_adi(item)}: " + " · ".join(f"{x[0] + 1}) {x[3]:.0f}–{x[4]:.0f}" for x in ad_)
                + (f"; son deneme ({gr_[0][4]:.0f}–{gr_[0][5]:.0f}) hedefe en yakın olan {gr_[0][1] + 1}. denemeden ({gr_[0][2]:.0f}–{gr_[0][3]:.0f}) kötüydü, o geri yazıldı"
                   + (f" ({gm_[0][1]:.0f}–{gm_[0][2]:.0f})" if gm_ else "") if gr_ else "; son deneme kaldı") + ".")
    except Exception:
        pass
    try:  # Kullanıcı (19 Aralık): pencere gibi küçük aşırı parlak/koyu küme algılandıysa söylenir (aynı klipte aynı not bir kez)
        kid_, pn_ = klip_kimlik(item), (DURUM.get("pencere") or {}).get(klip_kimlik(item)) or []
        if r_ and pn_ and DURUM.setdefault("pencere_bildirildi", {}).get(kid_) != pn_:
            DURUM["pencere_bildirildi"][kid_] = pn_
            log(f"Pencere/ışık kümesi · {klip_adi(item)}: " + "; ".join(pn_) + " (en çok %6, 11'de yine tek doğrusal ayar).")
        elif not pn_:
            (DURUM.get("pencere_bildirildi") or {}).pop(kid_, None)
    except Exception:
        pass
    if r_:
        try:
            DURUM.setdefault("parade_son", {})[klip_kimlik(item)] = (r_[0], tuple(round(v, 1) for v in r_[1]) if r_[1] else None, klip_adi(item), bool(coklu))
        except Exception:
            pass
    return r_


PARADE_NEDEN = {"tutmadi": "denendi, oturmadı", "kisitli": "Slope sınırında, üstte boşluk kaldı (daha çok açmak görüntüyü bozar)",
                "durduruldu": "iş durduruldu", "olculemedi": "kare ölçülemedi",
                "secilemedi": "oynatma kafasındaki klip doğrulanamadı", "yazilamadi": "11 PARLAKLIK'a yazılamadı"}


def parade_neden(kod):
    """Günlükte Parade'in neden oturmadığı. Grup/Timeline tarzında look 11 PARLAKLIK'tan SONRA gelir: uçları look belirler."""
    s_ = PARADE_NEDEN.get(kod, kod)
    if kod == "tutmadi" and katman_nodlari():
        s_ += "; Grup/Timeline tarzında look 11'den sonra gelir, uçları look belirler"
    return s_


def parade_oturdu(x):
    """seviye_sabitle sonucu ya da parade_son kaydı: Parade oturdu mu. "tam" (son denemede 1–4,5 / 1018–1022,5 yakınlığı dahil);
    "kisitli" (Slope sınırı) ancak üstte en çok 4 kod boşluk kaldıysa."""
    if not x:
        return False
    if x[0] == "tam":
        return True
    return x[0] == "kisitli" and bool(x[1]) and x[1][0] <= 4.5 and x[1][1] >= 1018.0


def parade_raporu(klipler, olcusuz_say=True):
    """Toplu işin sonunda: bu işte renk alan kliplerin Parade durumu; oturmayanlar nedeniyle (gözle kontrol). Günlük satırları."""
    P_ = DURUM.get("parade_son", {})
    L = [(it, P_.get(klip_kimlik(it))) for it in klipler]
    olcusuz = [klip_adi(it) for it, x in L if not x]
    L = [x for _, x in L if x]
    kotu = {}
    for x in L:
        if not parade_oturdu(x):
            kotu.setdefault(parade_neden(x[0]), []).append(x[2] + (f" ({x[1][0]:.0f}–{x[1][1]:.0f})" if x[1] else ""))
    n_ = sum(len(v) for v in kotu.values())
    DURUM["parade_oturmayan"] = n_
    if not L:
        return []
    S = [f"Parade denetimi (son bakış grafikte): {len(L)} klipten {len(L) - n_} tanesi 1–1022'ye oturdu."]
    if n_:
        S.append(f"  Oturmayan {n_} klip, gözle kontrol et (her biri en çok 5 kez, Hızlı'da 3 kez denendi):")
    for neden, ad in kotu.items():
        S.append(f"    {neden}: " + ", ".join(ad[:12]) + (f" ve {len(ad) - 12} klip daha" if len(ad) > 12 else ""))
    if olcusuz and olcusuz_say:
        S.append(f"  Parade'i ölçülmeyen {len(olcusuz)} klip (panelin ağacı değil ya da iş durduruldu): " + ", ".join(olcusuz[:8])
                 + (f" ve {len(olcusuz) - 8} klip daha" if len(olcusuz) > 8 else ""))
    return S


def _bitmis(item, yuzler):
    """(kare, ölçü) bitmiş hali; gerçek ağaçta önce Parade 1–1022'ye sabitlenir (seviye_sabitle) ve doğrulama karesi ölçü olur: aynı kare iki kez okunmaz."""
    try:
        r_ = seviye_sabitle(item)
    except Exception as e:
        log(f"Parade sabitleme yapılamadı ({e}).")
        r_ = None
    return olcu_kare(r_[2], yuzler) if r_ and r_[2] else bitmis_olcu(yuzler)


# ------------------------------------------------------------------ parçalı ışık, denetim ve son bakış

def dal_nodelari(g):
    """Panelin parçalı dalındaki node'ların sırası: {ad: numara}. Dal yoksa boş."""
    if not gercek(g):
        return {}
    return {ad: i for i in range(1, g.GetNumNodes() + 1) for ad in (X.ayir(g.GetNodeLabel(i))[0],) if ad in X.DAL}


def renk_drx(item, fn):
    """Klibin rengini .drx olarak alır, fn(kaynak, hedef) ile değiştirir, geri uygular."""
    proj, tl = ctx()
    if klip_kimlik(tl.GetCurrentVideoItem()) != klip_kimlik(item):
        return False
    d, still = tempfile.mkdtemp(prefix="claude_renk_"), None
    album = proj.GetGallery().GetCurrentStillAlbum()
    try:
        nabiz()
        dpx_once = galeri_dpx_liste()
        still = tl.GrabStill()
        if not still or not album.ExportStills([still], d, "renk", "drx"):
            return False
        kaynak, hedef = glob.glob(os.path.join(d, "*.drx"))[0], os.path.join(d, "yeni.drx")
        fn(kaynak, hedef)
        nabiz()
        stab_kalkan(item)
        return bool(X.drx_uygula(item.GetNodeGraph(1), hedef, 0, log))
    finally:
        if still:
            if album.DeleteStills([still]):
                galeri_dpx_sil(dpx_once)
        shutil.rmtree(d, ignore_errors=True)


def _daire_yaz(p, ters=False):
    """Plan penceresini Circle olarak kodlar: "kalibre" işaretliyse Resolve'da ölçülen kodlamayla (odak, ışıklı alan), değilse eski yolla (yüz, ufuk)."""
    f = X.daire_kalibre if p.get("kalibre") else X.daire
    return f(p["x"], p["y"], p["rx"], p["ry"], p["yumusak"], ters=ters)


def dal_kur(item, plan):
    """Parçalı dalı plana göre kurar (varsa yenisiyle değiştirir); plan None ise kaldırır. Öbür node'lar ve elle yapılan ayarlar kalır."""
    duz = None
    if plan:
        p, s_ = plan["pencere"], plan["secici"]
        ozne = {X.DAIRE: _daire_yaz(p)}
        if s_:
            ozne[X.QUALIFIER] = X.ten_secici(s_["ton"], s_["genis"], s_["yumusak"], s_["doy"], s_["isik"])
        a_ = plan.get("arka_pencere", p)  # arka plan kendi büyük ve yumuşak elipsinde (15 Aralık)
        duz = {"ozne": ozne, "arka": {X.DAIRE: _daire_yaz(a_, ters=True)}}
    if not renk_drx(item, lambda a, b: X.dal_yaz(a, b, duz)):
        return False
    no = dal_nodelari(item.GetNodeGraph(1))
    if not plan:
        return not no
    if set(no) != set(X.DAL):
        return False
    return bool(cdl_yaz(item, no[X.DAL[0]], plan["ozne"]) and cdl_yaz(item, no[X.DAL[1]], plan["arka"]))


def kare_olcusu(item, tl):
    """Pencere koordinatlarının ölçüsü. Edit'te büyütülmüş, kaydırılmış ya da döndürülmüş klipte pencere yerini şaşırır: None."""
    try:
        o = item.GetProperty() or {}
        oyna = (any(abs(float(o.get(a, 1) or 1) - 1) > 0.002 for a in ("ZoomX", "ZoomY"))
                or any(abs(float(o.get(a, 0) or 0)) > 0.5 for a in ("Pan", "Tilt", "RotationAngle", "Pitch", "Yaw")) or o.get("FlipX") or o.get("FlipY"))
        return None if oyna else (int(tl.GetSetting("timelineResolutionWidth")), int(tl.GetSetting("timelineResolutionHeight")))
    except Exception:
        return None


def kare_boyu(item, tl):
    """(ölçü, oynak): pencere koordinatlarının ölçüsü. Edit'te büyütülmüş, kaydırılmış, döndürülmüş ya da çevrilmiş klipte de pencere konur: Resolve penceresi
    çıktı karesinde çalışıyor (23 Aralık ölçümü: zoom 1,51 ve kaydırmada hesapla gerçek aynı), sonuç hesapla uyuşmazsa dal zaten kaldırılır.
    oynak=True ise nedene not düşülür. Zaman çizelgesi ölçüsü de okunamazsa (None, True)."""
    boy = kare_olcusu(item, tl)
    if boy:
        return boy, False
    try:
        return (int(tl.GetSetting("timelineResolutionWidth")), int(tl.GetSetting("timelineResolutionHeight"))), True
    except Exception:
        return None, True


def yuz_gezintisi(tl, item):
    """Klibin başında ve sonunda bulunan yüzler: sabit pencere klip boyunca yüzün üstünde mi kalıyor?"""
    tc, kid, yer = tl.GetCurrentTimecode(), klip_kimlik(item), []
    fps = int(round(float(str(tl.GetSetting("timelineFrameRate")).split()[0] or 25)))
    try:
        for oran in (0.08, 0.92):
            f = int(item.GetStart() + item.GetDuration() * oran)
            tl.SetCurrentTimecode(f"{f // (fps * 3600):02d}:{f // (fps * 60) % 60:02d}:{f // fps % 60:02d}:{f % fps:02d}")
            dinlen(0.2)
            if klip_kimlik(tl.GetCurrentVideoItem()) == kid:
                kare = kare_oku()
                yer.append(yuz_bul(kare) if kare else [])
    finally:
        tl.SetCurrentTimecode(tc)
        dinlen(0.2)
    return yer


def bitmis_olcu(yuzler, uclar=True):
    """(kare, ölçü): klibin şu anki bitmiş hali."""
    kare = kare_oku(uclar=uclar)
    if not kare:
        raise RuntimeError("kare okunamadı")
    return olcu_kare(kare, yuzler, uclar)


def olcu_kare(kare, yuzler, uclar=True):
    """Okunmuş bir karenin (kare, ölçü) çifti: bitmis_olcu'nun okuma dışındaki işi (aynı kare yeniden okunmasın diye ayrı)."""
    sahne, yuz = _noktalar(kare, yuzler)
    py = _pikseller(kare, yuz)
    ten = ten_olc(py)
    ogren_olcu_tut(kare, ten)
    m_ = GZ.olcu(_pikseller(kare, sahne) + py, ten, kare[3] if uclar and len(kare) > 3 else None,
                 sekil=kare[4] if len(kare) > 4 else None, kare=kare)  # uçlar ve şekil tiff_oku'da yalnız klip alanından ölçülür
    try:  # sahneye göre Parade tavanı seçildiyse ölçü de bilir ("uçlara yayılmadı" eşiği ona göre değişir)
        kid_ = klip_kimlik(ctx()[1].GetCurrentVideoItem())
        h_ = DURUM.get("parade_sahneye_gore") and (DURUM.get("parade_hedef") or {}).get(kid_)
        if h_ and h_ < GZ.PARADE_TAVAN_KOD:
            m_["parade_hedef"] = h_
            m_["parade_sinif"] = (DURUM.get("parade_sinif") or {}).get(kid_)
        a_ = (DURUM.get("parade_alt") or {}).get(kid_)  # mat look: siyah tabanı bilerek yüksek (ölçü "uçlara yayılmadı" demesin)
        if a_ and DURUM.get("mat_siyah"):
            m_["parade_alt"] = a_
        r_ = (DURUM.get("referans_karar") or {}).get(kid_)  # ten çizgisi sahneye göre esnemişse ölçü de bilir
        if r_ and DURUM.get("ten_sahneye_gore") and abs(r_["ten_aci"] - 123.0) > 0.05:
            m_["ten_hedef"] = r_["ten_aci"]
    except Exception:
        pass
    return kare, m_


def parcali_not_et(item, sonuc):
    """Toplu işte klibin parçalı sonucunu (plan, neden) sonda özetlemek için saklar (22 Aralık); sonucu aynen döndürür. Hata verirse sessiz geçer."""
    try:
        if DURUM.get("toplu_is") and isinstance(sonuc, tuple) and len(sonuc) == 2:
            DURUM.setdefault("toplu_parcali", {})[klip_kimlik(item)] = (klip_adi(item), bool(sonuc[0]), str(sonuc[1]))
    except Exception:
        pass
    return sonuc


def parcali_ozet_yaz(L, en_cok=30):
    """[(klip adı, kuruldu mu, neden)] → toplu işin sonundaki "Parçalı ışık" özeti: kaç klipte kuruldu, kurulmayanların nedeni (sayılı), klip klip liste."""
    kuruldu = [a for a, ok, _ in L if ok]
    yok = [(a, n) for a, ok, n in L if not ok]
    satir = [f"Parçalı ışık: {len(kuruldu)} klipte kuruldu, {len(yok)} klipte kurulmadı."]
    if kuruldu:
        satir.append("  Kurulan: " + ", ".join(kuruldu[:12]) + (f" ve {len(kuruldu) - 12} klip daha" if len(kuruldu) > 12 else ""))
    if yok:
        sayi = {}
        for _, n in yok:
            k_ = re.sub(r"\s*\([^)]*\)", "", n).strip().rstrip(".") or "neden yok"  # parantez içi sayılar nedeni bölmesin
            sayi[k_] = sayi.get(k_, 0) + 1
        satir.append("  Kurulmayan nedenler: " + "; ".join(f"{c} klip: {k_}" for k_, c in sorted(sayi.items(), key=lambda t: -t[1])))
        satir += [f"    {a} · {n}" for a, n in yok[:en_cok]]
        if len(yok) > en_cok:
            satir.append(f"    ve {len(yok) - en_cok} klip daha")
    return "\n".join(satir)


def _bolge_parcali(item, tl, ayar=None, ref=None):
    """Yüzsüz klipte (drone, mimari, stok) ufuk varsa gökyüzüne (13 ARKA PLAN) ve zemine (12 ÖZNE) ayrı ayrı dokunur (GZ.bolge_plan),
    Resolve'daki sonucu hesapla karşılaştırır, Parade uçlarını oynatırsa yarım güçte dener, olmazsa dalı kaldırır. (plan, açıklama) döner.
    Kullanıcı (22 Aralık): "parçalı sonda yapmıyor", "o parçalıyı da geliştirmemiz lazım". Kapatma: DURUM["bolge_parcali"] = False."""
    if not DURUM.get("bolge_parcali", True):
        return None, "yüz yok, parçalı gerekmedi"
    if ref and not ref.get("ortak"):
        return None, "yüz yok, referans renginde bölgesel parçalı konmadı"
    boy, oynak = kare_boyu(item, tl)
    if not boy:
        return None, "yüz yok, klip Edit'te büyütülmüş ya da kaydırılmış, pencere koymadım"
    dinlen(0.1)
    once, m = bitmis_olcu([])
    kid_ = klip_kimlik(item)

    def maske_al():  # Vision kişi maskesi (yüzü görünmeyen kişi ana nesne olur); klip başına bir kez, yüzlü yolun önbelleğiyle ortak
        G_ = DURUM.setdefault("kisi", {})
        if kid_ not in G_:
            G_[kid_] = kisi_maskesi(once)
        return G_[kid_]

    plan, neden = GZ.yuzsuz_plan(once, boy, ayar=ayar, maske_al=maske_al, odak=bool(DURUM.get("odak_parcali", True)),
                                 isik=bool(DURUM.get("isik_parcali", True)), ufuk=bool(DURUM.get("ufuk_parcali", False)))
    if not plan:
        return None, neden
    # Parade uçları: 1–1022 dışına çıkmak ya da 6 koddan fazla içeri çekilmek bozar (Gamma uçlara dokunmaz, ama gövdeyi oynatır)
    bozdu = lambda k_: bool(m["uc"] and k_ and len(k_) > 3 and k_[3] and (k_[3][0] * 1023 < 0.5 <= m["uc"][0] * 1023 or k_[3][1] * 1023 > 1022.5 >= m["uc"][1] * 1023
                                                                         or k_[3][0] * 1023 > m["uc"][0] * 1023 + 6 or k_[3][1] * 1023 < m["uc"][1] * 1023 - 6))
    tamam = dal_kur(item, plan)
    sonra = None
    if tamam:
        dinlen(0.15)
        sonra = kare_oku(uclar=True)
        tamam, olcum = GZ.parcali_dogru(once, sonra, plan) if sonra else (False, 1.0)
        plan["olcum"] = olcum
        if tamam:  # küçük etkide "hiçbir şey olmadı" da hesaba yakın çıkar: değişimin eğimine de bakılır
            tamam, plan["etki_orani"] = GZ.ufuk_etki_dogru(once, sonra, plan)
    if tamam and bozdu(sonra):  # önce etkiyi yarıya indirip dene; yine bozarsa kaldır
        for d in (plan["ozne"], plan["arka"]):
            d["p"], d["sat"], d["s"] = 1 + (d["p"] - 1) * 0.5, 1 + (d["sat"] - 1) * 0.5, [1 + (v - 1) * 0.5 for v in d["s"]]
        sonra = None
        if dal_kur(item, plan):
            dinlen(0.15)
            sonra = kare_oku(uclar=True)
        if not sonra or bozdu(sonra):
            dal_kur(item, None)
            return None, "yüz yok, bölgesel parçalı Parade uçlarını oynattı, kaldırdım"
        plan["neden"].append("Parade için yarım güçte")
    if not tamam:
        dal_kur(item, None)
        return None, "yüz yok, pencere beklenen yere oturmadı" + (" (klip Edit'te büyütülmüş ya da kaydırılmış)" if oynak else "") + ", kaldırdım"
    return plan, ", ".join(plan["neden"])


def bolge_parcali(item, tl, ayar=None, ref=None):
    """_bolge_parcali'nın sigortası: yeni ve yüzsüz kliplerin hepsine dokunan kod, beklenmedik bir kare yüzünden klibin bütün renk işini düşürmesin.
    Hata olursa dal kaldırılır ve neden yazılır; Durdur (Durduruldu) sarılmadan geçer."""
    try:
        return _bolge_parcali(item, tl, ayar, ref)
    except Exception as e_:
        if type(e_).__name__ == "Durduruldu":
            raise
        try:
            dal_kur(item, None)
        except Exception:
            pass
        return None, f"yüz yok, bölgesel parçalı yapılamadı ({type(e_).__name__}: {e_})"


def parcali_isik(item, yuzler, ayar=None, ref=None):
    """Gerekiyorsa özneyi ve arka planı ayrı ayrı ışıklandırır, Resolve'daki sonucu hesapla karşılaştırır. (plan, açıklama) döner."""
    _, tl = ctx()
    ayar = ayar or {}
    kid, g = klip_kimlik(item), item.GetNodeGraph(1)
    if dal_nodelari(g) and not dal_kur(item, None):
        return None, "eski parçalı node'lar kaldırılamadı"
    if not yuzler:  # yüzsüzde ufuk varsa gökyüzü ve zemin (22 Aralık); yoksa eskisi gibi gerekmedi
        return bolge_parcali(item, tl, ayar, ref)
    boy, oynak = kare_boyu(item, tl)
    if not boy:
        return None, "klip Edit'te büyütülmüş ya da kaydırılmış, pencere koymadım"
    dinlen(0.1)
    once, m = bitmis_olcu(yuzler)
    G = DURUM.setdefault("kisi", {})
    if kid not in G:
        G[kid] = kisi_maskesi(once)
    maske = G[kid]
    boya = None if ref else STILLER[secili_stil()].get("arka_renk")   # mor, mavi, pembe look: renk yalnız fonda
    plan, neden = GZ.ozne_plan(once, yuzler, m["ten"], boy, maske, ayar=ayar, arka_renk=boya)
    if plan:
        Gz = DURUM.setdefault("gezinti", {})
        if kid not in Gz:
            Gz[kid] = yuz_gezintisi(tl, item)
        p2, neden = GZ.ozne_plan(once, yuzler, m["ten"], boy, maske, Gz[kid], ayar=ayar, arka_renk=boya)
        plan = (p2 or (None if "yer değiştir" in neden else plan))
    if not plan:
        return None, neden
    tamam = dal_kur(item, plan)
    if tamam:
        dinlen(0.15)
        sonra = kare_oku(uclar=True)
        tamam, olcum = GZ.parcali_dogru(once, sonra, plan)
        plan["olcum"] = olcum
        if tamam:  # gerçek karede geçiş: hesap ne derse desin, Resolve'un verdiği karede fon düzgün mü
            plan["gercek"] = GZ.gercek_gecis(once, sonra, maske)
            if plan["gercek"]["egim"] > 2.0 * GZ.EGIM_SINIR:
                dal_kur(item, None)
                gg = plan["gercek"]
                return None, (f"pencere geçişi gerçek karede belli oldu ({gg['egim'] * 1023:.1f} kod/adım"
                              + (f", {GZ.bolge_adi(*gg['yer'])}" if gg["yer"] else "") + f"; hesapta {plan['gecis']['egim'] * 1023:.1f}), kaldırdım")
        tasti = lambda k_: m["uc"] and (k_[3][0] * 1023 < 0.5 <= m["uc"][0] * 1023 or k_[3][1] * 1023 > 1022.5 >= m["uc"][1] * 1023)
        if tamam and tasti(sonra):  # önce etkiyi yarıya indirip dene; yine taşarsa kaldır
            for d in (plan["ozne"], plan["arka"]):
                d["p"], d["sat"], d["s"] = 1 + (d["p"] - 1) * 0.5, 1 + (d["sat"] - 1) * 0.5, [1 + (v - 1) * 0.5 for v in d["s"]]
            if dal_kur(item, plan):
                dinlen(0.15)
                sonra = kare_oku(uclar=True)
            if not sonra or tasti(sonra):
                dal_kur(item, None)
                return None, "parçalı ışık Parade'ı sınıra değdirdi, kaldırdım"
            plan["neden"].append("Parade sınırı için yarım güçte")
        if tamam and ref and not ref.get("ortak") and RF.yakinlik(ref, kart_cikar(sonra, yuzler))[0] < RF.yakinlik(ref, kart_cikar(once, yuzler))[0] - 1:
            dal_kur(item, None)
            return None, "referanstan uzaklaştırdı, kaldırdım"
    if not tamam:
        dal_kur(item, None)
        return None, "pencere beklenen yere oturmadı" + (" (klip Edit'te büyütülmüş ya da kaydırılmış)" if oynak else "") + ", kaldırdım"
    isik = {-1: ", ışık soldan", 1: ", ışık sağdan"}.get(plan["yon"], "")
    return plan, f"{', '.join(plan['neden'])}{isik}"


def goz_saglayici():
    """Son bakışı kim yapacak: Codex seçiliyse o, Claude seçiliyse Claude'un en güçlü modeli. Yerel modlarda None: yalnız ölçüm."""
    y = I["yorum"].CurrentIndex
    if y == YORUM_CODEX:
        return "codex"
    if y == YORUM_LMSTUDIO:
        return "yerel"
    return "claude" if y in (YORUM_ABONELIK, YORUM_CLAUDE) and AB.claude_yolu() else None


def goz_sor(istem, kare, saglayici, rol="ust", iptal=None):
    """iptal (threading.Event) yalnız Claude'da işler: kurulunca çalışan çağrı öldürülür (Tekrar bakışta Üst akıl onaylamayınca Çalışan boşa beklemez)."""
    png = M.png_bytes(*kare[:3])
    if saglayici == "yerel":
        return arkada_yz(YZ.panel_sor, GZ.goz_istemi(), istem, png, 300)
    if saglayici == "codex":
        return arkada_yz(CX.sor, GZ.goz_istemi(), istem, png, 180, **yz_model_arg("codex", rol))
    arg_ = yz_model_arg("claude", rol)
    ek_ = {"iptal": iptal} if iptal is not None else {}
    try:
        return arkada_yz(AB.sor, GZ.goz_istemi(), istem, png, 180, **dict({"model": AB.GOZ_MODELI}, **arg_, **ek_))
    except AB.AbonelikHatasi:
        if "model" in arg_ or AB.GOZ_MODELI == AB.GOZ_YEDEK or (iptal is not None and iptal.is_set()):  # kullanıcı model seçtiyse ya da iptal edildiyse yedeğe düşülmez
            raise
        log(f"Son bakış {SC.model_adi(AB.GOZ_MODELI)} ile yapılamadı, {SC.model_adi(AB.GOZ_YEDEK)} ile deniyorum.")
        return arkada_yz(AB.sor, GZ.goz_istemi(), istem, png, 180, **dict({"model": AB.GOZ_YEDEK}, **arg_, **ek_))


def iki_model_secili(sag):
    """Üst akıl ve Çalışan kutularının ikisinde de model seçili mi (Otomatik değil)?"""
    try:
        return bool(sag) and bool(yz_model(sag, "ust")) and bool(yz_model(sag, "calisan"))
    except Exception:
        return False


def ust_model_adi(sag):
    """Üst akıl kutusundaki seçili modelin görünen adı (günlük satırı için)."""
    try:
        kimlik = yz_model(sag, "ust")
        return dict(yz_model_liste(sag)).get(kimlik, kimlik) or "otomatik"
    except Exception:
        return "otomatik"


def iki_goz(sag):
    """Son bakışta Çalışan da bakar mı? VARSAYILAN: HAYIR, yalnız Üst akıl bakar (ilk bakış + tekrar bakış); onaylarsa son dokunuş kalır.
    Kullanıcı, 19 Aralık 18:58 (sesli): "Son bakışı üst akıl yapsın." Bu, 18 Aralık'taki "çalışan ve üst akıl aynı anda baksınlar, o denetimi
    sıkı olsun" kuralının yerine geçti (süre ve kredi). Eski sıkı denetim (iki kutuda da model seçiliyse ikisi de bakar, ikisi de
    onaylarsa kalır) için DURUM["son_bakis_iki_model"] = True; arayüzde bu seçenek yok."""
    return bool(DURUM.get("son_bakis_iki_model", False)) and iki_model_secili(sag)


def yan_yana(a, b):
    w, h = a[:2]
    return 2 * w, h, b"".join(a[2][3 * w * y:3 * w * (y + 1)] + b[2][3 * w * y:3 * w * (y + 1)] for y in range(h))


SCOPE_ONBELLEK = []  # [(kare baytları, grafik)]: aynı kare için scope bir kez çizilir (ilk bakış ve tekrar bakışın sol yarısı aynı kare)


def scope_ciz(kare):
    for raw_, gr_ in SCOPE_ONBELLEK:
        if raw_ is kare[2]:
            return gr_
    gr_ = SCP.ciz(kare)
    SCOPE_ONBELLEK.insert(0, (kare[2], gr_))
    del SCOPE_ONBELLEK[3:]
    return gr_


def grafikli(sayfa, kare):
    """Yapay zekâ sayfasının altına karenin Parade, Waveform ve Vectorscope'u eklenir (SCP.ciz). Çizilemezse sayfa olduğu gibi gider."""
    try:
        return SCP.alta_ekle(sayfa, scope_ciz(kare))
    except Exception:
        return sayfa


def yan_yana_grafikli(a, b):
    """Önce/sonra karesi yan yana, altında her birinin grafiği (solun grafiği solda)."""
    try:
        return SCP.alta_ekle(yan_yana(a, b), SCP.yan_yana(scope_ciz(a), scope_ciz(b)))
    except Exception:
        return yan_yana(a, b)


def bitir(item, E, P, k, yuzler, ref, sessiz):
    """Ana renkten sonra: parçalı ışık → ölçümle hata denetimi → en iyi modelin son bakışı → düzeltme → tekrar bakış.
    Ölçüyü bozan ya da ikinci bakışta beğenilmeyen düzeltme geri alınır. Toplu işte yapay zekâ çağrılmaz."""
    kid, ekran, toplu = klip_kimlik(item), k == K_REC709, DURUM.get("toplu_is")
    S = DURUM["adim"][kid]
    durum = lambda s_: None if toplu else setattr(I["durum"], "Text", s_)
    plan, neden = None, ""
    t_bitir, okuma_0, t_cok = time.time(), (OLCU["sayi"], OLCU["disa"] + OLCU["oku"]), 0.0  # süre günlüğü (son_onay_sure_yaz)

    def tur(S_, A):
        """Verilen denge ve son bakış ayarlarıyla 02, son node ve parçalı dal; bitmiş kareyi ölçer."""
        nonlocal plan, neden
        if S_ is not S:
            if not _denge_yaz(item, S_, ekran) or not otomatik_duzelt(item, sessiz=True, E=E, P=P, k=k, yuzler=yuzler, ref=ref, ek=PARLAK_ADIM * A.get("parlak", 0.0)):
                raise RuntimeError("düzeltme yazılamadı")
        plan, neden = parcali_isik(item, yuzler, A, ref) if P.get("parcali", 1) else (None, "kapalı")
        dinlen(0.1)
        return _bitmis(item, yuzler)

    durum("Parçalı ışık ölçülüyor…")
    DURUM["bitir_ara"] = kid  # ara turlarda Parade tek kareden sabitlenir; çok kareli sabitleme en sonda bir kez
    kare, m = tur(S, {})
    # Çok gözlü inceleme: genel, bölge bölge, özne; teknik, colorist ve yönetmen gözüyle. Bulunan kusur düzeltilir,
    # kare yeniden incelenir; düzeltme ölçüyü ve incelemeyi iyileştirmezse geri alınır. En çok 3 tur.
    incele = lambda k_, m_: GZ.inceleme(k_, m_, yuzler, DURUM.get("kisi", {}).get(kid), (plan or {}).get("gercek"))
    B = incele(kare, m)
    H = GZ.hatalar(m)
    if not sessiz:
        log("İnceleme 1: " + GZ.inceleme_yaz(B))
    A_top, etki, geri_gerek = {}, 1.0, False
    for tur_no in range(2, 7):  # en çok 5 deneme; düzeltme ölçüyü iyileştirmezse yarı güçle yeniden denenir (kullanıcı, 18 Aralık: "olana kadar en çok 5 kere")
        if not B or (ref and not ref.get("ortak")):
            break
        if durdurma_istendi():  # Durdur (22 Aralık): deneme turları bırakılır; kabul edilmiş hal aşağıdaki geri alma ile Resolve'da kalır
            durdur_yarim(item)
            break
        A = dict(A_top)
        for k_, v in GZ.inceleme_ayari(B).items():
            A[k_] = GZ.sinirla(A.get(k_, 0.0) + v * etki, -1.0, 1.0)
        durum(f"İnceleme {tur_no}: bulunanlar düzeltiliyor…")
        eski = (S, m, kare, plan, neden)
        S2 = GZ.denge_ekle(S, {k_: v - A_top.get(k_, 0.0) for k_, v in A.items()}, ekran)
        kare2, m2 = tur(S2, A)
        B2 = incele(kare2, m2)
        p1, p2 = GZ.ceza(m) + 0.5 * GZ.inceleme_puani(B), GZ.ceza(m2) + 0.5 * GZ.inceleme_puani(B2)
        if p2 < p1 - 0.2:
            S, m, kare, B, A_top = S2, m2, kare2, B2, A
            H = GZ.hatalar(m)
            geri_gerek, etki = False, 0.6
            if not sessiz:
                log(f"İnceleme {tur_no}: " + GZ.inceleme_yaz(B))
        else:
            S, m, kare, plan, neden = eski
            geri_gerek, etki = True, etki * 0.5
            if not sessiz:
                log(f"İnceleme {tur_no}: düzeltme iyileştirmedi (puan {p1:.1f} → {p2:.1f}; {GZ.inceleme_yaz(B2)}), "
                    + ("yarı güçle yeniden deniyorum." if etki >= 0.15 and tur_no < 6 else "geri aldım."))
            if etki < 0.15:
                break
    if geri_gerek:  # son deneme beğenilmedi: Resolve'da o deneme duruyor, kabul edilen duruma dön ve Parade'i yeniden sabitle
        DURUM["durdur_yoksay"] = True  # Durdur istenmiş olsa da geri alma yarım kalmasın: kabul edilen halin Parade'i yine oturur
        try:
            _geri_kur(item, S, E, P, k, yuzler, ref, ekran, A_top.get("parlak", 0.0))
            plan, neden = parcali_isik(item, yuzler, A_top, ref=ref) if P.get("parcali", 1) else (None, "kapalı")
            _bitmis(item, yuzler)
        finally:
            DURUM["durdur_yoksay"] = False
    # Kullanıcı (19 Aralık): öğrendiğini aynı klibe ve benzerine yorumlayarak uygula, görüntü ve grafikle doğrula, tutmazsa uygulama, hangi dersi uyguladığını söyle
    dk = None
    if ders_acik() and not (ref and not ref.get("ortak")) and not durdurma_istendi():
        try:
            dk = ders_bul(item, k, kare, m)
        except Exception as e_:
            log(f"Öğrendiğim ders aranamadı ({type(e_).__name__}: {e_}).")
    if dk and not dk["A"]:
        ders_bildir(dk, True, "", item, k)
    elif dk:
        durum("Öğrendiğim ders uygulanıyor…")
        eski_ = (S, m, kare, plan, neden)
        try:
            S2 = GZ.denge_ekle(S, dk["A"], ekran)
            A2 = dict(A_top)
            for a_, v_ in dk["A"].items():
                A2[a_] = A2.get(a_, 0.0) + v_
            kare2, m2 = tur(S2, A2)
            ok_, acik_ = ders_denetle(dk, kare, m, kare2, m2)
        except Exception as e_:
            ok_, acik_ = False, f"uygulanamadı ({type(e_).__name__}: {e_})"
        if ok_:
            S, m, kare, A_top, H = S2, m2, kare2, A2, GZ.hatalar(m2)
        else:  # ölçüm tutmadı: Resolve'daki deneme duruyor, dersten önceki hale dön
            S, m, kare, plan, neden = eski_
            _geri_kur(item, S, E, P, k, yuzler, ref, ekran, A_top.get("parlak", 0.0))
            plan, neden = parcali_isik(item, yuzler, A_top, ref=ref) if P.get("parcali", 1) else (None, "kapalı")
            _bitmis(item, yuzler)
        ders_bildir(dk, ok_, acik_, item, k)
    DURUM["bitir_ara"] = None
    n_ara_, t_ara_ = OLCU["sayi"], time.time() - t_bitir  # süre günlüğü: ilk ölçüm ve inceleme ne kadar okudu, ne kadar sürdü
    t_, r_ = time.time(), None
    try:  # çok noktalı tarama: klibin 3 karesi, binde bir uçlar (İyi); Hızlı'da bitir çalışmaz
        r_ = seviye_sabitle(item)
        if r_ and r_[2]:
            kare, m = olcu_kare(r_[2], yuzler)
            H = GZ.hatalar(m)
    except Exception as e:
        log(f"Çok kareli Parade sabitleme yapılamadı ({e}).")
    t_cok = time.time() - t_
    n_cok_ = OLCU["sayi"]
    DURUM["adim"][kid] = S
    DURUM.setdefault("bitir_A", {})[kid] = dict(A_top)
    if not sessiz:
        log("Parçalı ışık: " + (neden + "." if plan else f"gerek yok ({neden})."))
        log("Denetim: " + ("; ".join(h[1] for h in H) + "." if H else "teknik hata yok.") + " " + GZ.ozet_yaz(m) + ".")
    if toplu:  # toplu işte parçalı nedeni sonda özetlenir
        parcali_not_et(item, (plan, neden))
    if toplu and "toplu_kayit" in DURUM:
        DURUM["toplu_kayit"][kid] = {"it": item, "S": S, "kamera": k, "kart": kart_cikar(kare, yuzler), "yuzler": yuzler}
    sag = None if toplu or not I["sonbakis"].Checked else goz_saglayici()
    if not sag:
        return
    # Süre günlüğü (19 Aralık, "son onay çok uzun sürüyor"): ölçüm tarafı bitir'in başından buraya, yapay zekâ tarafı aşağıda parça parça
    sure = {"olcum": time.time() - t_bitir, "okuma_n": OLCU["sayi"] - okuma_0[0], "okuma_sn": OLCU["disa"] + OLCU["oku"] - okuma_0[1], "cok_kare": t_cok,
            "once": t_ara_, "okuma_ayr": {"once": n_ara_ - okuma_0[0], "cok": n_cok_ - n_ara_}}
    if DURUM.get("son_bakis_parade_atla", True) and parade_oturdu(r_):  # Kullanıcı (20 Aralık): "Üst akıl bakmasın, daha az bakılsın", "parade doğruysa devam etsin"
        sure["toplam"] = 0.0
        log("Son bakış atlandı: Parade " + (f"sahnenin tavanına ({m['parade_hedef']:.0f}) " if m.get("parade_hedef") else "1–1022'ye ") + "oturdu"
            + (f" ({r_[1][0]:.0f}–{r_[1][1]:.0f})" if r_[1] else "") + ", yapay zekâ bakmadı (Parade doğruysa devam).")
        son_onay_sure_yaz(item, sag, sure, "atlandı: Parade oturdu")
        return
    if durdurma_istendi():  # Kullanıcı (22 Aralık): "durdur çalışmıyor"; yapay zekâ çağrısına hiç başlanmaz
        log("Son bakış atlandı: Durdur istendi.")
        return
    t_sb, sonuc_ = time.time(), "yapılamadı"
    try:
        durum("Son bakış: en iyi model kareye bakıyor…")
        if iki_goz(sag):
            log("Sıkı denetim: Üst akıl ve Çalışan birlikte bakıyor; son dokunuş ancak ikisi de onaylarsa kalır, en son Parade oturtulur.")
        elif iki_model_secili(sag):  # iki model seçili ama anahtar kapalı (varsayılan): Çalışan çağrılmaz
            log(f"Son bakış: yalnız Üst akıl ({ust_model_adi(sag)})")
        t_ = time.time()
        sayfa = grafikli(GZ.kontrol_sayfasi(kare, yuzler[0] if yuzler else None), kare)  # Kullanıcı: grafik esas, görüntü aldatabilir
        istem_ = GZ.goz_istem(m, E["ad"], KAMERALAR[k], H, tercih_metni(), neden if plan else "", GZ.inceleme_yaz(B) if B else "")
        sure["hazir"] = time.time() - t_
        t_ = time.time()
        AB.SON_CAGRI = {}
        yanit_ = goz_sor(istem_, sayfa, sag)
        sure["ust1"] = time.time() - t_
        _api_not(sure, "ust1")
        if durdurma_istendi():  # yanıt geldi ama son dokunuş yapılmaz: klip bu halde kalır
            sonuc_ = "durduruldu"
            return
        puan, yorum, A = GZ.goz_oku(yanit_, grafik_sart=True)
        uygun = klip_kimlik(ctx()[1].GetCurrentVideoItem()) == kid
        log(f"Son bakış{f' ({puan:.0f}/10)' if puan is not None else ''}: {yorum or 'yorum yok'}")
        sin_ = GZ.sinematik_oku(yanit_)
        if sin_:
            log(f"Genel bakış (sinematik{f' {sin_[0]:.0f}/10' if sin_[0] is not None else ''}): {sin_[1] or 'yorum yok'}")
        if not plan and not neden.startswith(("yüz, ten", "yüz yok")):  # pencere konamayan klipte bölgesel istek karşılıksız kalır
            A = {a: v for a, v in A.items() if a not in GZ.BOLGESEL}
        if not yuzler:
            A = {a: v for a, v in A.items() if a not in GZ.BOLGESEL}
        if not A or not uygun:
            sonuc_ = "ayar yok" if not A else "klip değişti"
            return
        # incelemenin bölgesel ve parlaklık ayarları kalır; son bakışınki üstüne eklenir
        A = dict({a: v for a, v in A_top.items() if a in GZ.BOLGESEL or a == "yumusat"}, **A)
        # parlaklık artık 02'nin pozlamasından gider ve S'de birikir: incelemenin "parlak"ı S'de var, yeniden eklenmez
        durum("Son dokunuş yapılıyor…")
        S2 = GZ.denge_ekle(S, A, ekran)
        t_, n_dok_ = time.time(), OLCU["sayi"]
        kare2, m2 = tur(S2, A)
        sure["dokunus"] = time.time() - t_
        sure["okuma_ayr"]["dokunus"] = OLCU["sayi"] - n_dok_

        def tekrar():
            """Tekrar bakış: Üst akıl önce/sonra karesine bakar; onaylarsa dokunuş kalır (19 Aralık 18:58, kullanıcı: son bakışı Üst akıl yapsın).
            Dönen: geri alma nedeni, onaylandıysa "". DURUM["son_bakis_iki_model"] açıksa ve iki model seçiliyse (eski sıkı denetim) Çalışan da bakar:
            Claude'da AYNI ANDA (kullanıcı, 18 Aralık: "aynı anda baksınlar"), Üst akıl onaylamazsa Çalışan'ın çağrısı kesilir.
            Yanıt gelmezse ya da okunamazsa onay sayılmaz: onaysız dokunuş kalmaz."""
            if durdurma_istendi():  # onay beklenmeden bırakılır: onaysız dokunuş kalmaz (aşağıda geri alınır)
                return "Durdur istendi, son dokunuş geri alındı"
            t0_ = time.time()
            durum("Tekrar bakılıyor…")
            gorsel2 = yan_yana_grafikli(kare, kare2)  # iki model aynı resme bakar: bir kez çizilir
            istem2 = GZ.goz_istem2(m, m2, E["ad"], tercih_metni())
            sure["hazir2"] = time.time() - t0_

            def sureli(ad_, *a_, **k_):
                t1_ = time.time()
                try:
                    AB.SON_CAGRI = {}
                    return goz_sor(*a_, **k_)
                finally:
                    sure[ad_] = time.time() - t1_
                    _api_not(sure, ad_)
            iki_, paralel_ = iki_goz(sag), iki_goz(sag) and sag == "claude"
            iptal_ = threading.Event() if paralel_ else None
            t0_ = time.time()
            try:
                if paralel_:
                    durum("Tekrar bakılıyor: Üst akıl ve Çalışan aynı anda…")
                    sure["paralel"] = 1.0
                    ust_ = ArkaIs(sureli, "tekrar_ust", istem2, gorsel2, sag)
                    cal_ = ArkaIs(sureli, "tekrar_cal", istem2, gorsel2, sag, rol="calisan", iptal=iptal_)
                    bekle_ust, bekle_cal = ust_.bekle, cal_.bekle
                else:
                    bekle_ust = lambda: sureli("tekrar_ust", istem2, gorsel2, sag)
                    bekle_cal = lambda: sureli("tekrar_cal", istem2, gorsel2, sag, rol="calisan")
                j = GZ.json_bul(bekle_ust())
                if not GZ.grafik_var(j):  # grafik okumadan "gördüm" denmez (kullanıcı, 19 Aralık)
                    return "Üst akıl grafik okumadan baktı, onay sayılmadı"
                if j.get("secim") == "sol":
                    return str(j.get("yorum") or "önceki hali daha iyi")[:200]
                log("Tekrar bakış: " + str(j.get("yorum") or "son hali daha iyi.")[:300])
                if iki_:
                    if not paralel_:
                        durum("Çalışan da bakıyor…")
                    j2 = GZ.json_bul(bekle_cal())
                    if j2.get("secim") != "sag" or not GZ.grafik_var(j2):  # sıkı: açıkça onaylamadıysa ya da grafik okumadıysa kalmaz
                        return "Çalışan onaylamadı: " + str(j2.get("yorum") or ("grafik okuması yok" if not GZ.grafik_var(j2) else "önceki hali daha iyi"))[:200]
                    log("Tekrar bakış (Çalışan): " + str(j2.get("yorum") or "son hali daha iyi.")[:300])
                return ""
            except (AB.AbonelikHatasi, CX.CodexHatasi, ValueError, Durduruldu) as e_:
                return f"Tekrar bakış yapılamadı ({e_})"
            finally:
                if iptal_ is not None:
                    iptal_.set()  # Üst akıl onaylamadıysa Çalışan'ın çağrısı kesilir; bittiyse zararsız
                sure["tekrar"] = time.time() - t0_
        geri = ""
        if GZ.ceza(m2) > GZ.ceza(m) + 0.25:
            geri = "ölçüm bozuldu"
        else:
            geri = tekrar()
        if geri:
            t_, n_geri_ = time.time(), OLCU["sayi"]
            DURUM["durdur_yoksay"] = True  # geri alma yarım kalmasın: Parade yine oturtulur, klip temiz bitsin (Durdur sonraki kliple işler)
            try:
                _geri_kur(item, S, E, P, k, yuzler, ref, ekran, A_top.get("parlak", 0.0))
                if P.get("parcali", 1):
                    parcali_isik(item, yuzler, A_top, ref=ref)
                _bitmis(item, yuzler)
            finally:
                DURUM["durdur_yoksay"] = False
            sure["geri"] = time.time() - t_
            sure["okuma_ayr"]["geri"] = OLCU["sayi"] - n_geri_
            log(f"Son dokunuş geri alındı: {geri.rstrip('.')}.")
            sonuc_ = "geri alındı: " + geri[:80]
        else:
            DURUM["adim"][kid] = S2
            log("Son dokunuş: " + ", ".join(f"{GZ_AD[a]} {v:+.1f}" for a, v in A.items()) + ".")
            sonuc_ = "kaldı"
    except (AB.AbonelikHatasi, CX.CodexHatasi, ValueError, Durduruldu) as e:
        log(f"Son bakış yapılamadı ({e}). Renk ölçümle tamamlandı.")
    finally:
        sure["toplam"] = time.time() - t_sb
        son_onay_sure_yaz(item, sag, sure, sonuc_)


def _api_not(sure, ad):
    """Claude çağrısının kendi bildirdiği süre ve jeton sayısı (AB.SON_CAGRI): süre günlüğünde "api" altında. Çağrı başarısızsa ya da Claude değilse boş kalır."""
    try:
        c_ = dict(getattr(AB, "SON_CAGRI", None) or {})
        if c_:
            sure.setdefault("api", {})[ad] = c_
    except Exception:
        pass


def son_onay_sure_yaz(item, sag, sure, sonuc):
    """Son onayın her parçasının süresi (19 Aralık, "son onay çok uzun sürüyor"): panel günlüğüne tek satır, raporlar/son_onay_sure.jsonl'e bir kayıt.
    Sonradan gerçek süre (Üst akıl ve Çalışan çağrıları dahil) buradan okunur. Yazılamazsa sessiz geçer, renk işini bozmaz."""
    try:
        P_ = [f"ölçüm {sure['olcum']:.0f} sn (kare okuma {sure['okuma_n']}× {sure['okuma_sn']:.0f} sn; çok kareli Parade {sure['cok_kare']:.0f} sn)"]
        for a_, ad_ in (("hazir", "görüntü ve scope"), ("ust1", "Üst akıl ilk bakış"), ("dokunus", "dokunuş ölçümü"), ("hazir2", "önce/sonra görüntüsü")):
            if a_ in sure:
                P_.append(f"{ad_} {sure[a_]:.1f} sn" if a_.startswith("hazir") else f"{ad_} {sure[a_]:.0f} sn")
        if "tekrar" in sure:
            ayr_ = ", ".join(f"{ad_} {sure[a_]:.0f}" for a_, ad_ in (("tekrar_ust", "Üst akıl"), ("tekrar_cal", "Çalışan")) if a_ in sure)
            P_.append(f"tekrar bakış {sure['tekrar']:.0f} sn" + (f" ({ayr_}{'; aynı anda' if sure.get('paralel') and 'tekrar_cal' in sure else ''})" if ayr_ else ""))
        if "geri" in sure:
            P_.append(f"geri alma {sure['geri']:.0f} sn")
        o_ = sure.get("okuma_ayr")
        if o_:  # kare okumalar nerede: ilk ölçüm ve inceleme, çok kareli Parade, dokunuş, geri alma
            P_.append("okuma dağılımı: " + ", ".join(f"{ad_} {o_[a_]}×" for a_, ad_ in (("once", "ilk ölçüm ve inceleme"), ("cok", "çok kareli"), ("dokunus", "dokunuş"), ("geri", "geri alma")) if a_ in o_)
                      + (f" (ilk ölçüm ve inceleme {sure['once']:.0f} sn)" if "once" in sure else ""))
        api_ = sure.get("api")
        if api_:  # Claude'un kendi bildirdiği: API süresi (sürecin başlatılması dahil değil) ve çıkış jetonu
            P_.append("Claude'un bildirdiği: " + ", ".join(
                f"{ad_} {c_['api_sn']:.0f} sn" + (f" ({c_['cikti_jeton']} çıkış jetonu)" if c_.get("cikti_jeton") is not None else "") + (f", süreç {c_['sn']:.0f} sn" if c_.get("sn") is not None else "")
                for ad_, c_ in api_.items() if c_.get("api_sn") is not None))
        P_.append(f"toplam {sure['olcum'] + sure['toplam']:.0f} sn")
        log("Süre (son onay): " + " · ".join(P_) + ".")
        kayit = {"zaman": datetime.datetime.now().isoformat(timespec="seconds"), "klip": klip_adi(item), "sonuc": sonuc, "saglayici": sag,
                 "sure_sn": {a_: round(v_, 2) for a_, v_ in sure.items() if a_ not in ("okuma_n", "paralel", "okuma_ayr", "api")}, "kare_okuma": sure["okuma_n"],
                 "paralel": bool(sure.get("paralel"))}
        for a_ in ("okuma_ayr", "api"):
            if sure.get(a_):
                kayit[a_] = sure[a_]
        for rol_ in ("ust", "calisan"):
            try:
                kayit[rol_] = yz_model_arg(sag, rol_)
            except Exception:
                pass
        with open(os.path.join(RAPOR, "son_onay_sure.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(kayit, ensure_ascii=False) + "\n")
    except Exception:
        pass


GZ_AD = {"isi": "sıcaklık", "tint": "tint", "parlak": "parlaklık", "kontrast": "kontrast", "siyah": "siyahları aç", "doygunluk": "doygunluk",
         "yumusat": "geçişi yumuşat", "ozne_isik": "özne ışığı", "arka_isik": "arka plan ışığı", "arka_doygunluk": "arka plan doygunluğu", "ten_doygunluk": "ten doygunluğu"}


PARLAK_ADIM = 0.08  # "parlak" ayarının 1'i son node hedefinde kaç luma (15 Aralık: 0.045 yüzü yerinden oynatamıyordu)


def _geri_kur(item, S, E, P, k, yuzler, ref, ekran, parlak=0.0):
    """02 ve son node'u verilen dengeye döndürür."""
    _denge_yaz(item, S, ekran)
    otomatik_duzelt(item, sessiz=True, E=E, P=P, k=k, yuzler=yuzler, ref=ref, ek=PARLAK_ADIM * parlak)


def tercih_metni():
    """Kullanıcının öğrenilen zevki ve seçili müşteri notu: bütün yapay zekâ modlarında aynı metin gider."""
    p = secili_profil() if DURUM.get("ref_modu") == 2 else None
    return "; ".join(v for v in (RF.tercih_yaz(tercih_oku()), f"müşteri notu ({p['musteri']}): {p['not']}" if p and p["not"] else "") if v)


def panel_kodu():
    """Panelde seçili stil ve karıştırma: referansla eşlenen klipte kullanıcı başka stil seçti mi, bununla anlaşılır."""
    return [STILLER[secili_stil()]["id"], DURUM["kar"], round(DURUM["kar_t"], 2)]


WB_KABUL = 0.012  # bitmiş karede nötr yüzeyin hedeften sapması (kanal başına, parlaklığa oranla) bunun altındaysa beyaz dengesi oturmuş sayılır


def wb_dogrula(item, S, ekran, yer_s):
    """Beyaz dengesi (02 DENGE) yazıldıktan sonra, STİL HENÜZ YOKKEN bitmiş karede nötr yüzeyin rengini ölçer ve beyaz_dengesi'nin hedefiyle karşılaştırır
    (kullanıcı, 30 Aralık: "beyaz ayarını tam oturtmadan ilerliyor"). Hedefin dışındaysa en çok 2 düzeltme yazar; her adımın sapması saklanır ve deneme
    bitince son hal değil sapması en küçük hal kalır. Dönen: (S, adımlar). Nötr yüzey ya da hedef yoksa ve ölçüm olmazsa S aynen döner."""
    iz = dict(WB_IZ)
    if not iz.get("hedef"):
        return S, []
    adimlar, en_iyi, S_, canli = [], None, S, S  # canli: Resolve'daki 02 DENGE'nin şimdiki hali
    for tur in range(3):
        dinlen(0.15)
        kare = kare_oku()
        n = notr_olc(_pikseller(kare, yer_s), iz["kayik"]) if kare else None
        if not n:
            break
        y = max(M.luma(*n), 1e-3)
        fark = [iz["hedef"][i] - (n[i] - y) / y for i in range(3)]
        a = {"no": tur + 1, "e": max(abs(v) for v in fark), "S": S_}
        adimlar.append(a)
        if en_iyi is None or a["e"] < en_iyi["e"] - 1e-9:
            en_iyi = a
        if a["e"] < WB_KABUL or tur == 2:
            break
        wb = [S_["wb"][i] + fark[i] * (1.0 if ekran else 0.6 * y) for i in range(3)]
        ort = sum(LUMA_K[i] * wb[i] for i in range(3))
        wb = [min(iz["sinir"], max(-iz["sinir"], v - ort)) for v in wb]
        S_ = dict(S_, wb=wb)
        if not _denge_yaz(item, S_, ekran):
            break
        canli = S_
    secilen = en_iyi["S"] if en_iyi is not None else S
    if secilen is not canli:  # son yazım ölçülemedi ya da ölçüyü kötüleştirdi: ölçülmüş en iyi hal geri yazılır
        _denge_yaz(item, secilen, ekran)
        if adimlar:
            adimlar[-1]["geri"] = en_iyi["no"]
    return secilen, adimlar


# Renk koruma (30 Aralık, kullanıcı "Evet": "beyazlar, griler ve ten doğru kalsın, look yalnız geri kalanı boyasın"): stil yazıldıktan sonra AYNI karede
# stil öncesi ve sonrası karşılaştırılır; gri/beyaz yüzeylerin renk kayması, ten açısı ve ten doygunluğu sınırı aşarsa stilin gücü düşürülür.
RENK_KORU = {"notr": 0.05, "ten_aci": 10.0, "ten_doy": (0.6, 1.7)}
RENK_KORU_GUC = (0.8, 0.6, 0.45)  # sınır aşılırsa stil gücü bu çarpanlarla denenir (en düşük %45: stil tümden kapanmasın)
RENK_KORU_KAPALI = "renk_koru_kapali.txt"  # KIT'te bu dosya varsa koruma çalışmaz


def renk_koruma_olc(once, sonra, yuz_once=None, yuz_sonra=None):
    """Aynı karenin stil öncesi ve sonrası piksel listeleri (aynı yerler). Dönen: (nötr kayma, ten açı kayması °, ten doygunluk oranı, nötr piksel sayısı).
    Nötr: stil öncesi doygunluğu <= 0,10 ve parlaklığı 0,20–0,90 olan pikseller; kayma = (Cb, Cr) uzaklığının parlaklığa oranının ortancası."""
    N = []
    for p0, p1 in zip(once, sonra):
        if 0.20 <= M.luma(*p0) <= 0.90 and (max(p0) - min(p0)) / max(max(p0), 0.05) <= 0.10:
            cb0, cr0, _ = _renk(p0)
            cb1, cr1, y1 = _renk(p1)
            N.append(math.hypot(cb1 - cb0, cr1 - cr0) / max(y1, 0.1))
    notr = sorted(N)[len(N) // 2] if len(N) >= 40 else None
    t0, t1 = (ten_olc(yuz_once), ten_olc(yuz_sonra)) if yuz_once and yuz_sonra else (None, None)
    aci = abs((t1["aci"] - t0["aci"] + 180.0) % 360.0 - 180.0) if t0 and t1 else None
    oran = (t1["doy"] / max(t1["luma"], 0.05)) / max(t0["doy"] / max(t0["luma"], 0.05), 1e-3) if t0 and t1 else None
    return notr, aci, oran, len(N)


def renk_koruma_puani(notr, aci, oran):
    """Sınırın kaç katı (1 = sınırda, 1'den büyük = aşıldı); ölçülemeyen kalem hesaba girmez."""
    p = [0.0]
    if notr is not None:
        p.append(notr / RENK_KORU["notr"])
    if aci is not None:
        p.append(aci / RENK_KORU["ten_aci"])
    if oran is not None:
        lo, hi = RENK_KORU["ten_doy"]
        p.append(lo / max(oran, 1e-3) if oran < lo else oran / hi if oran > hi else 0.0)
    return max(p)


def renk_koru(item, E, P, k, kare0, yer_s, yer_y, sessiz):
    """Stil yazıldıktan sonra çağrılır; kare0 stilden önceki karedir. Gri/beyaz ve ten sınırı aşılırsa stil gücünü RENK_KORU_GUC çarpanlarıyla düşürüp yeniden
    ölçer, sınırı sağlayan ilk halde durur; sağlamazsa puanı en düşük hal kalır (son hal değil). Dönen: kurulumun devam edeceği P."""
    try:
        once_s, once_y = _pikseller(kare0, yer_s), _pikseller(kare0, yer_y)[:700]

        def olc(P_):
            dinlen(0.15)
            k1 = kare_oku()
            if not k1:
                return None
            n_, a_, o_, ns_ = renk_koruma_olc(once_s, _pikseller(k1, yer_s), once_y, _pikseller(k1, yer_y)[:700])
            return renk_koruma_puani(n_, a_, o_), n_, a_, o_, ns_

        r0 = olc(P)
        if r0 is None:
            return P
        adimlar = [(1.0, P, r0)]
        if r0[0] > 1.0:
            for f in RENK_KORU_GUC:
                P2 = dict(P, guc=round(P.get("guc", 1.0) * f, 4))
                g_ = item.GetNodeGraph(1)
                if not klibe_uygula(item, P=P2, kamera=k, sessiz=True, E=E, mevcut_agac=g_, yedekli=True, olcum=False):
                    break
                r2 = olc(P2)
                if r2 is None:
                    break
                adimlar.append((f, P2, r2))
                if r2[0] <= 1.0:
                    break
            en_iyi = min(adimlar, key=lambda a_: a_[2][0])
            if en_iyi is not adimlar[-1]:  # son deneme en iyisi değil: en iyi hal geri yazılır
                klibe_uygula(item, P=en_iyi[1], kamera=k, sessiz=True, E=E, mevcut_agac=item.GetNodeGraph(1), yedekli=True, olcum=False)
        else:
            en_iyi = adimlar[0]
        r = en_iyi[2]
        DURUM.setdefault("renk_koru", {})[klip_kimlik(item)] = en_iyi[0]
        if len(adimlar) > 1 or not sessiz:
            ol = lambda a_: ("nötr %.3f" % a_[1] if a_[1] is not None else "nötr ölçülemedi") + (", ten %.0f°" % a_[2] if a_[2] is not None else "")
            log(f"Renk koruma · {klip_adi(item)}: " + " → ".join(f"stil %{round(f * 100)}: {ol(a_)} (sınırın {a_[0]:.1f} katı)" for f, _, a_ in adimlar)
                + (f"; sınır aşıldığı için stil gücü %{round(en_iyi[0] * 100)}'e indi." if en_iyi[0] < 1.0 else "; sınır içinde, stil gücü aynen.")
                + (" Sınır yine de aşık kaldı (look bu karede gri ya da teni boyuyor), gözle kontrol et." if r[0] > 1.0 else ""))
        return en_iyi[1]
    except Exception as e:
        log(f"Renk koruma denetlenemedi ({type(e).__name__}: {e}); stil olduğu gibi kaldı.")
        return P


def kur(item, E=None, P=None, k=None, ref=None, g=None, yedek=True, sessiz=False, bekledi=False, S_ortak=None, iskelet=None):
    """Klibi sıfırdan kurar: kamera dönüşümü → nötr yüzeyden beyaz dengesi → yüzden pozlama (02 DENGE) → look katmanı →
    son node (yalnız Primaries seviye ayarı; yüz/orta ton ışığı 02'de). Önceki klipten ya da klibin eski renginden hiçbir ölçü taşımaz. Tamamsa "" döner.
    iskelet="kur": yalnız kamera katmanı kurulur (ağaç, kamera dönüşümü, look; denge nötr, ölçüm yok). iskelet=kayıt: toplu iş
    bu klibe kamera katmanını yapıştırdı; yazılı araçların kaydı odur, ağaç ve look yeniden yazılmaz."""
    proj, tl = ctx()
    kid = klip_kimlik(item)
    temizle_zorla = DURUM.pop("temizle_zorla", False)  # düğmeyle gelen yeni renk: node'lar aynı düzende de olsa sıfırdan kurulur
    uygun = lambda: klip_kimlik(tl.GetCurrentVideoItem()) == kid
    if not uygun():
        return "oynatma kafası bu klibin üstünde değil"
    E, P = E or etkin_E(), dict(M.VARSAYILAN, **(P or DURUM["P"]))
    k = I["kamera"].CurrentIndex if k is None else k
    ekran = k == K_REC709
    if k == K_DLOGM and not dji_lut(item):
        return "DJI modeline uygun D-Log M → Rec.709 LUT’u bulunamadı"
    disk = medya_diski_yok(item)
    if disk:  # renge ve eski renge dokunmadan: çevrimdışı karede ölçüm düz gri kare üzerinden yapılırdı
        return f"medya çevrimdışı ({disk} bağlı değil)"
    yedekli = yedek and yedek_al(item, "uygula")
    if yedekli:  # şablondan önce: 'Orijinale dön' klibin gerçek haline dönsün
        DURUM.setdefault("yedeklenen", set()).add(kid)
    if not g:  # sıfırdan: grubun ya da eski düzenin rengi ölçüme ve yeni rengin üstüne binmesin
        renk_grubundan_cikar(item, sessiz=DURUM.get("toplu_is"))
        timeline_rengi_uyar(tl)
    if not g and (yenilenecek(item.GetNodeGraph(1)) or (temizle_zorla and not bos_grade(item.GetNodeGraph(1)))):
        # eski ya da farklı node düzeni, ya da düğmeyle yeniden oluşturma: still al, sil, yenisini kur
        hata = eski_duzeni_sil(item, yedek=not yedekli)
        if hata:
            return hata
    unut(item)
    DURUM["nr"].pop(kid, None)
    DURUM["kur"].pop(kid, None)
    DURUM.get("kisi", {}).pop(kid, None)
    DURUM["drt"].pop((kid, k), None)
    if isinstance(iskelet, dict) and iskelet:
        DURUM["arac"][kid] = dict(iskelet)
    # Sıra (30 Aralık, kullanıcı: "önce kursun, ışık ayarını, beyaz ayarını yapsın, sonra stili versin"): sıfırdan kurulan klipte ağaç ve kamera
    # dönüşümü STİLSİZ (look node'ları nötr) kurulur, beyaz dengesi ve ışık (02 DENGE) bu halde ölçülüp yazılır, stil (ARRI karışımı ya da
    # Bu Mac'in LUT'u dahil) bunlardan SONRA uygulanır. Toplu işte gelen hazır ağaç (g) ve iskelet kurulumları aynen eski gibi.
    stilsiz = not g and not iskelet
    E_ilk = dict(M.NOTR, id=str(E.get("id", "")) + "_stilsiz", ad=E.get("ad", ""), kategori=E.get("kategori", ""), lut_yol=None) if stilsiz else E
    g = g or agac(item, deger=arac_degerleri(item, E_ilk, M.p_lut(P), k, I["calisma"].CurrentIndex, I["drt"].CurrentIndex) if X.var() else None)
    if not g:
        return "node düzeni kurulamadı"
    gt = gercek(g)
    if gt and dal_nodelari(g):  # parçalı dal bu klibin yeni haline göre baştan planlanır
        if not dal_kur(item, None):
            return "eski parçalı node'lar kaldırılamadı"
        g = item.GetNodeGraph(1)
    n = son_node(g) if gt else min(10, g.GetNumNodes())
    for t_ in () if gt else TEN_ADIM:  # bu look'un ten açısı takımı; hazırsa dosya yazılmaz
        look_lutleri(os.path.join(CL, "look"), E, dict(M.p_lut(P), ten_oto=t_))
    if not cdl_yaz(item, 2, NOTR_CDL):
        return "02 DENGE yazılamadı"
    DURUM.pop("look_neden", None)
    if not klibe_uygula(item, P=P, kamera=k, sessiz=True, E=E_ilk, mevcut_agac=g, yedekli=True, olcum=False):
        return "look yazılamadı" + (f" ({DURUM['look_neden']})" if DURUM.get("look_neden") else "")
    if iskelet == "kur":
        return ""
    g = item.GetNodeGraph(1)
    cdl_yaz(item, 3, NOTR_CDL)
    acik = {i: (i != 4 or not ekran) if gt else i != 10 and (i not in (1, 4) or bool(g.GetLUT(i))) for i in range(1, n + 1)}
    try:
        katman_kapat()
        for i in range(5, n + 1):
            g.SetNodeEnabled(i, False)
        dinlen(0.15)
        ekrani = kare_oku() or thumb_ham(tl)
        for i in (1, 4):
            if acik[i]:
                g.SetNodeEnabled(i, False)
        dinlen(0.15)
        ham = (kare_oku(gurultu=gt) or thumb_ham(tl)) if acik[1] or acik[4] else ekrani
        if gt and log_kamera(k) and ekrani and ham and len(ham[2]) == len(ekrani[2]):
            DURUM["drt"][(kid, k)] = gamut_ayari(item, g, ekrani, ham, k)
            g = item.GetNodeGraph(1)
    finally:
        katman_ac()
        for i, a in acik.items():
            g.SetNodeEnabled(i, a)
        onuncu_node(g, P)
    if not ekrani or not ham or len(ham[2]) != len(ekrani[2]):
        return "kare okunamadı"
    if cevrimdisi(ham):
        if not bekledi:  # proje yeni açıldıysa medya birkaç saniyede gelir
            dinlen(3)
            return kur(item, E, P, k, ref, None, False, sessiz, True, S_ortak, iskelet)
        return "medya çevrimdışı (Media Offline) ya da kare tek renk, ölçülecek görüntü yok"
    if gt:
        DURUM["nr"][kid] = nr_esigi(ham[3]) if len(ham) > 3 else 0.0
    yuzler = yuz_bul(ekrani)
    cevir = None if ekran else giris_fn(k)
    yer_s, yer_y = _noktalar(ham, yuzler, 1500)
    sahne, yuz = _pikseller(ham, yer_s), _pikseller(ham, yer_y)[:700]
    if not ten_olc(_benzet(yuz, NOTR_CDL, cevir)):
        yuz = []
    if S_ortak:  # aynı kurulumun grubu: beyaz dengesi ve pozlama grubun ilk klibinden aynen gelir
        S, wb, notr_var = dict(S_ortak), S_ortak["wb"], False
    else:
        wb, notr_var = beyaz_dengesi(sahne, yuz, cevir, ekran)
        S = pozlama_bul(sahne, yuz, wb, cevir, ekran)
    zevk = {} if ref or S_ortak else RF.tercih_ayar(tercih_oku())
    if zevk:
        S = GZ.denge_ekle(S, zevk, ekran)
    DURUM.setdefault("ders_kamera", {})[kid] = {}
    if not (ref or S_ortak):
        S = ders_uygula(S, k, ekran)
        DURUM["ders_kamera"][kid] = ders_ayari_k(k)
    if not uygun() or not _denge_yaz(item, S, ekran):
        return "02 DENGE yazılamadı"
    wb_adim = []
    if stilsiz and gt and not S_ortak and notr_var and WB_IZ.get("hedef"):  # stil gelmeden önce: bitmiş karede ölç, tutmadıysa düzelt, en iyi hal kalsın
        try:
            S, wb_adim = wb_dogrula(item, S, ekran, yer_s)
            wb = S["wb"]
        except Exception as e:
            log(f"Beyaz dengesi ölçüyle doğrulanamadı ({type(e).__name__}: {e}); ilk yazılan değer duruyor.")
    DURUM.setdefault("ilk_S", {})[kid] = dict(S)  # toplu iş: grubun ortak kararı (sonraki ince ayarlardan önceki hal)
    DURUM.setdefault("adim", {})[kid] = {"wb": S["wb"], "poz": S["poz"], "kon": S.get("kon", 1.0), "gam": S.get("gam", 1.0), "sat": S.get("sat", 1.0),
                                         "ys": 0, "yi": 0, "lut": True, "look": True}
    DURUM.setdefault("bu_oturum", {})[kid] = zevk
    if stilsiz:  # beyaz dengesi ve ışık yazıldı: stil şimdi, en son (son ölçüm ve ten kapanışı stilin üstünde yapılır)
        g = item.GetNodeGraph(1)
        DURUM.pop("look_neden", None)
        kare_oncesi = None
        if gt and not ref and not os.path.exists(os.path.join(KIT, RENK_KORU_KAPALI)):
            dinlen(0.15)
            kare_oncesi = kare_oku()  # stilsiz kare: stilin gri/beyazı ve teni boyayıp boyamadığı aynı karede karşılaştırılır
        if not klibe_uygula(item, P=P, kamera=k, sessiz=True, E=E, mevcut_agac=g, yedekli=True, olcum=False):
            return "look yazılamadı" + (f" ({DURUM['look_neden']})" if DURUM.get("look_neden") else "")
        g = item.GetNodeGraph(1)
        if kare_oncesi:
            P = renk_koru(item, E, P, k, kare_oncesi, yer_s, yer_y if yuz else [], sessiz)
            g = item.GetNodeGraph(1)
    if ref and not ref.get("ortak"):
        for tur_ in (True, False):
            E = referans_look(g, n, E, ref, yuzler, P, tur_)
            if not klibe_uygula(item, P=P, kamera=k, sessiz=True, E=E, mevcut_agac=g, yedekli=True):
                return "referans tonu yazılamadı"
            g = item.GetNodeGraph(1)
    if not sessiz:
        log(f"{klip_adi(item)} · {KAMERALAR[k]}{' (fotoğraf)' if foto_mu(item) else ''} · {len(yuzler) if yuz else 'yüz yok'}{' yüz' if yuz else ''} · beyaz dengesi "
            + ("gri/beyaz yüzeyden" if notr_var else "değişmedi (nötr yüzey yok)")
            + (f" R {wb[0]:+.3f} B {wb[2]:+.3f}" if any(wb) else "")
            + (f" · pozlama {S['poz'] / 0.0733:+.1f} stop" if S["poz"] else "") + (f" · gamma {S['gam']:.2f}" if S.get("gam", 1) != 1 else "")
            + (f" · stil ({E['ad']}) bunlardan sonra uygulandı" if stilsiz else ""))
        if wb_adim and (len(wb_adim) > 1 or wb_adim[0]["e"] >= WB_KABUL):
            log(f"Beyaz dengesi ölçümü · {klip_adi(item)}: " + " → ".join(f"{a_['no']}. ölçüm: hedeften %{a_['e'] * 100:.1f} sapma" for a_ in wb_adim)
                + (f"; son deneme daha kötüydü, {wb_adim[-1]['geri']}. denemenin hali geri yazıldı." if wb_adim[-1].get("geri") else
                   "; oturdu." if wb_adim[-1]["e"] < WB_KABUL else "; tam oturmadı (en iyi hal kaldı)."))
    poz_ = None if S_ortak or not gt else DURUM["adim"][kid]  # grup üyesi pozlamayı grubun ilk klibinden alır
    if (ref or I["oto"].Checked) and not otomatik_duzelt(item, sessiz=sessiz, E=E, P=P, k=k, yuzler=yuzler if yuz else [], ref=ref, poz=poz_):
        return "son ölçüm ve ten kapanışı yazılamadı"
    if poz_ is not None:
        DURUM["ilk_S"][kid].update(poz=poz_["poz"], gam=poz_["gam"])  # grup kararı pozlamanın son halini taşısın
    DURUM.pop("look_neden", None)
    if not klibe_uygula(item, P=P, kamera=k, sessiz=True, E=E, mevcut_agac=g, yedekli=True):
        return "look yazılamadı" + (f" ({DURUM['look_neden']})" if DURUM.get("look_neden") else "")
    if gt and I["oto"].Checked and durdurma_istendi():
        durdur_yarim(item)
    elif gt and I["oto"].Checked:
        try:
            bitir(item, E, P, k, yuzler if yuz else [], ref, sessiz)
        except Exception as e:  # ana renk tamam: son dokunuşun hatası klibi düşürmesin
            log(f"Son dokunuş tamamlanamadı ({e}); ana renk duruyor.")
    if gt and I["oto"].Checked:
        try:
            # bitir zaten sabitlediyse (ya da denediyse) aynı renkte yeniden denenmez: deneme sınırı İyi'de 5
            DURUM.pop("bitir_ara", None)
            sonuc_ = DURUM.get("parade_son", {}).get(klip_kimlik(item)) or seviye_sabitle(item)
            if sonuc_ and not parade_oturdu(sonuc_) and not DURUM.get("toplu_is"):  # toplu işte iş sonunda listelenir
                log(f"Parade 1–1022'ye oturmadı ({parade_neden(sonuc_[0])}" + (f", {sonuc_[1][0]:.0f}–{sonuc_[1][1]:.0f}" if sonuc_[1] else "")
                    + f"): {klip_adi(item)}; gözle kontrol et.")
        except Exception as e:
            log(f"Parade sabitleme yapılamadı ({e}).")
    if ref:
        kare = kare_oku()
        if kare:
            puan, fark = RF.yakinlik(ref, kart_cikar(kare, yuzler if yuz else []))
            DURUM["yakin"] = (f" · renk kartına yakınlık %{puan:.0f}" + (f" (en çok ayrılan: {', '.join(fark)})" if fark else "") if puan >= 60 else
                              f" · sahne referanstan çok farklı ({', '.join(fark)}): renk karakteri aktarıldı, birebir benzemez")
    return ""


def toplu_ince_ayar(tl, E, P, ref, git):
    """Toplu işin ikinci geçişi: aynı sahnenin klipleri karşılaştırılır, yüz ışığı, ten doygunluğu ya da sıcaklığı sahnesinden
    ayrılan klip küçük bir adımla ortak değere çekilir. Yaklaşmayan düzeltme geri alınır. (sahne, düzeltilen) sayısı döner."""
    K_, duzelen = DURUM.get("toplu_kayit") or {}, 0
    G = RF.sahneler(K_)
    for grup in G:
        ort = RF.birlestir([K_[kid]["kart"] for kid in grup])
        for kid in grup:
            if durdurma_istendi():
                return len(G), duzelen
            x = K_[kid]
            p0, A = RF.sapma(x["kart"], ort)
            if not A or not git(x["it"]):
                continue
            I["durum"].Text = f"Klipler eşitleniyor · {klip_adi(x['it'])}"
            ekran, S2 = x["kamera"] == K_REC709, GZ.denge_ekle(x["S"], A, x["kamera"] == K_REC709)
            tamam = _denge_yaz(x["it"], S2, ekran) and otomatik_duzelt(x["it"], sessiz=True, E=E, P=P, k=x["kamera"], yuzler=x["yuzler"], ref=ref, ek=PARLAK_ADIM * A.get("parlak", 0.0))
            if tamam and P.get("parcali", 1):
                parcali_not_et(x["it"], parcali_isik(x["it"], x["yuzler"], ref=ref))
            dinlen(0.1)
            kare = kare_oku(uclar=True)
            uc_iyi = kare and not (kare[3][0] * 1023 < 0.5 or kare[3][1] * 1023 > 1022.5)
            if tamam and uc_iyi and RF.sapma(kart_cikar(kare, x["yuzler"]), ort)[0] < p0 - 0.1:
                DURUM["adim"][kid] = S2
                duzelen += 1
                seviye_sabitle(x["it"])  # son bakış grafiğe: oturmadan sonraki klibe geçilmez
                continue
            _geri_kur(x["it"], x["S"], E, P, x["kamera"], x["yuzler"], ref, ekran)
            if P.get("parcali", 1):
                parcali_not_et(x["it"], parcali_isik(x["it"], x["yuzler"], ref=ref))
            seviye_sabitle(x["it"])
    return len(G), duzelen


def medya_diski_yok(item):
    """Klibin dosyasının durduğu harici disk bu bilgisayara bağlı değil mi (macOS /Volumes/AD, Windows sürücü harfi). Diskin yolu ya da ""."""
    try:
        mpi = item.GetMediaPoolItem()
        yol = str(mpi.GetClipProperty("File Path") or "") if mpi else ""
    except Exception:
        return ""
    m = re.match(r"(/Volumes/[^/]+)/", yol) or re.match(r"([A-Za-z]:[\\/])", yol)
    return m.group(1) if m and not os.path.exists(m.group(1)) else ""


def cevrimdisi(kare):
    """Resolve'un 'Media Offline' levhası mı? Proje yeni açılınca kısa süre gerçek karenin yerinde durur. 15 Aralık: Resolve 21.1'de
    levha koyu bordo (10 bitte yaklaşık 195/68/48, R 0.18–0.21) çıktı, eski eşik (R > 0.25) tanımıyordu; panel levhayı ölçüp "tamam"
    diyebiliyordu. Tek renk kare de (disk bağlı değilken görülen düz gri) sayılır: ölçülecek görüntü yoktur."""
    px = [p for p in _tum_px(kare, 2500)]
    L = sorted(px)
    r_, g_, b_ = L[len(L) // 2]
    ayni = sum(max(abs(a - b) for a, b in zip(p, (r_, g_, b_))) < 0.03 for p in px) / len(px)
    if ayni > 0.995:
        return True
    return r_ > 0.12 and g_ < 0.5 * r_ + 0.02 and b_ < 0.4 * r_ + 0.02 and ayni > 0.9


def ortak_referans(tl, L, P, ref, git):
    """Toplu işte referansın look'u bir kez çıkarılır: timeline'a yayılmış en çok 5 klip referansa ayrı ayrı eşlenir, değerlerin
    ortancası bütün kliplere gider. Böylece klibin kendi içeriği look'u değiştirmez. (E, ref) ya da None."""
    adim = max(1, len(L) // 5)
    E_ = []
    for it, k in L[adim // 2::adim][:5]:
        if durdurma_istendi():
            return None
        if not git(it):
            continue
        I["durum"].Text = f"Referansın ortak rengi çıkarılıyor · {klip_adi(it)}"
        if not kur(it, ref_E(ref), P, k, ref=ref, yedek=False, sessiz=True):
            E_.append((DURUM["kur"].get(klip_kimlik(it)) or {}).get("E"))
    E_ = [e for e in E_ if e]
    return (RF.ortak_look(E_), dict(ref, ortak=True)) if E_ else None


def gamut_ayari(item, g, ekrani, ham, k):
    """Resolve'un CST'si LED ekran, neon gibi aşırı doygun renkleri panelin film tonundan farklı sığdırır. Karede böyle bir alan
    varsa fark ölçülür ve 04'e bu klibe özel Hue eğrisi olarak yazılır. Yoksa None: 04 olduğu gibi kalır."""
    cevir, yer = giris_fn(k), range(0, len(ham[2]) - 2, 3 * max(1, len(ham[2]) // 9000))
    hedef = [tuple(M.c01(v) for v in cevir(*p)) for p in _pikseller(ham, yer)]
    kar = _pikseller(ekrani, yer)
    uzak = sorted(max(abs(a - b) for a, b in zip(p, q)) for p, q in zip(kar, hedef))[int(0.96 * len(hedef))]
    if uzak < 0.04:  # LED yok: gerekirse küçük bir ton düzeltmesi yeter, yeni ölçüm istemez
        return {"diz": 1.0, "ton": M.gamut_farki(kar, hedef)} if uzak > 0.012 else None
    w, d = I["calisma"].CurrentIndex, I["drt"].CurrentIndex
    for i in (1, 4):
        g.SetNodeEnabled(i, True)
    gamut = {"diz": M.GAMUT_DIZ, "ton": M.gamut_farki([], [])}  # önce düzeltmesiz, yumuşak sığdırma
    for tur in (0, 1):
        ad = X.AGAC[3]
        if not arac_yaz(item, {ad: donusum_degeri(item, k, w, d, gamut)[ad]}):
            return None
        if not tur:
            dinlen(0.15)
            kare = kare_oku()
            if not kare or len(kare[2]) != len(ham[2]):
                return gamut
            gamut = {"diz": M.GAMUT_DIZ, "ton": M.gamut_farki(_pikseller(kare, yer), hedef)}
    return gamut


def referans_look(g, n, E, ref, yuzler, P, ilk=True):
    """Look katmanını (05–08) referansın renk kartına yaklaştırır. ilk=False: yazılmış look ölçülüp kalan fark eklenir."""
    for i in range(son_node(g) if gercek(g) else 9, n + 1):
        g.SetNodeEnabled(i, False)
    dinlen(0.15)
    kare = kare_oku()
    if g.GetNumNodes() >= 9:
        g.SetNodeEnabled(9, True)
    onuncu_node(g, P)
    if not kare:
        return E
    simdi = kart_cikar(kare, yuzler)
    E = dict(E, id="referans", ad="Referans: " + ref["ad"])
    if ref.get("E"):  # referans klip panelin stiliyle renklendi: stil zaten aynı, yalnız ton ve ten farkı
        ref = dict(ref, sektor=[None] * 7, doy=simdi["doy"])
    return RF.look(E, ref, simdi, M.X_CTRL, P["guc"], ilk=ilk and not ref.get("E"))


def klibe_git_kur(tl, item, E, P, k, sessiz=True, ref=None, g=None, S_ortak=None, iskelet=None):
    """Toplu işlerde: oynatma kafasını klibe götürür ve klibi sıfırdan kurar. Tamamsa "" döner."""
    oynatma_klibe(tl, item)
    if klip_kimlik(tl.GetCurrentVideoItem()) != klip_kimlik(item):
        return "oynatma kafasındaki klip doğrulanamadı"
    return kur(item, E, P, k, ref=ref, g=g, yedek=False, sessiz=sessiz, S_ortak=S_ortak, iskelet=iskelet)


# ------------------------------------------------------------------ proje hafızası

def hafiza_yolu():
    proj, _ = ctx()
    return os.path.join(HAFIZA, guvenli(proj.GetName() if proj else "proje") + ".json")


def hafiza_oku():
    try:
        return json.load(open(hafiza_yolu(), encoding="utf-8"))
    except Exception:
        return {}


def hafiza_yaz(item, E, P, k):
    if DURUM.get("toplu_is"):
        return
    try:
        H = hafiza_oku()
        H["stil"] = E["id"]
        H["P"], H["surum"] = P, KUR_SURUM
        H["kar"] = [STILLER[DURUM["kar"]]["id"], DURUM["kar_t"]] if DURUM["kar"] >= 0 and DURUM["kar_t"] > 0 else None
        H.setdefault("kamera", {})[klip_adi(item)] = k
        H.setdefault("kullanim", {})[E["id"]] = H.get("kullanim", {}).get(E["id"], 0) + 1
        H.setdefault("klipler", {})[klip_adi(item)] = {"stil": E.get("id"), "P": P, "kar": H["kar"], "surum": KUR_SURUM}
        with open(hafiza_yolu(), "w", encoding="utf-8") as fh:
            json.dump(H, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass


def hafizadan_baslat():
    H = hafiza_oku()
    if not H.get("stil"):
        return
    i = next((j for j, s_ in enumerate(STILLER) if s_["id"] == H["stil"]), None)
    if i is None:
        return
    I["kategori"].CurrentIndex = 0
    stil_listesi_doldur(i)
    DURUM["P"] = secimler(H.get("P", {}))
    if H.get("surum", 0) < 3:
        DURUM["P"]["parcali"] = 1
    if H.get("kar"):
        j = next((x for x, s_ in enumerate(STILLER) if s_["id"] == H["kar"][0]), None)
        if j is not None:
            I["karistir"].CurrentIndex = j + 1
            I["s_kar"].Value = int(round(H["kar"][1] * 100))
            kar_degisti()
    p_to_ui()
    log(f"Proje hafızası: son kullanılan stil {STILLER[i]['ad']} ve yoğunluğu geri yüklendi.")


# ------------------------------------------------------------------ yazılı komut

BILGI = """Sen DaVinci Resolve'da calisan deneyimli bir colorist ve renk bilimcisin. Kisa, net, Turkce konus.
Bilgi:
- Node agaci: 01 CST IN (kamera log -> calisma uzayi), 02 DENGE (pozlama/beyaz dengesi, Offset), 03 ELLE (panel kaydiricilari CDL olarak: kontrast, doygunluk, sicaklik, pozlama),
  04 DRT (film tonu, ekran donusumu), 05 KONTRAST (egri), 06 DOYGUNLUK (bolgesel), 07 RENK AYRIMI (golge/orta/isik tonlari),
  08 RENK TONU (hue vs hue/sat), 09 KORUMA (parade tabani 36, tavani 977). Ten cizgisi vectorscope'ta 123 derece; teni +-5 dereceden fazla kaydirma.
- Duygu -> renk: huzun = dusuk doygunluk, serin, yumusak kontrast; gerilim = sert kontrast, yesil/teal golge, solgun ten;
  nostalji = kalkik siyah, sicak solmus isiklar, maviler teale; romantik = yumusak, pembe golge, altin isik; korku/tedirginlik = kirli yesil,
  bastirilmis isik; umut = aydinlik, sicak; yalnizlik = soguk, cok dusuk doygunluk; ofke = kirmizi, sert; huzur = dogal yesil, yumusak; gizem = derin siyah, mavi-mor.
- Isik/gun saati: safak serin-yumusak; ogle sert, mavi gokyuzu; altin saat turuncu-altin; mavi saat mavi-mor + sicak pratikler; gece ay isigi soguk,
  dusuk doygunluk; tungsten amber; floresan yesilimsi; mum/ates derin siyah + turuncu.
- Tasarim: once dogru pozlama ve denge, sonra look. Look gucu cogu zaman 0.6-0.9 yeterli. Ten ve gokyuzu korumasi insanli/dis mekan sahnede ise yarar.
- Resolve araclari: Color Wheels (Lift/Gamma/Gain/Offset), Log wheels, Curves (Custom, Hue vs Hue/Sat, Lum vs Sat, Sat vs Sat), Color Warper,
  Qualifier (HSL), Power Window, Magic Mask, Noise Reduction, Film Look Creator (gren, halation), CST, RCM/ACES.
Parametreler (P) ve araliklari: guc 0-1, kontrast -1..1, siyah -0.05..0.15, beyaz -0.25..0.05, doy/gdoy/idoy 0-2, sicaklik -8..8,
gaci/iaci derece (ten 123, turuncu 135, altin 150, sari 172, yesil 230, teal 255, camgobegi 283, mavi 352, magenta 50),
gmik/imik 0-15, tenk -15..15, tend 0.5-1.5, sarik/yesk/mavk -30..30, yesd/mavd 0-2, tenkoru/gokkoru 0-1."""


def golge_teal_notu():
    """Gölgede teal kuralı (kullanıcı, 23 Aralık): varsayılan temkinli; sahne gerçekten isterse hafif ve kontrollü.
    DURUM["golge_teal_izin"] = False: eski sert kural (gölgede teal/mavi yok)."""
    if DURUM.get("golge_teal_izin", True):
        return ("Golgede teal/yesil-mavi varsayilan olarak YOK; yalniz sahne gercekten istiyorsa (gece, soguk isik kaynagi, atmosfer, gerilim) ve dogru gozle "
                "bakinca gerekiyorsa hafif ve kontrollu olabilir (gaci 230-283, gmik en cok 6). Zorlama, her sahneye ekleme; kullanici acikca isterse uygula. "
                "Ten 123 kalir, golge detayi ve parade bozulmaz.")
    return "Golgeye teal/mavi verme (gerilim ya da gece sahnesinde bile); golgeler teal'e kaymasin."


def bilgi_metni():
    """BILGI + gölgede teal notu (bayrağa göre)."""
    return BILGI + "\n" + golge_teal_notu()


def secili_saglayici():
    return {YORUM_CODEX: "codex", YORUM_LMSTUDIO: "yerel"}.get(I["yorum"].CurrentIndex, "claude")


def claude_metin(sistem, istem, png=None, max_tokens=900, sure=60, saglayici=None, rol="calisan"):
    """Yapay zekânın yanıt metni. Codex seçiliyse Codex; abonelik seçiliyse ya da Claude API anahtarı yoksa
    Claude Code (ikisi de abonelikle, ek ücret yok); aksi halde Claude API.
    rol: hangi kutunun modeli kullanılsın, "calisan" (işi yapan, varsayılan) ya da "ust" (üst akıl)."""
    saglayici = saglayici or secili_saglayici()
    if saglayici == "yerel":
        return arkada_yz(YZ.panel_sor, sistem, istem, png, max(sure, 240))
    if saglayici == "codex":
        return arkada_yz(CX.sor, sistem, istem, png, max(sure, 150), **yz_model_arg("codex", rol))
    kf = os.path.join(KIT, "claude_api_key.txt")
    if I["yorum"].CurrentIndex in (YORUM_ABONELIK, YORUM_CODEX) or not os.path.exists(kf):
        return arkada_yz(AB.sor, sistem, istem, png, max(sure, 120), **yz_model_arg("claude", rol))
    import urllib.request
    with open(kf) as fh:
        key = fh.read().strip()
    icerik = istem if not png else [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(png).decode()}},
        {"type": "text", "text": istem}]
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", method="POST",
                                 data=json.dumps({"model": yz_model("claude", rol) or "claude-sonnet-5-5", "max_tokens": max_tokens, "system": sistem,
                                                  "messages": [{"role": "user", "content": icerik}]}).encode(),
                                 headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    r = json.loads(arkada_yz(lambda: urllib.request.urlopen(req, timeout=sure).read()))
    return "".join(b_.get("text", "") for b_ in r.get("content", []))


def claude_api(metin, P, stil_i, kare=True, saglayici=None):
    """Claude'a sor. kare=True ise geçerli klibin küçük resmi de gider: Claude sahneyi görerek karar verir."""
    stiller = "; ".join(f"{i}:{s_['ad']}" for i, s_ in enumerate(STILLER) if not s_.get("kutuphane"))  # istem şişmesin
    md = DURUM.get("meta") or {}
    istem = (f"Su anki stil: {stil_i} ({STILLER[stil_i]['ad']}). Su anki P: {json.dumps(P)}. "
             f"Kamera: {KAMERALAR[I['kamera'].CurrentIndex]}; metadata: {json.dumps({k_: v for k_, v in md.items() if k_ != 'notlar'}, ensure_ascii=False)}. "
             f"Stil listesi: {stiller}.\n"
             "Yalniz JSON dondur: {\"sahne\": \"mekan, isik kaynagi, gunun saati, duygu (kisa)\", \"P\": {degisen anahtarlar}, "
             "\"stil\": <indeks ya da null>, \"aciklama\": \"ne yaptin, neden (1-2 cumle)\"}.\n"
             + (f"Bu kullanicinin zevki: {tercih_metni()}.\n" if tercih_metni() else "")
             + f"Istek: {metin}")
    png = None
    if kare:
        _, tl = ctx()
        t = thumb_ham(tl)
        if t:
            png = M.png_bytes(*t)
    saglayici = saglayici or secili_saglayici()
    txt = claude_metin(bilgi_metni(), istem, png, saglayici=saglayici)
    j = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
    sinirlar = {k_: (mn / sc, mx / sc) for _, _, mn, mx, sc, k_ in SL + GENEL}
    P2 = dict(P, **{k_: max(sinirlar[k_][0], min(sinirlar[k_][1], float(v))) if k_ in sinirlar else float(v)
                    for k_, v in (j.get("P") or {}).items() if k_ in P and k_ != "sis"})  # sis (ağır efekt) yalnız kullanıcıdan gelir
    st = j.get("stil")
    notlar = (["Sahne: " + j["sahne"]] if j.get("sahne") else []) + [{"codex": "Codex: "}.get(saglayici, "Claude: ") + j.get("aciklama", "")]
    return P2, (int(st) if isinstance(st, (int, float)) and 0 <= int(st) < len(STILLER) else stil_i), notlar


def yerel_baglam(proj, tl, item):
    try:
        timeline_id = tl.GetUniqueId()
    except AttributeError:
        timeline_id = id(tl)
    surum = item.GetCurrentVersion() or {}
    return (proj.GetName(), timeline_id, klip_kimlik(item), surum.get("versionType"), surum.get("versionName"), imza(),
            I["kamera"].CurrentIndex, I["calisma"].CurrentIndex, I["drt"].CurrentIndex, I["yorum"].CurrentIndex)


def yerel_oneri_baslat(metin):
    saglayici, anahtar = "ChatGPT", openai_anahtar()
    if not anahtar:
        log("ChatGPT için Gelişmiş’ten bir OpenAI API anahtarı kaydet.")
        return False
    if canli_t is None:
        log("Bu Resolve sürümünde panel zamanlayıcısı yok. Yerel yorumlayıcıyı kullanabilirsin.")
        return False
    if DURUM.get("yerel_is"):
        log("Önceki renk önerisi hazırlanıyor.")
        return False
    proj, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    kare = thumb_ham(tl) if item else None
    if not kare or not all(kare[:2]) or len(kare[2]) != kare[0] * kare[1] * 3:
        log("Renk önerisi için Color sayfasında bir klip seç.")
        return False

    baglam = yerel_baglam(proj, tl, item)
    ayarlar = dict(DURUM["P"])
    kamera = KAMERALAR[I["kamera"].CurrentIndex]
    stil = STILLER[secili_stil()]["id"]
    stiller = {s_["id"]: s_["ad"] for s_ in STILLER if not s_.get("kutuphane") or s_["id"] == stil}
    sinirlar = {k: (mn / sc, mx / sc) for _, _, mn, mx, sc, k in SL + GENEL}
    yanit = queue.Queue(maxsize=1)

    def model_calistir():
        # Resolve ve pencere işlemleri ana iş parçacığında kalır.
        try:
            sonuc = O.renk_oner(anahtar, metin, M.png_bytes(*kare), kamera, kare_olc(kare), ayarlar, stil, stiller, sinirlar)
            yanit.put((sonuc, None))
        except Y.YerelModelHatasi as exc:
            yanit.put((None, str(exc)))
        except Exception:
            yanit.put((None, f"{saglayici} renk önerisini hazırlayamadı."))

    DURUM.pop("yerel_oneri", None)
    I["yerel_uygula"].Enabled = False
    DURUM["yerel_is"] = (baglam, yanit, saglayici)
    cark_ac(True)
    threading.Thread(target=model_calistir, daemon=True).start()
    log(f"{klip_adi(item)} · {saglayici} kareyi inceliyor.")
    return True


def yerel_oneri_kontrol(proj, tl, item):
    bekleyen = DURUM.get("yerel_is")
    if not bekleyen:
        return
    baglam, yanit, saglayici = bekleyen
    try:
        sonuc, hata = yanit.get_nowait()
    except queue.Empty:
        return
    DURUM.pop("yerel_is", None)
    cark_ac(False)
    if hata:
        log(hata)
        return
    if not item or baglam != yerel_baglam(proj, tl, item):
        log("Öneri geldiğinde klip, sağlayıcı veya ayarlar değişmişti. Yeni bir istek gönder.")
        return

    P = DURUM["P"]
    st = STILLER[secili_stil()]["id"]
    degisen = {k: v for k, v in sonuc["P"].items() if v != P[k]}
    stil = sonuc["stil"] or st
    if sonuc["sahne"]:
        log(f"Sahne: {sonuc['sahne']}")
    if sonuc["aciklama"]:
        log(f"{saglayici} önerisi: {sonuc['aciklama']}")
    if degisen or stil != st:
        ad = next((s_["ad"] for s_ in STILLER if s_["id"] == stil), None)
        if ad is None:
            log("Önerilen stil listede değişti. Yerel öneriyi yeniden al.")
            return
        ayar_adlari = {k: ad for _, ad, _, _, _, k in SL + GENEL}
        ozet = ", ".join(f"{ayar_adlari[k]} {P[k]:.2f} → {v:.2f}" for k, v in degisen.items())
        log(f"Önerilen stil: {ad}" + (f" · {ozet}" if ozet else ""))
        DURUM["yerel_oneri"] = (baglam, stil, degisen)
        I["yerel_uygula"].Enabled = True


def yerel_oneriyi_uygula(ev=None):
    oneri = DURUM.pop("yerel_oneri", None)
    I["yerel_uygula"].Enabled = False
    if not oneri:
        return
    baglam, stil, degisen = oneri
    proj, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    if not item or baglam != yerel_baglam(proj, tl, item):
        log("Klip veya ayarlar değişti. Yerel öneriyi yeniden al.")
        return
    g = item.GetNodeGraph(1)
    if not g or (item.GetCurrentVersion() or {}).get("versionType") != 0:
        log("Yerel öneriyi uygulamak için klibin yerel renk sürümünü seç.")
        return
    if not panel_agaci_taniniyor(g):
        log("Bu klipte 85 Color Lab node düzeni tanınmadı. Güvenli deneme kopyasında panel şablonunu hazırla.")
        return
    st = next((j for j, s_ in enumerate(STILLER) if s_["id"] == stil), None)
    if st is None:
        log("Önerilen stil listede değişti. Yerel öneriyi yeniden al.")
        return
    P = dict(DURUM["P"], **degisen)
    if not klibe_uygula(item, stil_i=st, P=P, mevcut_agac=g):
        log("Yerel öneri klibe uygulanamadı.")
        return
    if st != secili_stil():
        I["kategori"].CurrentIndex = 0
        stil_listesi_doldur(st)
    DURUM["P"] = P
    p_to_ui()
    DURUM["uygulanan"][klip_kimlik(item)] = imza()
    I["komut"].Text = ""


def komut_uygula(ev=None, *, claude=False):
    metin = I["komut"].Text.strip()
    mod = YORUM_CLAUDE if claude else I["yorum"].CurrentIndex
    if mod == YORUM_CHATGPT:
        return yerel_oneri_baslat(metin or "Sahneyi tarif et. Gerekliyse bir stil ve renk düzeltmesi öner.")
    if not metin:
        if claude:
            log("Önce ana penceredeki komut kutusuna isteğini yaz.")
        return False
    hatirla = re.match(r"(?i)\s*(?:hatırla|hatirla|unutma)\s*[:,]?\s*(.+)", metin)
    if hatirla:
        tercih_oku().setdefault("notlar", []).append(hatirla.group(1).strip()[:160])
        tercih_kaydet()
        I["komut"].Text = ""
        log(f"Zevkine yazdım: {hatirla.group(1).strip()[:160]}")
        return True
    sonuc = None
    if mod in (YORUM_CLAUDE, YORUM_ABONELIK, YORUM_CODEX, YORUM_LMSTUDIO):
        saglayici = {YORUM_CODEX: "codex", YORUM_LMSTUDIO: "yerel"}.get(mod, "claude")
        ad = {"codex": "Codex", "claude": "Claude", "yerel": "Yerel yapay zekâ"}[saglayici]
        _, tl = ctx()
        item = tl.GetCurrentVideoItem() if tl else None
        onceki = klip_kimlik(item) if item else None
        log(f"{ad} kareye bakıyor...")
        try:
            sonuc = claude_api(metin, dict(DURUM["P"]), secili_stil(), saglayici=saglayici)
        except Durduruldu:
            log(f"Durduruldu: {ad} cevabı beklenmedi, hiçbir şey uygulanmadı.")
            return False
        except Exception as e:
            if claude or mod != YORUM_CLAUDE:
                log(f"{ad}: yanıt alınamadı ({e}).")
                return False
            log(f"Claude'a ulasilamadi ({e}); yerel yorumlayici kullanildi.")
        item = tl.GetCurrentVideoItem() if tl else None
        if (klip_kimlik(item) if item else None) != onceki:
            log("Yanıt gelene kadar klip değişti; hiçbir şey uygulanmadı. Klibi seçip yeniden gönder.")
            return False
    P, st, notlar = sonuc or K.yorumla(metin, dict(DURUM["P"]), secili_stil(), STILLER)
    if not notlar:
        log("Anlayamadim. Ornek: 'golgeleri teal yap', 'isiklar patliyor', 'kontrasti artir', 'ten daha dogal', "
            "'yesiller daha sari', 'Dune gibi yap', 'yuzleri koru', 'look'u hafiflet', 'sifirla'.")
        return False
    DURUM["P"] = P
    if st != secili_stil():
        I["kategori"].CurrentIndex = 0
        stil_listesi_doldur(st)
    p_to_ui()
    log("Yorum: " + "; ".join(notlar))
    if not klibe_uygula():
        return False
    T_ = tercih_oku()
    T_["istekler"] = (T_.get("istekler", []) + [metin[:120]])[-20:]
    tercih_kaydet()
    I["komut"].Text = ""
    return True


def key_kaydet(ev=None):
    k = I["apikey"].Text.strip()
    if not k:
        return
    with open(os.path.join(KIT, "claude_api_key.txt"), "w") as fh:
        fh.write(k)
    I["apikey"].Text = ""
    log("API anahtarı kaydedildi. Claude’a sor düğmesi veya Claude yazı modu API hesabını kullanır.")


def openai_anahtar():
    ortam = os.environ.get("OPENAI_API_KEY", "").strip()
    if ortam:
        return ortam
    try:
        with open(os.path.join(KIT, "openai_api_key.txt"), encoding="utf-8") as dosya:
            return dosya.read(4096).strip()
    except OSError:
        return ""


def openai_key_kaydet(ev=None):
    anahtar = I["openai_key"].Text.strip()
    if not anahtar:
        return
    gecici = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=KIT, delete=False) as dosya:
            gecici = dosya.name
            dosya.write(anahtar)
        os.replace(gecici, os.path.join(KIT, "openai_api_key.txt"))
    except OSError:
        if gecici and os.path.exists(gecici):
            os.unlink(gecici)
        log("OpenAI API anahtarı kaydedilemedi.")
        return
    I["openai_key"].Text = ""
    log("OpenAI API anahtarı kaydedildi. Yapay zekâ listesinden ChatGPT’yi seçebilirsin.")


def stil_kaydet(ev=None):
    ad = I["komut"].Text.strip() or ("Stilim " + datetime.datetime.now().strftime("%d.%m %H:%M"))
    base = STILLER[secili_stil()]
    temel = base["id"]
    for s in json.load(open(KSTIL, encoding="utf-8")).get("stiller", []) if os.path.exists(KSTIL) else []:
        if s["id"] == temel:
            temel = s.get("temel", temel)
    D = json.load(open(KSTIL, encoding="utf-8")) if os.path.exists(KSTIL) else {"stiller": []}
    sid = "u_" + guvenli(ad).lower()
    D["stiller"] = [s for s in D["stiller"] if s["id"] != sid] + [
        {"id": sid, "ad": ad, "temel": temel, "P": DURUM["P"], "tarif": f"{etkin_E()['ad']} + kendi ayarlarin",
         "karistir": STILLER[DURUM["kar"]]["id"] if DURUM["kar"] >= 0 and DURUM["kar_t"] > 0 else None, "t": DURUM["kar_t"]}]
    with open(KSTIL, "w", encoding="utf-8") as fh:
        json.dump(D, fh, ensure_ascii=False, indent=1)
    STILLER[:] = stilleri_yukle()
    kategori_doldur()
    karistir_doldur()
    kar_degisti()
    I["kategori"].CurrentIndex = 1
    stil_listesi_doldur(0)
    I["komut"].Text = ""
    log(f"Stil kaydedildi: Kendi Stillerim › {ad}")


# ------------------------------------------------------------------ sahne eşleştirme (thumbnail + CDL, kapalı döngü)

def siyah_kutu(kare):
    """Karedeki klip alanı (x0, y0, x1, y1): üst, alt, sol, sağdaki tam siyah boşluk (simetrik ya da tek taraflı) dışarıda kalır."""
    w, h, raw = kare[:3]
    if len(raw) < 3 * w * h:
        return 0, 0, w, h
    return _klip_kutusu(raw, w, h, 3, 1)


def siyah_bantlari_ayir(kare):
    """Karedeki tam siyah boşluk kenarlarını ölçüm dışında bırak: simetrik bant da, klip kaydırılınca kalan tek taraflı boşluk da (22 Aralık).
    Kırpılmış (w, h, ham) döner; boşluk yoksa kare aynen."""
    w, h, raw = kare[:3]
    x0, y0, x1, y1 = siyah_kutu(kare)
    if (x0, y0, x1, y1) == (0, 0, w, h):
        return kare
    return x1 - x0, y1 - y0, b"".join(raw[(row * w + x0) * 3:(row * w + x1) * 3] for row in range(y0, y1))


def thumb_ham(tl, bantlari_ayir=False):
    """Color sayfasındaki geçerli klibin (grade'li) küçük resmi: (genişlik, yükseklik, RGB baytları)."""
    kare = kare_oku()
    if not kare:  # kare dışa aktarılamadıysa Resolve'un küçük resmi (oynatma kafasını gecikmeli izleyebilir)
        d = tl.GetCurrentClipThumbnailImage() if tl else None
        if not d or not d.get("data"):
            return None
        kare = int(d["width"]), int(d["height"]), base64.b64decode(d["data"])
    if (bantlari_ayir or DURUM.get("esleme_toplu")) and len(kare[2]) == 3 * kare[0] * kare[1]:
        return siyah_bantlari_ayir(kare)
    return kare


def thumb_olc(tl):
    t = thumb_ham(tl)
    return kare_olc(t) if t else None


def kare_olc(kare):
    w, h, raw = kare
    n = w * h
    step = max(1, n // 6000)
    px = [(raw[3 * i] / 255.0, raw[3 * i + 1] / 255.0, raw[3 * i + 2] / 255.0) for i in range(0, n, step) if 3 * i + 2 < len(raw)]
    return M.olc(px)


def cdl_yaz(item, node, c):
    nabiz()
    ogren_isaretle(item)
    try:  # panel bu oturumda bu klibe renk yazdı: bundan sonra kaydırıcı değişiklikleri anında yansıyabilir (zamanlayici)
        DURUM.setdefault("oturumda_yazildi", set()).add(klip_kimlik(item))
    except Exception:
        pass
    try:  # klibin rengi değişti: Parade sabitleme (seviye_sabitle) yeniden gerekir
        DURUM.setdefault("sabit", {}).pop(klip_kimlik(item), None)
        DURUM.setdefault("parade_son", {}).pop(klip_kimlik(item), None)
    except Exception:
        pass
    try:  # olmayan node'a CDL yazmak Resolve'u kararsız bırakabilir
        if int(node) > item.GetNodeGraph(1).GetNumNodes():
            return False
    except Exception:
        pass
    return item.SetCDL({"NodeIndex": str(node), "Slope": " ".join(f"{v:.5f}" for v in c["s"]),
                        "Offset": " ".join(f"{v:.5f}" for v in c["o"]), "Power": f"{c['p']:.5f} {c['p']:.5f} {c['p']:.5f}",
                        "Saturation": f"{c['sat']:.5f}"})


def esleme_node(item):
    g = item.GetNodeGraph(1)
    return 2 if claude_agaci(g) else g.GetNumNodes()


def ust_kaplamalar(tl, item):
    """Klibi kaplayan üst klipler: [(başlangıç, bitiş, ad)] (bitiş dahil değil). Edit'te klibin üstündeki etkin video kanalında başka bir klip
    (B-roll, kesme resmi) varsa dışa verilen karede asıl klibin YERİNE o görünür; tl.GetCurrentVideoItem() ise alttaki klibi döndürür
    (22/23 Aralık, C7163 altında 659_1208.MXF: üç kare okuma 'bu klip' sanıp üstteki klibi ölçtü). Adjustment/Generator (medya havuzu öğesi
    olmayan) ve kapalı kanal/klip sayılmaz. Okunamazsa [] (eski davranış)."""
    out = []
    try:
        ti = int(item.GetTrackTypeAndIndex()[1])
        a, b = int(item.GetStart()), int(item.GetEnd())
        for k in range(ti + 1, int(tl.GetTrackCount("video") or 0) + 1):
            if not tl.GetIsTrackEnabled("video", k):
                continue
            for it in tl.GetItemListInTrack("video", k) or []:
                s, e = int(it.GetStart()), int(it.GetEnd())
                if s < b and e > a and it.GetClipEnabled() and it.GetMediaPoolItem():
                    out.append((s, e, klip_adi(it)))
    except Exception:
        return []
    return out


def acik_kare(f, bas, son, kap):
    """f karesi kap'taki (başlangıç, bitiş, ad) aralıklarından birindeyse, klibin [bas, son) içinde ona en yakın KAPLANMAMIŞ kare (eşitse öncesi);
    kaplanmamışsa f aynen. Klibin tamamı kaplıysa None."""
    kapli = lambda g: any(s <= g < e for s, e, _ in kap)
    if not kapli(f):
        return f
    for d in range(1, max(1, son - bas)):
        for g in (f - d, f + d):
            if bas <= g < son and not kapli(g):
                return g
    return None


def oynatma_klibe(tl, item, oran=0.5):
    """Oynatma kafasını klibin oran'ındaki kareye götürür (0.5 = orta; çok kareli Parade ölçümü 0.25 ve 0.75'e de gider).
    Klibin üstünde başka bir klip varsa (Edit'te üst üste binen B-roll) o kare asıl klibi göstermez: en yakın kaplanmamış kareye gidilir
    (23 Aralık, C7163: %75 karesi 659_1208.MXF'e denk geldi, ölçüm onu C7163 sandı, Slope tavana dayandı, klip beyaza patladı)."""
    fps = float(str(tl.GetSetting("timelineFrameRate")).split()[0] or 25)
    f = int(item.GetStart() + (item.GetDuration() // 2 if oran == 0.5 else int(item.GetDuration() * oran)))
    kap_ = ust_kaplamalar(tl, item)
    if kap_:
        g_ = acik_kare(f, int(item.GetStart()), int(item.GetStart() + item.GetDuration()), kap_)
        gorulen_ = DURUM.setdefault("ust_kaplama_log", set())
        if (klip_kimlik(item), oran) not in gorulen_:
            gorulen_.add((klip_kimlik(item), oran))
            if g_ is None:
                log(f"Uyarı: klibin tamamı üstteki {kap_[0][2]} klibinin altında; ölçüm üstteki klibi de içerir, Edit'te üstteki klibi kapatıp yeniden dene.")
            elif g_ != f:
                log(f"Üstte başka klip var ({kap_[0][2]}, kare {kap_[0][0]}–{kap_[0][1]}): ölçüm karesi {f} yerine {g_} alındı (üstteki klip ölçüme karışmasın).")
        f = f if g_ is None else g_
    r = int(round(fps))
    tc = f"{f // (r * 3600):02d}:{(f // (r * 60)) % 60:02d}:{(f // r) % 60:02d}:{f % r:02d}"
    tl.SetCurrentTimecode(tc)
    dinlen(0.3)


def _tum_px(kare, adet=6000):
    return _pikseller(kare, range(0, len(kare[2]) - 2, 3 * max(1, len(kare[2]) // (3 * adet))))


def kart_cikar(kare, yuzler):
    """Bir karenin renk kartı (RF.kart); yüz varsa ten yüzün ortasından."""
    kare = siyah_bantlari_ayir(kare[:3])
    nabiz()
    return RF.kart(_tum_px(kare), ten_olc(_pikseller(kare, _noktalar(kare, yuzler)[1])) if yuzler else None)


def ref_yukle(ev=None, yollar=None):
    """Video ya da fotoğraflardan referans: kareler → her karenin renk kartı → ortak kart. Dosyalar yerinde kalır; kite yalnız kart görseli yazılır."""
    try:
        yollar = yollar or arkada(RF.sec, "Renk referansı: video ya da fotoğraf seç")
        if not yollar:
            return
        I["durum"].Text = "Referanstan kareler alınıyor…"
        with tempfile.TemporaryDirectory() as d:
            L = []
            for y in arkada(RF.kareler, yollar, d):
                k_ = tiff_oku(y)
                if k_:
                    k_ = siyah_bantlari_ayir(k_[:3])
                    if GZ.orta([GZ.luma(p) for p in _tum_px(k_, 800)], 0.95) > 0.08:  # siyah geçiş karesi sayılmaz
                        L.append(k_)
        if not L:
            raise RF.ReferansHatasi("Dosyada kullanılabilir kare yok (hepsi siyah ya da okunamadı).")
        I["durum"].Text = "Renk kartı çıkarılıyor…"
        K_ = [kart_cikar(k_, yuz_bul(k_)) for k_ in L]
        ad = os.path.splitext(os.path.basename(yollar[0]))[0][:40] + (f" +{len(yollar) - 1}" if len(yollar) > 1 else "")
        ref = dict(RF.birlestir(K_), ad=ad, E=None, guc=1.0, renk="", klip_id=None, timeline_id=None)
        ref["kare"], ref["palet"] = RF.mozaik(L), RF.palet([p for k_ in L for p in _tum_px(k_, 1200)])
        with open(os.path.join(REFKART, guvenli(ad) + ".png"), "wb") as fh:
            fh.write(M.png_bytes(*RF.kart_gorseli(ref["kare"], ref["palet"])))
    except (RF.ReferansHatasi, subprocess.TimeoutExpired, OSError) as e:
        log(f"Referans yüklenemedi: {e}")
        return
    DURUM["ref"] = ref
    referans_modu(1)
    I["refetiket"].Text = ref_etiketi()
    log(f"Referans hazır: {ad} · {len(L)} kare · {RF.kart_yazisi(ref)}. Şimdi 'Referansa eşle'ye bas. Kart: referanslar/{guvenli(ad)}.png"
        + ("\nBu referans renklendirilmemiş log görüntüye benziyor; bitmiş (renkli) halini yüklersen daha doğru olur." if RF.log_gibi(ref) else ""))


# ------------------------------------------------------------------ ajans ve müşteri profilleri

def profil_doldur(ajans=None, musteri=None):
    A = DURUM["profil"] = RF.profil_oku(PROFIL)
    DURUM["profil_sync"] = True
    try:
        for kutu, L, sec_ in (("ajans", list(A), ajans),):
            I[kutu].Clear()
            for a in L or ["Profil yok: Düzenle'ye bas"]:
                I[kutu].AddItem(a)
            I[kutu].CurrentIndex = L.index(sec_) if sec_ in L else 0
        L = list(A.get(_profil_ajans(), {}))
        I["musteri"].Clear()
        for m_ in L or ["-"]:
            I["musteri"].AddItem(m_)
        I["musteri"].CurrentIndex = L.index(musteri) if musteri in L else 0
    finally:
        DURUM["profil_sync"] = False
    DURUM["profil_ajans_son"] = _profil_ajans()
    profil_goster()


def _profil_ajans():
    L, i = list(DURUM["profil"]), I["ajans"].CurrentIndex
    return L[i] if 0 <= i < len(L) else None


def secili_profil():
    M_ = list(DURUM["profil"].get(_profil_ajans(), {}).values())
    i = I["musteri"].CurrentIndex
    return M_[i] if 0 <= i < len(M_) else None


def profil_ajans_degisti(ev=None):
    # Seçim gerçekten değişmediyse dokunma: Clear/AddItem yeni "değişti" olayı üretir, her olayda yeniden doldurmak
    # olay döngüsünü kısır döngüye sokup panelin donmasına yol açıyordu (Ajans sekmesi açılınca yeniden çizim ağırlaşır).
    if DURUM.get("profil_sync"):
        return
    a = _profil_ajans()
    if a != DURUM.get("profil_ajans_son"):
        profil_doldur(a)


def profil_goster(ev=None):
    p = secili_profil()
    if DURUM.get("profil_sync") or not p:
        return
    anahtar = (p["ajans"], p["musteri"], p["not"], p["tur"])
    if ev is not None and anahtar == DURUM.get("profil_goster_son"):
        return  # aynı profil için gelen yinelenen olay
    DURUM["profil_goster_son"] = anahtar
    I["pr_ajans"].Text, I["pr_musteri"].Text, I["pr_not"].Text = p["ajans"], p["musteri"], p["not"]
    serit = "".join(f'<span style="background-color:{h}">&nbsp;&nbsp;&nbsp;&nbsp;</span>' for h, _ in p["palet"])
    I["pr_durum"].Text = (f"{html.escape(p['ajans'])} › {html.escape(p['musteri'])} · " + ("referans kartı" if p["tur"] == "referans" else "stil ve ayarlar") + (f"<br>{serit}" if serit else ""))


def profil_pencere(ev=None):
    win3.Show()
    profil_goster()


def profil_yaz(p):
    d = os.path.join(PROFIL, guvenli(p["ajans"]))
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, guvenli(p["musteri"]) + ".json"), "w", encoding="utf-8") as fh:
        json.dump({a: v for a, v in p.items() if a != "dosya"}, fh, ensure_ascii=False, indent=1)
    profil_doldur(p["ajans"], p["musteri"])


def profil_kaydet(tur):
    """Yeni profil ya da var olanın yenisi: yüklü referansın kartı ya da paneldeki stil ve ayarlar."""
    ajans, musteri = I["pr_ajans"].Text.strip(), I["pr_musteri"].Text.strip()
    if not ajans or not musteri:
        I["pr_durum"].Text = "Önce ajans ve müşteri adını yaz."
        return
    p = {"surum": RF.PROFIL_SURUM, "tur": tur, "ajans": ajans, "musteri": musteri, "not": I["pr_not"].Text.strip()}
    if tur == "referans":
        ref = DURUM["ref"]
        if not ref or "sektor" not in ref:
            I["pr_durum"].Text = "Önce Referans sekmesinden video ya da fotoğraf yükle."
            return
        p.update(kart={a: ref[a] for a in ("q", "siyah", "orta", "beyaz", "ten", "bolge", "doy", "sektor")}, palet=ref.get("palet") or [])
    else:
        E = etkin_E()
        p.update(stil=E["id"], P=secimler(DURUM["P"]))
        p["P"].update({a: DURUM["P"][a] for a in DURUM["P"] if a in M.VARSAYILAN})
        if not E.get("lut_yol"):  # MFY look'u ARRI LUT'undan türer: dosyaya değeri değil yalnız adı yazılır
            p["E"] = {a: E[a] for a in ("ad", "cy", "cm", "sat", "spl", "hs", "hg", "mix")}
    try:
        p = RF.profil_denetle(p)
    except (ValueError, KeyError, TypeError) as e:
        I["pr_durum"].Text = f"Kaydedilemedi: {e}"
        return
    profil_yaz(p)
    log(f"Profil kaydedildi: {p['ajans']} › {p['musteri']}.")


def profil_not_yaz(ev=None):
    p = secili_profil()
    if p:
        profil_yaz(dict(p, **{"not": I["pr_not"].Text.strip()[:600]}))
        log(f"Not kaydedildi: {p['ajans']} › {p['musteri']}.")


def profil_sil(ev=None):
    """Profili silmez, 'silinen' klasörüne taşır."""
    p = secili_profil()
    if not p:
        return
    d = os.path.join(KIT, "silinen_profiller")
    os.makedirs(d, exist_ok=True)
    shutil.move(p["dosya"], os.path.join(d, f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{guvenli(p['ajans'])}_{guvenli(p['musteri'])}.json"))
    profil_doldur(p["ajans"])
    log(f"Profil kaldırıldı: {p['ajans']} › {p['musteri']} (silinen_profiller klasöründe duruyor).")


def profil_ver(ev=None):
    """Seçili ajansın bütün profillerini tek dosyada paylaşıma hazırlar. LUT ve kare içermez."""
    ajans = _profil_ajans()
    if not ajans:
        return
    L = [{a: v for a, v in p.items() if a != "dosya"} for p in DURUM["profil"][ajans].values()]
    yol = os.path.join(PAYLAS, guvenli(ajans) + ".claude-renk.json")
    with open(yol, "w", encoding="utf-8") as fh:
        json.dump({"claude_renk_profil": RF.PROFIL_SURUM, "profiller": L}, fh, ensure_ascii=False, indent=1)
    log(f"{ajans}: {len(L)} profil paylaşıma hazır: paylasim/{os.path.basename(yol)}")
    I["pr_durum"].Text = f"Hazır: paylasim/{os.path.basename(yol)}. Karşı taraf 'Dosyadan yükle' ile alır."
    if sys.platform == "darwin":
        subprocess.Popen(["/usr/bin/open", "-R", yol])


def profil_al(ev=None, yol=None):
    """Başkasından gelen profil dosyası. Yalnız renk sayıları okunur; aynı adlı profil varsa üzerine yazmaz, adına (2) ekler."""
    try:
        if not yol:
            c = arkada(subprocess.run, ["/usr/bin/osascript", "-e", 'POSIX path of (choose file with prompt "85 Color Lab profil dosyası")'], capture_output=True, text=True, timeout=900)
            yol = c.stdout.strip()
        if not yol:
            return
        if os.path.getsize(yol) > 5_000_000:
            raise ValueError("dosya çok büyük")
        with open(yol, encoding="utf-8") as fh:
            j = json.load(fh)
        L = [RF.profil_denetle(p) for p in (j["profiller"] if "profiller" in j else [j])[:200]]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        log(f"Profil yüklenemedi: {e}")
        return
    for p in L:
        ad, i = p["musteri"], 2
        while os.path.exists(os.path.join(PROFIL, guvenli(p["ajans"]), guvenli(p["musteri"]) + ".json")):
            p["musteri"], i = f"{ad} ({i})", i + 1
        profil_yaz(p)
    log(f"{len(L)} profil yüklendi: {', '.join(p['musteri'] for p in L[:6])}.")


def profil_ref(p):
    return dict(p["kart"], ad=p["musteri"], E=None, guc=1.0, renk="", klip_id=None, timeline_id=None, palet=p["palet"], **{"not": p["not"]})


def profil_stili(p):
    """Stil profilinin look'u: stil bu bilgisayarda varsa o, yoksa dosyadaki değerler. (E, P) ya da None."""
    E = next((s_ for s_ in STILLER if s_["id"] == p["stil"] and (s_.get("lut_yol") or "E" not in p)), None)
    if not E:
        if "E" not in p:
            return None
        E = dict(M.NOTR, id="profil_" + guvenli(p["musteri"]), kategori="Profil", tarif="", kaynak="", notlar="", etiket=p["musteri"], **p["E"])
    return dict(E, ad=p["musteri"]), dict(M.VARSAYILAN, **{a: v for a, v in p.get("P", {}).items() if a in M.VARSAYILAN})


def kaynak_renk():
    """Paneldeki seçime göre uygulanacak renk: (E, P, ref, ad). Stil sekmesinde E ve ref None'dır. Eksikse hata metni."""
    mod = DURUM.get("ref_modu", 0)
    if mod == 0:
        return None, None, None, etkin_E()["ad"]
    if mod == 1:
        ref = DURUM["ref"]
        return (ref_E(ref), dict(secimler(DURUM["P"]), guc=ref["guc"]), ref, ref["ad"]) if ref else "Önce 'Dosya yükle' ile bir video ya da fotoğraf seç, ya da 'Bu klip' ile seçili klibi referans yap."
    p = secili_profil()
    if not p:
        return "Henüz profil yok. 'Düzenle'ye basıp ajans ve müşteri adıyla bir profil kaydet."
    if p["tur"] == "referans":
        ref = profil_ref(p)
        return ref_E(ref), secimler(DURUM["P"]), ref, f"{p['ajans']} › {p['musteri']}"
    EP = profil_stili(p)
    return (*EP, None, f"{p['ajans']} › {p['musteri']}") if EP else f"Bu profilin stili ('{p['stil']}') bu bilgisayarda yok."


# ------------------------------------------------------------------ öğrenilen zevk

def tercih_oku():
    if DURUM.get("tercih") is None:
        try:
            with open(TERCIH, encoding="utf-8") as fh:
                DURUM["tercih"] = json.load(fh)
        except (OSError, ValueError):
            DURUM["tercih"] = {"surum": 1, "notlar": [], "istekler": [], "klipler": []}
    return DURUM["tercih"]


def tercih_kaydet():
    try:
        with open(TERCIH, "w", encoding="utf-8") as fh:
            json.dump(tercih_oku(), fh, ensure_ascii=False, indent=1)
    except OSError:
        pass


def klipten_ogren(kid, P):
    """Klipten ayrılırken: panelin bu oturumda kurduğu klipte kullanıcının elle bıraktığı ayarlar zevkine yazılır."""
    if kid in DURUM.get("bu_oturum", {}):
        RF.tercih_ogren(tercih_oku(), kid, P, DURUM["bu_oturum"][kid])
        tercih_kaydet()


def ref_yap(ev=None):
    proj, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    kare = thumb_ham(tl, bantlari_ayir=True) if item else None
    st = kare_olc(kare) if kare else None
    if not st:
        log("Referans icin Color sayfasinda bir klip sec.")
        return
    st.update(kart_cikar(kare, yuz_bul(kare)))
    st["ad"], st["kare"], st["palet"] = klip_adi(item), RF.mozaik([kare]), RF.palet(_tum_px(kare))
    kayit = kur_oku(item)
    st["E"] = next((dict(s_) for s_ in STILLER if kayit and stil_kodu(s_) == kayit["stil"]), None) or (kayit or {}).get("E")
    st["guc"] = hafiza_oku().get("klipler", {}).get(st["ad"], {}).get("P", {}).get("guc", 1.0) if st["E"] else 1.0
    st["timeline_id"] = tl.GetUniqueId()
    st["klip_id"] = klip_kimlik(item)
    try:
        st["renk"] = item.GetClipColor()
    except Exception:
        st["renk"] = ""
    DURUM["ref"] = st
    log(f"Referans: {st['ad']} (medyan {st['q50'] * 1023:.0f}, etiket rengi '{st['renk'] or 'yok'}')")
    klip_bilgi()


def esle_tek(ev=None):
    proj, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    if not DURUM["ref"] or not item:
        log("Önce 'Dosya yükle' ile bir video ya da fotoğraf seç (ya da 'Bu klip' ile bir klibi referans yap), sonra eşlenecek klibi seç.")
        return
    ref = DURUM["ref"]
    if klip_kimlik(item) == ref.get("klip_id"):
        log("Seçili klip referansın kendisi. Eşlenecek başka bir klip seç.")
        return
    hata = kur(item, ref_E(ref), dict(secimler(DURUM["P"]), guc=ref["guc"]), ref=ref)
    yakin = DURUM.pop("yakin", None)
    log(f"{klip_adi(item)} eşlenemedi: {hata}." if hata else f"Eşlendi: {klip_adi(item)} → {ref['ad']}{yakin or ''}. Vazgeçersen '↶ Geri al'.")
    DURUM["imza"] = imza()
    DURUM["uygulanan"][klip_kimlik(item)] = DURUM["imza"]
    adim_goster(item)


def ref_E(ref):
    """Referans klip panelin bir stiliyle renklendiyse o stil, değilse düz (nötr) look."""
    return ref["E"] or dict(M.NOTR, id="referans", ad="Referans: " + ref["ad"])


def temiz_referans_esle(it, ref, sablon, surum):
    """Kopyadaki klip için temiz, yerel bir sürüm kur. Başarısızsa önceki sürüme dön."""
    once = it.GetCurrentVersion() or {}
    if not once.get("versionName") or once.get("versionType") not in (0, 1):
        return "önceki renk sürümü okunamadı"
    stab_kalkan(it)
    if not it.AddVersion(surum, 0):
        return "yeni yerel renk sürümü oluşturulamadı"
    kid = klip_kimlik(it)
    tamam = False
    try:
        it.LoadVersionByName(surum, 0)
        guncel = it.GetCurrentVersion() or {}
        if (guncel.get("versionName"), guncel.get("versionType")) != (surum, 0):
            return "yerel renk sürümü açılamadı"
        g = it.GetNodeGraph(1)
        g = yeni_agac(it) if g else None
        if not g:
            g = it.GetNodeGraph(1)
            if not g or not X.drx_uygula(g, sablon, 0, log):
                return "temiz node şablonu uygulanamadı"
            g = it.GetNodeGraph(1)
            if not g or g.GetNumNodes() != 9 or any(g.GetLUT(i) or g.GetToolsInNode(i) for i in range(1, 10)):
                return "temiz 9 node doğrulanamadı"
        hata = kur(it, ref_E(ref), dict(secimler(DURUM["P"]), guc=ref["guc"]), ref=ref, g=g, yedek=False, sessiz=True)
        if hata:
            return hata
        tamam = True
        return ""
    finally:
        if not tamam:
            DURUM.get("adim", {}).pop(kid, None)
            it.LoadVersionByName(once["versionName"], once["versionType"])
            unut(it)
            guncel = it.GetCurrentVersion() or {}
            if (guncel.get("versionName"), guncel.get("versionType")) != (once["versionName"], once["versionType"]):
                log(f"{klip_adi(it)} · önceki renk sürümüne dönülemedi: {once['versionName']}")


def esle_tum(ev=None, etiketli=True):
    proj, asil = ctx()
    ref = DURUM["ref"]
    if not asil or DURUM.get("toplu_is"):
        return
    if not ref or (etiketli and not ref.get("renk")):
        log("Önce 'Bu klip referans'ı seç. Etikete göre eşleme için referansa ve hedeflere aynı klip rengini ver.")
        return
    if resolve.GetCurrentPage() != "color":
        log("Toplu referans eşlemesini Color sayfasında başlat.")
        return
    sablon = os.path.join(SABLON, REF_SABLON + ".png")
    if not os.path.isfile(sablon) or not os.path.isfile(os.path.splitext(sablon)[0] + ".drx"):
        log("Temiz referans şablonu eksik. PNG ve DRX birlikte kurulmalı.")
        return
    if int(proj.GetSetting("nodeStackLayers") or 1) != 1:
        log("Toplu referans eşlemesi tek klip node katmanlı projelerde çalışır.")
        return
    asil_id, tc = asil.GetUniqueId(), asil.GetCurrentTimecode()
    ref_konum = None
    if ref.get("timeline_id") == asil_id:
        ref_konum = next(((ti, it.GetStart(), it.GetDuration(), klip_adi(it))
                          for ti in range(1, asil.GetTrackCount("video") + 1)
                          for it in asil.GetItemListInTrack("video", ti) or []
                          if klip_kimlik(it) == ref["klip_id"]), None)
    kameralar = hafiza_oku().get("kamera", {})
    kamera_once = I["kamera"].CurrentIndex
    eslenen, atlanan = 0, []
    track_once, track_durum = {}, {}
    kopya = None
    DURUM.update(toplu_is=True, esleme_toplu=True)
    try:
        kopya = guvenli_deneme("REFERANS")
        aktif = proj.GetCurrentTimeline()
        if not kopya or not aktif or kopya.GetUniqueId() == asil_id or aktif.GetUniqueId() != kopya.GetUniqueId():
            log("Referans işlemi için ayrı timeline kopyası açılamadı.")
            kopya = None
            return
        track_once = {ti: kopya.GetIsTrackEnabled("video", ti) for ti in range(1, kopya.GetTrackCount("video") + 1)}
        track_durum = dict(track_once)
        surum = f"Referans {datetime.datetime.now():%H%M%S_%f}"
        for ti in track_once:
            for it in kopya.GetItemListInTrack("video", ti) or []:
                aktif = proj.GetCurrentTimeline()
                if not aktif or aktif.GetUniqueId() != kopya.GetUniqueId():
                    log("Timeline değişti. Referans işlemi durduruldu.")
                    return
                if etiketli and it.GetClipColor() != ref["renk"]:
                    continue
                ad = klip_adi(it)
                if (ti, it.GetStart(), it.GetDuration(), ad) == ref_konum:
                    continue
                try:
                    mpi = it.GetMediaPoolItem()
                    dosya = mpi.GetClipProperty("File Path") if mpi else ""
                    if not dosya or (os.path.splitext(dosya)[1].lower() in (".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".gif", ".webp", ".exr", ".dpx") and not foto_mu(it)):
                        atlanan.append(f"{ad} · video medyası yok")
                        continue
                    k = kamera_hafiza(kameralar, it)
                    if type(k) is not int or not 0 <= k < len(KAMERALAR):
                        k = kamera_tahmin(it)[0]
                    if k is None:
                        atlanan.append(f"{ad} · kamera profili belirsiz")
                        continue
                    for kanal in track_durum:
                        hedef = kanal == ti
                        if track_durum[kanal] != hedef:
                            if not kopya.SetTrackEnable("video", kanal, hedef):
                                raise RuntimeError("video kanalı yalıtılamadı")
                            track_durum[kanal] = hedef
                    oynatma_klibe(kopya, it)
                    if klip_kimlik(kopya.GetCurrentVideoItem()) != klip_kimlik(it):
                        atlanan.append(f"{ad} · oynatma kafasındaki klip doğrulanamadı")
                        continue
                    I["kamera"].CurrentIndex = k
                    hata = temiz_referans_esle(it, ref, sablon, surum)
                    if hata:
                        atlanan.append(f"{ad} · {hata}")
                    else:
                        eslenen += 1
                except Exception as e:
                    atlanan.append(f"{ad} · {e}")
        log(f"{kopya.GetName()} · {ref['ad']} referansı · {eslenen} klip sıfırdan eşlendi, {len(atlanan)} atlandı.")
        for satir in atlanan:
            log("  " + satir)
    finally:
        try:
            if kopya:
                for ti, acik in track_once.items():
                    if track_durum.get(ti) != acik and not kopya.SetTrackEnable("video", ti, acik):
                        log(f"V{ti} kanalının önceki görünürlüğü geri yüklenemedi.")
                kopya.SetCurrentTimecode(tc)
        finally:
            I["kamera"].CurrentIndex = kamera_once
            DURUM.pop("esleme_toplu", None)
            DURUM.pop("toplu_is", None)


# ------------------------------------------------------------------ Claude köprüsü

def kare_gonder(ev=None):
    proj, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    if not item:
        log("Secili klip yok.")
        return
    ad = guvenli(klip_adi(item)) + "_" + datetime.datetime.now().strftime("%H%M%S")
    ok = proj.ExportCurrentFrameAsStill(os.path.join(KARE, ad + ".png"))
    with open(os.path.join(KARE, ad + ".json"), "w", encoding="utf-8") as fh:
        json.dump({"klip": klip_adi(item), "kamera": KAMERALAR[I["kamera"].CurrentIndex], "stil": STILLER[secili_stil()]["id"],
                   "P": DURUM["P"], "node": item.GetNodeGraph(1).GetNumNodes()}, fh, ensure_ascii=False, indent=1)
    log(f"Kare kaydedildi: kareler/{ad}.png" if ok else "Kare kaydedilemedi.")
    log("Claude'a 'kareyi gonderdim' de.")


def gelen_uygula(ev=None, sessiz=False):
    """komutlar/*.json: {"klip": ad | [adlar] | "secili", "stil": id, "kamera": i, "P": {...}, "metin": "...",
    "cdl": {"node": n, "slope": [...], "offset": [...], "power": p, "sat": s}, "mesaj": "Claude'un notu"}"""
    proj, tl = ctx()
    isler = sorted(glob.glob(os.path.join(KOMUT, "*.json")))
    if not isler:
        if not sessiz:
            log("Claude'dan bekleyen iş yok.")
        return
    os.makedirs(os.path.join(KOMUT, "yapildi"), exist_ok=True)
    for f in isler:
        try:
            j = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue  # dosya henüz yazılıyor olabilir; bir sonraki turda
        if j.get("mesaj"):
            log("Claude: " + j["mesaj"])
        hedef = j.get("klip", "secili")
        if hedef == "secili":
            items = [tl.GetCurrentVideoItem()]
        else:
            adlar = hedef if isinstance(hedef, list) else [hedef]
            items = [it for ti in range(1, tl.GetTrackCount("video") + 1) for it in (tl.GetItemListInTrack("video", ti) or [])
                     if klip_adi(it) in adlar]
        tc = tl.GetCurrentTimecode()
        for it in [x for x in items if x]:
            if hedef != "secili" and (j.get("stil") or j.get("P") or j.get("metin")):
                oynatma_klibe(tl, it)  # gerçek araçlar yalnız oynatma kafasındaki klibe yazılabilir
            if "cdl" in j:
                c = j["cdl"]
                cdl_yaz(it, c.get("node", esleme_node(it)), {"s": c.get("slope", [1, 1, 1]), "o": c.get("offset", [0, 0, 0]),
                                                             "p": c.get("power", 1.0), "sat": c.get("sat", 1.0)})
            if j.get("stil") or j.get("P") or j.get("metin"):
                st = next((i for i, s in enumerate(STILLER) if s["id"] == j.get("stil")), secili_stil())
                P = dict(M.VARSAYILAN, **j.get("P", {}))
                if j.get("metin"):
                    P, st, _ = K.yorumla(j["metin"], P, st, STILLER)
                kam = j.get("kamera")
                if kam is None:
                    kam = kamera_tahmin(it)[0]
                klibe_uygula(it, st, P, I["kamera"].CurrentIndex if kam is None else kam, sessiz=True)
                if hedef == "secili":  # panel de aynı ayarları göstersin
                    DURUM["P"] = P
                    I["kategori"].CurrentIndex = 0
                    stil_listesi_doldur(st)
                    p_to_ui()
        if hedef != "secili":
            tl.SetCurrentTimecode(tc)
        log(f"Claude isi uygulandi: {os.path.basename(f)} → {len([x for x in items if x])} klip")
        shutil.move(f, os.path.join(KOMUT, "yapildi", os.path.basename(f)))


# ------------------------------------------------------------------ kurulum: şablon, DCTL, Gallery

def sablon_kaydet(ev=None):
    proj, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    g = item.GetNodeGraph(1) if item else None
    if not claude_agaci(g):
        log(f"Bu klipte {g.GetNumNodes() if g else 0} node var; 9 seri node kur (01 CST IN ... 09 KORUMA; istersen 10. PARÇALI), sonra tekrar bas.")
        return
    album = proj.GetGallery().GetCurrentStillAlbum()
    yol = still_disa_aktar(tl, album, SABLON, "Claude_11node" if gercek(g) else "Claude_9node")
    log(f"Şablon kaydedildi: {os.path.basename(yol)} ve DRX" if yol else "Şablon kaydedilemedi. PNG ve DRX çifti oluşmadı.")


def dctl_kur(ev=None):
    hedef = os.path.join(CL, "DCTL")
    os.makedirs(hedef, exist_ok=True)
    n = 0
    for f in glob.glob(os.path.join(KIT, "DCTL", "*.dctl")):
        shutil.copy(f, hedef)
        n += 1
    resolve.GetProjectManager().GetCurrentProject().RefreshLUTList()
    log(f"{n} DCTL kuruldu: LUT/Claude/DCTL. Effects › OpenFX › DCTL'i bir node'a surukle, DCTL List'ten Claude_Stil'i sec. "
        "Listede gorunmezse Resolve'u yeniden baslat.")


def galeri_kur(ev=None):
    proj, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    if not item or not agac(item):
        return
    gal = proj.GetGallery()
    eski = gal.GetCurrentStillAlbum()
    yedek_png = still_disa_aktar(tl, eski, SABLON, "yedek")
    if not yedek_png:
        log("Gallery kurulumu için PNG ve DRX çifti oluşturulamadı.")
        return
    album = None
    try:
        album = gal.CreateGalleryPowerGradeAlbum()
    except Exception:
        album = None
    album = album or gal.CreateGalleryStillAlbum()
    try:
        gal.SetAlbumName(album, f"Claude Stiller - {KAMERALAR[I['kamera'].CurrentIndex]}")
    except Exception:
        pass
    if not gal.SetCurrentStillAlbum(album):
        log("Yeni album secilemedi; stiller mevcut albume eklenecek.")
    log(f"{sum(not s.get('kutuphane') for s in STILLER)} stil kuruluyor...")
    for i, s in enumerate(STILLER):
        if s.get("kutuphane"):  # yüzlerce MFY karışımı galeriye tek tek basılmaz; Stüdyo'dan seçilir
            continue
        klibe_uygula(item, i, dict(M.VARSAYILAN, **s.get("P", {})), sessiz=True)
        st = tl.GrabStill()
        try:
            album.SetLabel(st, f"{s['kategori']} - {s['ad']}")
        except Exception:
            pass
    gal.SetCurrentStillAlbum(eski or album)
    if not X.drx_uygula(item.GetNodeGraph(1), yedek_png, 0, log):
        log("Gallery still'leri oluşturuldu. Kaynak grade yedeği yeniden yüklenemedi.")
        return
    unut(item)
    log("Bitti. Gallery'de 'Claude Stiller' albumu: stile sag tik › Apply Grade → 9 node'luk agac gelir.")



# ------------------------------------------------------------------ Stüdyo: stil galerisi (Magnific tarzı)
#  Solda büyük önizleme kartları (bu klibin karesinde), sağda kamera bilgisi, stil grupları, güç, yazı kutusu ve UYGULA.

ORNEK = os.path.join(KIT, "ornek_kare_224x126.rgb")
ONIZ = os.path.join(KIT, "onizleme")
TW, TH = 224, 126
SAYFA = 12
GRUPLAR = [("MFY Special", MFY_KATLAR), ("Renge göre", RENK_KATLAR), ("Film görünümü", ["Drama", "Gerilim", "Bilimkurgu", "Korku", "Aksiyon", "Dönem", "Romantik", "Fantastik", "Komedi",
                               "Türk Sineması", "Savaş", "Western"]),
           ("Film stoğu", ["Film Stoğu", "Siyah-Beyaz"]), ("Işık", ["Işık / Gün Saati"]), ("Duygu", ["Duygu"]),
           ("Mimari", ["Mimari"]), ("Belgesel ve iş", ["Belgesel", "Başlangıç Paketi", "Müzik-Reklam"]),
           ("Teknik", ["Teknik"]), ("Kendi stillerim", ["Kendi Stillerim", "Ürettiklerim"])]
GALERI = {"win": None, "n": 0, "sayfa": 0, "grup": 0, "alt": "MFY Special", "taban": None, "liste": [], "secili": None}

KOYU = "background-color: #151515; color: #e6e6e6;"
KART = ("QPushButton { background-color: #1d1d1d; border: 2px solid #1d1d1d; border-radius: 10px; padding: 0px; }"
        "QPushButton:hover { border: 2px solid #5a5a5a; }")
KART_SECILI = "QPushButton { background-color: #1d1d1d; border: 2px solid #5b7cfa; border-radius: 10px; padding: 0px; }"
GRUP = ("QPushButton { text-align: left; padding: 9px 14px; background-color: transparent; color: #e6e6e6; border: 1px solid transparent;"
        " border-radius: 10px; font-size: 14px; } QPushButton:hover { background-color: #222222; }")
GRUP_SECILI = ("QPushButton { text-align: left; padding: 9px 14px; background-color: #222222; color: #ffffff; border: 1px solid #555555;"
               " border-radius: 10px; font-size: 14px; }")
BASLIK = "color: #9a9a9a; font-size: 11px; font-weight: bold; letter-spacing: 1px;"
MAVI = ("QPushButton { background-color: #5b6ef5; color: white; border-radius: 10px; font-size: 15px; font-weight: bold; padding: 10px; }"
        "QPushButton:hover { background-color: #6c7ef7; }")
KUCUK = ("QPushButton { background-color: #222222; color: #dddddd; border: 1px dashed #444444; border-radius: 8px; padding: 8px; }"
         "QPushButton:hover { border: 1px solid #666666; }")


def giris_fn(k):
    """Kamera görüntüsünü (log) ekrana çeviren fonksiyon; Rec.709'da kimlik."""
    w, d = I["calisma"].CurrentIndex, I["drt"].CurrentIndex
    if log_kamera(k):
        return lambda r, g, b: M.drt_pixel(*M.cst_pixel(r, g, b, k, w, T), w, T, d)
    if k == K_DLOGM:
        lut = dji_lut()
        if lut:
            return M.cube_fn(lut)
    return lambda r, g, b: (r, g, b)


def taban_kare():
    """Önizleme tabanı: bu klibin look'suz karesi (Claude node'ları kısa süre kapatılıp okunur). Olmazsa örnek kare."""
    proj, tl, item = secili(log_yoksa=False)
    if item and tl:
        g = item.GetNodeGraph(1)
        n = g.GetNumNodes() if g else 0
        claude = n > 0 and (g.GetLUT(n) or "").endswith("_TEK.cube")
        kapat_ = list(range(5, (n if gercek(g) else 9) + 1)) if claude_agaci(g) else ([n] if claude else [])
        kapananlar = []
        kt_ = bool(claude_agaci(g))
        try:
            if kt_:
                katman_kapat()
            for i in kapat_:
                if g.SetNodeEnabled(i, False):
                    kapananlar.append(i)
            if kapananlar or kt_:
                dinlen(0.8)
            t = thumb_ham(tl)
        finally:
            if kt_:
                katman_ac()
            for i in kapananlar:
                g.SetNodeEnabled(i, True)
            if gercek(g):
                onuncu_node(g, DURUM["P"])
        if t:
            w, h, raw = M.kucult(*t, W=TW, H=TH)
            pre = (lambda r, g_, b: (r, g_, b)) if claude_agaci(g) else giris_fn(I["kamera"].CurrentIndex)
            return w, h, raw, pre, f"bu klip ({klip_adi(item)})"
    raw = open(ORNEK, "rb").read() if os.path.exists(ORNEK) else bytes(TW * TH * 3)
    return TW, TH, raw, (lambda r, g_, b: (r, g_, b)), "örnek kare"


def onizleme_yolu(taban_id, E, P):
    import hashlib
    h = hashlib.md5(json.dumps([E.get("cy"), E.get("spl"), E.get("hs"), E.get("hg"), E.get("sat"), P], sort_keys=True).encode()).hexdigest()[:8]
    return os.path.join(ONIZ, taban_id, f"{guvenli(E['id'])}_{h}.png")


def sekmeler_(gi):
    """Stüdyo'da sekmeli grupların (MFY Special, Renge göre) sekmeleri: (kategori, düğme yazısı)."""
    kats = GRUPLAR[gi][1]
    if kats not in (MFY_KATLAR, RENK_KATLAR):
        return []
    say = {}
    for s_ in STILLER:
        say[s_["kategori"]] = say.get(s_["kategori"], 0) + 1
    return [(k, f"{'Favoriler' if k == 'MFY Special' else k.split(' · ')[1]} · {say[k]}") for k in kats if say.get(k)]


def grup_listesi(gi, hepsi=False):
    kats = GRUPLAR[gi][1]
    if kats in (MFY_KATLAR, RENK_KATLAR) and not hepsi:  # yalnız seçili sekme
        if GALERI["alt"] not in kats:
            GALERI["alt"] = kats[0]
        kats = [GALERI["alt"]]
    return [i for i, s_ in enumerate(STILLER) if s_["kategori"] in kats]


def galeri_goster(sayfa=0, grup=None):
    import hashlib
    if GALERI["win"] is not None:
        try:
            GALERI["win"].Hide()
        except Exception:
            pass
    gi = GALERI["grup"] if grup is None else grup
    GALERI["grup"] = gi
    liste = grup_listesi(gi)
    sayfa_say = max(1, (len(liste) + SAYFA - 1) // SAYFA)
    sayfa = max(0, min(sayfa, sayfa_say - 1))
    GALERI["sayfa"] = sayfa
    parca = liste[sayfa * SAYFA:(sayfa + 1) * SAYFA]
    GALERI["liste"] = parca
    if GALERI["taban"] is None:
        I["durum"].Text = "Önizlemeler hazırlanıyor..."
        GALERI["taban"] = taban_kare()
    w, h, raw, pre, kaynak = GALERI["taban"]
    tid = hashlib.md5(raw[::97] + str(I["kamera"].CurrentIndex).encode()).hexdigest()[:10]
    if os.path.isdir(ONIZ):
        for d_ in os.listdir(ONIZ):
            if d_ != tid:
                shutil.rmtree(os.path.join(ONIZ, d_), ignore_errors=True)
    P = dict(M.VARSAYILAN, tenkoru=DURUM["P"].get("tenkoru", 0.5))
    secili_id = STILLER[secili_stil()]["id"]
    hucreler = []
    for j, i in enumerate(parca):
        E = STILLER[i]
        PP = dict(P, **E.get("P", {}))
        yol = onizleme_yolu(tid, E, PP)
        if not os.path.exists(yol):
            lf = M.look_fn(E, PP)
            M.onizleme(yol, w, h, raw, M.lut_fn(lambda r, g_, b, lf=lf: lf(*pre(r, g_, b)), 13))
        ad = E["ad"] if len(E["ad"]) <= 30 else E["ad"][:28] + "…"
        hucreler.append(ui.VGroup({"Weight": 0, "Spacing": 4}, [
            ui.Button({"ID": f"g{j}", "Icon": ui.Icon({"File": yol}), "IconSize": [w, h], "MinimumSize": [w + 8, h + 8],
                       "MaximumSize": [w + 8, h + 8], "Flat": True, "ToolTip": f"{E['ad']} — {E.get('tarif', '')}",
                       "StyleSheet": KART_SECILI if E["id"] == secili_id else KART}),
            ui.Label({"ID": f"gad{j}", "Text": ("✓ " if E["id"] == secili_id else "") + ad, "MinimumSize": [w + 8, 24], "MaximumSize": [w + 8, 24],
                      "StyleSheet": "color: #e6e6e6; font-size: 13px; padding-left: 6px;"})]))
    while len(hucreler) % 3:
        hucreler.append(ui.HGap(w + 8, 0))
    satirlar = [ui.HGroup({"Weight": 0, "Spacing": 12}, hucreler[r:r + 3]) for r in range(0, len(hucreler), 3)]
    kam = KAMERALAR[I["kamera"].CurrentIndex]
    yan = [ui.Label({"Text": "KAMERA", "Weight": 0, "StyleSheet": BASLIK}),
           ui.Label({"Text": kam, "Weight": 0, "WordWrap": True, "StyleSheet": "color: #ffffff; font-size: 14px;"}),
           ui.Label({"Text": "CST ve DRT otomatik kurulur", "Weight": 0, "StyleSheet": "color: #888888; font-size: 11px;"}),
           ui.VGap(6),
           ui.Label({"Text": "REFERANS", "Weight": 0, "StyleSheet": BASLIK}),
           ui.HGroup({"Weight": 0}, [ui.Button({"ID": "gref", "Text": "＋ Bu klip referans", "StyleSheet": KUCUK}),
                                     ui.Button({"ID": "gesle", "Text": "Referansa eşle", "StyleSheet": KUCUK})]),
           ui.VGap(6),
           ui.Button({"ID": "guret", "Text": "✨ Renk üret (renk ve duygu seç)", "Weight": 0, "StyleSheet": KUCUK}),
           ui.VGap(6),
           ui.Label({"Text": "STİLLER", "Weight": 0, "StyleSheet": BASLIK})]
    gdugme = [ui.Button({"ID": f"grup{k_}", "Text": f"{gad} · {len(grup_listesi(k_, True))}", "StyleSheet": GRUP_SECILI if k_ == gi else GRUP,
                         "MinimumSize": [0, 34]}) for k_, (gad, _) in enumerate(GRUPLAR) if grup_listesi(k_, True)]
    yan += [ui.HGroup({"Weight": 0}, gdugme[r:r + 2]) for r in range(0, len(gdugme), 2)]
    yan += [ui.VGap(6),
            ui.HGroup({"Weight": 0}, [ui.Label({"Text": "GÜÇ", "Weight": 0, "StyleSheet": BASLIK}),
                                      ui.Slider({"ID": "gguc", "Minimum": 0, "Maximum": 150, "Value": int(DURUM["P"]["guc"] * 100),
                                                 "Orientation": "Horizontal"}),
                                      ui.Label({"ID": "gguc_v", "Text": f"{DURUM['P']['guc']:.2f}", "Weight": 0, "MinimumSize": [36, 0]})]),
            ui.Label({"Text": "GENEL AYAR  ·  Color Wheels'a yazılır (03 ELLE)", "Weight": 0, "StyleSheet": BASLIK}),
            ] + [ui.HGroup({"Weight": 0}, [ui.Label({"Text": ad_, "Weight": 0, "MinimumSize": [96, 0], "StyleSheet": "color: #cfcfcf; font-size: 12px;", **GENEL_IPUCU.get(id_, {})}),
                                           ui.Slider({"ID": id_, "Minimum": mn, "Maximum": mx, "Orientation": "Horizontal",
                                                      "Value": int(round(DURUM["P"].get(key, M.VARSAYILAN[key]) * sc)), **GENEL_IPUCU.get(id_, {})}),
                                           ui.Label({"ID": id_ + "_v", "Text": f"{DURUM['P'].get(key, M.VARSAYILAN[key]):.2f}", "Weight": 0,
                                                     "MinimumSize": [40, 0], "StyleSheet": "color: #9a9a9a; font-size: 11px;"})])
                 for id_, ad_, mn, mx, sc, key in GENEL] + [
            ui.HGroup({"Weight": 0}, [ui.Button({"ID": "gsifir", "Text": "Sıfırla", "StyleSheet": KUCUK}),
                                      ui.Button({"ID": "gtum", "Text": "Tüm kliplere uygula", "StyleSheet": KUCUK})]),
            ui.Label({"Text": "NE İSTİYORSUN?", "Weight": 0, "StyleSheet": BASLIK}),
            ui.TextEdit({"ID": "gistek", "PlaceholderText": "örn: biraz hüzünlü olsun, gölgeler serin, taş sıcak kalsın",
                         "MinimumSize": [0, 70], "MaximumSize": [16777215, 90],
                         "StyleSheet": "background-color: #1b1b1b; color: #e6e6e6; border: 1px solid #2c2c2c; border-radius: 10px; padding: 8px; font-size: 13px;"}),
            ui.Button({"ID": "gcalistir", "Text": "Uygula", "MinimumSize": [0, 44], "StyleSheet": MAVI}),
            ui.HGroup({"Weight": 0, "Spacing": 8}, [
                cark("gdonen"), ui.Label({"ID": "gdurum", "Text": "", "WordWrap": True, "StyleSheet": "color: #9a9a9a; font-size: 11px;"})])]
    GALERI["n"] += 1
    wid = f"Galeri{GALERI['n']}"
    ust = ui.HGroup({"Weight": 0}, [
        ui.Label({"Text": f"{GRUPLAR[gi][0]}  ·  önizleme: {kaynak}", "StyleSheet": "color: #bbbbbb; font-size: 13px;"}),
        ui.Button({"ID": "gyenile", "Text": "↻ Kareyi yenile", "Weight": 0, "StyleSheet": KUCUK}),
        ui.Button({"ID": "geri", "Text": "◂", "Weight": 0, "MinimumSize": [34, 0], "StyleSheet": KUCUK}),
        ui.Label({"Text": f"{sayfa + 1}/{sayfa_say}", "Weight": 0, "MinimumSize": [40, 0], "Alignment": {"AlignHCenter": True}}),
        ui.Button({"ID": "ileri", "Text": "▸", "Weight": 0, "MinimumSize": [34, 0], "StyleSheet": KUCUK})])
    sekmeler = sekmeler_(gi)
    sdugme = [ui.Button({"ID": f"alt{n_}", "Text": yazi, "StyleSheet": GRUP_SECILI if k_ == GALERI["alt"] else GRUP,
                         "MinimumSize": [0, 30]}) for n_, (k_, yazi) in enumerate(sekmeler)]
    sekme_satir = [ui.HGroup({"Weight": 0, "Spacing": 4}, sdugme[r:r + 4]) for r in range(0, len(sdugme), 4)]
    gw = disp.AddWindow({"ID": wid, "WindowTitle": "85 Color Lab · Stüdyo",
                         "Geometry": [60, 50, 3 * (w + 20) + 340, 120 + 4 * (h + 44) + 34 * len(sekme_satir)], "StyleSheet": KOYU}, [
        ui.HGroup({"Spacing": 16}, [
            ui.VGroup({"Weight": 3, "Spacing": 10}, [ust] + sekme_satir + satirlar + [ui.VGap(0, 1)]),
            ui.VGroup({"Weight": 0, "Spacing": 6, "MinimumSize": [300, 0], "MaximumSize": [320, 16777215]}, yan + [ui.VGap(0, 1)]),
        ])])
    GI = gw.GetItems()
    on = gw.On
    CARK["yer"] = [I["donen"], I["donen2"], GI["gdonen"]] + ([I["mn_donen"]] if win7 is not None else [])

    def bas(id_, fn):
        getattr(on, id_).Clicked = calisirken(lambda ev: fn())
    for j in range(len(parca)):
        bas(f"g{j}", lambda j=j: galeri_sec(j))
    for k_ in range(len(GRUPLAR)):
        if grup_listesi(k_, True):
            bas(f"grup{k_}", lambda k_=k_: galeri_goster(0, k_))
    for n_, (k_, _) in enumerate(sekmeler):
        bas(f"alt{n_}", lambda k_=k_: (GALERI.update(alt=k_), galeri_goster(0, 0)))
    bas("geri", lambda: galeri_goster(GALERI["sayfa"] - 1))
    bas("ileri", lambda: galeri_goster(GALERI["sayfa"] + 1))
    bas("gyenile", lambda: (GALERI.update(taban=None), galeri_goster(GALERI["sayfa"])))
    bas("guret", uretici_ac)
    bas("gref", lambda: (ref_yap(), setattr(GI["gdurum"], "Text", "Referans alındı: başka klibe geç, 'Referansa eşle'.")))
    bas("gesle", lambda: (esle_tek(), setattr(GI["gdurum"], "Text", "Eşlendi (02 DENGE).")))

    def guc(ev=None):
        DURUM["P"]["guc"] = GI["gguc"].Value / 100.0
        GI["gguc_v"].Text = f"{DURUM['P']['guc']:.2f}"
        p_to_ui()  # ana penceredeki kaydırıcı da değişir; anlık mod klibe yansıtır
    on.gguc.ValueChanged = guc

    def genel(ev=None):
        for id_, _, _, _, sc, key in GENEL:
            DURUM["P"][key] = GI[id_].Value / sc
            GI[id_ + "_v"].Text = f"{DURUM['P'][key]:.2f}"
        p_to_ui()  # ana penceredeki Kontrast/Doygunluk/Sıcaklık da aynı değeri gösterir; anlık mod Color Wheels'a yazar
    for id_, *_ in GENEL:
        getattr(on, id_).ValueChanged = genel

    def genel_sifir(ev=None):
        for id_, _, _, _, sc, key in GENEL:
            GI[id_].Value = int(round(M.VARSAYILAN[key] * sc))
        genel()
    on.gsifir.Clicked = genel_sifir
    bas("gtum", lambda: setattr(GI["gdurum"], "Text", tum_kliplere_cdl()))

    def calistir(ev=None):
        metin = GI["gistek"].PlainText.strip()
        if metin:
            I["komut"].Text = metin
            if komut_uygula():
                GI["gistek"].PlainText = ""
                GI["gdurum"].Text = ("Renk önerisi ana pencerede görünecek." if I["yorum"].CurrentIndex == YORUM_CHATGPT
                                     else "İstek uygulandı. Ayrıntı ana penceredeki kayıtta.")
            else:
                GI["gdurum"].Text = "İstek tamamlanamadı. Ayrıntı ana penceredeki kayıtta."
        else:
            GI["gdurum"].Text = (f"Uygulandı: {STILLER[secili_stil()]['ad']}" if klibe_uygula()
                                  else "Stil uygulanamadı. Ayrıntı ana penceredeki kayıtta.")
    bas("gcalistir", calistir)
    getattr(on, wid).Close = lambda ev: gw.Hide()
    GALERI["win"] = gw
    gw.Show()
    I["durum"].Text = f"Stüdyo: {GRUPLAR[gi][0]} ({len(liste)} stil)."


GENEL_IPUCU = {"gpiv": {"ToolTip": "Kontrastın döndüğü nokta. 435 = otomatik (eski kayıtlar da 435): çalışma uzayının %18 orta grisi, "
                                  f"DaVinci Intermediate'te {M.ws_enc(0, 0.18) * 1000:.0f}, ARRI LogC3'te {M.ws_enc(1, 0.18) * 1000:.0f}; "
                                  "orta gri kontrastla kaymaz. Başka değer elle seçimdir, aynen kalır. Rec.709 klipte 435 eski haliyle çalışır."}}
GENEL = [("gpoz", "Pozlama", -200, 200, 100.0, "pozlama"), ("gkon", "Kontrast", -100, 100, 100.0, "kontrast"),
         ("gpiv", "Pivot", 300, 600, 1000.0, "pivot"), ("gdoy", "Doygunluk", 0, 200, 100.0, "doy"),
         ("gsic", "Sıcaklık", -80, 80, 10.0, "sicaklik"), ("gtint", "Ton (yeşil↔mor)", -80, 80, 10.0, "tint"),
         ("gsiy", "Siyah", -50, 150, 1000.0, "siyah"), ("gbey", "Beyaz", -250, 50, 1000.0, "beyaz")]


def tum_kliplere_cdl():
    """Genel ayarı (CDL) timeline'daki Claude ağaçlı bütün kliplerin Color Wheels'ına yazar."""
    _, tl = ctx()
    if not tl:
        return "Timeline yok."
    H = hafiza_oku().get("klipler", {})
    n = 0
    for it in tum_klipler(tl):
        say = claude_agaci(it.GetNodeGraph(1))
        if not say and klip_adi(it) not in H:
            continue
        k_ = kamera_tahmin(it)[0]
        k_ = I["kamera"].CurrentIndex if k_ is None else k_
        cdl_yaz(it, 3 if say else 1, M.cdl_hesapla(DURUM["P"], "ekran" if k_ == K_REC709 else "log"))
        n += 1
    log(f"Genel ayar (Color Wheels) {n} klibe yazıldı.")
    return f"{n} klibe yazıldı."


def uretici_ac():
    """Stüdyo'dan 'Renk üret': renk ve duygu seçip bu filme özel look."""
    if GALERI["taban"] is None:
        GALERI["taban"] = taban_kare()
    w, h, raw, pre, _ = GALERI["taban"]
    ornek = [raw[i] for i in range(0, len(raw), 31)]
    parlaklik = sum(ornek) / (255.0 * max(1, len(ornek)))
    proj, _, _ = secili(log_yoksa=False)

    def onizle(E):
        PP = dict(M.VARSAYILAN, **E["P"])
        yol = onizleme_yolu("uretici_" + hashlib.md5(raw[::97]).hexdigest()[:8], E, PP)
        if not os.path.exists(yol):
            lf = M.look_fn(E, PP)
            M.onizleme(yol, w, h, raw, M.lut_fn(lambda r, g, b: lf(*pre(r, g, b)), 13))
        return yol, w, h

    def uret_fn(renkler, duygular, film, tur):
        tabanlar = [s_ for s_ in STILLER if s_["kategori"] in MFY_KATLAR]
        by = {s_["id"]: s_ for s_ in tabanlar}
        def kur(E):    # cilt, klibe yazılacak araçlarla ölçülür
            D = look_degeri(E, M.p_lut(dict(M.VARSAYILAN, **E["P"])))
            return M.zincir(*(M.arac_fn(D[X.AGAC[i]]["arac"]) for i in (4, 5, 6, 7)))
        tarifler = UR.uret(tabanlar, UR.ozellikler(KIT), renkler, duygular, film, tur, parlaklik=parlaklik, kur=kur)
        return [(t, UR.stil(t, by, "Ürettiklerim")) for t in tarifler]

    def sec(t):
        i = next((j for j, s_ in enumerate(STILLER) if s_["id"] == t["id"]), None)
        if i is None:
            E = UR.stil(t, {s_["id"]: s_ for s_ in STILLER}, "Ürettiklerim")
            if not E:
                return False
            UR.sakla(KIT, t)
            STILLER.append(E)
            i = len(STILLER) - 1
            kategori_doldur()
            karistir_doldur()
        I["kategori"].CurrentIndex = 0
        stil_listesi_doldur(i)
        stil_degisti()
        return klibe_uygula()
    if GALERI.get("uretici") is None:
        GALERI["uretici"] = UR.Pencere({"film": proj.GetName() if proj else ""})
    U = GALERI["uretici"]
    U.o.update(ui=ui, disp=disp, onizle=onizle, uret_fn=uret_fn, sec=sec, calisirken=calisirken, film=U.film,
               stiller={"KOYU": KOYU, "KART": KART, "KART_SECILI": KART_SECILI, "GRUP": GRUP, "GRUP_SECILI": GRUP_SECILI,
                        "BASLIK": BASLIK, "MAVI": MAVI})
    U.goster()


def galeri_ac(ev=None):
    GALERI["taban"] = None  # her açılışta seçili klibin karesi yeniden okunur
    ks = STILLER[secili_stil()]["kategori"]
    gi = next((k_ for k_, (_, kats) in enumerate(GRUPLAR) if ks in kats), 0)
    if ks in MFY_KATLAR + RENK_KATLAR:
        GALERI["alt"] = ks
    try:
        galeri_goster(0, gi)
    except Exception as e:
        log(f"Stüdyo açılamadı ({e}).")


def galeri_sec(j):
    if not 0 <= j < len(GALERI["liste"]):
        return
    i = GALERI["liste"][j]
    I["kategori"].CurrentIndex = 0
    stil_listesi_doldur(i)
    stil_degisti()
    GI = GALERI["win"].GetItems()
    if not klibe_uygula():
        GI["gdurum"].Text = "Stil uygulanamadı. Ayrıntı ana penceredeki kayıtta."
        return
    for k, si in enumerate(GALERI["liste"]):
        ad = STILLER[si]["ad"]
        GI[f"g{k}"].StyleSheet = KART_SECILI if k == j else KART
        GI[f"gad{k}"].Text = ("✓ " if k == j else "") + (ad if len(ad) <= 30 else ad[:28] + "…")
    GI["gdurum"].Text = f"Uygulandı: {STILLER[i]['ad']}"


# ------------------------------------------------------------------ araçlar

def secili(log_yoksa=True):
    proj, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    if not item and log_yoksa:
        log("Seçili klip yok (Color sayfasında bir klip seç).")
    return proj, tl, item


def rapor_satirlari(t):
    L = []
    tb, tv = [v * 1023 for v in t["taban"]], [v * 1023 for v in t["tavan"]]
    L.append(f"Siyah taban (R G B): {tb[0]:.0f} {tb[1]:.0f} {tb[2]:.0f}   Beyaz tavan: {tv[0]:.0f} {tv[1]:.0f} {tv[2]:.0f}   Orta: {t['q50'] * 1023:.0f}")
    if min(tb) < 8:
        L.append("  ! Siyahlar ezilmiş: bir kanal tabana yapışıyor (Siyah kaydırıcısını biraz aç ya da 09 KORUMA açık mı bak).")
    elif min(tb) > 120:
        L.append("  ! Siyahlar süt gibi: kontrast az (Siyah'ı indir ya da Kontrast'ı artır).")
    if max(tv) > 1012:
        L.append("  ! Işıklar patlıyor: bir kanal tavanda (Beyaz'ı indir).")
    elif max(tv) < 780:
        L.append("  ! Beyazlar sönük: görüntü gri duruyor (Beyaz'ı ya da 02 DENGE Gain'i aç).")
    iqr = (t["q90"] - t["q10"]) * 1023
    L.append(f"Kontrast (q10-q90 aralığı): {iqr:.0f}" + ("  ! düz" if iqr < 380 else ("  ! çok sert" if iqr > 820 else "  (iyi)")))
    if t.get("ten_aci") is not None:
        d = t["ten_aci"] - 123.0
        yon = "sarıya" if d > 0 else "kırmızı/pembeye"
        L.append(f"Ten: {t['ten_aci']:.0f}° (çizgi 123°)" + (f"  ! {abs(d):.0f}° {yon} kaymış" if abs(d) > 6 else "  (doğal)"))
    Y = max(M.luma(*t["n"]), 1e-3)
    rb = (t["n"][0] - t["n"][2]) / Y
    gm = (t["n"][1] - (t["n"][0] + t["n"][2]) / 2) / Y
    ton = []
    if abs(rb) > 0.05:
        ton.append("sıcak (turuncu)" if rb > 0 else "soğuk (mavi)")
    if abs(gm) > 0.04:
        ton.append("yeşil" if gm > 0 else "magenta")
    L.append("Nötr bölgeler: " + (", ".join(ton) + " kayıyor" if ton else "nötr"))
    L.append(f"Ortalama doygunluk: %{t['sat'] * 200:.1f}")
    return L


def kontrol_raporu():
    proj, tl, item = secili()
    t = thumb_olc(tl) if item else None
    if not t:
        return
    log(f"KONTROL · {klip_adi(item)} (küçük resimden; scope kadar hassas değil)")
    for satir in rapor_satirlari(t):
        log("  " + satir)


# ------------------------------------------------------------------ sadece seçilen işler
def bos_grade(g):
    return bool(g) and g.GetNumNodes() == 1 and not (g.GetLUT(1) or g.GetToolsInNode(1) or g.GetNodeLabel(1))


def node_duzeni_kur(item, k):
    """11 node'luk düzeni sıfırdan kurup 01 ve 04'e kameraya göre CST yazar; diğer node'lar nötr kalır.
    Klipte bir renk varsa önce Galeri'ye still alınır, sonra silinir. Tamamsa "" döner."""
    g = item.GetNodeGraph(1)
    if not g:
        return "node grafiği okunamadı"
    if not X.var():
        return "gerçek araçlı node düzeni bu bilgisayarda yazılamıyor"
    if k == K_DLOGM and not dji_lut(item):
        return "DJI modeline uygun D-Log M → Rec.709 LUT’u bulunamadı"
    if not bos_grade(g):
        hata = eski_duzeni_sil(item)
        if hata:
            return hata
        g = item.GetNodeGraph(1)
    else:
        yedek_al(item, "node")
    bos = bos_grade(g)
    D = donusum_degeri(item, k, I["calisma"].CurrentIndex, I["drt"].CurrentIndex)
    if bos:
        D[X.AGAC[8]], D[X.AGAC[9]] = {"guc": 0.0}, {"guc": 0.0}
        D[X.HALATION] = {"guc": 0.5, "ac": False}
        g = agac(item, g, deger=D)
        if not g or not gercek(g):
            return "node düzeni kurulamadı"
    unut(item)
    if not arac_yaz(item, D):
        return "CST yazılamadı"
    g = item.GetNodeGraph(1)
    g.SetNodeEnabled(1, True)
    g.SetNodeEnabled(4, k != K_REC709)
    return ""


def isik_ayarla(item, k):
    """Yalnız ışık: "Rengi oluştur" ile aynı doğal pozlama (yüzden, yoksa orta tondan). Kontrast eklemez, beyazları tavana
    taşımaz; beyaz ayarı korunur. Aralık zaten doğalsa 02 eski pozlamada nötr kalır."""
    proj, tl = ctx()
    g = item.GetNodeGraph(1)
    ekran = k == K_REC709
    eski = adim_durum(item)
    n = g.GetNumNodes()
    kapali = []
    ekrani = ham = None
    if not cdl_yaz(item, 2, NOTR_CDL):
        return False
    try:
        katman_kapat()
        kapali += [i for i in range(5, n + 1) if g.SetNodeEnabled(i, False)]
        dinlen(0.5)
        ekrani = kare_oku() or thumb_ham(tl)
        if not ekran:
            kapali += [i for i in (1, 4) if g.SetNodeEnabled(i, False)]
            dinlen(0.5)
        ham = ekrani if ekran else (kare_oku() or thumb_ham(tl))
    finally:
        katman_ac()
        for i in kapali:
            g.SetNodeEnabled(i, True)
        onuncu_node(g, DURUM["P"])
    if not ekrani or not ham or len(ham[2]) != len(ekrani[2]):
        _denge_yaz(item, eski, ekran)
        return False
    yuzler = yuz_bul(ekrani)
    cevir = None if ekran else giris_fn(k)
    yer_s, yer_y = _noktalar(ham, yuzler, 1500)
    sahne, yuz = _pikseller(ham, yer_s), _pikseller(ham, yer_y)[:700]
    if not ten_olc(_benzet(yuz, NOTR_CDL, cevir)):
        yuz = []
    S = pozlama_bul(sahne, yuz, eski["wb"], cevir, ekran)
    if not _denge_yaz(item, S, ekran):
        return False
    eski.update({"poz": S["poz"], "kon": 1.0, "gam": S.get("gam", 1.0), "yi": 0})
    DURUM["isik_not"] = ("Pozlama değişti." if S["poz"] or S.get("gam", 1.0) != 1 else
                         "Işık zaten doğal aralıkta, pozlamaya dokunmadım.")
    return True


def secili_isler(item, k, isler):
    """Yalnız işaretlenen işleri yapar: "node", "beyaz", "isik", "look". İşaretsiz node'lara dokunmaz. Tamamsa "" döner."""
    g = item.GetNodeGraph(1)
    if "node" in isler or bos_grade(g) or yenilenecek(g):
        hata = node_duzeni_kur(item, k)
        if hata:
            return hata
        g = item.GetNodeGraph(1)
    if not (g and gercek(g)):
        return "panelin node düzeni kurulamadı"
    I["kamera"].CurrentIndex = k
    if "beyaz" in isler or "isik" in isler:
        S = adim_durum(item)
        S["lut"] = node_dolu(g, 1) or node_dolu(g, 4)
        S["look"] = any(node_dolu(g, i) for i in range(5, 9))
        if "beyaz" in isler and not adim_sicaklik(sirada=True):
            return "beyaz ayarı yapılamadı"
        if "isik" in isler and not isik_ayarla(item, k):
            return "ışık ayarı yapılamadı"
    if "look" in isler:
        yedek_al(item, "look")
        E, P = etkin_E(), dict(DURUM["P"])
        if not arac_yaz(item, look_degeri(E, M.p_lut(P))):
            return "look yazılamadı"
        g = item.GetNodeGraph(1)
        for i in range(5, min(9, g.GetNumNodes() + 1)):
            g.SetNodeEnabled(i, True)
        onuncu_node(g, P)
        DURUM["lut_imza"].pop(klip_kimlik(item), None)
        hafiza_yaz(item, E, P, k)
    if ("isik" in isler or "look" in isler) and not DURUM.get("sabit", {}).get(klip_kimlik(item)):
        try:  # son bakış grafiğe (kullanıcı, 18 Aralık)
            seviye_sabitle(item)
        except Exception:
            pass
    DURUM["uygulanan"][klip_kimlik(item)] = imza()  # zamanlayıcı bunun üstüne kendiliğinden yazmasın
    return ""


def yenilendi_notu():
    return " Eski rengi Galeri'ye still olarak kaydettim." if DURUM.pop("yenilendi", False) else ""


IS_ADLARI = {"node": "Node + CST", "beyaz": "Beyaz ayarı", "isik": "Işık", "look": "Look"}


def isler_tik(ev=None):
    isler = [a for a in IS_ADLARI if I["is_" + a].Checked]
    if not isler:
        log("Önce eklemek istediğin işi işaretle.")
        return
    if I["is_kapsam"].CurrentIndex == 1:
        tum_kliplere_uygula(isler=isler)
        return
    proj, tl, item = secili()
    if not item:
        return
    kimlik = klip_kimlik(item)
    k = I["kamera"].CurrentIndex
    DURUM.pop("isik_not", None)
    DURUM.pop("yenilendi", None)
    hata = secili_isler(item, k, isler)
    if klip_kimlik(tl.GetCurrentVideoItem()) == kimlik:
        DURUM["imza"] = imza()
        DURUM["uygulanan"][kimlik] = DURUM["imza"]
    adlar = ", ".join(IS_ADLARI[a] for a in isler)
    log(f"{klip_adi(item)}: {hata}." if hata else f"{klip_adi(item)} · eklendi: {adlar}. {DURUM.pop('isik_not', '')}{yenilendi_notu()} Beğenmezsen '↶ Geri al'.")


def _kisalt(metin, n):
    metin = " ".join(str(metin).split())
    return metin if len(metin) <= n else metin[:n - 1] + "…"


def mini_esitle(ev=None):
    """Küçük şeridin yazılarını ana pencereden alır (klip adı, durum satırı, ana düğmenin adı). Değişmeyen yazıya dokunmaz."""
    if win7 is None:
        return
    try:
        klip = str(I["klip"].Text or "").replace("Klip: ", "", 1).split("  ·  ")[0]
        for kimlik, yeni in (("mn_klip", _kisalt(klip, 30)), ("mn_durum", _kisalt(I["durum"].Text, 48)), ("mn_olustur", I["olustur"].Text)):
            if I[kimlik].Text != yeni:
                I[kimlik].Text = yeni
    except Exception:
        pass
    mini_esitle_secimler()


def mini_esitle_secimler():
    """Şeritteki Kamera, Stil ve Yoğunluk ana penceredekini gösterir (kullanıcı şeritten değiştirince ana pencereye yazılır)."""
    DURUM["mini_sync"] = True
    try:
        if I["mn_kamera"].CurrentIndex != I["kamera"].CurrentIndex:
            I["mn_kamera"].CurrentIndex = I["kamera"].CurrentIndex
        liste = tuple(DURUM.get("liste") or ())
        imza = (liste, I["stil"].CurrentIndex)
        if DURUM.get("mini_stil_imza") != imza:
            if DURUM.get("mini_liste_imza") != liste:
                I["mn_stil"].Clear()
                for i_ in liste:
                    I["mn_stil"].AddItem(f"{STILLER[i_]['kategori']} - {STILLER[i_]['ad']}")
                DURUM["mini_liste_imza"] = liste
            I["mn_stil"].CurrentIndex = I["stil"].CurrentIndex
            DURUM["mini_stil_imza"] = imza
        v_ = I["s_guc"].Value
        if I["mn_guc"].Value != v_:
            I["mn_guc"].Value = v_
        yaz_ = f"{v_}"
        if I["mn_guc_v"].Text != yaz_:
            I["mn_guc_v"].Text = yaz_
    except Exception:
        pass
    finally:
        DURUM["mini_sync"] = False


def mini_kamera_degisti(ev=None):
    if DURUM.get("mini_sync"):
        return
    i_ = I["mn_kamera"].CurrentIndex
    if 0 <= i_ and I["kamera"].CurrentIndex != i_:
        I["kamera"].CurrentIndex = i_


def mini_stil_degisti(ev=None):
    if DURUM.get("mini_sync"):
        return
    i_ = I["mn_stil"].CurrentIndex
    if 0 <= i_ < len(DURUM.get("liste") or ()) and I["stil"].CurrentIndex != i_:
        I["stil"].CurrentIndex = i_
        DURUM["mini_stil_imza"] = (tuple(DURUM["liste"]), i_)


def mini_guc_degisti(ev=None):
    if DURUM.get("mini_sync"):
        return
    v_ = I["mn_guc"].Value
    I["mn_guc_v"].Text = f"{v_}"
    if I["s_guc"].Value != v_:
        I["s_guc"].Value = v_
        ui_to_p()


def ekran_olcusu():
    """Ana ekranın kullanılabilir alanı (x, genişlik, yükseklik), nokta olarak. macOS'ta JXA ile okunur (izin istemez). Bulunamazsa None."""
    if "ekran" not in DURUM:
        olcu = None
        try:
            r_ = subprocess.run(["osascript", "-l", "JavaScript", "-e",
                                 'ObjC.import("AppKit"); var f = $.NSScreen.mainScreen.visibleFrame; [f.origin.x, f.size.width, f.size.height].join(",")'],
                                capture_output=True, text=True, timeout=6)
            sayilar_ = re.findall(r"-?\d+(?:\.\d+)?", r_.stdout.strip() or r_.stderr.strip())  # JXA sonucu bazen stderr'e yazar
            x_, w_, h_ = (int(float(v_)) for v_ in sayilar_[:3])
            if w_ > 400:
                olcu = (x_, w_, h_)
        except Exception:
            pass
        DURUM["ekran"] = olcu
    return DURUM["ekran"]


def mini_konumla():
    """Küçük şeridi boyutuna getirir ve ekranın sağ (ya da sol) kenarına yaslar. Kenar bulunamazsa olduğu yerde kalır."""
    try:
        win7.Resize(MINI_BOY)
    except Exception:
        pass
    ek_ = ekran_olcusu()
    if not ek_:
        return
    try:
        x0_, w_, _h = ek_
        win7.Move([x0_ + (w_ - MINI_BOY[0] - 4 if DURUM.get("mini_kenar", "sag") == "sag" else 4), 130])
    except Exception:
        pass


def mini_kenar_degistir(ev=None):
    DURUM["mini_kenar"] = "sol" if DURUM.get("mini_kenar", "sag") == "sag" else "sag"
    mini_konumla()
    pencere_yaz()


PENCERE_YOLU = os.path.join(KIT, "pencere.json")


def pencere_oku():
    try:
        with open(PENCERE_YOLU, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def pencere_yaz():
    """Şerit mi tam pencere mi, hangi kenar: bir sonraki açılışta aynı hal gelir."""
    try:
        with open(PENCERE_YOLU, "w", encoding="utf-8") as fh:
            json.dump({"kucuk": bool(DURUM.get("kucuk")), "kenar": DURUM.get("mini_kenar", "sag")}, fh)
    except Exception:
        pass


def kucult_tik(ev=None):
    """Küçült / Aç. Küçültünce ana pencere gizlenir, küçük şerit açılır (hep üstte, ekran kenarına yaslı); şeritteki Aç tersini yapar.
    Şerit kurulamadıysa eski yol: ana pencerenin bir bölümü gizlenir."""
    kucuk = not DURUM.get("kucuk")
    DURUM["kucuk"] = kucuk
    if win7 is None:
        I["detay"].Hidden = I["klip"].Hidden = kucuk
        I["kucult"].Text = "▾ Büyüt" if kucuk else "▴ Küçült"
        try:
            win.RecalcLayout()
            win.Resize([320, 230] if kucuk else [320, 440])
        except Exception:
            pass
        return
    try:
        if kucuk:
            mini_esitle()
            win7.Show()
            mini_konumla()
            win.Hide()
        else:
            win.Show()
            win7.Hide()
    except Exception as e_:  # panel ortada kalmasın: ana pencere geri gelir
        DURUM["kucuk"] = False
        try:
            win.Show()
            win7.Hide()
        except Exception:
            pass
        log(f"Küçük şerit açılamadı ({e_}).")
    pencere_yaz()


def tum_klipler(tl):
    out = []
    for ti in range(1, tl.GetTrackCount("video") + 1):
        out += [it for it in (tl.GetItemListInTrack("video", ti) or [])]
    return sorted(out, key=lambda it: it.GetStart())


def hiz_degisti(kaynak):
    """Ana penceredeki ve toplu penceredeki Hız kutuları hep aynı seçimi gösterir."""
    if DURUM.get("hiz_esitle"):
        return
    DURUM["hiz_esitle"] = True
    try:
        for k_ in ("hiz", "tp_hiz"):
            if k_ != kaynak:
                I[k_].CurrentIndex = I[kaynak].CurrentIndex
    finally:
        DURUM["hiz_esitle"] = False


def toplu_sec_ac(ev=None):
    win4.Show()


def toplu_sec(orijinalde):
    win4.Hide()
    DURUM["toplu_hiz"] = "hizli" if I["tp_hiz"].CurrentIndex == 1 else "iyi"
    tum_kliplere_uygula(orijinalde=orijinalde)


# Timeline taraması: klip kareleri kaynak dosyadan ffmpeg ile okunur. Resolve'a dokunmadığı için arka plan iş parçacığında,
# panel boştayken çalışır; "Tüm kliplere uygula"ya basıldığında timeline'ın hangi klipleri aynı kurulumdan, bilinir.
TARAMA = {"kare": {}, "liste": {}, "istenen": set(), "sira": queue.Queue(), "isci": 0, "kilit": threading.Lock(), "tl": None, "bekleyen": []}
TARAMA_EN, TARAMA_BOY = 96, 54
GORSEL_UZANTI = (".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".gif", ".webp")
KENAR_HUCRE = [sy * 6 + sx for sy in range(4) for sx in (0, 1, 4, 5)]  # özne ortada değişir; kurulumu kenarlar anlatır


def ffmpeg_yolu():
    """Resolve'dan açılan script'in PATH'i kısıtlı: bilinen kurulum yerlerine de bakılır. Yoksa None."""
    if "ffmpeg" not in TARAMA:
        TARAMA["ffmpeg"] = next((y for y in (os.environ.get("CLAUDE_RENK_FFMPEG"), "/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg",
                                             os.path.expanduser("~/.local/bin/ffmpeg"), shutil.which("ffmpeg"))
                                 if y and os.path.isfile(y) and os.access(y, os.X_OK)), None)
    return TARAMA["ffmpeg"]


KARE_JS = """ObjC.import('Foundation'); ObjC.import('CoreMedia'); ObjC.import('CoreVideo'); ObjC.import('CoreImage'); ObjC.import('AppKit');
$.NSBundle.bundleWithPath('/System/Library/Frameworks/AVFoundation.framework').load;
function C(n){ return $.NSClassFromString(n); }
function run(a){
  var v=C('AVURLAsset').URLAssetWithURLOptions($.NSURL.fileURLWithPath(a[0]),$.NSDictionary.dictionary);
  var rd=C('AVAssetReader').assetReaderWithAssetError(v,$());
  var o=C('AVAssetReaderTrackOutput').assetReaderTrackOutputWithTrackOutputSettings(v.tracksWithMediaType('vide').objectAtIndex(0),
    $({PixelFormatType:1111970369,Width:parseInt(a[3]),Height:parseInt(a[4])}));
  rd.addOutput(o);
  if(!rd.startReading) return 'baslamadi';
  var sn=parseFloat(a[1]), t0=null, b=null;
  for(;;){
    b=o.copyNextSampleBuffer;
    if(Number(rd.status)!==1) return 'yok';
    var t=$.CMTimeGetSeconds($.CMSampleBufferGetPresentationTimeStamp(b));
    if(t0===null) t0=t;
    if(t-t0>=sn) break;
  }
  var r=C('NSBitmapImageRep').alloc.initWithCIImage(C('CIImage').imageWithCVPixelBuffer($.CMSampleBufferGetImageBuffer(b)));
  var d=r.representationUsingTypeProperties(1,$.NSDictionary.dictionary);
  return d.writeToFileAtomically(a[2],true)?'tamam':'yazilamadi'; }"""


def bmp_oku(veri):
    """Sıkıştırılmamış 24/32 bit BMP → (w, h, RGB) ya da None."""
    if veri[:2] != b"BM" or len(veri) < 54:
        return None
    bas, w, h, bit, sikistirma = (struct.unpack_from("<I", veri, 10)[0], *struct.unpack_from("<ii", veri, 18),
                                  struct.unpack_from("<H", veri, 28)[0], struct.unpack_from("<I", veri, 30)[0])
    if bit not in (24, 32) or sikistirma not in (0, 3) or w <= 0 or not h:
        return None
    adim, satir = bit // 8, (w * bit // 8 + 3) & ~3
    if len(veri) < bas + satir * abs(h):
        return None
    cikti = bytearray(w * abs(h) * 3)
    for y in range(abs(h)):
        r = veri[bas + (abs(h) - 1 - y if h > 0 else y) * satir:][:w * adim]
        for c in range(3):
            cikti[y * w * 3 + c:(y + 1) * w * 3:3] = r[2 - c::adim]
    return w, abs(h), bytes(cikti)


def mac_kare(dosya, sn):
    """ffmpeg yokken macOS'un kendi video çözücüsüyle (AVFoundation) kare. Çözemediği kodekte None."""
    yol = os.path.join(tempfile.gettempdir(), f"claude_renk_tarama_{os.getpid()}_{threading.get_ident()}.bmp")
    try:
        subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", KARE_JS, dosya, f"{max(sn, 0.0):.3f}", yol, str(TARAMA_EN), str(TARAMA_BOY)],
                       capture_output=True, text=True, timeout=30)
        with open(yol, "rb") as fh:
            return bmp_oku(fh.read())
    except Exception:
        return None
    finally:
        try:
            os.remove(yol)
        except OSError:
            pass


def tarama_var():
    """Kaynak dosyadan kare okunabiliyor mu: ffmpeg ya da macOS."""
    return bool(ffmpeg_yolu()) or sys.platform == "darwin"


def kaynak_kare(dosya, sn):
    """Kaynak dosyanın küçük bir karesi (w, h, RGB) ya da None. Resolve çağrısı yok: arka plan iş parçacığında çalışır."""
    ff = ffmpeg_yolu()
    if not os.path.isfile(dosya):
        return None
    if not ff:
        # macOS yolu dosyayı baştan sırayla çözer (JXA'da CMTime ObjC metoduna geçmediği için atlama yok): uzun klipte
        # ortadaki kare dakikalar sürer. Kurulumu tanımak için klibin ilk saniyeleri yeter.
        return mac_kare(dosya, min(sn, 2.0)) if sys.platform == "darwin" else None
    try:
        r = subprocess.run([ff, "-v", "error", "-nostdin", "-ss", f"{max(sn, 0.0):.3f}", "-i", dosya, "-frames:v", "1",
                            "-vf", f"scale={TARAMA_EN}:{TARAMA_BOY}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           capture_output=True, timeout=30)
        return (TARAMA_EN, TARAMA_BOY, r.stdout) if len(r.stdout) == TARAMA_EN * TARAMA_BOY * 3 else None
    except Exception:
        return None


def cihaz_adi(dosya):
    """Kaynağın yanındaki Sony XML'inden kamera gövdesi (model ve seri no); yoksa ''."""
    try:
        with open(os.path.splitext(dosya)[0] + "M01.XML", encoding="utf-8", errors="ignore") as fh:
            m = re.search(r'<Device[^>]*modelName="([^"]*)"[^>]*serialNo="([^"]*)"', fh.read(20000))
        return f"{m.group(1)} {m.group(2)}" if m else ""
    except OSError:
        return ""


def kurulum_imzasi(kare):
    """Aynı kurulumu (sabit kadraj, arka plan ve ışık) tanımak için karenin 6×4 hücrelik özeti:
    her hücre (parlaklık, kırmızı payı, mavi payı)."""
    w, h, b = kare[0], kare[1], kare[2]
    H = []
    for sy in range(4):
        for sx in range(6):
            t, n = [0, 0, 0], 0
            for y in range(sy * h // 4, (sy + 1) * h // 4, max(1, h // 48)):
                for x in range(sx * w // 6, (sx + 1) * w // 6, max(1, w // 96)):
                    i = (y * w + x) * 3
                    t[0] += b[i]
                    t[1] += b[i + 1]
                    t[2] += b[i + 2]
                    n += 1
            top = (t[0] + t[1] + t[2]) or 1
            H.append((top / (765.0 * max(n, 1)), t[0] / top, t[2] / top))
    return H


def ayni_kurulum(a, b):
    """İki imza aynı kurulum mu: kenar hücrelerinin en az dörtte üçü yakın, karenin bütünü de yakın parlaklıkta olmalı."""
    uyan = 0
    for i in KENAR_HUCRE:
        (y1, r1, b1), (y2, r2, b2) = a[i], b[i]
        if abs(y1 - y2) < 0.04 and (min(y1, y2) < 0.06 or (abs(r1 - r2) < 0.012 and abs(b1 - b2) < 0.012)):
            uyan += 1
    return uyan >= 12 and abs(sum(c[0] for c in a) - sum(c[0] for c in b)) / len(a) < 0.06


def imza_farki(a, b):
    return sum(abs(a[i][0] - b[i][0]) + 3 * (abs(a[i][1] - b[i][1]) + abs(a[i][2] - b[i][2])) for i in KENAR_HUCRE) / len(KENAR_HUCRE)


def _tarama_iscisi():
    try:
        while True:
            try:
                anahtar, dosya, sn = TARAMA["sira"].get_nowait()
            except queue.Empty:
                break
            try:
                kare = kaynak_kare(dosya, sn) or (kaynak_kare(dosya, 0.0) if sn > 0 else None)
                TARAMA["kare"][anahtar] = {"imza": kurulum_imzasi(kare) if kare else None, "cihaz": cihaz_adi(dosya)}
            except Exception:
                TARAMA["kare"][anahtar] = {"imza": None, "cihaz": ""}
    finally:
        with TARAMA["kilit"]:
            TARAMA["isci"] -= 1


def tarama_baslat():
    """Kuyrukta iş varsa en çok 3 arka plan işçisi çalıştırır."""
    with TARAMA["kilit"]:
        while TARAMA["isci"] < 3 and TARAMA["sira"].qsize() > TARAMA["isci"]:
            TARAMA["isci"] += 1
            threading.Thread(target=_tarama_iscisi, daemon=True).start()


def tarama_kaydi(it, kameralar=None):
    """Klibin tarama kaydı. Resolve çağrıları burada (ana iş parçacığı); kare okuma işi kuyruğa girer. Video değilse None."""
    mpi = it.GetMediaPoolItem()
    dosya = (mpi.GetClipProperty("File Path") if mpi else "") or ""
    if not dosya or os.path.splitext(dosya)[1].lower() in GORSEL_UZANTI:
        return None
    try:
        fps = float(str(mpi.GetClipProperty("FPS") or 25).split()[0] or 25)
    except ValueError:
        fps = 25.0
    try:
        bas = float(it.GetLeftOffset() or 0)
    except Exception:
        bas = 0.0
    kare_no = int(bas + (it.GetDuration() or 0) / 2)
    ad = klip_adi(it)
    k = kamera_hafiza(kameralar, it)
    if type(k) is not int or not 0 <= k < len(KAMERALAR):
        k = kamera_tahmin(it)[0]
    anahtar = f"{dosya}|{kare_no}"
    if anahtar not in TARAMA["kare"] and anahtar not in TARAMA["istenen"]:
        TARAMA["istenen"].add(anahtar)
        TARAMA["sira"].put((anahtar, dosya, kare_no / max(fps, 1.0)))
    return {"anahtar": anahtar, "ad": ad, "k": k}


def tarama_tik(tl):
    """Panel boştayken zamanlayıcıdan: açık timeline'ın klipleri azar azar listelenir, kareleri arka planda okunur."""
    if not tl or not tarama_var():
        return
    tid = tl.GetUniqueId()
    if TARAMA["tl"] != tid:
        TARAMA.update(tl=tid, bekleyen=[it for it in tum_klipler(tl) if klip_kimlik(it) not in TARAMA["liste"]])
    if TARAMA["bekleyen"]:
        kameralar = hafiza_oku().get("kamera", {})
        for it in TARAMA["bekleyen"][:3]:
            try:
                TARAMA["liste"][klip_kimlik(it)] = tarama_kaydi(it, kameralar)
            except Exception:
                TARAMA["liste"][klip_kimlik(it)] = None
        del TARAMA["bekleyen"][:3]
    tarama_baslat()


def tarama_tamamla(tl, kameralar):
    """Toplu işin başında: timeline'ın bütün klipleri listelenir, eksik kareler beklenir (çoğu panel açıkken okunmuştur).
    (klipler, tarama yapılabildi mi) döner."""
    klipler = tum_klipler(tl)
    if not tarama_var():
        return klipler, False
    for it in klipler:
        kid = klip_kimlik(it)
        if kid not in TARAMA["liste"]:
            try:
                TARAMA["liste"][kid] = tarama_kaydi(it, kameralar)
            except Exception:
                TARAMA["liste"][kid] = None
    son = time.time() + min(180.0, 15.0 + TARAMA["sira"].qsize())
    while (TARAMA["sira"].qsize() or TARAMA["isci"]) and time.time() < son and not durdurma_istendi():
        tarama_baslat()
        I["durum"].Text = f"Klipler taranıyor · {TARAMA['sira'].qsize() + TARAMA['isci']} kare kaldı"
        dinlen(0.2)
    return klipler, True


def _tarama_bilgi(it):
    kayit = TARAMA["liste"].get(klip_kimlik(it))
    kare = TARAMA["kare"].get(kayit["anahtar"]) if kayit else None
    return (kayit["k"], kare.get("cihaz") or "", kare["imza"]) if kayit and kayit["k"] is not None and kare and kare.get("imza") else None


def kurulum_gruplari(klipler):
    """Taranmış klipleri kuruluma göre gruplar: aynı kamera profili, aynı gövde (biliniyorsa) ve yakın imza.
    ([[kimlik, …]] en az 2 klipli gruplar, {kimlik: grup no}, temsilciler) döner; temsilci grubun ortasına en yakın klip."""
    B = {klip_kimlik(it): b for it in klipler for b in (_tarama_bilgi(it),) if b}
    G = []
    for kid, (k, cihaz, imza_) in B.items():
        for gr in G:
            k0, c0, i0 = B[gr[0]]
            if k0 == k and (not c0 or not cihaz or c0 == cihaz) and ayni_kurulum(i0, imza_):
                gr.append(kid)
                break
        else:
            G.append([kid])
    G = [gr for gr in G if len(gr) > 1]
    temsilci = {min(gr, key=lambda x: sum(imza_farki(B[x][2], B[y][2]) for y in gr[:60])) for gr in G}
    return G, {kid: gi for gi, gr in enumerate(G) for kid in gr}, temsilci


def tarama_ozeti(klipler, gruplar, temsilci):
    ad = {klip_kimlik(it): klip_adi(it) for it in klipler}
    S = [f"Ön tarama: {sum(1 for it in klipler if _tarama_bilgi(it))}/{len(klipler)} klibin karesi okundu, {len(gruplar)} kurulum grubu bulundu (aynı kamera, kadraj ve ışık)."]
    for i, gr in enumerate(gruplar):
        t = next((x for x in gr if x in temsilci), gr[0])
        S.append(f"  Grup {i + 1} · {len(gr)} klip · temsilci {ad.get(t, '?')}: " + ", ".join(ad.get(x, "?") for x in gr[:8]) + (" …" if len(gr) > 8 else ""))
    return "\n".join(S)


def sahne_cezasi(m):
    """Kişiden bağımsız teknik puan: ten sayılmaz (aynı kurulumda oturan kişi değişir, sahne değişmez)."""
    return GZ.ceza(dict(m, ten=None))


FON_ESIK = 6 / 1023.0  # bundan küçük arka plan farkı eşitlenmez
FON_SINIR = 0.75  # üyeye en çok kaç durak pozlama eklenir (kamera irisi/ND oynamışsa); fazlası kurulum farkıdır, dokunulmaz


def fon_parlakligi(kare):
    """Karenin kenar hücrelerinin ortalama parlaklığı (0–1): aynı kurulumda arka planı anlatır, oturan kişiden etkilenmez."""
    H = kurulum_imzasi(kare)
    return sum(H[i][0] for i in KENAR_HUCRE) / len(KENAR_HUCRE)


def _poz_ekle(S, v, ekran):
    """Dengeye v durak pozlama ekler: log klipte Offset (durak başına 0.0733), Rec.709'da Gamma."""
    S2 = copy.deepcopy(S)
    if ekran:
        S2["gam"] = S.get("gam", 1.0) * 2.0 ** -v
    else:
        S2["poz"] = S.get("poz", 0.0) + 0.0733 * v
    return S2


def fon_esitle(it, k, hedef, kare, m, yuzler):
    """Yapıştırılan üyenin arka plan parlaklığını temsilcininkine çeker. Aynı kurulumda kameranın pozlaması klipten klibe
    oynayabilir; aynı renk yapıştırılınca fark bitmiş karede büyür (15 Aralık, bir deneme projesi: grupta 74 ve 48 kod). Yalnız
    02 DENGE'nin pozlaması değişir, en çok FON_SINIR durak, en çok iki adım. Parade sınırı aşılırsa ya da fark küçülmezse
    eski haline döner. (kare, ölçü, açıklama) döner; dokunulmadıysa açıklama ""."""
    kid, ekran = klip_kimlik(it), k == K_REC709
    S0 = (DURUM.get("adim") or {}).get(kid)
    f0 = fon_parlakligi(kare)
    if not S0 or abs(f0 - hedef) < FON_ESIK:
        return kare, m, ""
    uc_iyi = lambda m_: not m_["uc"] or (m_["uc"][0] * 1023 >= 0.5 and m_["uc"][1] * 1023 <= 1022.5)
    en, yazili = (abs(f0 - hedef), 0.0, S0, kare, m, f0), S0
    v_a, f_a = 0.0, f0
    v = GZ.sinirla((hedef - f0) / max(0.3 * (f0 + hedef) / 2, 0.02), -FON_SINIR, FON_SINIR)  # 1 durak ≈ parlaklığın %30'u
    try:
        for _ in range(2):
            S = _poz_ekle(S0, v, ekran)
            if not _denge_yaz(it, S, ekran):
                break
            yazili = S
            dinlen(0.1)
            kare_, m_ = bitmis_olcu(yuzler)
            f = fon_parlakligi(kare_)
            if uc_iyi(m_) and abs(f - hedef) < en[0]:
                en = (abs(f - hedef), v, S, kare_, m_, f)
            if abs(f - hedef) < FON_ESIK or abs(f - f_a) < 0.002 or (f - f_a) * (v - v_a) <= 0:
                break
            v_a, f_a, v = v, f, GZ.sinirla(v + (hedef - f) * (v - v_a) / (f - f_a), -FON_SINIR, FON_SINIR)
            if abs(v - v_a) < 0.02:
                break
    except Exception:  # kare okunamadı: o ana kadarki en iyi hal kalır
        pass
    _, v, S, kare_, m_, f = en
    if yazili is not S:
        _denge_yaz(it, S, ekran)
        dinlen(0.1)
    if S is S0:
        return kare, m, f"arka plan {f0 * 1023:.0f} kod, grubunki {hedef * 1023:.0f}; pozlama eşitlemesi yaklaştırmadı, dokunulmadı"
    DURUM["adim"][kid] = S
    sinir = " (sınırda)" if abs(abs(v) - FON_SINIR) < 0.01 else ""
    return kare_, m_, f"arka plan {f0 * 1023:.0f} → {f * 1023:.0f} kod (grubunki {hedef * 1023:.0f}), pozlama {v:+.2f} durak{sinir}"


# Öğrenerek toplu renk (17 Aralık, kullanıcı: "öğrense klipleri, direkt yapıştıra gitse… ama bir hata yaptığı zaman onu da sürdürmemesi
# lazım"). Sıfırdan kurulup bitmiş karesinde teknik hata çıkmayan klip ÖRNEK olur. Sonraki klip aynı kamera profilinden ve kaynak
# karesinin imzası yakınsa önce örneğin rengiyle başlar, yalnız küçük düzeltme yapılır (02 pozlaması, ten, parçalı ışık, 11);
# ölçüm geçmezse klip sıfırdan kurulur. Ölçümü geçmeyen klip örnek olmaz, iki kez tutmayan örnek bırakılır, denemelerin yarısından
# çoğu tutmazsa öğrenme o iş için kapanır. Örnekten başlayıp tamamlanan klip örnek olmaz: hata zincirleme taşınmaz.
ORNEK_ESIK = 0.12  # imza_farki: aynı kurulum genelde 0.02–0.07; bundan uzak klip örnekten başlamaz


def ornek_olc(it, yuzler):
    """Sıfırdan kurulan klip örnek olabilir mi: bitmiş karede teknik hata yoksa (GZ.hatalar boş, Parade içeride) {"ceza", "fon"}, varsa None."""
    kare, m = bitmis_olcu(yuzler)
    if [h for h in GZ.hatalar(m) if h[0] != "parade_bosluk"]:
        return None
    return {"ceza": sahne_cezasi(m), "fon": fon_parlakligi(kare)}


def ornek_bul(ornekler, it, k):
    """Aynı kamera profilinde (gövde biliniyorsa aynı gövdede, DJI'da aynı LUT'ta) kaynak karesinin imzası en yakın örnek.
    ORNEK_ESIK'ten uzaksa, klip taranmadıysa ya da örnek iki kez tutmadıysa None."""
    b = _tarama_bilgi(it)
    if not b or not ornekler:
        return None
    dji = dji_lut(it) if k == K_DLOGM else None
    L = [(imza_farki(o["imza"], b[2]), i, o) for i, o in enumerate(ornekler)
         if o["k"] == k and o["red"] < 2 and (not o["cihaz"] or not b[1] or o["cihaz"] == b[1]) and o["dji"] == dji]
    return min(L)[2] if L and min(L)[0] < ORNEK_ESIK else None


def hizli_seviye(it):
    """Hızlı modda klip başına tek iş: 11 PARLAKLIK bu klibin karesine göre ölçülüp Parade 1–1022'ye oturtulur (seviye_sabitle).
    Tutmayan ya da ölçülemeyen klip rengini korur, gözle kontrol listesine yazılır. Tamamsa "", olmazsa nedeni."""
    r_ = seviye_sabitle(it, 3)  # Kullanıcı: Hızlı modda 11 en çok 3 kez ayarlanır
    if r_ and r_[0] == "secilemedi":
        return "oynatma kafasındaki klip doğrulanamadı"
    if r_ and r_[2] and cevrimdisi(r_[2]):
        return "medya çevrimdışı (Media Offline) ya da kare tek renk, ölçülecek görüntü yok"
    durum = r_[0] if r_ else "eski ağaç, ölçülmedi"
    if durum not in ("tam", "kisitli"):
        DURUM.setdefault("hizli_kontrol", {}).setdefault(durum, []).append(klip_adi(it))
    elif r_[2]:  # Kullanıcı: sonda hem grafiğe hem görüntüye bak. Parade 11'de oturdu; sabitleme karesinden görüntü hataları da yazılır (ten, patlak, ezik, gölge rengi)
        try:
            for kod_, _ in GZ.hatalar(olcu_kare(r_[2], yuz_bul(r_[2]))[1]):
                if not kod_.startswith("parade"):
                    DURUM.setdefault("hizli_kontrol", {}).setdefault("görüntü: " + kod_, []).append(klip_adi(it))
        except Exception:
            pass
    return ""


def hizli_denge(tl, it, k, P):
    """Hızlı mod: kamera katmanı yapıştırılmış klibin 02 DENGE'si bu klibin karesine göre kurulur: beyaz dengesi (gri/beyaz yüzeyden,
    yoksa tenden) ve pozlama, kur'daki aynı ölçüm ve aynı fonksiyonlarla (beyaz_dengesi, pozlama_bul). Klip başına iki kare okunur
    (01–04 açık, sonra yalnız 02–03 açık). Ağaç, look, parçalı ışık, inceleme ve gamut ayarı yoktur. Tamamsa "", olmazsa nedeni."""
    kid, ekran = klip_kimlik(it), k == K_REC709
    g = it.GetNodeGraph(1)
    if not gercek(g):
        return ""
    if k == K_DLOGM and not dji_lut(it):
        return "DJI modeline uygun D-Log M → Rec.709 LUT’u bulunamadı"
    n = son_node(g)
    acik = {i: (i != 4 or not ekran) for i in range(1, n + 1)}
    try:
        katman_kapat()
        for i in range(5, n + 1):
            g.SetNodeEnabled(i, False)
        dinlen(0.15)
        ekrani = kare_oku() or thumb_ham(tl)
        for i in (1, 4):
            if acik[i]:
                g.SetNodeEnabled(i, False)
        dinlen(0.15)
        ham = (kare_oku(gurultu=True) or thumb_ham(tl)) if acik[1] or acik[4] else ekrani
    finally:
        katman_ac()
        for i, a in acik.items():
            g.SetNodeEnabled(i, a)
        onuncu_node(g, P)
    if not ekrani or not ham or len(ham[2]) != len(ekrani[2]):
        return "kare okunamadı"
    if cevrimdisi(ham):
        return "medya çevrimdışı (Media Offline) ya da kare tek renk, ölçülecek görüntü yok"
    if klip_kimlik(tl.GetCurrentVideoItem()) != kid:
        return "oynatma kafasındaki klip doğrulanamadı"
    yuzler = yuz_bul(ekrani)
    cevir = None if ekran else giris_fn(k)
    yer_s, yer_y = _noktalar(ham, yuzler, 1500)
    sahne, yuz = _pikseller(ham, yer_s), _pikseller(ham, yer_y)[:700]
    if not ten_olc(_benzet(yuz, NOTR_CDL, cevir)):
        yuz = []
    wb, notr_var = beyaz_dengesi(sahne, yuz, cevir, ekran)
    S = pozlama_bul(sahne, yuz, wb, cevir, ekran)
    zevk = RF.tercih_ayar(tercih_oku())
    if zevk:
        S = GZ.denge_ekle(S, zevk, ekran)
    S = ders_uygula(S, k, ekran)
    if not _denge_yaz(it, S, ekran):
        return "02 DENGE yazılamadı"
    DURUM.setdefault("ilk_S", {})[kid] = dict(S)
    DURUM.setdefault("adim", {})[kid] = {"wb": S["wb"], "poz": S["poz"], "kon": S.get("kon", 1.0), "gam": S.get("gam", 1.0), "sat": S.get("sat", 1.0),
                                         "ys": 0, "yi": 0, "lut": True, "look": True}
    DURUM.setdefault("bu_oturum", {})[kid] = zevk
    DURUM.setdefault("hizli_wb", {})[kid] = (bool(notr_var), [round(v, 3) for v in S["wb"]], round(S["poz"] / 0.0733, 2))
    return ""


def hizli_katman(tl, it, iskelet, k=None, P=None):
    """Hızlı mod, kamera katmanı yapıştırılmış klip: ağaç, kamera dönüşümü ve look kamera katmanınınki kalır (02 DENGE nötr);
    klibin kendi dengesi, parçalı ışık ve inceleme turları yapılmaz, yalnız 11 PARLAKLIK ölçülür."""
    disk = medya_diski_yok(it)
    if disk:
        return f"medya çevrimdışı ({disk} bağlı değil)"
    oynatma_klibe(tl, it)
    if klip_kimlik(tl.GetCurrentVideoItem()) != klip_kimlik(it):
        return "oynatma kafasındaki klip doğrulanamadı"
    DURUM["arac"][klip_kimlik(it)] = dict(iskelet)
    if k is not None:  # Kullanıcı: Hızlı modda da beyaz dengesi (ve pozlama) bu klibin karesine göre
        hata = hizli_denge(tl, it, k, P)
        if hata:
            return hata
    return hizli_seviye(it)


def vaka_yaz(kayit):
    """Yerel yapay zekâ için vaka arşivi (bilgi/vakalar/AAAA-AA.jsonl, biçim bilgi/vakalar/SEMA.md): bir satır JSON eklenir.
    Görüntü yazılmaz, yalnız ölçüm ve sayılar. Klasör yoksa ya da yazılamazsa sessizce False."""
    try:
        d = os.path.join(KIT, "bilgi", "vakalar")
        if not os.path.isdir(d):
            return False
        an = datetime.datetime.now().astimezone()
        kayit = dict({"id": an.strftime("%Y-%m-%dT%H:%M:%S") + "-" + str(kayit.get("tur", "vaka")), "zaman": an.isoformat(timespec="seconds"),
                      "kim": "panel", "model": None, "tepki": "yok", "kapsam": "musteri", "ogretilebilir": "evet"}, **kayit)
        with open(os.path.join(d, an.strftime("%Y-%m") + ".jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(kayit, ensure_ascii=False) + "\n")
        return True
    except Exception:
        return False


# ------------------------------------------------------------------ Öğren (18 Aralık)
# Kullanıcı: "yaptı klibi diyelim, ben de sonra onun algılayamadığını düzenlediğim zaman onu öğrenip neyi yanlış eksik gördüğünü anlar…
# hem klibi öğrenme olsun hem de timelineyi en sonda öğrensin"; "karışık node açabilirim… hem teknikte ne yapmışım hem de görüntüde
# ne yapmışım onu anlasın". Panel bir klibe renk yazınca (cdl_yaz) klip işaretlenir; düğme işi bitince timeline .drt olarak dışa
# aktarılır, panelin bıraktığı node'lar ve klibin son ölçülen karesi saklanır (projeler/ogren/<proje>/<timeline>.json). Öğren şimdiki
# hali bununla karşılaştırır: node node fark (adsız, karışık node'lar dahil) ve aynı karede görüntü farkı. Dersler proje başına
# (projeler/ogren/<proje>/dersler.json), klip başına son düzeltme; aynı kamerada en az 3 klip aynı yöne düzeltilince sonraki
# kurulumlarda 02 DENGE'ye yarım ölçüde eklenir (ders_uygula). Öğren Resolve'a renk yazmaz: dışa aktarır, kare okur, oynatma
# kafasını gezdirip sonda yerine koyar. Her düzeltme bilgi/vakalar'a "duzeltti" vakası olarak yazılır (yerel yapay zekâ için).
OGREN = os.path.join(HAFIZA, "ogren")
OGREN_BEKLEYEN = {}  # timeline kimliği → (timeline, {klip kimliği: (klip, ilk işaret zamanı)})


def ogren_isaretle(item):
    """Panel bu klibe renk yazdı: düğme işi bitince panelin bıraktığı hal kaydedilir (ogren_kaydet)."""
    try:
        _, tl = ctx()
        if tl and item:
            OGREN_BEKLEYEN.setdefault(str(tl.GetUniqueId()), (tl, {}))[1].setdefault(klip_kimlik(item), (item, time.time()))
    except Exception:
        pass


def ogren_olcu_tut(kare, ten):
    """Panelin ölçtüğü her bitmiş kare: oynatma kafasındaki klibin son ölçüsü ve karenin yeri (Öğren aynı kareye bakar)."""
    if DURUM.get("ogren_okuyor"):
        return
    try:
        _, tl = ctx()
        it = tl.GetCurrentVideoItem() if tl else None
        if it:
            DURUM.setdefault("ogren_olcu", {})[klip_kimlik(it)] = (OG.olc(kare, ten), tl.GetCurrentTimecode(), time.time())
    except Exception:
        pass


def ogren_durum(m):
    I["durum"].Text = m
    nabiz()


def ogren_klasoru():
    proj, _ = ctx()
    return os.path.join(OGREN, guvenli(proj.GetName() if proj else "proje"))


def ogren_hal_yolu(tl):
    return os.path.join(ogren_klasoru(), guvenli(tl.GetName()) + "_" + hashlib.sha1(str(tl.GetUniqueId()).encode()).hexdigest()[:8] + ".json")


def ogren_json(yol, bos):
    try:
        with open(yol, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return bos


def ogren_json_yaz(yol, veri):
    try:
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        with open(yol + ".yeni", "w", encoding="utf-8") as fh:
            json.dump(veri, fh, ensure_ascii=False)
        os.replace(yol + ".yeni", yol)
        return True
    except OSError:
        return False


def ogren_anahtar(it, kanal=None):
    """kanal|başlangıç|ad (.drt'deki anahtarla aynı). Kanal verilmezse Resolve'a sorulur, bilinmezse 0."""
    if kanal is None:
        try:
            kanal = int(it.GetTrackTypeAndIndex()[1])
        except Exception:
            kanal = 0
    return f"{kanal}|{int(it.GetStart() or 0)}|{it.GetName() or ''}"


def ogren_bul(S, it, kanal=None):
    """S içinde bu klibin anahtarı: önce tam (kanal dahil), olmazsa başlangıç ve adla, tek eşleşme varsa."""
    a = ogren_anahtar(it, kanal)
    if a in S:
        return a
    son = a.split("|", 1)[1]
    L = [k for k in S if k.split("|", 1)[1] == son]
    return L[0] if len(L) == 1 else None


def ogren_drt(tl, klipler):
    """{klip kimliği: node listesi}: timeline .drt olarak dışa aktarılır, istenen kliplerin etkin renk sürümü okunur.
    klipler: [(klip, kanal ya da None)]. Olmazsa {}."""
    if not tl or not klipler or not X.var():
        return {}
    d = tempfile.mkdtemp(prefix="claude_renk_ogren_")
    try:
        yol = os.path.join(d, "timeline.drt")
        nabiz()
        if not tl.Export(yol, resolve.EXPORT_DRT) or not os.path.exists(yol):
            return {}
        nabiz()
        H = {f"{a[0]}|{a[1]}|{a[2]}": b for a, b in OG.drt_renkleri(yol).items()}
        N = {}
        for it, kanal in klipler:
            a = ogren_bul(H, it, kanal)
            if a:
                try:
                    N[klip_kimlik(it)] = OG.dugumler(H[a])
                except Exception:
                    pass
            nabiz()
        return N
    except Exception:
        return {}
    finally:
        shutil.rmtree(d, ignore_errors=True)


OGREN_BEKLE = 8.0  # kısa işten sonra panelin hali bu kadar boş kalınca saklanır (canlı güncellemede her yazımda .drt alınmasın)


def ogren_kaydet(sure=0.0, hemen=False, canli=False):
    """Düğme işi bitti: panelin renk yazdığı kliplerin son hali (node'lar, son ölçülen kare ve yeri) Öğren için saklanır. Toplu iş
    sürerken saklanmaz (iş bitince saklanır). 5 sn'den kısa işlerde (canlı güncelleme, art arda basış) .drt hemen alınmaz:
    zamanlayıcı panel OGREN_BEKLE sn boş kalınca alır (ogren_zamanla)."""
    if not OGREN_BEKLEYEN or DURUM.get("toplu_is"):
        return
    if not hemen and sure < 5.0:
        DURUM["ogren_bekle_t"] = time.time()
        if not canli:
            DURUM["ogren_vaka"] = True  # bekleyen hal panelin gerçek işinden: saklanınca vaka da yazılır
        return
    vaka_ = DURUM.pop("ogren_vaka", False) or not canli
    B = list(OGREN_BEKLEYEN.values())
    OGREN_BEKLEYEN.clear()
    for tl, klipler in B:
        try:
            N = ogren_drt(tl, [(it, None) for it, _ in klipler.values()])
            if not N:
                continue
            yol = ogren_hal_yolu(tl)
            S = ogren_json(yol, {"surum": 1, "klipler": {}})
            S["timeline"] = tl.GetName()
            for kid, (it, t0) in klipler.items():
                if kid not in N:
                    continue
                o = DURUM.get("ogren_olcu", {}).get(kid)
                o = o if o and o[2] >= t0 - 1.0 else None  # bu işten önceki ölçü panelin son halini göstermez
                k_ = kamera_tahmin(it)[0]
                S["klipler"][ogren_anahtar(it)] = {"ad": klip_adi(it), "kamera": KAMERALAR[k_] if k_ is not None else None,
                                                   "zaman": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                                                   "dugum": N[kid], "imza": OG.imza(N[kid]), "olcu": o[0] if o else None, "tc": o[1] if o else None,
                                                   "kimlik": kaynak_kimlik(it)}
            ogren_json_yaz(yol, S)
            if vaka_:
                panel_vakasi(tl, S, klipler)
        except Exception:
            pass


def panel_vakasi(tl, S, klipler):
    """Panelin bu işte bıraktığı her klip vaka arşivine (yerel yapay zekâ için): 02 DENGE ayarı, node'lar, görüntü ölçüsü ve
    grafiğin (Parade) şekli. Aynı hal ikinci kez yazılmaz."""
    proj, _ = ctx()
    for kid, (it, _) in klipler.items():
        k = S["klipler"].get(ogren_anahtar(it))
        if not k or k.get("vaka") == k.get("imza"):
            continue
        A_ = (DURUM.get("adim") or {}).get(kid) or {}
        vaka_yaz({"proje": proj.GetName() if proj else None, "tur": "panel_uygulama", "kim": "panel",
                  "girdi": {"timeline": tl.GetName(), "klip": k.get("ad"), "kamera": k.get("kamera")},
                  "cikti": {"denge": {a: A_[a] for a in ("wb", "poz", "kon", "gam", "sat") if a in A_},
                            "node": [n_["ad"] or f"adsız {n_['sira']}" for n_ in k.get("dugum", [])], "olcu": k.get("olcu")}})
        k["vaka"] = k.get("imza")
    ogren_json_yaz(ogren_hal_yolu(tl), S)


def ogren_zamanla():
    """Zamanlayıcıdan: kısa işlerden kalan bekleyen hal, panel OGREN_BEKLE sn boş kaldıysa saklanır."""
    if OGREN_BEKLEYEN and time.time() - DURUM.get("ogren_bekle_t", 0.0) >= OGREN_BEKLE:
        try:
            ogren_kaydet(hemen=True, canli=True)
        except Exception:
            pass


def ogren_gorsel(tl, it, tc=None):
    """Klibin şimdiki görüntü ölçüsü, panelin ölçtüğü karede (o kare bu klipteyse) ya da klibin ortasında. Olmazsa None."""
    try:
        if tc:
            tl.SetCurrentTimecode(tc)
            dinlen(0.3)
        if not tc or klip_kimlik(tl.GetCurrentVideoItem()) != klip_kimlik(it):
            oynatma_klibe(tl, it)
        if klip_kimlik(tl.GetCurrentVideoItem()) != klip_kimlik(it):
            return None
        kare = kare_oku(uclar=True, tum=True)
        if not kare:
            return None
        _, yuz = _noktalar(kare, yuz_bul(kare))
        return OG.olc(kare, ten_olc(_pikseller(kare, yuz)))
    except Exception:
        return None


def ogren_bir(tl, S, a, dugum, sonra):
    """Bir klibin düzeltmesi öğrenilir: (ders cümleleri, None) ya da öğrenecek bir şey yoksa (None, neden). S yerinde güncellenir."""
    k = S["klipler"][a]
    im = OG.imza(dugum)
    if im == k.get("imza"):
        return None, "panelin bıraktığı gibi duruyor"
    if im == k.get("ogrenilen"):
        return None, "bu düzeltme zaten öğrenildi"
    teknik = OG.fark(k["dugum"], dugum)
    gorsel = OG.gorsel_fark(k.get("olcu"), sonra)
    C = OG.ders_cumleleri(teknik, gorsel)
    try:  # Kullanıcı (19 Aralık): kopya değil mantık; panel neyi yanlış anladı, grafikte ve görüntüde ne değişti ("ha bu yüzdenmiş")
        nd = DR.neden_cikar(teknik, gorsel, k.get("olcu"), sonra)
    except Exception:
        nd = None
    if nd:
        C = ["neden: " + s_ for s_ in nd["neden"][:3]] + (["grafikte: " + "; ".join(nd["grafik"])] if nd["grafik"] else []) + C
    OG.ders_ekle(os.path.join(ogren_klasoru(), "dersler.json"), a, k.get("kamera"), gorsel, teknik, im, k.get("ad"), neden=nd, kimlik=k.get("kimlik"))
    k["ogrenilen"] = im
    DURUM["ders_isik"] = {}
    proj, _ = ctx()
    vaka_yaz({"proje": proj.GetName() if proj else None, "tur": "kullanici_duzeltmesi", "kim": "kullanici", "tepki": "duzeltti",
              "girdi": {"timeline": tl.GetName(), "klip": k.get("ad"), "kamera": k.get("kamera"), "panel_olcu": k.get("olcu"),
                        "panel_zaman": k.get("zaman")},
              "cikti": {"kullanici_olcu": sonra, "gorsel_fark": gorsel, "ders": C, "neden": nd,
                        "eklenen": teknik["eklenen"], "silinen": [e["node"] for e in teknik["silinen"]],
                        "degisen": [{"node": e["node"], "param": e["param"][:12], "fx": e["fx"]} for e in teknik["degisen"]]}})
    return C, None


def ogren_klip(ev=None):
    """Öğren: seçili klipte panelin bıraktığı hal ile şimdiki (elle düzeltilmiş) hal karşılaştırılır, ders çıkarılır."""
    _, tl, it = secili()
    if not it:
        return
    if any(klip_kimlik(it) in kl_ for _, kl_ in OGREN_BEKLEYEN.values()):  # panel bu klibe az önce yazdı: önce onun hali saklanır
        ogren_kaydet(hemen=True, canli=True)
    yol = ogren_hal_yolu(tl)
    S = ogren_json(yol, {"klipler": {}})
    a = ogren_bul(S.get("klipler", {}), it)
    if not a:
        log("Öğren: bu klipte panelin bıraktığı hal kayıtlı değil. Önce panel bu klibe renk yapsın, sonra elle düzelt ve Öğren'e bas.")
        return
    ogren_durum("Öğren: klibin şimdiki node'ları okunuyor…")
    N = ogren_drt(tl, [(it, None)])
    kid = klip_kimlik(it)
    if kid not in N:
        log("Öğren: klibin şimdiki node'ları okunamadı (timeline dışa aktarılamadı).")
        return
    tc0 = tl.GetCurrentTimecode()
    DURUM["ogren_okuyor"] = True
    try:
        sonra = ogren_gorsel(tl, it, S["klipler"][a].get("tc"))
    finally:
        DURUM["ogren_okuyor"] = False
        tl.SetCurrentTimecode(tc0)
    C, neden = ogren_bir(tl, S, a, N[kid], sonra)
    if C is None:
        log(f"Öğren · {klip_adi(it)}: {neden}, öğrenecek bir şey yok.")
        return
    ogren_json_yaz(yol, S)
    log(f"Öğren · {klip_adi(it)}: " + ("; ".join(C) if C else "node'lar değişmiş ama ölçülen bir görüntü farkı yok") + "."
        + ("" if sonra else " (Görüntü ölçülemedi: oynatma kafası bu klibe doğrulanamadı; yalnız node'lar karşılaştırıldı.)"))
    kam = S["klipler"][a].get("kamera")
    A = OG.ders_ayari(OG.ders_oku(os.path.join(ogren_klasoru(), "dersler.json")), kam)
    if A:
        log(f"  Bu projede {kam} kliplerine bundan sonra eklenecek: {OG.ayar_yaz(A)}.")
    if (((OG.ders_oku(os.path.join(ogren_klasoru(), "dersler.json")).get("klip") or {}).get(a) or {}).get("neden") or {}).get("yon"):
        log("  Bu dersi aynı klibe tam, benzer kliplere %70 güçle uygulayacağım; uygulayınca görüntüde ve grafikte doğrulayıp tutmazsa geri alırım "
            "(kapatmak: Gelişmiş › Öğrendiklerimi uygula).")


def ogren_tara(tl, sadece=None, sessiz=False):
    """Panelin daha önce renk yaptığı kliplerde kullanıcının elle düzeltmeleri bulunur, görüntüsüne ve grafiğine bakılıp öğrenilir.
    sadece: yalnız bu klip kimlikleri. Kayıt yoksa ya da timeline okunamazsa None; yoksa (öğrenilen, satırlar, kayıtlı klip, durduruldu).
    Kayıtlı klip yoksa .drt alınmaz."""
    yol = ogren_hal_yolu(tl)
    S = ogren_json(yol, {"klipler": {}})
    if not S.get("klipler"):
        return None
    # panelin son yazdığı hali henüz saklanmamış klip atlanır: elindeki kayıt eski, şimdiki hal panelin kendisi
    L, bek = [], {kid for _, kl_ in OGREN_BEKLEYEN.values() for kid in kl_}
    for i in range(1, int(tl.GetTrackCount("video") or 0) + 1):
        for it in tl.GetItemListInTrack("video", i) or []:
            if (sadece is not None and klip_kimlik(it) not in sadece) or klip_kimlik(it) in bek:
                continue
            a = ogren_bul(S["klipler"], it, i)
            if a:
                L.append((it, i, a))
    if not L:
        return None
    ogren_durum(f"Öğren: {len(L)} klibin şimdiki node'ları okunuyor…")
    N = ogren_drt(tl, [(it, i) for it, i, _ in L])
    if not N:
        return None
    # tek node'a inmiş klip sıfırlanmıştır (Reset Grades), düzeltme değil: ondan ders çıkmaz
    D = [(it, a) for it, _, a in L if klip_kimlik(it) in N and len(N[klip_kimlik(it)]) > 1
         and OG.imza(N[klip_kimlik(it)]) not in (S["klipler"][a].get("imza"), S["klipler"][a].get("ogrenilen"))]
    if not D:
        return 0, [], len(L), False
    if not sessiz:
        log(f"Timeline'dan öğren: {len(L)} klibin {len(D)} tanesinde senin düzeltmen var, her birinin görüntüsüne ve grafiğine bakıyorum…")
    tc0, satir, n, dur = tl.GetCurrentTimecode(), [], 0, False
    DURUM["ogren_okuyor"] = True
    try:
        for it, a in D:
            if durdurma_istendi():
                dur = True
                break
            ogren_durum(f"Öğren: {n + 1}/{len(D)} · {klip_adi(it)}")
            sonra = ogren_gorsel(tl, it, S["klipler"][a].get("tc"))
            C, _ = ogren_bir(tl, S, a, N[klip_kimlik(it)], sonra)
            n += 1
            if C is not None and len(satir) < 25:
                satir.append(f"  {klip_adi(it)}: " + ("; ".join(C[:4]) if C else "node'lar değişmiş, görünür fark ölçülmedi"))
    finally:
        DURUM["ogren_okuyor"] = False
        tl.SetCurrentTimecode(tc0)
        ogren_json_yaz(yol, S)
    return n, satir, len(L), dur


def ogren_once(tl=None, sadece=None):
    """Panel renk yazmadan önce (Tüm kliplere uygula, Rengi oluştur): daha önce yaptığı kliplerde kullanıcının elle düzeltmesi varsa
    üstüne yazılıp kaybolmadan önce öğrenilir. Kayıtlı klip yoksa ya da klibi panel az önce yazdıysa (canlı modda art arda basış)
    .drt alınmaz, hiçbir şey yapmaz; öğrendiği varsa günlüğe yazar."""
    try:
        if tl is None:
            _, tl = ctx()
        if not tl or not X.var():
            return
        r = ogren_tara(tl, sadece, sessiz=True)
        if r and r[0]:
            log(f"Öğren: önceki renkten sonra elle düzelttiğin {r[0]} klibe baktım, öğrendim; şimdi üstüne yeniden kuruyorum."
                + ("\n" + "\n".join(r[1][:5]) if r[1] else ""))
        if r and r[3]:
            durdurma_temizle()
    except Exception:
        pass


def ogren_timeline(ev=None):
    """Timeline'dan öğren: panelin yaptığı bütün kliplerde kullanıcının düzeltmeleri bulunur, görüntüsüne ve grafiğine bakılıp öğrenilir."""
    _, tl = ctx()
    if not tl:
        log("Açık timeline yok.")
        return
    ogren_kaydet(hemen=True, canli=True)
    r = ogren_tara(tl)
    if r is None:
        log("Timeline'dan öğren: bu timeline'da panelin yaptığı bir iş kayıtlı değil ya da timeline dışa aktarılamadı.")
        return
    n, satir, toplam, dur = r
    if dur:
        durdurma_temizle()
        log(f"Durduruldu: {n} klip öğrenildi.")
    if not n:
        log(f"Timeline'dan öğren: {toplam} klipte panelin bıraktığından farklı yeni bir şey yok.")
        return
    if satir:
        log("\n".join(satir) + (f"\n  … ve {n - len(satir)} klip daha" if n > len(satir) else ""))
    Dr = OG.ders_oku(os.path.join(ogren_klasoru(), "dersler.json"))
    ozet = OG.ders_ozeti(Dr) + DR.yanilgi_ozeti(Dr)
    if ozet:
        log("Bu projede öğrendiklerim:\n" + "\n".join("  " + s_ for s_ in ozet))
    for kam in sorted({k.get("kamera") for k in Dr.get("klip", {}).values() if k.get("kamera")}):
        A = ders_ayari_k(KAMERALAR.index(kam)) if kam in KAMERALAR else OG.ders_ayari(Dr, kam)
        if A:
            log(f"  Bundan sonra {kam} kliplerine eklenecek: {OG.ayar_yaz(A)}.")


def ders_acik():
    """Öğrendiklerimi uygula kutusu (Gelişmiş) açık mı; kapalıysa ya da DURUM["ders_uygula"] False ise hiçbir ders (kamera, aynı klip, benzer klip) uygulanmaz."""
    try:
        return bool(DURUM.get("ders_uygula", True)) and bool(I["ders"].Checked)
    except Exception:
        return bool(DURUM.get("ders_uygula", True))


def kaynak_kimlik(it):
    """Klibin kaynağı: [dosya yolu, kaynakta başlangıç karesi]. Timeline kopyasında da aynı kalır (aynı klip tanınsın). Okunamazsa None."""
    try:
        mpi = it.GetMediaPoolItem()
        dosya = mpi.GetClipProperty("File Path") if mpi else ""
        return [dosya, int(it.GetLeftOffset() or 0)] if dosya else None
    except Exception:
        return None


def ders_bul(item, k, kare, m):
    """Bu klibe özel ders (DR.ders_ara): aynı klibin kendi düzeltmesi, yoksa aynı kamerada benzer durum. kare, m: panelin şimdiki sonucu. Yoksa None."""
    D = OG.ders_oku(os.path.join(ogren_klasoru(), "dersler.json"))
    if not (D.get("klip") or {}):
        return None
    simdi = OG.olc(kare, m.get("ten"))
    dk = DR.ders_ara(D, KAMERALAR[k] if k is not None else None, kaynak_kimlik(item), simdi, (DURUM.get("ders_kamera") or {}).get(klip_kimlik(item)) or {})
    if dk:
        dk["simdi"] = simdi
    return dk


def ders_denetle(dk, kare0, m0, kare1, m1):
    """Uygulanan dersin sonucu görüntü ve grafikle denetlenir (DR.denetle): (kabul, açıklama)."""
    return DR.denetle(dk, OG.olc(kare0, m0.get("ten")), OG.olc(kare1, m1.get("ten")), [h[0] for h in GZ.hatalar(m0)], [h[0] for h in GZ.hatalar(m1)])


def ders_bildir(dk, kabul, aciklama, item, k):
    """Hangi dersi neden uyguladığı (ya da uygulamadığı) günlüğe ve vaka arşivine yazılır."""
    log(DR.ders_yaz(dk, kabul, aciklama))
    try:
        proj, _ = ctx()
        vaka_yaz({"proje": proj.GetName() if proj else None, "tur": "ders_uygulama", "kim": "panel",
                  "girdi": {"klip": klip_adi(item), "kamera": KAMERALAR[k] if k is not None else None, "kaynak": dk["kaynak"], "mesafe": dk.get("mesafe")},
                  "cikti": {"ayar": dk["A"], "kabul": bool(kabul), "aciklama": aciklama, "dersler": dk["dersler"]}})
    except Exception:
        pass


def ders_ayari_k(k):
    """k kamerası için öğrenilen ayar: önce bu projenin dersleri (en az 3 klip, yarım ölçü); bu projede yoksa bütün öteki projelerin
    dersleri (en az 6 klip, çeyrek ölçü: projeden projeye look değişir). Ders yoksa, kapalıysa ya da okunamazsa {}."""
    if k is None or not ders_acik():
        return {}
    try:
        kendi = os.path.join(ogren_klasoru(), "dersler.json")
        A = OG.ders_ayari(OG.ders_oku(kendi), KAMERALAR[k])
        if not A:
            G = OG.ders_birlestir([OG.ders_oku(p_) for p_ in sorted(glob.glob(os.path.join(OGREN, "*", "dersler.json")))
                                   if os.path.abspath(p_) != os.path.abspath(kendi)])
            A = OG.ders_ayari(G, KAMERALAR[k], en_az=6, yarim=0.25)
        return A
    except Exception:
        return {}


def ders_isik(item=None):
    """Oynatma kafasındaki (ya da verilen) klibin kamerası için öğrenilen ışık kayması (durak). isik_hedefi'nin hedef bandı bu kadar
    kayar; kurulumun ilk pozlaması da aynı dersle başlar (ders_uygula). Ders yoksa 0."""
    if not ders_acik():
        return 0.0
    try:
        if item is None:
            _, tl = ctx()
            item = tl.GetCurrentVideoItem() if tl else None
        if not item:
            return 0.0
        C, kid = DURUM.setdefault("ders_isik", {}), klip_kimlik(item)
        if kid not in C:
            C[kid] = OG.isik_kaydir(ders_ayari_k(kamera_tahmin(item)[0]))
        return C[kid]
    except Exception:
        return 0.0


def ders_uygula(S, k, ekran):
    """Bu projede kullanıcının aynı kameradaki elle düzeltmelerinden öğrenilen ölçülü ayar 02 DENGE'ye eklenir (OG.ders_ayari: en az
    3 klip aynı yönde, ortalamanın yarısı, her biri ±0.6; kontrast, doygunluk ve ısı yalnız kullanıcının o türe dokunduğu kliplerden).
    DURUM["ders_uygula"] False ise eklenmez."""
    A = ders_ayari_k(k)
    if not A:
        return S
    B = DURUM.setdefault("ders_bildirildi", {})
    if B.get(KAMERALAR[k]) != A:
        B[KAMERALAR[k]] = A
        log(f"Öğrendiklerim ({KAMERALAR[k]}, senin düzeltmelerinden): {OG.ayar_yaz(A)} ekleniyor.")
    return GZ.denge_ekle(S, A, ekran)


def grup_yapistir(tl, kaynak, it, k, P, ref, hizli=False, benzer=False):
    """Aynı kurulumun klibine temsilcinin rengi aynen yapıştırılır (elle 'rengi kopyala' gibi); yalnız parçalı dal bu klibin
    kendi yüzüne göre yeniden kurulur. Tamamsa "", olmazsa nedeni döner: çağıran klibi tek başına kurar.
    hizli: parçalı dal kaldırılır, yalnız 11 PARLAKLIK ölçülür. benzer: kaynak aynı kurulum değil, ölçümü geçmiş benzer bir klip
    (örnek); 02 pozlaması, ten ve 11 bu klibe göre yeniden ölçülür (otomatik_duzelt), sonuç teknik hata vermemeli."""
    kid, kit = klip_kimlik(it), kaynak["it"]
    kkid = klip_kimlik(kit)
    g0 = kit.GetNodeGraph(1)
    try:
        if not claude_agaci(g0) or not kit.CopyGrades([it]):
            return "renk yapıştırılamadı"
        if not KT.kopya_uye(kit, it):  # Grup tarzı: ortak look renk grubundadır, CopyGrades grubu taşımaz
            return "renk grubuna atanamadı"
    except Exception:
        return "renk yapıştırılamadı"
    oynatma_klibe(tl, it)
    if klip_kimlik(tl.GetCurrentVideoItem()) != kid:
        return "oynatma kafasındaki klip doğrulanamadı"
    g = it.GetNodeGraph(1)
    if not claude_agaci(g) or g.GetNumNodes() != g0.GetNumNodes():
        return "yapıştırılan renk doğrulanamadı"
    unut(it)
    DURUM.get("sabit", {}).pop(kid, None)  # temsilcinin 11'i onun karesine göre: bu klipte yeniden oturtulur
    for ad_ in ("arac", "lut_imza", "nr", "adim"):  # panelin kayıtları da temsilcininkiyle aynı olsun
        if kkid in DURUM.get(ad_, {}):
            DURUM[ad_][kid] = copy.deepcopy(DURUM[ad_][kkid])
    DURUM["drt"][(kid, k)] = copy.deepcopy(DURUM["drt"].get((kkid, k)))
    for ad_ in ("kisi", "gezinti"):
        DURUM.get(ad_, {}).pop(kid, None)
    kayit = kur_oku(kit)
    if kayit:
        kur_yaz(it, copy.deepcopy(kayit))
    if hizli:  # temsilcinin yüzüne göre kurulmuş parçalı dal bu klipte yanlış yere düşer: kaldırılır, yalnız 11 ölçülür
        if dal_nodelari(g) and not dal_kur(it, None):
            return "temsilcinin parçalı node'ları kaldırılamadı"
        DURUM.get("sabit", {}).pop(kid, None)
        return hizli_seviye(it)
    kare = kare_oku() or thumb_ham(tl)
    if not kare:
        return "kare okunamadı"
    yuzler = yuz_bul(kare)
    if yuzler and not ten_olc(_pikseller(kare, _noktalar(kare, yuzler)[1])):
        yuzler = []
    if benzer:  # örnek başka çekimden: ışık ve ten bu klibin yüzüne ya da orta tonuna göre yeniden ölçülür
        if dal_nodelari(g) and not dal_kur(it, None):
            return "örneğin parçalı node'ları kaldırılamadı"
        DURUM.get("sabit", {}).pop(kid, None)
        if not otomatik_duzelt(it, sessiz=True, E=kaynak.get("E"), P=P, k=k, yuzler=yuzler, ref=ref, poz=DURUM.get("adim", {}).get(kid)):
            return "küçük düzeltme yazılamadı"
    if P.get("parcali", 1):
        plan, neden = parcali_isik(it, yuzler, kaynak.get("A") or {}, ref=ref)
        kaynak.setdefault("not", []).append(f"{klip_adi(it)} · {len(yuzler)} yüz · parçalı " + ("kuruldu: " + neden if plan else "yok: " + neden))
    elif dal_nodelari(g):
        dal_kur(it, None)
    dinlen(0.1)
    kare, m = _bitmis(it, yuzler) if benzer else bitmis_olcu(yuzler)
    if not benzer and kaynak.get("fon") is not None and P.get("fon_esitle", 1):
        kare, m, not_ = fon_esitle(it, k, kaynak["fon"], kare, m, yuzler)
        if not_:
            kaynak.setdefault("not", []).append(f"{klip_adi(it)} · {not_}")
    if not benzer:  # Kullanıcı (18 Aralık): son bakış grafiğe; Parade bu klipte 1–1022'ye oturmadan sonraki klibe geçilmez
        r_ = seviye_sabitle(it)
        if r_ and r_[2]:
            kare, m = olcu_kare(r_[2], yuzler)
    if m["uc"] and (m["uc"][0] * 1023 < 0.5 or m["uc"][1] * 1023 > 1022.5):
        return "yapıştırılan renk bu klipte Parade sınırını aştı"
    if benzer and [h for h in GZ.hatalar(m) if h[0] != "parade_bosluk"]:
        return "ölçüm geçmedi (" + "; ".join([h[1] for h in GZ.hatalar(m) if h[0] != "parade_bosluk"][:2]) + ")"
    if sahne_cezasi(m) > kaynak["ceza"] + 0.5:
        return "örneğinden kötü çıktı" if benzer else "klip grubundan farklı çıktı"
    return ""


# Genelden özele: önce envanter (hangi kameradan ne kadar var), sonra kamera katmanı (her profilin ağacı ve look'u bir klipte
# kurulur, aynı profilin kliplerine yapıştırılır), sonra kurulum grupları, en son klibin kendi dengesi.
GRAFIK_SOZCUK = ("jenerik", "animasyon", "animation", "logo", "intro", "outro", "title", "yazi", "altyazi", "grafik")
_SADE_HARF = str.maketrans("ıİşŞğĞüÜöÖçÇ", "iisSgGuUoOcC")


def grafik_mi(ad, hafiza=None):
    """Yazı ya da grafik animasyonu mu (jenerik, logo, alt yazı…): kamera çekimi değildir, renk yapılmaz. Proje hafızasının
    'atla' listesindeki klip adları da böyle sayılır."""
    if ad in ((hafiza or {}).get("atla") or ()):
        return True
    return any(p.startswith(GRAFIK_SOZCUK) for p in re.split(r"[^a-z0-9]+", os.path.splitext(ad)[0].translate(_SADE_HARF).lower()))


def renk_bos(g):
    """Klipte renk yok mu: tek boş node ya da hiçbir şey yazılmamış 9–10 node'luk şablon."""
    n = g.GetNumNodes() if g else 0
    return n in (1, 9, 10) and not any(g.GetLUT(i) or g.GetToolsInNode(i) or g.GetNodeLabel(i) for i in range(1, n + 1))


def klip_sinifi(it, kameralar, hafiza=None):
    """(kamera no ya da None, renk almayacaksa nedeni) · toplu işin envanteri ve kamera katmanı aynı karara bakar."""
    mpi = it.GetMediaPoolItem()
    dosya = (mpi.GetClipProperty("File Path") if mpi else "") or ""
    ad = klip_adi(it)
    if not dosya or (os.path.splitext(dosya)[1].lower() in GORSEL_UZANTI and not foto_mu(it)):
        return None, "medyasız öğe (başlık, geçiş, ayar klibi)"
    if grafik_mi(ad, hafiza):
        return None, "yazı ya da grafik animasyonu"
    k = kamera_hafiza(kameralar, it)
    if type(k) is not int or not 0 <= k < len(KAMERALAR):
        k = kamera_tahmin(it)[0]
    return (k, "") if k is not None else (None, "kamera profili belirsiz")


def envanter_ozeti(klipler, kameralar, hafiza=None, kanali=None):
    """Toplu işin ilk adımı: timeline'da hangi kameradan kaç klip, sürenin ne kadarı, hangi kanallarda; neler renk almayacak."""
    S, yok, top = {}, {}, 0
    for it in klipler:
        try:
            k, neden = klip_sinifi(it, kameralar, hafiza)
            sure = it.GetDuration() or 0
        except Exception:
            k, neden, sure = None, "okunamadı", 0
        if k is None:
            yok[neden] = yok.get(neden, 0) + 1
            continue
        kayit = TARAMA["liste"].get(klip_kimlik(it))
        govde = ((TARAMA["kare"].get(kayit["anahtar"]) or {}).get("cihaz") or "") if kayit else ""
        x = S.setdefault((KAMERALAR[k], govde.rsplit(" ", 1)[0]), [0, 0, {}])
        x[0], x[1], top = x[0] + 1, x[1] + sure, top + sure
        kn = (kanali or {}).get(klip_kimlik(it))
        if kn:
            x[2][kn] = x[2].get(kn, 0) + 1
    L = [f"Envanter · {len(klipler)} öğe, {len({a for a, _ in S})} kamera profili:"]
    for (ad, govde), (n, sure, kn) in sorted(S.items(), key=lambda x: -x[1][0]):
        yer = ", ".join(f"V{c} {m}" for c, m in sorted(kn.items(), key=lambda x: -x[1])[:3])
        L.append(f"  {ad}{' · ' + govde if govde else ''}: {n} klip, sürenin %{100.0 * sure / max(top, 1):.0f}'i" + (f" ({yer})" if yer else ""))
    if yok:
        L.append("  Renk almayacak: " + ", ".join(f"{n} {a}" for a, n in yok.items()) + ".")
    return "\n".join(L)


def iskelet_dagit(adaylar, E, P, git):
    """Kamera katmanı: her kamera profilinin bir klibine ağaç, kamera dönüşümü ve look kurulur (02 DENGE nötr), aynı profilin
    rengi boş öbür kliplerine yapıştırılır. Bütün timeline bir iki dakikada ortak görünümü alır; klip başına kalan iş denge ve
    ince ayardır. {klip kimliği: yazılı araç kaydı} döner; orada olmayan klip eski yoldan baştan kurulur."""
    hazir, sinif = {}, {}
    for it, k in adaylar:
        sinif.setdefault((k, dji_lut(it) if k == K_DLOGM else None), []).append(it)
    for (k, _), L in sinif.items():
        if len(L) < 2 or durdurma_istendi():
            continue
        I["durum"].Text = f"Kamera katmanı · {KAMERALAR[k]} · {len(L)} klip"
        kay = next((it for it in [x for x in L if not medya_diski_yok(x)][:3] if git(it) and not kur(it, E, P, k, yedek=False, sessiz=True, iskelet="kur")), None)
        if not kay:
            continue
        kkid = klip_kimlik(kay)
        gk_ = kay.GetNodeGraph(1)
        kayit, n0 = dict(DURUM["arac"].get(kkid) or {}), gk_.GetNumNodes()
        iz0 = X.ayir(gk_.GetNodeLabel(son_node(gk_)))[1] if gercek(gk_) else None  # 11 PARLAKLIK'ın sürüm izi: yapıştırma gerçekten oldu mu
        hazir[kkid] = kayit
        kalan = [it for it in L if klip_kimlik(it) != kkid]
        for i in range(0, len(kalan), 40):
            if durdurma_istendi():
                break
            nabiz()
            try:
                kay.CopyGrades(kalan[i:i + 40])
            except Exception:
                continue
            for it in kalan[i:i + 40]:  # sonuç klip klip doğrulanır: yapıştırılamayan klip baştan kurulur
                g_ = it.GetNodeGraph(1)
                if (claude_agaci(g_) and g_.GetNumNodes() == n0 and not renk_bos(g_)
                        and (iz0 is None or (gercek(g_) and X.ayir(g_.GetNodeLabel(son_node(g_)))[1] == iz0))):
                    hazir[klip_kimlik(it)] = kayit
    return hazir


# Stabilizasyon koruması (15 Aralık, kullanıcı: "stabilizasyonu bozmadan renk"). API stabilizasyonu okuyamıyor; timeline'ın DRT
# dışa aktarımında klibin gövdesinde (Body) kare başına iki 3×3 matrislik bir alan (3>9>1>6>2>4>1) duruyor. bir gerçek projede
# 51 timeline okunarak bulundu; stabilize edilmiş timeline'larda bütün kliplerde var (alanın stabilizasyon olduğu yapısından
# çıkarıldı). Renk kopyalama Resolve'da boyutlandırmayı da taşıyabildiği için stabilizasyonlu klip kopyanın ne kaynağı ne hedefi
# olur; iş bitince alan yeniden okunur, kaybolan ya da değişen klip Stabilize() ile yeniden analiz edilir.
STAB_IZ = b"\x95\x80\xc0\x81\x01"


def _stab_girisleri(raw):
    out = [raw]
    try:
        for f in (3, 9, 1, 6, 2, 4, 1):
            out = [v for b_ in out for f_, w_, v in X.coz(b_) if f_ == f and w_ == 2]
    except Exception:
        return []
    return out


def stab_haritasi(tl):
    """{(kanal, başlangıç karesi, klip adı): stabilizasyon verisinin özeti ya da None}. DRT alınamaz ya da okunamazsa None."""
    import zipfile
    if not tl or not X.var():  # gövde zstd ile sıkıştırılmış: Resolve'un kitaplığı gerekir
        return None
    d = tempfile.mkdtemp(prefix="claude_renk_stab_")
    yol = os.path.join(d, "timeline.drt")
    try:
        nabiz()
        if not tl.Export(yol, resolve.EXPORT_DRT) or not os.path.exists(yol):
            return None
        nabiz()
        with zipfile.ZipFile(yol) as z:
            t = z.read(next(n for n in z.namelist() if n.startswith("SeqContainer/"))).decode("utf-8", "replace")
        vs = t[t.index("<VideoTrackVec>"):t.index("</VideoTrackVec>")]
        H = {}
        for kanal, m in enumerate(re.finditer(r"<Sm2TiTrack DbId=.*?</Sm2TiTrack>", vs, re.S), 1):
            nabiz()
            for c in re.finditer(r"<Sm2TiVideoClip DbId=.*?</Sm2TiVideoClip>", m.group(0), re.S):
                alan = {a: (re.search(rf"<{a}>(.*?)</{a}>", c.group(0), re.S) or [None, ""])[1] for a in ("Name", "Start", "Body")}
                ozet = None
                if alan["Body"]:
                    try:
                        hb = bytes.fromhex(alan["Body"])
                        raw = X._ac(hb) if hb[:1] == b"\x81" else (hb[1:] if hb[:1] == b"\x80" else hb)
                        gir = _stab_girisleri(raw) if STAB_IZ in raw else []
                        ozet = hashlib.sha1(b"".join(gir)).hexdigest() if gir else None
                    except Exception:
                        ozet = None
                H[(kanal, int(alan["Start"] or 0), html.unescape(alan["Name"] or ""))] = ozet
        return H
    except Exception:
        return None
    finally:
        shutil.rmtree(d, ignore_errors=True)


def stab_anahtari(it, kanal):
    return (kanal, int(it.GetStart() or 0), it.GetName() or "")


def _stab_yeri(tl, k):
    try:
        fps = int(round(float(str(tl.GetSetting("timelineFrameRate") or 25).split()[0]))) or 25
    except (ValueError, TypeError):
        fps = 25
    sn, kare = divmod(int(k[1]), fps)
    return f"V{k[0]} {sn // 3600:02d}:{sn // 60 % 60:02d}:{sn % 60:02d}:{kare:02d} {k[2]}"


def stab_onar(tl, once, kanali, klipler):
    """İşten sonra: stabilizasyonu kaybolan ya da değişen klip Stabilize() ile yeniden analiz edilir; önceden olmayan yerde
    beliren stabilizasyon yalnız bildirilir (API kapatamıyor). Günlük satırları döner."""
    sonra = stab_haritasi(tl)
    n = sum(1 for v in once.values() if v)
    if sonra is None:
        return [f"Stabilizasyon iş sonunda okunamadı: {n} stabilizasyonlu klibi gözle denetle."] if n else []
    bozulan = [k for k, v in once.items() if v and sonra.get(k) != v]
    eklenen = [k for k, v in sonra.items() if v and not once.get(k)]
    if not bozulan and not eklenen:
        return [f"Stabilizasyon korundu: {n} klipte değişmedi."] if n else []
    L = []
    if bozulan:
        by = {stab_anahtari(it, kanali.get(klip_kimlik(it))): it for it in klipler}
        denenen = []
        for k in bozulan:
            it = by.get(k)
            if it and DURUM.get("stab_onar", True):
                I["durum"].Text = f"Stabilizasyon yeniden hesaplanıyor · {k[2]}"
                try:
                    nabiz()
                    if it.Stabilize():
                        denenen.append(k)
                except Exception:
                    pass
        son = stab_haritasi(tl) if denenen else sonra
        tamam = [k for k in denenen if son and son.get(k)]
        kalan = [k for k in bozulan if k not in tamam]
        L.append(f"UYARI · stabilizasyon {len(bozulan)} klipte bozuldu" + (f"; {len(tamam)} klip Stabilize ile yeniden hesaplandı (o anki stabilizatör ayarıyla, eskisiyle birebir aynı değil, gözle bak)" if tamam else "") + ":")
        L += ["  " + _stab_yeri(tl, k) + ("" if k in tamam else " · yeniden hesaplanamadı, elle stabilize et") for k in tamam + kalan]
    if eklenen:
        L.append(f"UYARI · {len(eklenen)} klipte önceden olmayan stabilizasyon belirdi (başka klipten taşınmış olabilir); Resolve'da elle kapat:")
        L += ["  " + _stab_yeri(tl, k) for k in eklenen]
    return L


# Tek klip yolları (15 Aralık gece). Panelin düğmeleri calisirken ile sarılı. Renk silen çağrıdan (ApplyGradeFromDRX,
# ResetAllGrades) hemen önce stab_kalkan(item) çağrılır: basıştaki ilk çağrıda o timeline'ın stabilizasyon haritası bir kez
# alınır (10 sn içinde aynı timeline'da alınmışsa o kullanılır, canlı modda her değişiklikte DRT alınmasın diye) ve anahtar
# kare modu Renk'e çekilir. En dıştaki iş bitince dokunulan kliplerden stabilizasyonlu olan varsa harita yeniden okunur,
# bozulan Stabilize() ile yeniden hesaplanır. Toplu iş kendi korumasını kullanır, orada kalkan kapalıdır.


def stab_kalkan(item):
    K = KALKAN
    if not item or not K["derin"] or DURUM.get("toplu_is") or not DURUM.get("stab_koru", True):
        return
    try:
        tl = ctx()[1]
        if not tl:
            return
        tid = tl.GetUniqueId()
        S = K["tl"].get(tid)
        if S is None:
            b = K["bellek"]
            once = b[2] if b and b[0] == tid and time.time() - b[1] < 10 else stab_haritasi(tl)
            S = K["tl"][tid] = {"tl": tl, "once": once, "dok": {}}
        if not K["km_alindi"]:
            K["km_alindi"] = True
            if resolve.GetCurrentPage() == "color" and hasattr(resolve, "KEYFRAME_MODE_COLOR"):
                K["km"] = resolve.GetKeyframeMode()
                resolve.SetKeyframeMode(resolve.KEYFRAME_MODE_COLOR)
        S["dok"][klip_kimlik(item)] = item
    except Exception:
        pass


def stab_kalkan_bitir():
    """En dıştaki düğme işi bitince: anahtar kare modu geri alınır, dokunulan stabilizasyonlu klip denetlenip onarılır."""
    K = KALKAN
    T, km, km_alindi = K["tl"], K["km"], K["km_alindi"]
    K.update(tl={}, km=None, km_alindi=False)
    if km_alindi and km is not None:
        try:
            resolve.SetKeyframeMode(km)
        except Exception:
            pass
    for tid, S in T.items():
        tl, once, dok = S["tl"], S["once"], S["dok"]
        try:
            if once is None:
                K["bellek"] = None
                if not K["uyarildi"]:
                    K["uyarildi"] = True
                    log("Bilgi · stabilizasyon okunamadı: renk verilen klipte stabilizasyon vardıysa silinmiş olabilir, gözle bak.")
                continue
            sonra = once
            if any(once.values()):
                kanali = {}
                for i in range(1, int(tl.GetTrackCount("video") or 0) + 1):
                    for it in tl.GetItemListInTrack("video", i) or []:
                        kanali[klip_kimlik(it)] = i
                if any(once.get(stab_anahtari(it, kanali.get(kid))) for kid, it in dok.items()):
                    for satir in stab_onar(tl, once, kanali, list(dok.values())):
                        log(satir)
                    sonra = None  # harita yeniden okundu ya da onarıldı: bir dahaki basışta baştan alınır
            K["bellek"] = (tid, time.time(), sonra) if sonra is not None else None
        except Exception as e:
            K["bellek"] = None
            log(f"UYARI · stabilizasyon denetimi yapılamadı ({e}); stabilizasyonlu klibi gözle denetle.")


def tum_kliplere_uygula(ev=None, isler=None, orijinalde=False):
    """Seçili görünümü kopyadaki (orijinalde=True ise bu timeline'daki) video kliplerine kendi kamera profilleriyle uygula."""
    proj, asil = ctx()
    if DURUM.get("toplu_is") or not asil:
        if not asil:
            log("Önce bir timeline aç.")
        return
    if not tum_klipler(asil):
        log("Timeline’da video klibi yok.")
        return
    R = kaynak_renk() if not isler else (None, None, None, "")
    if isinstance(R, str):
        log(R)
        return
    E, ayarlar, ref = R[0] or etkin_E(secili_stil()), R[1] or dict(DURUM["P"]), R[2]
    kamera_once = I["kamera"].CurrentIndex
    hafiza_ = hafiza_oku()
    kameralar = hafiza_.get("kamera", {})
    if not isler:  # önceki işten sonra elle düzeltilen klipler, üstüne yazılmadan önce öğrenilir
        ogren_once(asil)
    asil_id, tc = asil.GetUniqueId(), asil.GetCurrentTimecode()
    DURUM["toplu_is"], DURUM["toplu_kayit"], DURUM["toplu_parcali"] = True, {}, {}
    I["toplu"].Enabled = False
    durdurma_temizle()
    durduruldu = False
    ortak_sayi = 0
    OLCU.update(sayi=0, disa=0.0, oku=0.0)
    BEKLEME[0] = 0.0
    t_basla = time.time()
    sonuc, atlanan = 0, []
    km_once = None
    try:
        try:  # anahtar kare modu "Renk": renk uygulamaları boyutlandırma ve stabilizasyona dokunmasın (yalnız Color sayfasında)
            if resolve.GetCurrentPage() == "color" and hasattr(resolve, "KEYFRAME_MODE_COLOR"):
                km_once = resolve.GetKeyframeMode()
                resolve.SetKeyframeMode(resolve.KEYFRAME_MODE_COLOR)
        except Exception:
            km_once = None
        if orijinalde:
            # Kopya açmadan bu timeline'a yazılır; önce açılmadan duran bir YEDEK kopya alınır.
            yedek_ad = f"{asil.GetName()}_YEDEK_{datetime.datetime.now():%H%M}"
            try:
                yedek_tl = asil.DuplicateTimeline(yedek_ad)
            except Exception:
                yedek_tl = None
            if not yedek_tl:
                log("Timeline’ın yedek kopyası alınamadı, hiçbir klibe dokunulmadı.")
                return
            proj.SetCurrentTimeline(asil)
            kopya = asil
            log(f"Yedek: '{yedek_ad}' timeline’ı alındı. Şimdi '{asil.GetName()}' üzerinde çalışılıyor.")
            guncel = proj.GetCurrentTimeline()
            if not guncel or guncel.GetUniqueId() != asil_id:
                log("Yedekten sonra asıl timeline’a dönülemedi, hiçbir klibe dokunulmadı.")
                return
        else:
            kopya = guvenli_deneme("TOPLU_RENK")
            guncel = proj.GetCurrentTimeline()
            if not kopya or not guncel or kopya.GetUniqueId() == asil_id or guncel.GetUniqueId() != kopya.GetUniqueId():
                log("Toplu işlem için timeline kopyası açılamadı.")
                return
        kanal_once = {ti: kopya.GetIsTrackEnabled("video", ti) for ti in range(1, kopya.GetTrackCount("video") + 1)}
        acik = dict(kanal_once)
        kanali = {klip_kimlik(it): ti for ti in acik for it in kopya.GetItemListInTrack("video", ti) or []}
        def git(it):
            aktif_ = proj.GetCurrentTimeline()
            if not aktif_ or aktif_.GetUniqueId() != kopya.GetUniqueId():
                return False
            for kanal_ in acik:
                if acik[kanal_] != (kanal_ == kanali[klip_kimlik(it)]):
                    acik[kanal_] = not acik[kanal_]
                    kopya.SetTrackEnable("video", kanal_, acik[kanal_])
            oynatma_klibe(kopya, it)
            return klip_kimlik(kopya.GetCurrentVideoItem()) == klip_kimlik(it)
        if not isler:  # sıfırdan: renk gruplarının eski rengi yeni rengin üstüne binmesin
            cikan = [ad for ad in (renk_grubundan_cikar(it, sessiz=True) for it in tum_klipler(kopya)) if ad]
            if cikan:
                log(f"Renk grubu: {len(cikan)} klip rengi dolu gruplardan çıkarıldı ({', '.join(sorted(set(cikan)))}); grupların eski rengi yeni rengin üstüne binmesin.")
            timeline_rengi_uyar(kopya)
        koru_ = DURUM.get("stab_koru", True)
        stab_once, stabli = (stab_haritasi(kopya), set()) if koru_ else (None, set())
        if koru_ and stab_once is None:
            log("Stabilizasyon okunamadı (timeline dışa aktarılamadı): renk kopyalama kapalı, klipler tek tek kurulacak. Stabilizasyonlu klipleri iş bitince gözle denetle.")
        elif stab_once:
            stabli = {klip_kimlik(it) for it in tum_klipler(kopya) if stab_once.get(stab_anahtari(it, kanali.get(klip_kimlik(it))))}
            if stabli:
                log(f"Stabilizasyon: {len(stabli)} klipte var. Bunlara renk kopyalanmaz, her biri kendi başına kurulur; iş sonunda yeniden kontrol edilir.")
        kopya_yok = koru_ and stab_once is None  # stabilizasyon bilinmiyorsa renk kopyalama (CopyGrades) hiç kullanılmaz
        if ref:
            uygun_ = []
            for it in tum_klipler(kopya):
                mpi = it.GetMediaPoolItem()
                k = kamera_hafiza(kameralar, it)
                k = k if type(k) is int and 0 <= k < len(KAMERALAR) else kamera_tahmin(it)[0]
                if mpi and mpi.GetClipProperty("File Path") and k is not None and (it.GetCurrentVersion() or {}).get("versionType") == 0:
                    uygun_.append((it, k))
            R_ = ortak_referans(kopya, uygun_, ayarlar, ref, git)
            if not R_:
                log("Toplu işlem durduruldu." if durdurma_istendi() else "Referansın ortak rengi çıkarılamadı.")
                return
            E, ref = R_
        gecis = {"tarama": 0.0, "iskelet": 0.0, "kur": 0.0, "kur_n": 0, "esit": 0.0, "yapistir": 0.0, "yapistir_n": 0}
        # Grup modu: "kopya" temsilcinin rengini gruba yapıştırır, "ortak" yalnız ilk beyaz dengesi ve pozlamayı paylaştırır, "yok" eski akış.
        mod_ = DURUM.get("grup_modu", "kopya")
        if mod_ == "kopya" and kopya_yok:
            mod_ = "ortak"
        hizli = DURUM.get("toplu_hiz") == "hizli" and not isler
        if hizli and (ref or kopya_yok or not DURUM.get("iskelet_once", True)):
            log("Hızlı mod " + ("referansla" if ref else "kamera katmanı yapıştırılamadan") + " çalışmaz; İyi modda sürüyor.")
            hizli = False
        if hizli:  # Kullanıcı, 17 Aralık: "Parçalıya girmesin hızlı modda"; İyi'de ana penceredeki Parçalı ışık kutusu karar verir
            ayarlar = dict(ayarlar, parcali=0)
            log("Hız: Hızlı (ön izleme). Kamera katmanı ve aynı kurulumun rengi yapıştırılır, klip başına yalnız 11 PARLAKLIK ölçülür; "
                "klibe özel denge, parçalı ışık ve inceleme yok. Son teslim için İyi ile yeniden çalıştır.")
        DURUM["hizli_kontrol"], hizli_n = {}, [0]
        ogren = {"acik": not isler and not hizli and not kopya_yok and DURUM.get("ogren", True), "ornek": [], "gecmedi": 0, "dene": 0, "tutan": 0, "red": []}
        klipler_, gruplar_, grup_of, temsilci = tum_klipler(kopya), [], {}, set()
        if not isler and not ref and mod_ != "yok":
            t_ = time.time()
            klipler_, tarandi = tarama_tamamla(kopya, kameralar)
            gecis["tarama"] = time.time() - t_
            if tarandi:
                gruplar_, grup_of, temsilci = kurulum_gruplari([it for it in klipler_ if klip_kimlik(it) not in stabli])
                log(tarama_ozeti(klipler_, gruplar_, temsilci))
            else:
                log("Ön tarama yapılamadı (kaynak dosyadan kare okunamıyor): klipler tek tek kurulacak.")
        iskelet, biten = {}, set()
        if not isler and not ref:
            log(envanter_ozeti(klipler_, kameralar, hafiza_, kanali))
            if DURUM.get("iskelet_once", True) and not kopya_yok:
                t_, aday_ = time.time(), []
                for it in klipler_:
                    try:
                        k_ = klip_sinifi(it, kameralar, hafiza_)[0]
                        g_ = it.GetNodeGraph(1)
                        # Hızlı modda panelin kendi eski ağacı (önceki turdan kalan renk) da kamera katmanıyla tazelenir: yoksa her klip baştan kurulur
                        if (k_ is not None and klip_kimlik(it) not in stabli and (it.GetCurrentVersion() or {}).get("versionType") == 0
                                and (renk_bos(g_) or (DURUM.get("toplu_hiz") == "hizli" and gercek(g_)))):
                            aday_.append((it, k_))
                    except Exception:
                        pass
                iskelet = iskelet_dagit(aday_, E, ayarlar, git)
                gecis["iskelet"] = time.time() - t_
                if iskelet:
                    log(f"Kamera katmanı: {len(iskelet)} klibe kamera dönüşümü ve look tek seferde verildi ({gecis['iskelet']:.0f} sn). Sıra kliplerin kendi dengesinde.")
        grup_S, grup_tam, kopya_red = {}, {}, []

        def ornek_ekle(it, k):
            """Sıfırdan kurulan klibin bitmiş karesi ölçülür; teknik hata yoksa öğrenme örneği olur. Neredeyse aynı örnek varsa ölçülmez."""
            b = _tarama_bilgi(it)
            if not b or any(o["k"] == k and imza_farki(o["imza"], b[2]) < 0.02 for o in ogren["ornek"]):
                return
            try:
                o = ornek_olc(it, ((DURUM.get("toplu_kayit") or {}).get(klip_kimlik(it)) or {}).get("yuzler") or [])
            except Exception:
                o = None
            if o is None:
                ogren["gecmedi"] += 1
                return
            o.update(it=it, k=k, cihaz=b[1], imza=b[2], dji=dji_lut(it) if k == K_DLOGM else None, red=0, kullanildi=0, E=E,
                     A=(DURUM.get("bitir_A") or {}).get(klip_kimlik(it)) or {})
            ogren["ornek"].append(o)

        def bir_klip(it, kaynak=None):
            """Bir klibi kurar; kaynak verilirse önce onun rengi yapıştırılır, olmazsa klip tek başına kurulur. Tamamsa True."""
            nonlocal ortak_sayi
            ad = klip_adi(it)
            try:
                mpi = it.GetMediaPoolItem()
                dosya = mpi.GetClipProperty("File Path") if mpi else ""
                if not dosya or (os.path.splitext(dosya)[1].lower() in GORSEL_UZANTI and not foto_mu(it)):
                    atlanan.append(f"{ad} · video medyası yok")
                    return False
                if grafik_mi(ad, hafiza_):
                    atlanan.append(f"{ad} · yazı ya da grafik animasyonu, renk yapılmaz")
                    return False
                if (it.GetCurrentVersion() or {}).get("versionType") != 0:
                    atlanan.append(f"{ad} · yerel renk sürümü gerekli")
                    return False
                temiz = lambda g_: g_ and g_.GetNumNodes() == 1 and not (g_.GetLUT(1) or g_.GetToolsInNode(1) or g_.GetNodeLabel(1))
                g = it.GetNodeGraph(1)
                bos = temiz(g)
                if not X.var() and not bos and not (g and panel_agaci_taniniyor(g)):
                    atlanan.append(f"{ad} · özel node düzeni")
                    return False
                k = kamera_hafiza(kameralar, it)
                if type(k) is not int or not 0 <= k < len(KAMERALAR):
                    k = kamera_tahmin(it)[0]
                if k is None:
                    atlanan.append(f"{ad} · kamera profili belirsiz")
                    return False
                for kanal in acik:
                    if acik[kanal] != (kanal == kanali[klip_kimlik(it)]):
                        acik[kanal] = not acik[kanal]
                        kopya.SetTrackEnable("video", kanal, acik[kanal])
                kid_ = klip_kimlik(it)
                gi_ = grup_of.get(kid_)
                if isler:
                    oynatma_klibe(kopya, it)
                    if klip_kimlik(kopya.GetCurrentVideoItem()) != kid_:
                        hata = "oynatma kafasındaki klip doğrulanamadı"
                    else:
                        hata = secili_isler(it, k, isler)
                else:
                    hata, isk_ = "tek", iskelet.get(kid_)
                    if kaynak:
                        isk_ = None  # üstüne temsilcinin rengi yapıştırılıyor: kamera katmanının kaydı artık geçmez
                        hata = grup_yapistir(kopya, kaynak, it, k, dict(M.VARSAYILAN, **ayarlar), ref, hizli=hizli)
                        if hata:
                            kopya_red.append(f"{ad} · {hata}")
                            g = it.GetNodeGraph(1)
                            bos = temiz(g)
                        else:
                            ortak_sayi += 1
                    elif hizli and isk_ and kid_ not in temsilci:
                        hata = hizli_katman(kopya, it, isk_, k, dict(M.VARSAYILAN, **ayarlar))
                        if hata:
                            atlanan.append(f"{ad} · {hata}")
                            return False
                        hizli_n[0] += 1
                        biten.add(kid_)
                        return True
                    elif ogren["acik"] and kid_ not in stabli:
                        o_ = ornek_bul(ogren["ornek"], it, k)
                        if o_:
                            isk_ = None  # örneğin rengi yapıştırılıyor: tutmazsa klip ağacın üstünde sıfırdan ölçülür
                            ogren["dene"] += 1
                            hata = grup_yapistir(kopya, o_, it, k, dict(M.VARSAYILAN, **ayarlar), ref, benzer=True)
                            if hata:
                                o_["red"] += 1
                                ogren["red"].append(f"{ad} · örnek {klip_adi(o_['it'])} · {hata}")
                                g = it.GetNodeGraph(1)
                                bos = temiz(g)
                            else:
                                ogren["tutan"] += 1
                                o_["kullanildi"] += 1
                                if kid_ in temsilci:
                                    grup_tam[gi_] = {"it": it}
                            if ogren["dene"] >= 6 and ogren["tutan"] * 2 < ogren["dene"]:
                                ogren["acik"] = False
                                log(f"Öğrenme bu timeline'da tutmadı ({ogren['dene']} denemenin {ogren['dene'] - ogren['tutan']}'i geçmedi); kalan klipler sıfırdan kuruluyor.")
                    if hata:
                        S_ort = grup_S.get(gi_) if mod_ == "ortak" and kid_ not in temsilci else None
                        hata = klibe_git_kur(kopya, it, E, ayarlar, k, ref=ref, g=None if bos or yenilenecek(g) else g, S_ortak=S_ort, iskelet=isk_)
                        if not hata and S_ort:
                            ortak_sayi += 1
                        if not hata and kid_ in temsilci:
                            grup_tam[gi_] = {"it": it}
                            if (DURUM.get("ilk_S") or {}).get(kid_):
                                grup_S[gi_] = dict(DURUM["ilk_S"][kid_])
                        if not hata and ogren["acik"] and kid_ not in stabli:
                            ornek_ekle(it, k)
                if hata:
                    atlanan.append(f"{ad} · {hata}")
                    return False
                biten.add(kid_)
                return True
            except Exception as e_:
                atlanan.append(f"{ad} · klip işlenemedi ({type(e_).__name__}: {e_})")
                return False

        def kaynak_hazirla(gi):
            """Grubun temsilcisi kurulduysa yapıştırma kaydı {"it", "ceza", "fon", "A"}; temsilci ölçülemezse None."""
            x = grup_tam.get(gi)
            if x and "ceza" not in x:
                x["ceza"] = None
                tkid = klip_kimlik(x["it"])
                try:
                    if git(x["it"]):
                        kare_, m_ = bitmis_olcu(((DURUM.get("toplu_kayit") or {}).get(tkid) or {}).get("yuzler") or [])
                        x["ceza"], x["fon"] = sahne_cezasi(m_), fon_parlakligi(kare_)
                        x["A"] = (DURUM.get("bitir_A") or {}).get(tkid) or {}
                except Exception:
                    pass
            return x if x and x["ceza"] is not None else None

        def surebilir():
            nonlocal durduruldu, kesildi
            aktif_ = proj.GetCurrentTimeline()
            if not aktif_ or aktif_.GetUniqueId() != kopya.GetUniqueId():
                log("Timeline değişti. Toplu işlem durduruldu.")
                kesildi = True
            elif durdurma_istendi():  # bir önceki klip temiz bitti; kalanlara dokunulmaz
                durduruldu = True
            return not (kesildi or durduruldu)

        kesildi, uyeler = False, []
        n_uye_ = sum(1 for it in klipler_ if mod_ == "kopya" and klip_kimlik(it) in grup_of and klip_kimlik(it) not in temsilci)
        n_kur_, SR_ = len(klipler_) - n_uye_, sure_oku().get("hizli" if hizli else "iyi", {})

        def kalan_():
            """Kalan süre: bu işte ölçülen klip başına süreyle (ilk iki klipte önceki işlerinkiyle)."""
            a_ = gecis["kur"] / gecis["kur_n"] if gecis["kur_n"] >= 2 else SR_.get("kur")
            if not a_:
                return ""
            y_ = gecis["yapistir"] / gecis["yapistir_n"] if gecis["yapistir_n"] >= 2 else (SR_.get("yapistir") or 0.3 * a_)
            return " · " + sure_yaz(max(0, n_kur_ - gecis["kur_n"]) * a_ + max(0, n_uye_ - gecis["yapistir_n"]) * y_, kaldi=True)

        if SR_.get("kur"):
            log(f"Tahmini süre: {sure_yaz(n_kur_ * SR_['kur'] + n_uye_ * (SR_.get('yapistir') or 0.3 * SR_['kur']))} "
                f"(önceki işlerde klip başına {SR_['kur']:.0f} sn). Durdurmak için ■ Durdur.")
        else:
            log("Tahmini süre ilk iki klipten sonra yazılır. Durdurmak için ■ Durdur.")
        # 1. geçiş: grupların temsilcileri ve tek kalan klipler baştan kurulur (mod "ortak"ta temsilciler önce)
        for it in sorted(klipler_, key=lambda it_: 0 if mod_ == "ortak" and klip_kimlik(it_) in temsilci else 1):
            if not surebilir():
                break
            if mod_ == "kopya" and klip_kimlik(it) in grup_of and klip_kimlik(it) not in temsilci:
                uyeler.append(it)
                continue
            t_ = time.time()
            sonuc += bool(bir_klip(it))
            gecis["kur"], gecis["kur_n"] = gecis["kur"] + time.time() - t_, gecis["kur_n"] + 1
            I["durum"].Text = f"{sonuc}/{len(klipler_)} klip tamam · {klip_adi(it)}" + kalan_()

        durduruldu = durduruldu or durdurma_istendi()
        t_ = time.time()
        sahne_, duzelen = (0, 0) if isler or durduruldu or kesildi or hizli else toplu_ince_ayar(kopya, E, dict(M.VARSAYILAN, **ayarlar), ref, git)
        gecis["esit"] = time.time() - t_
        # 2. geçiş: grup üyelerine temsilcinin (eşitlemeden de geçmiş) rengi yapıştırılır
        for it in uyeler:
            if not surebilir():
                break
            t_ = time.time()
            sonuc += bool(bir_klip(it, kaynak_hazirla(grup_of[klip_kimlik(it)])))
            gecis["yapistir"], gecis["yapistir_n"] = gecis["yapistir"] + time.time() - t_, gecis["yapistir_n"] + 1
            I["durum"].Text = f"{sonuc}/{len(klipler_)} klip tamam · {klip_adi(it)} (grubunun rengiyle)" + kalan_()
        sabit_ = {}
        if not (isler or durduruldu or kesildi or hizli):  # sonda her klibin bitmiş karesi Parade 1–1022'ye bir kez daha sabitlenir (yalnız rengi sonradan değişenler)
            for it in tum_klipler(kopya):
                kid_ = klip_kimlik(it)
                if kid_ not in biten or DURUM.get("sabit", {}).get(kid_) or kid_ in DURUM.get("parade_son", {}) or not surebilir():
                    continue
                try:
                    oynatma_klibe(kopya, it)
                    sonuc_ = seviye_sabitle(it)
                    if sonuc_:
                        sabit_.setdefault(sonuc_[0], []).append(klip_adi(it))
                except Exception:
                    pass
            if sabit_:
                log("Parade sabitleme (sonda, rengi sonradan değişen klipler): " + ", ".join(f"{k_} {len(v_)}" for k_, v_ in sabit_.items()))
        for s_ in parade_raporu([it for it in tum_klipler(kopya) if klip_kimlik(it) in biten], olcusuz_say=not isler):
            log(s_)
        for kanal, a in kanal_once.items():
            if acik[kanal] != a:
                kopya.SetTrackEnable("video", kanal, a)
        aktif = proj.GetCurrentTimeline()
        if aktif and aktif.GetUniqueId() == kopya.GetUniqueId():
            kopya.SetCurrentTimecode(tc)
        if stab_once:
            for s_ in stab_onar(kopya, stab_once, kanali, tum_klipler(kopya)):
                log(s_)
        ne = ", ".join(IS_ADLARI[a] for a in isler) if isler else R[3]
        # durum satırı yalnız ilk satırı gösterir: atlama nedenleri orada toplu dursun
        nedenler = {}
        for satir in atlanan:
            neden = satir.rsplit(" · ", 1)[-1]
            nedenler[neden] = nedenler.get(neden, 0) + 1
        ozet = "; ".join(f"{n} klip: {a}" for a, n in nedenler.items())
        toplam_ = max(time.time() - t_basla, 0.001)
        if ortak_sayi or kopya_red:
            log("\n".join([f"{len(gruplar_)} kurulum grubu: {ortak_sayi} klibe " + ("temsilcinin rengi yapıştırıldı" if mod_ == "kopya" else "temsilcinin beyaz dengesi ve pozlaması verildi")
                           + (f"; {len(kopya_red)} klip uymadığı için tek başına kuruldu." if kopya_red else ".")] + ["  " + s_ for s_ in kopya_red]))
        log(f"Süre: {toplam_:.0f} sn · {OLCU['sayi']} kare okundu: Resolve'dan alma {OLCU['disa']:.0f} sn, Python'da çözme {OLCU['oku']:.0f} sn, geri kalan {toplam_ - OLCU['disa'] - OLCU['oku']:.0f} sn (bunun {BEKLEME[0]:.0f} sn'si sabit bekleme).")
        yarim_ = [kid for kid in iskelet if kid not in biten]
        if yarim_:
            log(f"{len(yarim_)} klip yalnız kamera katmanında kaldı: kamera dönüşümü ve look var, klibe özel denge yok.")
        log(f"Geçişler: tarama {gecis['tarama']:.0f} sn · kamera katmanı {gecis['iskelet']:.0f} sn · {gecis['kur_n']} klip baştan kuruldu {gecis['kur']:.0f} sn (klip başına {gecis['kur'] / max(gecis['kur_n'], 1):.1f})"
            f" · eşitleme {gecis['esit']:.0f} sn · {gecis['yapistir_n']} klibe yapıştırma {gecis['yapistir']:.0f} sn (klip başına {gecis['yapistir'] / max(gecis['yapistir_n'], 1):.1f}).")
        if not isler and not durduruldu:
            sure_kaydet("hizli" if hizli else "iyi", gecis)
        notlar = [n_ for x in grup_tam.values() for n_ in x.get("not", [])]
        if notlar:
            log("Yapıştırılan klipler:\n" + "\n".join("  " + n_ for n_ in notlar))
        pn_ = list((DURUM.get("toplu_parcali") or {}).values())
        if pn_:  # Kullanıcı (22 Aralık): toplu işte de parçalının neden kurulmadığı yazılsın
            log(parcali_ozet_yaz(pn_))
        if hizli:
            log(f"Hızlı mod: {hizli_n[0]} klip kamera katmanı + 11 PARLAKLIK, {ortak_sayi} klip grup rengi + 11 PARLAKLIK; grup temsilcileri, "
                "kamerası tek kalan ve stabilizasyonlu klipler İyi gibi kuruldu.")
            for d_, L_ in (DURUM.get("hizli_kontrol") or {}).items():
                if d_ in PARADE_NEDEN:  # Parade'i oturmayanlar yukarıdaki Parade denetiminde
                    continue
                log(f"  Gözle kontrol et (11 PARLAKLIK: {d_}): " + ", ".join(L_[:12]) + (f" ve {len(L_) - 12} klip daha" if len(L_) > 12 else ""))
        if ogren["ornek"] or ogren["dene"]:
            log(f"Öğrenerek: {len(ogren['ornek'])} klip ölçümü geçti ve örnek oldu" + (f" ({ogren['gecmedi']} klip geçmedi, örnek yapılmadı)" if ogren["gecmedi"] else "")
                + f". Benzer bir örneğin renginden başlayan: {ogren['dene']} klip (küçük düzeltmeyle biten {ogren['tutan']}, tutmayıp sıfırdan kurulan {len(ogren['red'])}).")
            for s_ in ogren["red"][:10]:
                log("  " + s_)
        if not isler and (ogren["ornek"] or ogren["dene"] or hizli):
            nedenler_ = {}
            for s_ in ogren["red"]:
                n_ = s_.rsplit(" · ", 1)[-1].split(" (")[0]
                nedenler_[n_] = nedenler_.get(n_, 0) + 1
            try:
                stil_ = stil_kodu(E)
            except Exception:
                stil_ = None
            vaka_yaz({"proje": proj.GetName() if proj else None, "tur": "toplu_ogrenme",
                      "girdi": {"timeline": kopya.GetName(), "klip": len(klipler_), "hiz": "hizli" if hizli else "iyi", "stil": stil_, "esik": ORNEK_ESIK},
                      "cikti": {"ornek": len(ogren["ornek"]), "gecmedi": ogren["gecmedi"], "deneme": ogren["dene"], "tutan": ogren["tutan"],
                                "tutmayan": len(ogren["red"]), "tutmama_nedeni": nedenler_, "hizli_klip": hizli_n[0],
                                "hizli_kontrol": {d_: len(L_) for d_, L_ in (DURUM.get("hizli_kontrol") or {}).items()},
                                "parade_oturmayan": DURUM.get("parade_oturmayan", 0),
                                "ornekler": [{"ad": klip_adi(o["it"]), "kamera": KAMERALAR[o["k"]], "kullanildi": o["kullanildi"], "tutmadi": o["red"]}
                                             for o in ogren["ornek"]][:40],
                                "sure_sn": round(time.time() - t_basla)}})
        if durduruldu:
            log(f"DURDURULDU: {sonuc} klip tamamlandı, " + ("kalan kliplerde yalnız kamera katmanı var" if yarim_ else "kalanlara dokunulmadı") + f". '{kopya.GetName()}' kopyası olduğu gibi duruyor."
                + (f" Durdur o sırada işlenen kliplerde ({', '.join(DURDUR['yarim'][-3:])}) inceleme ve Parade sabitlemeyi kısa kesti; gözle kontrol et." if DURDUR["yarim"] else ""))
        log("\n".join([f"{kopya.GetName()} · {ne} · {sonuc} klibe uygulandı, {len(atlanan)} atlandı." + (f" ({ozet})" if ozet else "")]
                      + ([f"  {sahne_} ortak sahne bulundu; {duzelen} klip sahnesindeki diğer kliplere yaklaştırıldı."] if sahne_ else [])
                      + ["  " + satir for satir in atlanan]))
    finally:
        if km_once is not None:
            try:
                resolve.SetKeyframeMode(km_once)
            except Exception:
                pass
        durdurma_temizle()
        I["kamera"].CurrentIndex = kamera_once
        DURUM.pop("toplu_is", None)
        DURUM.pop("toplu_kayit", None)
        DURUM.pop("toplu_parcali", None)
        DURUM.pop("yakin", None)
        I["toplu"].Enabled = True


def scriptleri_yukle():
    grup = {"Renk": [], "Kurgu": [], "Medya": [], "Diğer": []}
    gorulen = set()
    kullanici = os.path.dirname(util_klasoru())
    genel = os.path.join(os.path.dirname(lut_koku()), "Fusion", "Scripts")
    for kok in (kullanici, genel):
        kok = os.path.realpath(kok)
        for dizin, alt, dosyalar in os.walk(kok):
            alt[:] = sorted(a for a in alt if not a.startswith((".", "_")))
            klasor = os.path.relpath(dizin, kok).split(os.sep)[0].lower()
            for dosya in sorted(dosyalar, key=str.casefold):
                ad, uz = os.path.splitext(dosya)
                if uz.lower() not in (".py", ".lua") or ad.startswith((".", "_")) or ad.casefold() in ("claude_renk", "claude_renk_paneli", "85 color lab"):
                    continue
                yol = os.path.realpath(os.path.join(dizin, dosya))
                kod = os.path.relpath(yol, kok)
                if kod.startswith(".." + os.sep) or kod.casefold() in gorulen or not os.path.isfile(yol):
                    continue
                gorulen.add(kod.casefold())
                isim = ad.casefold()
                if klasor == "color" or any(s in isim for s in ("renk", "color", "lut")):
                    tur = "Renk"
                elif klasor in ("media", "deliver") or any(s in isim for s in ("proxy", "media", "render", "export")):
                    tur = "Medya"
                elif klasor in ("cut", "edit") or any(s in isim for s in ("cut", "edit", "kurgu")):
                    tur = "Kurgu"
                else:
                    tur = "Diğer"
                grup[tur].append((ad.replace("_", " "), yol))
    DURUM["scriptler"] = [(ad, sorted(liste)) for ad, liste in grup.items() if liste]
    I["script_grup"].Clear()
    for ad, _ in DURUM["scriptler"]:
        I["script_grup"].AddItem(ad)
    if DURUM["scriptler"]:
        I["script_grup"].CurrentIndex = 0
    script_grup_degisti()


def script_grup_degisti(ev=None):
    gruplar = DURUM.get("scriptler", [])
    i = I["script_grup"].CurrentIndex
    liste = gruplar[i][1] if 0 <= i < len(gruplar) else []
    DURUM["script_listesi"] = liste
    I["script_sec"].Clear()
    for ad, _ in liste:
        I["script_sec"].AddItem(ad)
    if liste:
        I["script_sec"].CurrentIndex = 0
    else:
        I["script_sec"].AddItem("Kurulu script bulunamadı")
    I["script_ac"].Enabled = bool(liste)


def script_ac(ev=None):
    i = I["script_sec"].CurrentIndex
    liste = DURUM.get("script_listesi", [])
    if not 0 <= i < len(liste):
        return
    ad, yol = liste[i]
    if not os.path.isfile(yol):
        scriptleri_yukle()
        log(f"{ad} dosyası kurulu script klasöründe bulunamadı.")
        return
    try:
        fu.RunScript(yol)
    except Exception:
        log(f"{ad} başlatılamadı. Resolve’un Workspace → Scripts menüsünü kontrol et.")


def panel_yenile(ev=None):
    klip_bilgi()
    scriptleri_yukle()


def timeline_olc(tl):
    """Her klibin ortasına gidip ölçer; sonunda oynatma kafasını geri koyar."""
    eski = tl.GetCurrentTimecode()
    sonuc = []
    for it in tum_klipler(tl):
        oynatma_klibe(tl, it)
        t = thumb_olc(tl)
        if t:
            Y = max(M.luma(*t["n"]), 1e-3)
            t["rb"] = (t["n"][0] - t["n"][2]) / Y
            t["gm"] = (t["n"][1] - (t["n"][0] + t["n"][2]) / 2) / Y
            sonuc.append((it, t))
    try:
        tl.SetCurrentTimecode(eski)
    except Exception:
        pass
    return sonuc


def medyan(v):
    v = sorted(v)
    return v[len(v) // 2] if v else 0.0


def timeline_tara():
    proj, tl = ctx()
    if not tl:
        return
    log("Timeline taranıyor (her klibin ortası ölçülüyor)...")
    S = timeline_olc(tl)
    if not S:
        log("Ölçülemedi (Color sayfasında mısın?).")
        return
    m50, mrb, mgm, mst = (medyan([t[k] for _, t in S]) for k in ("q50", "rb", "gm", "sat"))
    miq = medyan([t["q90"] - t["q10"] for _, t in S])
    n = 0
    for it, t in S:
        neden = []
        if abs(t["q50"] - m50) > 0.08:
            neden.append("daha " + ("açık" if t["q50"] > m50 else "koyu"))
        if abs((t["q90"] - t["q10"]) - miq) > 0.12:
            neden.append("kontrast " + ("fazla" if t["q90"] - t["q10"] > miq else "az"))
        if abs(t["rb"] - mrb) > 0.07:
            neden.append("daha " + ("sıcak" if t["rb"] > mrb else "soğuk"))
        if abs(t["gm"] - mgm) > 0.05:
            neden.append("yeşil" if t["gm"] > mgm else "magenta")
        if mst > 0 and not 0.7 < t["sat"] / mst < 1.4:
            neden.append("doygunluk " + ("fazla" if t["sat"] > mst else "az"))
        if neden:
            n += 1
            log(f"  {klip_adi(it)}: " + ", ".join(neden))
    log(f"Tarama bitti: {len(S)} klip, {n} tanesi diğerlerinden farklı duruyor." + (" Hepsi tutarlı." if not n else
        " Düzeltmek için iyi bir klibi 'Bu klip referans' yap, sonra farklı olanı seçip eşle."))


RENKLER = ["Orange", "Teal", "Yellow", "Violet", "Lime", "Blue", "Apricot", "Pink", "Olive", "Navy", "Tan", "Purple", "Green", "Brown"]


def sahneleri_grupla():
    proj, tl = ctx()
    if not tl:
        return
    log("Sahneler gruplanıyor (benzer ışıktaki ardışık klipler aynı klip rengini alır)...")
    S = timeline_olc(tl)
    grup, onceki = 0, None
    for it, t in S:
        f = (t["q50"], t["rb"], t["gm"], t["sat"] * 4)
        if onceki is not None and math.dist(f, onceki) > 0.09:
            grup += 1
        onceki = f
        try:
            it.SetClipColor(RENKLER[grup % len(RENKLER)])
        except Exception:
            pass
    log(f"{len(S)} klip {grup + 1 if S else 0} sahneye ayrıldı. Her sahnede iyi bir klibi referans yap → 'Aynı renk etiketlileri eşle'.")


def versiyonlar():
    proj, tl, item = secili()
    if not item:
        return
    i0 = secili_stil()
    kat = STILLER[i0]["kategori"]
    ayni = [i for i, s_ in enumerate(STILLER) if s_["kategori"] == kat and i != i0]
    secim = [i0] + (ayni[:2] if len(ayni) >= 2 else [(i0 + 1) % len(STILLER), (i0 + 2) % len(STILLER)])
    adlar = []
    for n, i in enumerate(secim):
        ad = f"Claude {chr(65 + n)} - {STILLER[i]['ad']}"[:60]
        try:
            item.AddVersion(ad, 0)
            item.LoadVersionByName(ad, 0)
        except Exception as e:
            log(f"Versiyon oluşturulamadı ({e}).")
            return
        unut(item)
        klibe_uygula(item, i, DURUM["P"], sessiz=True, E=etkin_E(i) if n == 0 else STILLER[i])
        adlar.append(ad)
    item.LoadVersionByName(adlar[0], 0)
    unut(item)
    log("3 versiyon: " + " | ".join(adlar))
    log("Karşılaştırmak için: klibe sağ tık › Local Versions, ya da viewer'da Split Screen › Versions.")


def claude_oner():
    if (I["yorum"].CurrentIndex not in (YORUM_CODEX, YORUM_LMSTUDIO) and not os.path.exists(os.path.join(KIT, "claude_api_key.txt"))
            and not AB.claude_yolu()):
        log("Bunun için Claude Code (abonelik) ya da Claude API anahtarı gerekli.")
        return
    log("Claude kareye bakıyor...")
    try:
        P, st, notlar = claude_api("Bu kareye bak: mekanı, isik kaynagini, gunun saatini ve duyguyu tani; en uygun stili ve ayarlari sec.",
                                   dict(DURUM["P"]), secili_stil())
    except Exception as e:
        log(f"Claude'a ulaşılamadı ({e}).")
        return
    DURUM["P"] = P
    I["kategori"].CurrentIndex = 0
    stil_listesi_doldur(st)
    p_to_ui()
    for n_ in notlar:
        log(n_)
    klibe_uygula()


def lut_disari():
    k = I["kamera"].CurrentIndex
    w, d = I["calisma"].CurrentIndex, I["drt"].CurrentIndex
    E = etkin_E()
    ad = guvenli(E["ad"])
    kam = T["kameralar"][k][0] if log_kamera(k) else ("dlogm_lookonly" if k == K_DLOGM else "rec709")
    yol = os.path.join(KIT, "LUT_disari", f"Claude_{ad}_{kam}.cube")
    M.tam_lut(yol, E, DURUM["P"], T, k=k if log_kamera(k) else None, w=w, d=d, n=33, baslik=f"Claude {E['ad']} ({KAMERALAR[k]})")
    hedef = os.path.join(CL, "Disari")
    os.makedirs(hedef, exist_ok=True)
    shutil.copy(yol, hedef)
    try:
        resolve.GetProjectManager().GetCurrentProject().RefreshLUTList()
    except Exception:
        pass
    log(f"LUT hazır: 85 Color Lab/LUT_disari/{os.path.basename(yol)} (33³). Set monitörüne ya da kameraya yükleyebilirsin.")
    if k == K_DLOGM:
        log("  Not: D-Log M için bu LUT yalnız look; monitörde önce DJI'nin D-Log M → Rec.709 LUT'u, sonra bu.")
    elif log_kamera(k):
        log(f"  Giriş: {KAMERALAR[k]} log. 02 DENGE ve 03 ELLE'deki klip ayarları LUT'ta yok (sette olmaz zaten).")


def cikis_luts():
    yol = M.cikis_lutleri(os.path.join(CL, "Cikis"))
    try:
        resolve.GetProjectManager().GetCurrentProject().RefreshLUTList()
    except Exception:
        pass
    log("Çıkış LUT'ları LUT/Claude/Cikis klasöründe: " + ", ".join(os.path.basename(v) for v in yol.values()))
    log("  Kullanım: timeline node'unun en sonuna ya da Project Settings › Color Management › Output LUT. "
        "Sadece o çıkışı alırken aç; grade'i Rec.709 Gamma 2.4'te yap.")


def teslim_kontrolu():
    log("TESLİM KONTROLÜ")
    log("  YouTube/web: Rec.709, Gamma 2.4 ile grade; Deliver'da renk etiketi Rec.709-A (Mac'te soluk görünmeyi önler) "
        "ya da 'Cikis_Web' LUT'u. H.265 10-bit ya da H.264 yüksek bit hızı.")
    log("  Instagram/telefon: Web ayarı + 'Cikis_Instagram_telefon' LUT'u; metin ve yüzler küçük ekranda okunur olsun.")
    log("  TV/yayın: Rec.709 Gamma 2.4, Data Levels: Video; ışıklar 10-bit legal'de 940'ı (tam aralıkta ~1019) aşmasın, "
        "doygunluk taşmasın (Color › Broadcast Safe açılabilir).")
    log("  Sinema (DCP): grade Rec.709'da ise Resolve CST ile P3-D65 Gamma 2.6'ya çevir; mümkünse karanlık odada, kalibre monitörde son kontrol.")
    proj, tl, item = secili(log_yoksa=False)
    t = thumb_olc(tl) if item else None
    if t:
        tv = max(t["tavan"]) * 1023
        log(f"  Bu klip: beyaz tavan {tv:.0f}" + ("  ! yayın için yüksek, Beyaz'ı biraz indir" if tv > 1012 else " (uygun)")
            + f", doygunluk %{t['sat'] * 200:.1f}" + ("  ! yüksek" if t["sat"] * 200 > 18 else ""))


def stil_disari():
    if not os.path.exists(KSTIL):
        log("Henüz kendi stilin yok ('Kendi stilim olarak kaydet' ile oluştur).")
        return
    D = json.load(open(KSTIL, encoding="utf-8"))
    yol = os.path.join(PAYLAS, "Claude_Stillerim_" + datetime.datetime.now().strftime("%Y%m%d_%H%M") + ".json")
    with open(yol, "w", encoding="utf-8") as fh:
        json.dump({"surum": 1, "kaynak": "Claude Renk", "stiller": D.get("stiller", [])}, fh, ensure_ascii=False, indent=1)
    log(f"{len(D.get('stiller', []))} stil dışa aktarıldı: 85 Color Lab/paylasim/{os.path.basename(yol)}. "
        "Bu dosyayı gönder; alan kişi kendi 'paylasim/gelen' klasörüne koyup 'Paylaşılan stilleri içe aktar'ı çalıştırır.")


def stil_iceri():
    gelen = sorted(glob.glob(os.path.join(PAYLAS, "gelen", "*.json")))
    if not gelen:
        log("85 Color Lab/paylasim/gelen klasörü boş. Sana gelen stil dosyasını oraya koy.")
        return
    D = json.load(open(KSTIL, encoding="utf-8")) if os.path.exists(KSTIL) else {"stiller": []}
    var = {s_["id"] for s_ in D["stiller"]}
    n = 0
    os.makedirs(os.path.join(PAYLAS, "gelen", "eklendi"), exist_ok=True)
    for f in gelen:
        try:
            for s_ in json.load(open(f, encoding="utf-8")).get("stiller", []):
                if not s_.get("id") or not s_.get("temel"):
                    continue
                while s_["id"] in var:
                    s_["id"] += "_2"
                var.add(s_["id"])
                D["stiller"].append(s_)
                n += 1
        except (OSError, ValueError) as e:
            log(f"{os.path.basename(f)} okunamadı ({e}).")
            continue
        shutil.move(f, os.path.join(PAYLAS, "gelen", "eklendi", os.path.basename(f)))
    with open(KSTIL, "w", encoding="utf-8") as fh:
        json.dump(D, fh, ensure_ascii=False, indent=1)
    STILLER[:] = stilleri_yukle()
    kategori_doldur()
    karistir_doldur()
    stil_listesi_doldur(0)
    log(f"{n} stil eklendi (Kendi Stillerim).")


def test_karti():
    yol = os.path.join(KIT, "Test_Karti.png")
    if not os.path.exists(yol):
        log("Test_Karti.png bulunamadı (85 Color Lab klasöründe olmalı).")
        return
    proj, tl = ctx()
    try:
        proj.GetMediaPool().ImportMedia([yol])
        log("Test kartı Media Pool'a eklendi. Timeline'a koy ve monitörde bak:")
    except Exception:
        log("Test kartını Media Pool'a sürükle (85 Color Lab/Test_Karti.png). Monitörde bak:")
    log("  • gri basamakların hepsi ayrı görünmeli (en koyu 2 ve en açık 2 dahil) • gri rampada renk olmamalı "
        "• ten kartları doğal görünmeli • waveform'da basamaklar düz çizgi olmalı.")


def acikla_simdi():
    for satir in M.acikla(etkin_E(), DURUM["P"]):
        log("  " + satir)


# ------------------------------------------------------------------ güvenli deneme, rapor, HDR, renk planı

def guvenli_deneme(ad_ek="DENEME"):
    """Şu anki timeline'ın kopyasını açar ve ona geçer: asıl timeline'a dokunulmaz."""
    proj, tl = ctx()
    if not tl:
        log("Açık timeline yok.")
        return None
    ad = f"{tl.GetName()}_CLAUDE_{ad_ek}_{datetime.datetime.now():%H%M}"
    try:
        yeni = tl.DuplicateTimeline(ad)
    except Exception:
        yeni = None
    if not yeni:
        log("Timeline kopyalanamadı (Resolve 18.5 ve sonrası gerekir). Elle: Media Pool'da timeline'a sağ tık › Duplicate Timeline.")
        return None
    proj.SetCurrentTimeline(yeni)
    log(f"Güvenli deneme: '{ad}' açıldı, şimdi bunun üzerinde çalışıyorsun. Asıl timeline '{tl.GetName()}' olduğu gibi duruyor.")
    return yeni


def _tc(kare, fps):
    r = max(1, int(round(fps)))
    return f"{kare // (r * 3600):02d}:{(kare // (r * 60)) % 60:02d}:{(kare // r) % 60:02d}:{kare % r:02d}"


def _html(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def proje_raporu():
    """Timeline'daki her klibe ne yapıldığını (kamera, stil, ayarlar, sahne) bir sayfada toplar. Tarayıcıda açılır;
    Dosya › Yazdır › PDF olarak kaydet ile PDF olur."""
    proj, tl = ctx()
    if not tl:
        log("Açık timeline yok.")
        return
    H = hafiza_oku()
    KL, KM, SH = H.get("klipler", {}), H.get("kamera", {}), H.get("sahne", {})
    try:
        fps = float(str(tl.GetSetting("timelineFrameRate")).split()[0] or 25)
    except Exception:
        fps = 25.0
    satir, say, n = [], {}, 0
    for ti in range(1, tl.GetTrackCount("video") + 1):
        for it in tl.GetItemListInTrack("video", ti) or []:
            n += 1
            ad = klip_adi(it)
            k = KL.get(ad) or {}
            E = next((s_ for s_ in STILLER if s_["id"] == k.get("stil")), None)
            P = dict(M.VARSAYILAN, **(k.get("P") or {}))
            km = KM.get(ad)
            kam = KAMERALAR[km] if isinstance(km, int) and 0 <= km < len(KAMERALAR) else "—"
            if E:
                say[E["ad"]] = say.get(E["ad"], 0) + 1
            try:
                renk = it.GetClipColor() or ""
            except Exception:
                renk = ""
            ayar = (f"güç {P['guc']:.2f} · kontrast {P['kontrast']:+.2f} · doygunluk {P['doy']:.2f} · sıcaklık {P['sicaklik']:+.1f}"
                    + (" · Parçalı" if P.get("parcali") else "")) if E else "—"
            satir.append(f"<tr><td>{n}</td><td>{_tc(int(it.GetStart()), fps)}</td><td>{_html(ad)}</td><td>{_html(kam)}</td>"
                         f"<td>{_html(SH.get(ad, ''))}</td><td>{_html(E['ad'] if E else 'Claude uygulanmadı')}</td>"
                         f"<td>{_html(ayar)}</td><td>{_html(renk)}</td></tr>")
    tarih = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    ozet = "".join(f"<li>{_html(a)}: {c} klip</li>" for a, c in sorted(say.items(), key=lambda x: -x[1]))
    plan_notu = ""
    pl = sorted(glob.glob(os.path.join(PLAN, "*.json")), key=os.path.getmtime)
    if pl:
        try:
            pj = json.load(open(pl[-1], encoding="utf-8"))
            plan_notu = (f"<h2>Renk planı</h2><p>{_html(pj.get('ozet', ''))}</p><ul>"
                         + "".join(f"<li><b>{_html(sh.get('ad', ''))}</b> — {_html(sh.get('duygu', ''))}. {_html(sh.get('not', ''))}</li>"
                                   for sh in pj.get("sahneler", [])) + "</ul>")
        except Exception:
            pass
    html = f"""<!doctype html><html lang="tr"><head><meta charset="utf-8"><title>Renk raporu - {_html(proj.GetName())}</title>
<style>body{{font:12px -apple-system,Helvetica,sans-serif;margin:28px;color:#111}}h1{{font-size:20px;margin:0}}
h2{{font-size:14px;margin:22px 0 6px}}.alt{{color:#666;margin:4px 0 16px}}table{{border-collapse:collapse;width:100%}}
th,td{{border-bottom:1px solid #ddd;padding:5px 6px;text-align:left;vertical-align:top}}th{{background:#f3f3f3}}
@media print{{body{{margin:12mm}}tr{{page-break-inside:avoid}}}}</style></head><body>
<h1>Renk raporu — {_html(proj.GetName())}</h1><div class="alt">Timeline: {_html(tl.GetName())} · {n} klip · {tarih} · 85 Color Lab</div>
<h2>Kullanılan stiller</h2><ul>{ozet or '<li>Henüz Claude stili uygulanmadı.</li>'}</ul>{plan_notu}
<h2>Klipler</h2><table><tr><th>#</th><th>Başlangıç</th><th>Klip</th><th>Kamera</th><th>Sahne</th><th>Stil</th><th>Ayarlar</th><th>Etiket</th></tr>
{''.join(satir)}</table></body></html>"""
    yol = os.path.join(RAPOR, f"{guvenli(proj.GetName())}_{guvenli(tl.GetName())}_{datetime.datetime.now():%Y%m%d_%H%M}.html")
    with open(yol, "w", encoding="utf-8") as fh:
        fh.write(html)
    log(f"Rapor hazır: 85 Color Lab/raporlar/{os.path.basename(yol)}. Tarayıcıda Dosya › Yazdır › 'PDF olarak kaydet' ile PDF olur.")
    try:
        import subprocess
        subprocess.Popen(["open", yol] if sys.platform == "darwin" else ["xdg-open", yol])
    except Exception:
        pass


def hdr_versiyonu():
    yol = M.hdr_lutleri(os.path.join(CL, "Cikis"))
    try:
        resolve.GetProjectManager().GetCurrentProject().RefreshLUTList()
    except Exception:
        pass
    log("HDR çıkış LUT'ları LUT/Claude/Cikis klasöründe: " + ", ".join(os.path.basename(v) for v in yol.values()))
    log("  Grade yine Rec.709 Gamma 2.4'te kalır; HDR'ı yalnız teslimde alırsın. Önce ayrı bir timeline kopyası aç "
        "(Araçlar › Güvenli deneme), timeline node'unun en sonuna LUT'u koy.")
    log("  PQ (HDR10, YouTube HDR): orta tonlar BT.2408 ölçeğinde, en parlak ışıklar 600 nite açılır. Deliver: Rec.2020 / ST2084, "
        "H.265 10-bit; renk etiketleri Rec.2020 + ST2084, MaxCLL 600 nit civarı.")
    log("  HLG (yayın, telefon): beyaz %75 sinyale oturur, genişletme yok; HDR olmayan ekranlarda da düzgün görünür. "
        "Deliver: Rec.2020 / HLG.")
    log("  Gerçek bir HDR monitörle kontrol etmeden teslim etme; MacBook ekranı HDR gösterir ama referans değildir.")


def belge_metni(yol):
    uz = os.path.splitext(yol)[1].lower()
    if uz in (".txt", ".md", ".json", ".fountain", ".srt"):
        return open(yol, encoding="utf-8", errors="replace").read()
    if uz == ".docx":
        import zipfile
        x = zipfile.ZipFile(yol).read("word/document.xml").decode("utf-8", "replace")
        x = re.sub(r"</w:p>", "\n", x)
        x = re.sub(r"<w:tab/>", "\t", x)
        return re.sub(r"<[^>]+>", "", x).replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
    if uz == ".pdf":
        raise RuntimeError("PDF'i panel okuyamıyor: .txt ya da .docx olarak kaydet, ya da PDF'i Claude sohbetine yükleyip 'renk planı çıkar' de")
    raise RuntimeError(f"{uz} okunamıyor: .txt, .md, .docx ya da .json kullan")


def timeline_klipleri():
    proj, tl = ctx()
    out = []
    try:
        fps = float(str(tl.GetSetting("timelineFrameRate")).split()[0] or 25)
    except Exception:
        fps = 25.0
    for ti in range(1, tl.GetTrackCount("video") + 1):
        for it in tl.GetItemListInTrack("video", ti) or []:
            try:
                renk = it.GetClipColor() or ""
            except Exception:
                renk = ""
            try:
                km = kamera_tahmin(it)[0]
            except Exception:
                km = None
            out.append({"ad": klip_adi(it), "baslangic": _tc(int(it.GetStart()), fps), "sure_sn": round(it.GetDuration() / fps, 1),
                        "etiket": renk, "kamera": KAMERALAR[km] if isinstance(km, int) and 0 <= km < len(KAMERALAR) else "bilinmiyor",
                        "_it": it})
    return out


PLAN_ISTEM = """Asagidaki belge bir filmin senaryosu, yonetmen notu ya da baska bir yapay zekanin yazdigi renk tarifi.
Timeline'daki klipler (ad, baslangic, sure, renk etiketi, kamera): {klipler}
Kullanilabilir stiller (indeks: ad): {stiller}
Gorev: belgeden filmin duygusal akisini cikar, sahne sahne renk plani yap ve klipleri sahnelere esle (ada, siraya, sureye, etikete bakarak;
emin olmadigin klibi bos birak). Her sahne icin bir stil ve gerekirse P ayarlari sec. Ten 123 derece cizgisinde kalsin; {golge_kural}
sicak/altin tonlar tercih edilir; parade 0 ve 1023'e dayanmasin.
Yalniz JSON dondur: {{"ozet": "filmin renk yayi (2-3 cumle)", "sahneler": [{{"ad": "sahne adi", "duygu": "kisa", "stil": <indeks>,
"P": {{degisen anahtarlar}}, "klipler": ["klip adi", ...], "renk_etiketi": "<varsa, ornegin Orange>", "not": "neden (1 cumle)"}}]}}
BELGE:
{metin}"""


def plan_cikar():
    """belgeler/ klasöründeki en yeni belgeden sahne sahne renk planı çıkarır → planlar/."""
    belgeler = sorted([f for f in glob.glob(os.path.join(BELGE, "*")) if os.path.isfile(f)], key=os.path.getmtime)
    if not belgeler:
        log("Belge yok. Senaryoyu, yönetmen notunu ya da başka bir yapay zekânın yazdığı renk tarifini "
            "'~/Library/Application Support/85 Color Lab/belgeler' klasörüne koy (.txt, .md, .docx), sonra tekrar çalıştır.")
        log("  Ya da belgeyi Claude sohbetine yükleyip 'renk planı çıkar' de; Claude planı 'planlar' klasörüne yazar, sonra 'Renk planını uygula'.")
        return
    yol = belgeler[-1]
    try:
        metin = belge_metni(yol)
    except Exception as e:
        log(f"{os.path.basename(yol)}: {e}")
        return
    ad = os.path.splitext(os.path.basename(yol))[0]
    hedef = os.path.join(PLAN, guvenli(ad) + "_plan.json")
    # 1) belge zaten bir plan (başka bir yapay zekâdan JSON)
    try:
        j = json.loads(metin)
        if isinstance(j, dict) and j.get("sahneler"):
            json.dump(dict(j, kaynak=os.path.basename(yol)), open(hedef, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            log(f"{os.path.basename(yol)} hazır bir plan: {len(j['sahneler'])} sahne. Araçlar › 'Renk planını uygula'.")
            return
    except ValueError:
        pass
    kf = os.path.join(KIT, "claude_api_key.txt")
    # 2) Claude (API ya da abonelik) belgeyi okuyup sahne planı çıkarır. Kısa tarif, seçilmedikçe yerelde okunur.
    if (os.path.exists(kf) or I["yorum"].CurrentIndex == YORUM_CODEX
            or ((I["yorum"].CurrentIndex == YORUM_ABONELIK or len(metin) > 3000) and AB.claude_yolu())):
        log(f"Claude {os.path.basename(yol)} belgesini okuyor ({len(metin)} karakter)...")
        try:
            kl = [{k_: v for k_, v in x.items() if k_ != "_it"} for x in timeline_klipleri()]
            istem = PLAN_ISTEM.format(golge_kural=golge_teal_notu(), klipler=json.dumps(kl, ensure_ascii=False)[:20000],
                                      stiller="; ".join(f"{i}:{s_['ad']}" for i, s_ in enumerate(STILLER) if not s_.get("kutuphane")), metin=metin[:60000])
            txt = claude_metin(bilgi_metni(), istem, max_tokens=6000, sure=180, rol="ust")
            j = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
        except Exception as e:
            log(f"Claude'a ulaşılamadı ({e}).")
            return
        j["kaynak"] = os.path.basename(yol)
        json.dump(j, open(hedef, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        log("Renk planı: " + j.get("ozet", ""))
        for sh in j.get("sahneler", []):
            st = sh.get("stil")
            stad = STILLER[int(st)]["ad"] if isinstance(st, (int, float)) and 0 <= int(st) < len(STILLER) else str(st)
            log(f"  • {sh.get('ad', '')}: {stad} · {len(sh.get('klipler') or [])} klip{(' + etiket ' + sh['renk_etiketi']) if sh.get('renk_etiketi') else ''}"
                f" — {sh.get('not', '')}")
        log("Uygun görürsen Araçlar › 'Renk planını uygula' (kopya timeline'da çalışır).")
        return
    # 3) API yok: kısa bir renk tarifiyse yerel yorumlayıcı panele yükler (uygulamaz)
    if len(metin) <= 3000:
        P, st, notlar = K.yorumla(metin, dict(DURUM["P"]), secili_stil(), STILLER)
        if notlar:
            DURUM["P"] = P
            if st != secili_stil():
                I["kategori"].CurrentIndex = 0
                stil_listesi_doldur(st)
            p_to_ui()
            log(f"{os.path.basename(yol)} renk tarifi olarak okundu: " + "; ".join(notlar) + ". Beğenirsen 'Rengi oluştur'a bas.")
            return
    log(f"{os.path.basename(yol)} uzun bir belge; sahne planı için Claude gerekiyor. İki yol: Gelişmiş › Yazı kutusu › Claude API anahtarı, "
        "ya da belgeyi Claude sohbetine yükleyip 'renk planı çıkar' de (Claude planı 'planlar' klasörüne yazar).")


def plan_uygula():
    """planlar/ klasöründeki en yeni planı, timeline'ın KOPYASINDA sahne sahne uygular."""
    pl = sorted(glob.glob(os.path.join(PLAN, "*.json")), key=os.path.getmtime)
    if not pl:
        log("Plan yok: önce Araçlar › 'Belgeden renk planı çıkar' ya da Claude sohbetinde 'renk planı çıkar'.")
        return
    try:
        pj = json.load(open(pl[-1], encoding="utf-8"))
    except Exception as e:
        log(f"Plan okunamadı ({e}).")
        return
    if not guvenli_deneme("PLAN"):
        return
    klipler = timeline_klipleri()
    H = hafiza_oku()
    SH = H.setdefault("sahne", {})
    toplam = 0
    for sh in pj.get("sahneler", []):
        st = sh.get("stil")
        if isinstance(st, (int, float)) and 0 <= int(st) < len(STILLER):
            st = int(st)
        else:
            st = next((i for i, s_ in enumerate(STILLER) if s_["id"] == st or s_["ad"] == st), secili_stil())
        P = dict(M.VARSAYILAN, **{k_: v for k_, v in (sh.get("P") or {}).items() if k_ in M.VARSAYILAN or k_ == "parcali"})
        adlar = set(sh.get("klipler") or [])
        et = sh.get("renk_etiketi")
        hedef = [x for x in klipler if x["ad"] in adlar or (et and x["etiket"] == et)]
        for x in hedef:
            try:
                km = kamera_tahmin(x["_it"])[0]
            except Exception:
                km = None
            if km is None or klibe_git_kur(ctx()[1], x["_it"], STILLER[st], P, km):
                klibe_uygula(x["_it"], st, P, km, sessiz=True)
            SH[x["ad"]] = sh.get("ad", "")
        toplam += len(hedef)
        log(f"  • {sh.get('ad', '')}: {STILLER[st]['ad']} → {len(hedef)} klip")
    try:
        H2 = hafiza_oku()
        H2["sahne"] = SH
        with open(hafiza_yolu(), "w", encoding="utf-8") as fh:
            json.dump(H2, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass
    log(f"Renk planı uygulandı: {toplam} klip ({os.path.basename(pl[-1])}). Asıl timeline'a dokunulmadı; "
        "beğenmediğin klipte '↶ Geri al' ya da panelden düzelt. Araçlar › 'Proje raporu' planı da yazar.")


# ------------------------------------------------------------------ adım adım: 1 sıcaklık → 2 ışık → 3 CST → 4 look
# Her adım kendi node'unda ve Resolve'un kendi aracında görünür. Sıcaklık ve ışık: 02 DENGE, Primaries (Color Wheels'ta
# Offset ya da Gain). CST: 01 CST IN ve 04 DRT. Look: 05'ten sona ve 03 ELLE. Bir düğmeye tekrar basınca o adım kareyi yeniden
# ölçüp yeniden yapar; her basışta başka bir ölçüm yöntemi dener. Qualifier, Power Window ve ikincil araçlara dokunulmaz.

ADIM_SIC = [("nötr alanlar", "orta tonlardaki renksiz yüzeyler beyaz/gri olsun"),
            ("beyaz nokta", "en parlak renksiz yerler (bulut, duvar, gömlek) beyaz olsun"),
            ("gölgeler", "koyu alanlar renk kaymasız olsun (istenmeyen teal/mavi kalmasın)")]
ADIM_ISIK = [("dengeli", 0.42, "siyahlar alt çizgiye, beyazlar üst çizgiye, orta tonlar ortaya"),
             ("daha aydınlık", 0.47, "uçlar çizgilerde, orta tonlar biraz yukarıda"),
             ("daha koyu", 0.37, "uçlar çizgilerde, orta tonlar biraz aşağıda, daha dramatik")]
LUMA_K = (0.2126, 0.7152, 0.0722)


def node_dolu(g, i):
    """Node'da panelin dönüşümü ya da look'u var mı: LUT'lu ağaçta LUT, gerçek ağaçta herhangi bir araç."""
    return bool(g.GetLUT(i) or (gercek(g) and g.GetToolsInNode(i)))


def adim_durum(item):
    """Klip başına adım durumu. Önceden (adım modu olmadan) look uygulanmış klipte sıcaklık/ışık 'önceden' (-2) sayılır:
    UYGULA onları yeniden ölçüp 02'deki eşleştirmeyi ezmesin; düğmeye basılırsa ölçülür."""
    A = DURUM.setdefault("adim", {})
    kid = klip_kimlik(item)
    if kid not in A:
        g = item.GetNodeGraph(1)  # ada değil klibin kendi node'larına bak: aynı adlı başka klip ya da sıfırlanmış renk yanıltmasın
        once = g.GetNumNodes() >= 9 and node_dolu(g, 5)
        A[kid] = {"wb": [0.0, 0.0, 0.0], "poz": 0.0, "kon": 1.0, "gam": 1.0, "ys": -2 if once else -1, "yi": -2 if once else -1,
                  "lut": once, "look": once}
    return A[kid]


def _sonraki(i, n):
    return 0 if i < 0 else (i + 1) % n


DENGE_PIVOT = 0.4  # yalnız yedek: çalışma uzayı bilinmiyorsa; normalde M.orta_gri_pivot() (uzayın %18 orta grisi)


def _denge_cdl(S, ekran):
    kon, gam = S.get("kon", 1.0), S.get("gam", 1.0)
    if ekran:
        return {"s": [2.0 ** S["wb"][i] * kon for i in range(3)], "o": [S["poz"]] * 3, "p": gam, "sat": S.get("sat", 1.0)}
    return {"s": [kon] * 3, "o": [S["wb"][i] + S["poz"] + M.orta_gri_pivot(None, DENGE_PIVOT) * (1 - kon) for i in range(3)], "p": gam, "sat": S.get("sat", 1.0)}


def _denge_yaz(item, S, ekran):
    """Sıcaklık ve ışık birlikte 02 DENGE'ye, Resolve'un Primaries'ine (CDL): Gain = Slope, Lift/Offset = Offset,
    Gamma = Power. Log klipte sıcaklık ve pozlama Offset'te, kontrast pivot etrafında; Rec.709'da sıcaklık Gain'de."""
    return cdl_yaz(item, 2, _denge_cdl(S, ekran))


def _adim_hazirla(item):
    """Claude ağacını hazırlar. Yeni kurulan ağaçta look (05–10) ve dönüşüm (01, 04) kapalı başlar: adımlar sırayla açar."""
    if katman_nodlari():
        log("Adım adım mod Grup ve Timeline tarzında yok (look paylaşılan grafikte): Klasik ya da Sade tarzına geç.")
        return None
    g = item.GetNodeGraph(1)
    n = g.GetNumNodes() if g else 0
    if not claude_agaci(g):
        if n > 1:
            log(f"Bu klipte {n} node var ve Claude ağacı değil; adım adım için tek node'lu ya da Claude ağaçlı bir klip seç.")
            return None
        g = agac(item, g)
        if not g:
            if not sablon_yolu():
                log("Adım adım için node şablonu gerekiyor (Gelişmiş › '9 node şablonunu kaydet').")
            return None
        DURUM.setdefault("adim", {})[klip_kimlik(item)] = {"wb": [0.0, 0.0, 0.0], "poz": 0.0, "kon": 1.0, "gam": 1.0,
                                                          "ys": -1, "yi": -1,
                                                          "lut": False, "look": False}
        for i in [1, 4] + list(range(5, g.GetNumNodes() + 1)):
            g.SetNodeEnabled(i, False)
        unut(item)
        cdl_yaz(item, 2, {"s": [1.0, 1.0, 1.0], "o": [0.0, 0.0, 0.0], "p": 1.0, "sat": 1.0})
    return g


def _adim_olc(tl, k, cevir):
    """Kareyi ölçmek için pikseller (0–1). Dönüşüm node'ları kapalıysa log görüntü Python'da ekrana çevrilir."""
    t = thumb_ham(tl)
    if not t:
        return None
    w, h, raw = t
    n = w * h
    f = giris_fn(k) if cevir else None
    px = []
    for i in range(0, n, max(1, n // 5000)):
        if 3 * i + 2 >= len(raw):
            break
        p = (raw[3 * i] / 255.0, raw[3 * i + 1] / 255.0, raw[3 * i + 2] / 255.0)
        if f:
            p = tuple(min(1.0, max(0.0, v)) for v in f(*p))
        px.append(p)
    return px


def _notr_ort(px, yontem):
    """Seçilen yönteme göre 'renksiz olması gereken' piksellerin ortalaması (None: yeterli piksel yok)."""
    def kroma(p):
        y = M.luma(*p)
        return math.hypot((p[2] - y) / 1.8556, (p[0] - y) / 1.5748), y
    kc = [(kroma(p), p) for p in px]
    if yontem == 0:
        return notr_olc(px)
    if yontem == 1:
        aday = sorted(((y, c, p) for (c, y), p in kc if 0.25 < y < 0.97), key=lambda x: -x[0])[:max(30, len(kc) // 25)]
        aday = sorted(aday, key=lambda x: x[1])[:max(15, len(aday) // 2)]
    else:
        ys = sorted(y for (c, y), p in kc)
        ust = ys[int(0.2 * (len(ys) - 1))] if ys else 0
        aday = [(y, c, p) for (c, y), p in kc if 0.025 < y <= max(ust, 0.05)]
    if len(aday) < 15:
        return None
    return [sum(a[2][i] for a in aday) / len(aday) for i in range(3)]


def _look_kapat(g, S):
    """Ölçüm sırasında look kapalı (sıcaklık ve ışık look'suz görüntüde ölçülür); sonra eski haline döner."""
    kapanan = []
    if S["look"]:
        for i in range(5, g.GetNumNodes() + 1):
            if g.SetNodeEnabled(i, False):
                kapanan.append(i)
        katman_kapat()
        kapanan.append("K")  # paylaşılan katman da kapatıldı: _look_ac geri açar
        dinlen(0.6)
    return kapanan


def _look_ac(g, kapanan):
    for i in kapanan:
        if i == "K":
            katman_ac()
        else:
            g.SetNodeEnabled(i, True)
    onuncu_node(g, DURUM["P"])


def adim_sicaklik(ev=None, sirada=False):
    proj, tl, item = secili()
    if not item:
        return False
    g = _adim_hazirla(item)
    if not g:
        return False
    S = adim_durum(item)
    k = I["kamera"].CurrentIndex
    ekran = k == K_REC709
    S["ys"] = _sonraki(S["ys"], len(ADIM_SIC))
    ad, tarif = ADIM_SIC[S["ys"]]
    yedek_al(item, "sicaklik")
    kapanan = _look_kapat(g, S)
    S["wb"] = [0.0, 0.0, 0.0]
    hata, tur = None, 0
    try:
        for tur in range(6):
            if not _denge_yaz(item, S, ekran):
                return False
            dinlen(0.5)
            px = _adim_olc(tl, k, not S["lut"])
            if not px:
                log("Kare okunamadı (Color sayfasında mısın?).")
                return False
            n_ = _notr_ort(px, S["ys"])
            if n_ is None:
                log(f"'{ad}' için karede yeterli alan yok; nötr alanlara göre ölçüyorum.")
                S["ys"], (ad, tarif) = 0, ADIM_SIC[0]
                n_ = _notr_ort(px, 0)
            if n_ is None:
                log("Karede gri ya da beyaz yüzey yok; sıcaklık değiştirilmedi.")
                break
            y = M.luma(*n_)
            if y <= 1e-3:
                break
            hata = max(abs(v - y) for v in n_) / y
            if hata < 0.012:
                break
            for i in range(3):
                S["wb"][i] += 0.8 * math.log2(y / max(n_[i], 1e-3)) if ekran else 0.6 * (y - n_[i])
            ort = sum(LUMA_K[i] * S["wb"][i] for i in range(3))
            S["wb"] = [min(0.6 if ekran else 0.08, max(-0.6 if ekran else -0.08, v - ort)) for v in S["wb"]]
        if not _denge_yaz(item, S, ekran):
            return False
    finally:
        _look_ac(g, kapanan)
    birim = "Gain (stop)" if ekran else "Offset"
    log(f"1 Sıcaklık · {ad}: {tarif}. 02 DENGE › Primaries {birim}: R {S['wb'][0]:+.3f}  G {S['wb'][1]:+.3f}  B {S['wb'][2]:+.3f}"
        f" ({tur + 1} ölçüm, kalan kayma %{(hata or 0) * 100:.1f}).")
    if not sirada:
        log(f"  Beğenmezsen tekrar bas: bu sefer '{ADIM_SIC[_sonraki(S['ys'], len(ADIM_SIC))][0]}' yöntemiyle yeniden ölçer.")
    adim_goster(item)
    return True


ISIK_TABAN, ISIK_TAVAN = 0.045, 0.94   # parade çizgileri: siyahlar ~46'ya, beyazlar ~962'ye


def _ham_kare(item, g, tl, S, adet=1500):
    """02 DENGE nötr, look ve dönüşüm kapalıyken kameranın ham karesi (log ya da Rec.709). Sonra her şey eski haline döner."""
    kapat = list(range(5, g.GetNumNodes() + 1)) if S["look"] else []
    if S["lut"]:
        kapat += [i for i in (1, 4) if node_dolu(g, i)]
    kapanan = [i for i in kapat if g.SetNodeEnabled(i, False)]
    cdl_yaz(item, 2, {"s": [1.0, 1.0, 1.0], "o": [0.0, 0.0, 0.0], "p": 1.0, "sat": 1.0})
    kt_ = bool(S["look"])
    try:
        if kt_:
            katman_kapat()
        dinlen(0.7)
        t = thumb_ham(tl)
    finally:
        if kt_:
            katman_ac()
        for i in kapanan:
            g.SetNodeEnabled(i, True)
        onuncu_node(g, DURUM["P"])
    if not t:
        return None
    w, h, raw = t
    n = w * h
    adim_ = max(1, n // adet)
    return [(raw[3 * i] / 255.0, raw[3 * i + 1] / 255.0, raw[3 * i + 2] / 255.0) for i in range(0, n, adim_) if 3 * i + 2 < len(raw)]


def _benzet(ham, c, cevir):
    """Ham piksellere 02'nin CDL'ini ve (varsa) kamera dönüşümünü Python'da uygular: Resolve'a yazmadan sonucu görmek için."""
    nabiz()
    s_, o_, p_ = c["s"], c["o"], c["p"]
    cikti = []
    for px in ham:
        v = [max(0.0, px[i] * s_[i] + o_[i]) ** p_ for i in range(3)]
        if cevir:
            v = cevir(*v)
        cikti.append((min(1.0, max(0.0, v[0])), min(1.0, max(0.0, v[1])), min(1.0, max(0.0, v[2]))))
    return cikti


def _seviye(px):
    """Parade özeti: en koyu kanal tabanı, en parlak kanal tavanı (%0.2 / %99.8) ve orta ton (luma medyanı)."""
    ic = [p for p in px if M.luma(*p) > 0.008] or px
    n = len(ic)
    kan = [sorted(p[i] for p in ic) for i in range(3)]
    Y = sorted(M.luma(*p) for p in ic)
    q = lambda L, f: L[min(n - 1, max(0, int(f * (n - 1))))]
    return min(q(kan[i], 0.002) for i in range(3)), max(q(kan[i], 0.998) for i in range(3)), q(Y, 0.5)


def _en_iyi(f, x0, adim_, alt, ust, tur=220):
    """Nelder–Mead (sınırlı): üç ayarı birlikte arar; biri değişince diğerlerinin de birlikte kayması gereken durumlar için."""
    sinirla = lambda v: [min(ust[i], max(alt[i], v[i])) for i in range(len(v))]
    n = len(x0)
    pts = [sinirla(list(x0))] + [sinirla([x0[j] + (adim_[j] if j == i else 0.0) for j in range(n)]) for i in range(n)]
    vals = [f(list(p_)) for p_ in pts]
    for _ in range(tur):
        sira = sorted(range(n + 1), key=lambda i: vals[i])
        pts, vals = [pts[i] for i in sira], [vals[i] for i in sira]
        if abs(vals[-1] - vals[0]) < 1e-9 and max(abs(pts[-1][j] - pts[0][j]) for j in range(n)) < 1e-4:
            break
        mer = [sum(p_[j] for p_ in pts[:-1]) / n for j in range(n)]
        yan = sinirla([mer[j] + (mer[j] - pts[-1][j]) for j in range(n)])
        fy = f(yan)
        if fy < vals[0]:
            gen = sinirla([mer[j] + 2 * (mer[j] - pts[-1][j]) for j in range(n)])
            fg = f(gen)
            pts[-1], vals[-1] = (gen, fg) if fg < fy else (yan, fy)
        elif fy < vals[-2]:
            pts[-1], vals[-1] = yan, fy
        else:
            ic = sinirla([mer[j] + 0.5 * (pts[-1][j] - mer[j]) for j in range(n)])
            fi = f(ic)
            if fi < vals[-1]:
                pts[-1], vals[-1] = ic, fi
            else:
                for i in range(1, n + 1):
                    pts[i] = sinirla([pts[0][j] + 0.5 * (pts[i][j] - pts[0][j]) for j in range(n)])
                    vals[i] = f(list(pts[i]))
    return pts[min(range(n + 1), key=lambda i: vals[i])]


def adim_isik(ev=None, sirada=False):
    """Görüntüyü parade'e yayar, sıkıştırmadan: siyahlar alt çizgiye (Lift/Offset), beyazlar üst çizgiye (Gain, kontrast),
    orta tonlar hedefe (Gamma). Hepsi 02 DENGE'de Primaries. Önce kamera karesi bir kez okunur, en iyi ayar Python'da
    hesaplanır (Resolve'a yüzlerce kez yazmadan), sonra yazılıp ölçülerek doğrulanır.
    Kurallar: kontrast 1'in altına inmez (sıkıştırma yok); hiçbir kanal 962'yi geçmez, 46'nın altına inmez;
    kaynakta zaten 1023'e dayanmış ışıklar varsa onlar hedeflenmez (09 KORUMA Look adımında yalnız o ucu yumuşatır)."""
    proj, tl, item = secili()
    if not item:
        return False
    g = _adim_hazirla(item)
    if not g:
        return False
    S = adim_durum(item)
    k = I["kamera"].CurrentIndex
    ekran = k == K_REC709
    S["yi"] = _sonraki(S["yi"], len(ADIM_ISIK))
    ad, orta, tarif = ADIM_ISIK[S["yi"]]
    yedek_al(item, "isik")
    ham = _ham_kare(item, g, tl, S)
    if not ham:
        _denge_yaz(item, S, ekran)
        log("Kare okunamadı (Color sayfasında mısın?).")
        return False
    cevir = None if ekran else giris_fn(k)
    # hız için: parlaklığa göre sıralı, eşit aralıklı 500 piksel (en koyu ve en parlak uçlar dahil)
    sirali = sorted(ham, key=lambda p_: M.luma(*p_))
    if len(sirali) > 500:
        ham = [sirali[int(i * (len(sirali) - 1) / 499)] for i in range(500)]
    S["poz"], S["kon"], S["gam"] = 0.0, 1.0, 1.0
    tb0, tv0, _ = _seviye(_benzet(ham, _denge_cdl(S, ekran), cevir))
    kirpik = tv0 >= 0.995  # kaynakta beyazlar zaten 1023'e dayanmış

    def maliyet(x):
        S["poz"], S["kon"], S["gam"] = x
        tb, tv, q50 = _seviye(_benzet(ham, _denge_cdl(S, ekran), cevir))
        m = 2.0 * (q50 - orta) ** 2
        m += 3.0 * (tb - ISIK_TABAN) ** 2
        if not kirpik:
            m += 3.0 * (tv - ISIK_TAVAN) ** 2
        # sert sınırlar: çizgilerin dışına itme (kaynak zaten dışarıdaysa daha da itme)
        ust_tasma = max(0.0, tv - max(ISIK_TAVAN + 0.002, tv0))
        alt_tasma = max(0.0, min(ISIK_TABAN - 0.002, tb0) - tb)
        m += 5000.0 * (ust_tasma ** 2 + alt_tasma ** 2) + 40.0 * (ust_tasma + alt_tasma)
        return m

    alt = (-0.6 if ekran else -0.3, 1.0, 0.6 if ekran else 0.75)   # Gamma log uzayında çok güçlü: daha dar
    ust = (0.2 if ekran else 0.3, 3.0, 1.8 if ekran else 1.5)
    # başlangıç: uçları çizgilere taşıyan doğrusal yayma (Rec.709'da tam, log'da yaklaşık)
    kon0 = min(3.0, max(1.0, (ISIK_TAVAN - ISIK_TABAN) / max(tv0 - tb0, 0.05))) if not kirpik else 1.0
    poz0 = (ISIK_TABAN - tb0 * kon0) if ekran else 0.0
    x = [min(ust[0], max(alt[0], poz0)), kon0, 1.0]
    adim0 = [0.05 if ekran else 0.06, 0.25, 0.15]
    adaylar = [_en_iyi(maliyet, x, adim0, alt, ust, 150),
               _en_iyi(maliyet, [x[0] + (0.06 if ekran else 0.04), x[1], 1.4], adim0, alt, ust, 150)]
    x = min(adaylar, key=maliyet)
    S["poz"], S["kon"], S["gam"] = x
    if not _denge_yaz(item, S, ekran):
        return False
    kapanan = _look_kapat(g, S)
    try:
        dinlen(0.5)
        px = _adim_olc(tl, k, not S["lut"])
    finally:
        _look_ac(g, kapanan)
    tb, tv, q50 = _seviye(px) if px else _seviye(_benzet(ham, _denge_cdl(S, ekran), cevir))
    log(f"2 Işık · {ad}: {tarif}. 02 DENGE › Primaries: Gain/kontrast x{S['kon']:.2f}, Lift/Offset {S['poz']:+.3f}, "
        f"Gamma {S['gam']:.2f}. Parade: siyah {tb * 1023:.0f}, orta {q50 * 1023:.0f}, beyaz {tv * 1023:.0f} "
        f"(ışık adımının çalışma payı 46 / {orta * 1023:.0f} / 962; önce {tb0 * 1023:.0f} / {tv0 * 1023:.0f}).")
    if kirpik:
        log("  Kaynakta beyazlar zaten 1023'e dayanmış (patlak); onları hedeflemedim, kontrastı onlar için açmadım. "
            "Look adımındaki 09 KORUMA yalnız en üst ucu yumuşatır, orta tonlara dokunmaz.")
    elif S["kon"] <= 1.001 and tv0 - tb0 > ISIK_TAVAN - ISIK_TABAN:
        log("  Bu karenin aralığı çizgilerden geniş; sıkıştırmadım. Uçları Look adımındaki 09 KORUMA yalnız kenarlarda yumuşatır.")
    if not sirada:
        log(f"  Beğenmezsen tekrar bas: bu sefer '{ADIM_ISIK[_sonraki(S['yi'], len(ADIM_ISIK))][0]}' yapar.")
    adim_goster(item)
    return True


def adim_lut(ev=None, sirada=False):
    proj, tl, item = secili()
    if not item:
        return False
    g = _adim_hazirla(item)
    if not g:
        return False
    S = adim_durum(item)
    k, w = I["kamera"].CurrentIndex, I["calisma"].CurrentIndex
    if k == K_REC709:
        g.SetNodeEnabled(1, False)
        g.SetNodeEnabled(4, False)
        S["lut"] = True
        log("3 CST: Rec.709 klip, dönüşüm gerekmiyor (01 ve 04 kapalı).")
        adim_goster(item)
        return True
    if S["lut"] and not sirada and log_kamera(k):
        I["drt"].CurrentIndex = (I["drt"].CurrentIndex + 1) % len(T["drt_adlari"])
    yedek_al(item, "lut")
    d = I["drt"].CurrentIndex
    drt = dji_lut(item) if k == K_DLOGM else None
    if k == K_DLOGM and not drt:
        log("3 CST: DJI modeline uygun D-Log M → Rec.709 LUT’u bulunamadı.")
        return False
    if gercek(g):
        if not arac_yaz(item, donusum_degeri(item, k, w, d, olcumler(klip_kimlik(item), k, kur_oku(item) or {})[1])):
            return False
        g = item.GetNodeGraph(1)
        if not (g.SetNodeEnabled(1, True) and g.SetNodeEnabled(4, True)):
            return False
    else:
        cst = None
        if log_kamera(k):
            cst, drt = donusum_lut(X.AGAC[0], k, w, d), donusum_lut(X.AGAC[3], k, w, d)
        if not g.SetNodeEnabled(1, bool(cst)) or (cst and not lut_koy(g, 1, cst)):
            return False
        if not (lut_koy(g, 4, drt) and g.SetNodeEnabled(4, True)):
            return False
    S["lut"] = True
    if log_kamera(k):
        log(f"3 CST: 01 CST IN {KAMERALAR[k]} → {T['calisma'][w][0]}, 04 DRT film tonu '{T['drt_adlari'][d]}'.")
        if not sirada:
            log(f"  Beğenmezsen tekrar bas: film tonu '{T['drt_adlari'][(d + 1) % len(T['drt_adlari'])]}' olur.")
    else:
        log(f"3 CST: 04'te DJI'nin resmi D-Log M → Rec.709 dönüşümü ({os.path.basename(drt)}).")
    adim_goster(item)
    return True


def adim_look(ev=None, sirada=False):
    proj, tl, item = secili()
    if not item:
        return False
    g = _adim_hazirla(item)
    if not g:
        return False
    S = adim_durum(item)
    if not S["look"]:
        unut(item)  # look node'ları kapalıysa yeniden yazılıp açılsın
    yedek_al(item, "look")
    if not klibe_uygula(item, sessiz=sirada, E=etkin_E(), yedekli=True):
        return False
    S["lut"] = S["look"] = True
    if I["oto"].Checked:
        otomatik_duzelt(item, sessiz=False)
    E = etkin_E()
    log(f"4 Look: {E['ad']} (05–{son_node(g):02d}), panel ayarları 03 ELLE'de." + ("" if sirada else
        " Tekrar basarsan kareyi yeniden ölçüp siyah/beyaz ve teni yeniden oturtur; başka look için listeden ya da Stüdyo'dan seç."))
    adim_goster(item)
    return True


# ---- Klipler arası ton devamlılığı (22 Aralık, kullanıcı sesle: "Rengi oluştur'a yan klipte de basınca aynı tonu yakalasa") ----
# Rengi oluştur her klipte beyaz dengesini ve pozlamayı o klibe bakıp yeniden bulur; hedef bir BANT olduğundan yan yana klipler bandın farklı
# yerine oturur. Son sıfırdan kurulan, Parade'i oturmuş klip "dayanak" olur. Sonraki klip aynı kameradan ve aynı kurulumdansa (taramanın imzası,
# ayni_kurulum) yine kendi başına kurulur (look, ten, 11 PARLAKLIK, Parade klibe özel) ama beyaz dengesi ve pozlama dayanaktan gelir (kur'un
# S_ortak'ı: toplu işin "ortak" grup modunun yolu), sonra arka plan parlaklığı dayanağa çekilir (fon_esitle, en çok FON_SINIR durak, sonra 11
# yeniden). Sonuç teknik hata verirse ya da dayanaktan kötüyse klip tek başına yeniden kurulur. Devamlılıkla kurulan klip dayanak olmaz (hata
# zincirleme taşınmaz). Ana penceredeki "Klipler arası devamlılık" kutusu kapalıyken hiçbir şey değişmez. Kapatma: DURUM["devamli_kapali"] = True.

def devamli_acik():
    try:
        return bool(I["devamli"].Checked) and not DURUM.get("devamli_kapali")
    except Exception:
        return False


def _yuzler_olc(kare):
    """grup_yapistir ile aynı: karedeki yüzler, ten ölçülemiyorsa yok sayılır."""
    yuzler = yuz_bul(kare)
    if yuzler and not ten_olc(_pikseller(kare, _noktalar(kare, yuzler)[1])):
        yuzler = []
    return yuzler


def _imza_bekle(it, sn=8.0):
    """(kamera, gövde, imza) ya da None: klibin kaynak karesinin kurulum imzası. Arka plan taraması henüz bakmadıysa bu klip öne alınır, en çok sn saniye beklenir."""
    if not tarama_var():
        return None
    kid = klip_kimlik(it)
    if TARAMA["liste"].get(kid) is None:
        try:
            TARAMA["liste"][kid] = tarama_kaydi(it, hafiza_oku().get("kamera", {}))
        except Exception:
            TARAMA["liste"][kid] = None
    son = time.time() + sn
    while _tarama_bilgi(it) is None and TARAMA["liste"].get(kid) and time.time() < son and not durdurma_istendi():
        tarama_baslat()
        dinlen(0.2)
        if not (TARAMA["sira"].qsize() or TARAMA["isci"]):
            break
    return _tarama_bilgi(it)


def devamli_dayanak(item, k):
    """(dayanak, "") ya da (None, neden): dayanak bu klip için kullanılabilir mi. Aynı proje ve timeline, başka klip, dayanak hâlâ panelin kurduğu hal
    (geri alınınca ya da elle değişince unut Parade kaydını siler), aynı kamera, aynı stil ve yoğunluk, kaynak karelerinin kurulumu benzer olmalı."""
    d = DURUM.get("dayanak")
    if not d:
        return None, "henüz dayanak klip yok"
    proj, tl = ctx()
    if d["proje"] != proje_adi() or d["tl"] != (tl.GetUniqueId() if tl else None):
        return None, "dayanak başka bir timeline'da"
    if d["kid"] == klip_kimlik(item):
        return None, "bu klip dayanağın kendisi"
    if not parade_oturdu((DURUM.get("parade_son") or {}).get(d["kid"])):
        return None, f"dayanak {d['ad']} sonradan değişmiş ya da geri alınmış"
    if d["k"] != k or d["P"] != secimler(DURUM["P"]) or d["stil"] != stil_kodu(etkin_E()):
        return None, "kamera, stil ya da yoğunluk dayanaktan farklı"
    b = _imza_bekle(item)
    if not b:
        return None, "kaynak karesinden kurulum imzası okunamadı"
    if b[0] != d["k"] or (d["cihaz"] and b[1] and d["cihaz"] != b[1]) or not ayni_kurulum(d["imza"], b[2]):
        return None, f"{d['ad']} ile aynı kurulum değil (farklı çekim ya da ışık)"
    return d, ""


def devamli_kaydet(item, k):
    """Klip sıfırdan kuruldu: Parade oturduysa bundan sonraki klipler için ton dayanağı olur. Kaydedildiyse "", yoksa nedeni."""
    kid = klip_kimlik(item)
    S = (DURUM.get("ilk_S") or {}).get(kid)
    if not S or not parade_oturdu((DURUM.get("parade_son") or {}).get(kid)):
        if (DURUM.get("dayanak") or {}).get("kid") == kid:
            DURUM.pop("dayanak", None)  # aynı klip yeniden kuruldu ama oturmadı: eski hali artık dayanak olamaz
        return "Parade 1–1022'ye oturmadı"
    b = _imza_bekle(item)
    if not b:
        return "kaynak karesinden kurulum imzası okunamadı"
    proj, tl = ctx()
    kare = kare_oku(uclar=True) or thumb_ham(tl)
    if not kare:
        return "kare okunamadı"
    kare, m = olcu_kare(kare, _yuzler_olc(kare))
    DURUM["dayanak"] = {"kid": kid, "ad": klip_adi(item), "proje": proje_adi(), "tl": tl.GetUniqueId() if tl else None, "k": k,
                        "cihaz": b[1], "imza": b[2], "S": copy.deepcopy(S), "fon": fon_parlakligi(kare), "ceza": sahne_cezasi(m),
                        "hata": sorted({h[0] for h in GZ.hatalar(m)}), "P": secimler(DURUM["P"]), "stil": stil_kodu(etkin_E())}
    return ""


GAM_SINIR = 1.25  # arka plan eşitlemesinde 02'nin gamma'sı en çok bu kadar çarpılır ya da bölünür (orta tonda yaklaşık yarım durak)


def devamli_orta(item, k, hedef, yuzler, kare, m):
    """Dayanaktan beyaz dengesi ve pozlama alan klibin arka plan parlaklığını dayanağınkine yaklaştırır: 02 DENGE'nin GAMMA'sıyla (orta ton; kullanıcının
    elle yöntemi: uçlar 11'de, orta ton 02'de). Pozlama (fon_esitle) kullanılmaz: gerçek Resolve'da (22 Aralık, bir belgesel klibi, dayanak 587 kod) pozlamayı
    oynatınca Parade'i yeniden 1–1022'ye oturtan adım parlaklığı geri götürüyordu (çıkan 513–633). Burada 11'e hiç dokunulmaz; her denemede Parade
    uçları ölçülür, dışarı çıkarsa ya da kıpırdarsa adım yarıya iner, olmazsa eski hal kalır. En çok 3 yazım, gamma en çok GAM_SINIR.
    (kare, ölçü, açıklama) döner; açıklama bitmiş karedeki GERÇEK sonucu söyler."""
    kid, ekran = klip_kimlik(item), k == K_REC709
    S0 = (DURUM.get("adim") or {}).get(kid)
    f0 = fon_parlakligi(kare)
    if not S0 or not m.get("uc"):
        return kare, m, "arka plan eşitlenemedi (uçlar ölçülemedi)"
    if abs(f0 - hedef) < FON_ESIK:
        return kare, m, f"arka plan {f0 * 1023:.0f} kod, dayanak {hedef * 1023:.0f}: zaten yakın"
    u0 = (m["uc"][0] * 1023, m["uc"][1] * 1023)
    uc_iyi = lambda m_: bool(m_.get("uc")) and 0.5 <= m_["uc"][0] * 1023 <= max(6.0, u0[0] + 3) and min(1016.0, u0[1] - 3) <= m_["uc"][1] * 1023 <= 1022.5
    g0 = S0.get("gam", 1.0)
    yeni_q = lambda f_, q_: q_ * math.log(max(hedef, 0.02)) / math.log(max(min(f_, 0.98), 0.02))  # f ≈ taban^q: hedefe giden çarpan
    en, yazili = (abs(f0 - hedef), g0, kare, m, f0), g0
    q = GZ.sinirla(yeni_q(f0, 1.0) ** 0.7, 1 / GAM_SINIR, GAM_SINIR)  # ilk deneme tam düzeltmenin biraz altı
    try:
        for _ in range(3):
            g_ = g0 * q
            if not _denge_yaz(item, dict(S0, gam=g_), ekran):
                break
            yazili = g_
            dinlen(0.1)
            kare_, m_ = bitmis_olcu(yuzler)
            f = fon_parlakligi(kare_)
            if not uc_iyi(m_):
                q = 1.0 + (q - 1.0) * 0.5  # uçlar oynadı: adım yarıya iner
                continue
            if abs(f - hedef) < en[0]:
                en = (abs(f - hedef), g_, kare_, m_, f)
            if abs(f - hedef) < FON_ESIK:
                break
            q_ = GZ.sinirla(yeni_q(f, q), 1 / GAM_SINIR, GAM_SINIR)
            if abs(q_ - q) < 0.005:
                break
            q = q_
    except Exception:  # kare okunamadı: o ana kadarki en iyi hal kalır
        pass
    _, g_son, kare_, m_, f = en
    if yazili != g_son:  # son yazılan en iyisi değil: en iyisi geri yazılır
        _denge_yaz(item, dict(S0, gam=g_son), ekran)
        dinlen(0.1)
    if g_son == g0:
        return kare, m, f"arka plan {f0 * 1023:.0f} kod, dayanak {hedef * 1023:.0f}: orta tonla yaklaştırılamadı, dokunulmadı"
    DURUM["adim"][kid] = dict(S0, gam=g_son)
    return kare_, m_, f"arka plan {f0 * 1023:.0f} → {f * 1023:.0f} kod (dayanak {hedef * 1023:.0f}), orta ton gamma ×{g_son / g0:.2f}"


def devamli_bitir(item, d, k):
    """Dayanaktan beyaz dengesi ve pozlama alarak kurulmuş klibin son işi: arka plan parlaklığı dayanağınkine orta tonla yaklaştırılır (devamli_orta:
    02 gamma'sı, 11'e dokunulmaz). (neden, not) döner: neden doluysa sonuç dayanaktan kötü (teknik hata ya da puan), çağıran klibi tek başına
    yeniden kurar; not günlük için ve bitmiş karedeki gerçek sonucu söyler."""
    proj, tl = ctx()
    kare = kare_oku(uclar=True) or thumb_ham(tl)
    if not kare:
        return "kare okunamadı", ""
    yuzler = _yuzler_olc(kare)
    kare, m = olcu_kare(kare, yuzler)
    kare, m, not_ = devamli_orta(item, k, d["fon"], yuzler, kare, m)
    yeni = [h for h in GZ.hatalar(m) if h[0] != "parade_bosluk" and h[0] not in d["hata"]]
    if yeni:
        return "ölçüm geçmedi (" + "; ".join(h[1] for h in yeni[:2]) + ")", not_
    if sahne_cezasi(m) > d["ceza"] + 0.5:
        return "dayanaktan kötü çıktı", not_
    return "", not_


def devamli_tik(ev=None):
    acik = bool(I["devamli"].Checked)
    try:
        SC.tercih_yaz(SECIM_DOSYASI, "devamli", {"acik": int(acik)})
    except OSError:
        pass
    log("Klipler arası devamlılık " + ("açık: Rengi oluştur, son sıfırdan kurulan klibin tonunu (beyaz dengesi, pozlama, arka plan parlaklığı) aynı kurulumdan klipte yakalar."
                                       if acik else "kapalı: her klip tek başına kurulur."))


def sirayla(ev=None):
    """UYGULA: yapılmamış adımları sırayla, her birini ekranda görerek yapar; look her zaman yenilenir."""
    proj, tl, item = secili()
    if not item:
        return
    if not claude_agaci(item.GetNodeGraph(1)) and not sablon_yolu() and not X.var():
        # şablon yok: eski yol (tek node LUT) — adımlar node'lara ayrılamaz
        if klibe_uygula() and I["oto"].Checked:
            otomatik_duzelt()
        I["adim_durum"].Text = "Adım adım için node şablonu gerekiyor; bu klip tek node'la uygulandı."
        return
    I["durum"].Text = "Klip ölçülüyor…"
    DURUM.pop("yenilendi", None)
    DURUM["temizle_zorla"] = True  # 'Rengi oluştur' her basışta eski node'ları temizleyip sıfırdan kurar
    devamli, dy, dy_neden, k_ = devamli_acik(), None, "", I["kamera"].CurrentIndex
    if devamli:  # klipler arası devamlılık: son sıfırdan kurulan klibin beyaz dengesi ve pozlaması (kur'un S_ortak'ı)
        try:
            dy, dy_neden = devamli_dayanak(item, k_)
        except Exception as e:
            dy, dy_neden = None, f"dayanak okunamadı ({e})"
    hata = kur(item, S_ortak=copy.deepcopy(dy["S"])) if dy else kur(item)
    devamli_not = ""
    if dy and not hata and not durdurma_istendi():
        try:
            neden_, fon_not = devamli_bitir(item, dy, k_)
        except Exception as e:
            neden_, fon_not = f"hata ({e})", ""
        if neden_:  # devamlılık tutmadı: klip tek başına yeniden kurulur, dayanak olabilir
            log(f"{klip_adi(item)}: {dy['ad']} tonuna eşitlenemedi ({neden_}); klip tek başına yeniden kuruluyor.")
            DURUM["temizle_zorla"] = True
            dy, hata = None, kur(item)
        else:
            devamli_not = f" Ton: {dy['ad']} klibine göre eşitlendi" + (f" ({fon_not})" if fon_not else "") + "."
    if hata:
        log(f"Renk oluşturulamadı: {hata}.")
        return
    if devamli and not dy and not DURDUR["istek"]:  # sıfırdan kurulan klip: oturduysa bundan sonrakilerin dayanağı olur
        try:
            neden_ = devamli_kaydet(item, k_)
        except Exception as e:
            neden_ = f"hata ({e})"
        if neden_:
            devamli_not = f" Dayanak olmadı ({neden_})."
        else:
            devamli_not = (f" Tek başına kuruldu ({dy_neden})." if dy_neden and dy_neden not in ("henüz dayanak klip yok", "bu klip dayanağın kendisi") else "") + \
                " Bu klip dayanak: yan klipler bu tona göre eşitlenir."
    if DURDUR["istek"]:
        log(f"DURDURULDU: {klip_adi(item)}" + ": inceleme ve Parade sabitleme tamamlanmamış olabilir"
            + ". Klip şu an kabul edilmiş son halinde; istemezsen '↶ Geri al', baştan istersen yine 'Rengi oluştur'.")
    else:
        log(f"Tamam: {klip_adi(item)} ← {etkin_E()['ad']}, yoğunluk %{DURUM['P']['guc'] * 100:.0f}.{yenilendi_notu()}{devamli_not} Beğenmezsen '↶ Geri al'.")
    adim_goster(item)


def adim_goster(item=None):
    try:
        if item is None:
            _, tl = ctx()
            item = tl.GetCurrentVideoItem() if tl else None
        if not item or klip_kimlik(item) not in DURUM.get("adim", {}):
            I["adim_durum"].Text = "Sıra: 1 Sıcaklık → 2 Işık → 3 CST → 4 Look"
            return
        S = DURUM["adim"][klip_kimlik(item)]
        def d(i, liste):
            return "önceden" if i == -2 else ("–" if i < 0 else "✓ " + str(liste[i][0]))
        I["adim_durum"].Text = (f"1 Sıcaklık {d(S['ys'], ADIM_SIC)}  ·  2 Işık {d(S['yi'], ADIM_ISIK)}  ·  "
                                f"3 CST {'✓' if S['lut'] else '–'}  ·  4 Look {'✓' if S['look'] else '–'}")
    except Exception:
        pass


ARAC_FN = [kontrol_raporu, timeline_tara, sahneleri_grupla, versiyonlar, claude_oner, lut_disari, cikis_luts,
           teslim_kontrolu, stil_disari, stil_iceri, test_karti, acikla_simdi,
           guvenli_deneme, proje_raporu, hdr_versiyonu, plan_cikar, plan_uygula, yedekleri_goster]


def arac_calistir(ev=None):
    i = I["arac"].CurrentIndex
    if 0 <= i < len(ARAC_FN):
        try:
            ARAC_FN[i]()
        except Exception as e:
            log(f"{ARACLAR[i]}: hata ({e})")


# ------------------------------------------------------------------ olaylar

def zamanlayici_dur():
    try:
        if canli_t is not None:
            canli_t.Stop()
    except Exception:
        pass


def kapat(ev=None):
    """Pencereler kapanır, zamanlayıcı durur, döngüden çıkılır. Resolve'dan çıkarken panel açık kalırsa
    çıkış takılıyordu: bu yüzden proje kapanınca/değişince zamanlayıcı da buraya gelir."""
    zamanlayici_dur()
    for w_ in (GALERI.get("win"), globals().get("win7"), globals().get("win8"), globals().get("win4"), globals().get("win3"), globals().get("win2"), globals().get("win")):
        try:
            w_.Hide()
        except Exception:
            pass
    disp.ExitLoop()


def kategori_degisti(ev):
    stil_listesi_doldur(secili_stil() if DURUM.get("liste") else None)  # paket: seçili stil listede varsa kalır
    stil_degisti()


def sifirla(ev):
    DURUM["P"] = dict(M.VARSAYILAN)
    p_to_ui()


OGRENILEN_YEDEK = os.path.join(KIT, "ogrenilen_yedek")


def ogrenilenler():
    """Panelin senden öğrendikleri: (yol, kitteki göreli ad). Yalnız var olanlar."""
    aday = [(TERCIH, "tercihler.json"), (OGREN, os.path.join("projeler", "ogren")),
            (os.path.join(KIT, "bilgi", "vakalar"), os.path.join("bilgi", "vakalar"))]
    return [(y, g) for y, g in aday if os.path.exists(y)]


def ogrenilenleri_sifirla(ev=None):
    """Öğrenilenleri sıfırlar: zevk (tercihler.json), Öğren dersleri (projeler/ogren) ve vaka arşivi (bilgi/vakalar) SİLİNMEZ,
    ogrenilen_yedek/<tarih>/ altına aynı yerleriyle taşınır (geri almak için içindekini eski yerine taşı). Önce onay sorar."""
    liste = ogrenilenler()
    if not liste:
        I["durum"].Text = "Sıfırlanacak öğrenilmiş bir şey yok."
        log("Öğrenilenleri sıfırla: öğrenilmiş zevk ya da ders bulunamadı, bir şey yapılmadı.")
        return
    soru = ("Panelin senden öğrendiği zevk ve dersler sıfırlansın mı?\n\n" + "\n".join("• " + g for _, g in liste)
            + "\n\nSilinmez: bir yedek klasörüne taşınır. Klipteki renkler ve ayarların değişmez.")
    try:
        c = arkada(subprocess.run, ["osascript", "-e", "on run a",
                                   "-e", 'display dialog (item 1 of a) with title "85 Color Lab" buttons {"Vazgeç", "Sıfırla"} default button "Vazgeç" with icon caution',
                                   "-e", "end run", soru], capture_output=True, text=True, timeout=300)
        onay = c.returncode == 0 and "Sıfırla" in (c.stdout or "")
    except Exception as e:
        log(f"Öğrenilenleri sıfırla: onay penceresi açılamadı ({e}); bir şey yapılmadı.")
        return
    if not onay:
        I["durum"].Text = "Öğrenilenler sıfırlanmadı (vazgeçildi)."
        return
    hedef = os.path.join(OGRENILEN_YEDEK, time.strftime("%Y%m%d_%H%M%S"))
    tasinan, hata = [], []
    for yol, goreli in liste:
        try:
            dst = os.path.join(hedef, goreli)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.move(yol, dst)
            tasinan.append(goreli)
        except OSError as e:
            hata.append(f"{goreli}: {e}")
    DURUM["tercih"] = None  # bellekteki kopyalar da boşalsın
    DURUM["ders_kamera"], DURUM["ders_bildirildi"], DURUM["ogren_olcu"] = {}, {}, {}
    OGREN_BEKLEYEN.clear()
    log(f"Öğrenilenler sıfırlandı ({', '.join(tasinan) or 'hiçbiri'}) → {hedef}. Geri almak için o klasördeki dosyaları eski yerine ({KIT}) taşı."
        + (f" Taşınamayanlar: {'; '.join(hata)}" if hata else ""))
    I["durum"].Text = "Öğrenilenler sıfırlandı" + (f" (hata: {len(hata)})" if hata else "") + f" · yedek: ogrenilen_yedek/{os.path.basename(hedef)}"


def gelismis_ac(ev=None):
    DURUM["gelismis"] = not DURUM["gelismis"]
    if DURUM["gelismis"]:
        win2.Show()
        try:
            win2.Resize([360, 460])
        except Exception:
            pass
        I["gelismis"].Text = "Gelişmiş ◂"
    else:
        win2.Hide()
        I["gelismis"].Text = "Gelişmiş ▸"


def gelismis_kapat(ev=None):
    DURUM["gelismis"] = True
    gelismis_ac()


# ---- Model seçimi: yorumlayan hangi modelle çalışsın (Claude: kitteki liste, Codex: Codex'in kendi listesi)
def yz_model_liste(sag):
    """[(kimlik, ad)]: Claude için kitteki liste (SC.MODELLER), Codex için Codex'in kendi önbelleği."""
    if sag == "codex":
        return CX.modeller()
    return [(m_, SC.model_adi(m_)) for m_ in SC.MODELLER["Claude"]]


def yz_model_sag():
    """Model kutusunun baktığı sağlayıcı: 'claude', 'codex' ya da None (yerel ve ChatGPT API modlarında model seçilmez)."""
    y = I["yorum"].CurrentIndex
    return "codex" if y == YORUM_CODEX else "claude" if y in (YORUM_ABONELIK, YORUM_CLAUDE) else None


YZ_ROLLAR = (("ust", "yz_ust", "Üst akıl"), ("calisan", "yz_calisan", "Çalışan"))
YZ_CABA_KUTU = {"ust": "yz_ust_caba", "calisan": "yz_calisan_caba"}


def yz_model_tercih():
    """secim_tercih.json'daki 'yz_model' kaydı: {'claude': {'ust': kimlik, 'calisan': kimlik}, 'codex': {...}}.
    Eski tek model kaydı iki role birden sayılır."""
    return SC.rol_kayit(SC.tercih_oku(SECIM_DOSYASI, "yz_model"))


def yz_model(sag, rol="calisan"):
    """Sağlayıcı ve rol için seçili modelin kimliği. Otomatik ya da liste dışıysa None: çağıran kendi varsayılanını kullanır."""
    kimlik = yz_model_tercih()[sag][rol]
    return kimlik if kimlik in dict(yz_model_liste(sag)) else None


def yz_caba(sag, rol="calisan"):
    """Seçili çaba seviyesi ('low'...'max'); Otomatik ise None (aracın varsayılanı)."""
    return SC.caba_kayit(SC.tercih_oku(SECIM_DOSYASI, "yz_caba"))[sag][rol]


def yz_model_arg(sag, rol="calisan"):
    """AB.sor / CX.sor'a eklenecek: seçilmiş model ve çaba ({'model': kimlik, 'caba': seviye}); Otomatik olanlar eklenmez (çağrı eskisi gibi)."""
    arg = {}
    kimlik = yz_model(sag, rol)
    if kimlik:
        arg["model"] = kimlik
    caba = yz_caba(sag, rol)
    if caba:
        arg["caba"] = caba
    return arg


def yz_model_doldur():
    """İki kutuyu yorumlayana göre doldurur: ilk satır Otomatik, sonra o sağlayıcının modelleri. Yerel ve API modlarında kapalı."""
    sag = yz_model_sag()
    DURUM["yz_yukleniyor"] = True
    try:
        for rol, kutu_id, _ in YZ_ROLLAR:
            kutu = I[kutu_id]
            kutu.Clear()
            if not sag:
                kutu.AddItem("— (bu modda model seçilmez)")
            else:
                if sag == "codex":
                    kutu.AddItem("Otomatik (Codex'in varsayılanı)")
                elif rol == "ust":
                    kutu.AddItem(f"Otomatik (son bakışta {SC.model_adi(AB.GOZ_MODELI)})")
                else:
                    kutu.AddItem(f"Otomatik ({SC.model_adi(AB.MODEL)})")
                idler = []
                for kimlik, ad in yz_model_liste(sag):
                    kutu.AddItem(ad)
                    idler.append(kimlik)
                secili_ = yz_model(sag, rol)
                kutu.CurrentIndex = 1 + idler.index(secili_) if secili_ in idler else 0
            kutu.Enabled = bool(sag)
            caba = I[YZ_CABA_KUTU[rol]]
            caba.Clear()
            caba.AddItem("Otomatik" if sag else "—")
            if sag:
                for _, ad in SC.CABALAR:
                    caba.AddItem(ad)
                seviye = yz_caba(sag, rol)
                caba.CurrentIndex = 1 + [k for k, _ in SC.CABALAR].index(seviye) if seviye else 0
            caba.Enabled = bool(sag)
    finally:
        DURUM["yz_yukleniyor"] = False


def yz_model_degisti(rol):
    """Kutuda seçim değişince yalnız o rolün kaydı güncellenir; öbür rol ve öbür sağlayıcı olduğu gibi kalır."""
    if DURUM.get("yz_yukleniyor"):
        return
    sag = yz_model_sag()
    if not sag:
        return
    kutu_id, rol_adi = {r: (k, a) for r, k, a in YZ_ROLLAR}[rol]
    liste = yz_model_liste(sag)
    i = I[kutu_id].CurrentIndex
    kimlik = liste[i - 1][0] if 1 <= i <= len(liste) else None
    t = yz_model_tercih()
    t[sag][rol] = kimlik
    try:
        SC.tercih_yaz(SECIM_DOSYASI, "yz_model", t)
    except OSError:
        pass
    log(f"{rol_adi}: " + (dict(liste)[kimlik] if kimlik else "otomatik") + (" (Codex)" if sag == "codex" else " (Claude)"))


def yz_caba_degisti(rol):
    """Çaba kutusunda seçim değişince yalnız o rolün çabası kaydedilir."""
    if DURUM.get("yz_yukleniyor"):
        return
    sag = yz_model_sag()
    if not sag:
        return
    i = I[YZ_CABA_KUTU[rol]].CurrentIndex
    seviye = SC.CABALAR[i - 1][0] if 1 <= i <= len(SC.CABALAR) else None
    t = SC.caba_kayit(SC.tercih_oku(SECIM_DOSYASI, "yz_caba"))
    t[sag][rol] = seviye
    try:
        SC.tercih_yaz(SECIM_DOSYASI, "yz_caba", t)
    except OSError:
        pass
    rol_adi = {r: a for r, _, a in YZ_ROLLAR}[rol]
    log(f"{rol_adi} çabası: " + (dict(SC.CABALAR)[seviye] if seviye else "otomatik") + (" (Codex)" if sag == "codex" else " (Claude)"))


TARZ_HAZIR = ("klasik", "sade") + (("grup", "timeline") if KATMAN_ACIK else ())


def tarz_degisti(ev=None):
    """Çalışma tarzı seçimi (15–19 Aralık): kaydedilir; yeni kurulan ağaçlar bu tarzda kurulur. Mevcut klibin ağacı kendiliğinden değişmez."""
    p_ = TARZLAR[max(0, I["tarz"].CurrentIndex)]
    if p_["id"] not in TARZ_HAZIR:
        I["tarz"].CurrentIndex = next((i for i, q in enumerate(TARZLAR) if q["id"] == YT.secili(KIT)), 0)
        log(f"{p_['ad']} tarzı henüz hazır değil." + (" Resolve 21.1 ortak look'u timeline/grup grafiğine .drx ile yazmadı (20 Aralık gerçek deneme); kod hazır, ayrıntı: kaynak/yamalar/katman_20261219/OKU.md." if p_["id"] in ("grup", "timeline") else ""))
        return
    if YT.secili(KIT) == p_["id"]:
        return
    YT.kaydet(KIT, p_["id"])
    log(f"Çalışma tarzı: {p_['ad']}. Yeni kurulan klipler bu tarzda olur; mevcut klibi değiştirmek için Node'ları temizle, sonra Rengi oluştur.")
    if p_["id"] in ("grup", "timeline"):
        log("  " + p_["aciklama"])
        log("  DENEME: gerçek Resolve'da henüz denenmedi, önce kopya timeline'da dene. Ten açısı klip başına düzeltilmez (look ortak); Glow/Gren yok.")


CLAUDE_BAGLA = """#!/bin/bash
clear
echo "85 Color Lab · Claude bağlama"
echo
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if command -v claude >/dev/null 2>&1; then
  echo "Claude zaten kurulu: $(command -v claude)"
else
  echo "Claude Code resmî kurulum komutu çalışıyor (https://claude.ai/install.sh) ..."
  if ! curl -fsSL https://claude.ai/install.sh | bash; then
    echo; echo "Kurulum olmadı. https://code.claude.com/docs/en/setup adresindeki adımlara bak, sonra panelde Bağla'ya yeniden bas."
    read -n 1 -p "Kapatmak için bir tuşa bas"; exit 1
  fi
  export PATH="$HOME/.local/bin:$PATH"
fi
echo
echo "Şimdi Claude açılacak. Giriş istenirse Claude aboneliğinle giriş yap."
echo "Giriş bitince /exit yazıp çık, sonra Resolve'daki panelde Bağla'ya yeniden bas."
echo
claude
"""
CODEX_BAGLA = """#!/bin/bash
clear
echo "85 Color Lab · Codex (ChatGPT) bağlama"
echo
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
CODEX="$(command -v codex || true)"
if [ -z "$CODEX" ] && [ -x /Applications/Codex.app/Contents/Resources/codex-cli/bin/codex ]; then
  CODEX=/Applications/Codex.app/Contents/Resources/codex-cli/bin/codex
fi
if [ -n "$CODEX" ]; then
  echo "Codex zaten kurulu."
else
  echo "Codex resmî kurulum komutu çalışıyor (https://chatgpt.com/codex/install.sh) ..."
  if ! curl -fsSL https://chatgpt.com/codex/install.sh | sh; then
    echo; echo "Kurulum olmadı. https://github.com/openai/codex adresindeki adımlara bak, sonra panelde Bağla'ya yeniden bas."
    read -n 1 -p "Kapatmak için bir tuşa bas"; exit 1
  fi
  CODEX="$(command -v codex || echo "$HOME/.local/bin/codex")"
fi
echo
if "$CODEX" login status 2>&1 | grep -q ChatGPT; then
  echo "ChatGPT girişi zaten var. Resolve'daki panel birkaç saniye içinde kendiliğinden algılar; bu pencereyi kapatabilirsin."
  echo "Bu Terminal'de giriş var, panel görmüyor diye onay kaydı yazıldı." > "$HOME/Library/Application Support/85 Color Lab/codex_giris_onay.txt"
  exit 0
fi
echo "Şimdi ChatGPT hesabınla giriş yapılacak (tarayıcı açılır)."
if "$CODEX" login; then
  echo
  echo "Giriş tamam. Resolve'daki panel birkaç saniye içinde kendiliğinden algılar; bu pencereyi kapatabilirsin."
  echo "Terminal'de codex login başarıyla bitti." > "$HOME/Library/Application Support/85 Color Lab/codex_giris_onay.txt"
else
  echo
  echo "Giriş tamamlanmadı. Bu pencereyi kapatıp panelde 'Bağla'ya yeniden basabilirsin."
fi
"""

BAGLAMA_PENCERE_SURE = 300  # osascript penceresi bu kadar sn açık kalır (cevap gelmezse kendiliğinden kapanır)
BAGLAMA_KILIT = os.path.join(KIT, ".baglama_penceresi")  # birden çok panel örneği aynı anda ikinci pencere açmasın


def baglama_penceresi(durum):
    """Bağlama adımı: Claude ya da Codex seçtirir (osascript penceresi). Dönen: "claude", "codex", "codex_onay" (giriş zaten var) ya da None (sonra).
    Hiçbir şey kendiliğinden kurulmaz: kurulum komutu yalnız kişi düğmeye basınca, Terminal'de görünür biçimde çalışır."""
    if durum == "codex_giris":
        mesaj = ("Codex bu Mac'te kurulu ama panel ChatGPT girişini göremiyor, o yüzden şimdilik yapay zekâsız yerel yorumlayıcıyla çalışıyor.\n\n"
                 "Giriş yapmadıysan 'Giriş yap'a bas: Terminal açılır, ChatGPT girişi başlar, bitince panel kendiliğinden algılar.\n\n"
                 "Codex'e zaten girişliysen 'Zaten giriş yaptım'a bas: panel Codex'i giriş yapılmış sayar.")
        dugmeler = '{"Sonra", "Zaten giriş yaptım", "Giriş yap (Codex)"}'
        varsayilan, eslesme = "Giriş yap (Codex)", {"Giriş yap (Codex)": "codex", "Zaten giriş yaptım": "codex_onay"}
    else:
        mesaj = ("85 Color Lab, renk isteklerini senin Claude ya da ChatGPT (Codex) aboneliğinle yorumlar, ek ücret yok. İkisi de bu Mac'te bulunamadı; "
                 "bağlamadan yalnız yapay zekâsız yerel yorumlayıcı çalışır.\n\nHangisini bağlayalım? Seçince Terminal açılır, resmî kurulum komutu çalışır "
                 "ve giriş yapman istenir. Bitince panel kendiliğinden algılar.")
        dugmeler, varsayilan, eslesme = '{"Sonra", "Codex (ChatGPT)", "Claude"}', "Claude", {"Claude": "claude", "Codex (ChatGPT)": "codex"}
    # Önce System Events üzerinden (pencere Resolve'un önüne çıkar: arkada kalırsa kişi göremeyip "Bağla"ya basıp duruyordu), olmazsa düz biçim.
    kalip = ('display dialog (item 1 of a) with title "85 Color Lab · Bağla" buttons ' + dugmeler + ' default button "' + varsayilan
             + '" giving up after ' + str(BAGLAMA_PENCERE_SURE))
    for betik in (["-e", "on run a", "-e", 'tell application "System Events"', "-e", "activate", "-e", kalip, "-e", "end tell", "-e", "end run"],
                  ["-e", "on run a", "-e", kalip, "-e", "end run"]):
        try:
            c = subprocess.run(["osascript"] + betik + [mesaj], capture_output=True, text=True, timeout=BAGLAMA_PENCERE_SURE + 60)
        except Exception:
            return None
        if c.returncode == 0:
            cikti = c.stdout or ""
            if "gave up:true" in cikti:
                return None
            for ad, kod in eslesme.items():
                if ("button returned:" + ad) in cikti:
                    return kod
            return None
        if "-128" in (c.stderr or ""):  # kişi iptal etti
            return None
    return None


def baglama_baslat(kod):
    """Seçilen aracın bağlama betiğini KIT'e yazıp Terminal'de açar (open ... .command); "codex_onay": giriş zaten var, panel Codex'i seçer.
    Aynı anda iki Terminal açılmaz. Dönen: günlük satırı."""
    if kod == "codex_onay":
        with open(os.path.join(KIT, "codex_giris_onay.txt"), "w", encoding="utf-8") as fh:
            fh.write("Kişi bağlama penceresinde 'Zaten giriş yaptım' dedi; panel Codex'i ChatGPT girişi yapılmış sayar. Yanlışsa bu dosyayı sil.\n")
        baglanti_uygula(yorumlayici_bul(3), sessiz=True)  # onay dosyası varken anında döner
        return "Codex girişi onaylandı: Codex (ChatGPT) yorumlayıcı olarak seçildi. İlk istekte giriş yoksa panel bunu yazar."
    simdi = time.time()
    if simdi - BAGLANTI["terminal_t"] < 90:
        return "Bağlama Terminal'de zaten açıldı; açılan pencereden devam et (görmüyorsan Cmd+Tab ile Terminal'e geç)."
    govde, ad = (CLAUDE_BAGLA, "Baglan_Claude.command") if kod == "claude" else (CODEX_BAGLA, "Baglan_Codex.command")
    yol = os.path.join(KIT, ad)
    with open(yol, "w", encoding="utf-8") as fh:
        fh.write(govde)
    os.chmod(yol, 0o755)
    subprocess.Popen(["open", yol])
    BAGLANTI["terminal_t"], BAGLANTI["izle_bitis"], BAGLANTI["izle_son"] = simdi, simdi + 600, 0.0
    return f"{'Claude' if kod == 'claude' else 'Codex'} bağlama Terminal'de açıldı ({ad}). Giriş bitince panel kendiliğinden algılar (en çok 10 dk)."


def baglanti_uygula(sonuc, sessiz=False):
    """yorumlayici_bul() sonucunu panele işler: bağlıysa yorumlayıcıyı seçer ve düğmeyi gizler. True: bağlı."""
    idx, durum, nota = sonuc
    BAGLANTI.update(durum=durum, **{"not": nota})
    if durum in ("claude", "codex"):
        I["yorum"].CurrentIndex = idx
        I["baglan"].Hidden = True
        BAGLANTI["izle_bitis"] = 0.0
        yorum_degisti()
        log(f"{'Claude' if durum == 'claude' else 'Codex (ChatGPT)'} bağlı: yorumlayıcı olarak seçildi.")
        return True
    I["baglan"].Hidden = False
    yorum_degisti()
    if not sessiz:
        log(f"Yorumlayıcı bağlı değil: {nota}")
    return False


def baglanti_yenile(sessiz=False):
    """Bağlantıyı yeniden denetler (panel donmasın diye arka planda, en çok ~20 sn). True: bağlı."""
    return baglanti_uygula(arkada(yorumlayici_bul, 20), sessiz)


def baglama_one_getir():
    """Açık bağlama penceresi Resolve'un arkasında kaldıysa öne getirmeyi dener (hata sessizce geçilir)."""
    try:
        subprocess.Popen(["osascript", "-e", 'tell application "System Events" to set frontmost of every process whose name is "osascript" or name is "System Events" to true'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def baglama_pencere_ac():
    """Bağlama penceresini ARKA planda açar; zaten açıksa (bu panelde ya da başka bir panel örneğinde) ikincisini açmaz. True: yeni pencere açıldı.
    Önceden pencere paneli bekleterek açılıyordu: pencere arkada kalınca kişi 'Bağla'ya basıp duruyor, sıradaki tıklar sırayla yığılıp pencereyi
    arka arkaya açıyordu (30 Aralık)."""
    simdi = time.time()
    if BAGLANTI["pencere"] and simdi - BAGLANTI["pencere"] < BAGLAMA_PENCERE_SURE + 70:
        return False
    try:
        if simdi - os.path.getmtime(BAGLAMA_KILIT) < BAGLAMA_PENCERE_SURE + 70:
            return False
    except OSError:
        pass
    try:
        with open(BAGLAMA_KILIT, "w") as fh:
            fh.write(f"{os.getpid()} {CALISMA}\n")
    except OSError:
        pass
    b = BAGLANTI["bekleyen"] = {"bitti": False, "kod": None, "an": simdi}
    BAGLANTI["pencere"] = simdi
    durum = BAGLANTI["durum"]

    def calis():
        try:
            b["kod"] = baglama_penceresi(durum)
        finally:
            b["bitti"] = True
            BAGLANTI["pencere"] = 0.0
            try:
                os.remove(BAGLAMA_KILIT)
            except OSError:
                pass
    threading.Thread(target=calis, daemon=True).start()
    return True


def baglan_tikla(ev=None):
    simdi = time.time()
    if simdi - BAGLANTI["tik"] < 3:  # üst üste basış ve sırada bekleyen tıklar tek sayılır
        return
    try:
        _baglan_tikla_ic(simdi)
    finally:
        BAGLANTI["tik"] = time.time()


def _baglan_tikla_ic(simdi):
    if BAGLANTI["pencere"] and simdi - BAGLANTI["pencere"] < BAGLAMA_PENCERE_SURE + 70:
        baglama_one_getir()
        I["durum"].Text = "Bağlama penceresi zaten açık: Resolve'un arkasında kalmış olabilir, Cmd+Tab ile bak."
        return
    if BAGLANTI["izle_bitis"] > simdi and simdi - BAGLANTI["terminal_t"] < 90:
        I["durum"].Text = "Terminal'de bağlama sürüyor, panel bitince kendisi algılar. Pencereyi görmüyorsan Cmd+Tab ile Terminal'e geç."
        return
    if baglanti_yenile(sessiz=True):
        I["durum"].Text = "Yorumlayıcı bağlı."
        return
    if globals().get("canli_t") is None:  # zamanlayıcı yok: pencerenin cevabı beklenip burada işlenir
        kod = arkada(baglama_penceresi, BAGLANTI["durum"])
        if kod:
            try:
                log(baglama_baslat(kod))
            except Exception as e:
                log(f"Bağlama betiği açılamadı ({type(e).__name__}: {e}).")
        return
    if baglama_pencere_ac():
        I["durum"].Text = "Bağlama penceresi açıldı; görmüyorsan Cmd+Tab ile bak."
    else:
        I["durum"].Text = "Bağlama penceresi zaten açık: Resolve'un arkasında kalmış olabilir, Cmd+Tab ile bak."


def baglama_yokla():
    """Zamanlayıcıdan çağrılır (ana iş parçacığı): açılış/düğme penceresinin yanıtını işler; Terminal'de giriş yapılırken bağlantıyı arka planda yoklar,
    bağlanınca yorumlayıcıyı kendiliğinden seçer ('Bağla'ya yeniden basmak gerekmez)."""
    simdi = time.time()
    b = BAGLANTI.get("bekleyen")
    if b and b.get("bitti"):
        BAGLANTI["bekleyen"], BAGLANTI["pencere"] = None, 0.0
        if b.get("kod"):
            try:
                log(baglama_baslat(b["kod"]))
                I["durum"].Text = "Terminal'de bağlamayı bitir, panel kendiliğinden algılar." if b["kod"] != "codex_onay" else "Codex girişi onaylandı."
            except Exception as e:
                log(f"Bağlama betiği açılamadı ({type(e).__name__}: {e}).")
    if not BAGLANTI["izle_bitis"]:
        return
    if simdi > BAGLANTI["izle_bitis"]:
        BAGLANTI["izle_bitis"], BAGLANTI["kontrol"] = 0.0, None
        log("Bağlama beklemesi bitti; hâlâ bağlı değilse 'Bağla'ya basıp yeniden dene.")
        return
    k = BAGLANTI.get("kontrol")
    if k is not None:
        if not k["bitti"]:
            return
        BAGLANTI["kontrol"] = None
        if k["sonuc"] and baglanti_uygula(k["sonuc"], sessiz=True):
            I["durum"].Text = "Bağlandı."
        return
    if simdi - BAGLANTI["izle_son"] < 8:
        return
    BAGLANTI["izle_son"] = simdi
    k = BAGLANTI["kontrol"] = {"bitti": False, "sonuc": None}

    def calis():
        try:
            k["sonuc"] = yorumlayici_bul(6)
        except Exception:
            pass
        finally:
            k["bitti"] = True
    threading.Thread(target=calis, daemon=True).start()


def baglama_acilis():
    """Panel açılırken Claude da Codex da bağlı değilse bağlama adımı doğrudan gelir (yerel yorumlayıcıya sessizce düşülmez); pencere arka planda açılır."""
    if BAGLANTI["durum"] in ("claude", "codex"):
        return
    if os.environ.get("CLAUDE_RENK_PANEL") or os.environ.get("CLAUDE_RENK_SESSIZ"):  # test düzeneği panelin gövdesini yükler: gerçek ekranda pencere açılmaz
        log("Bağlama penceresi test ortamında açılmadı.")
        return
    log(f"Yorumlayıcı bağlı değil: {BAGLANTI['not']} Bağlama adımı açıldı ('Bağla' düğmesiyle sonra da yapılır).")
    baglama_pencere_ac()


def yorum_degisti(ev=None):
    mod = I["yorum"].CurrentIndex
    I["yorum_mod"].Text = {
        YORUM_ABONELIK: "Claude aboneliğinle çalışır, ek ücret yok.",
        YORUM_CODEX: "ChatGPT aboneliğinle Codex üzerinden çalışır, ek ücret yok.",
        YORUM_YEREL: ("Yapay zekâsız yerel yorumlayıcı. İnternet gerekmez." if BAGLANTI["durum"] in ("claude", "codex") else
                      "Claude ya da Codex bağlı değil, yalnız yapay zekâsız yerel yorumlayıcı çalışır. " + BAGLANTI["not"] + " 'Bağla'ya bas."),
        YORUM_CLAUDE: "Claude API (ücretli). Anahtar Gelişmiş'te; yoksa aboneliğin kullanılır.",
        YORUM_CHATGPT: "OpenAI API (ücretli). Anahtar Gelişmiş'te.",
        YORUM_LMSTUDIO: "Bu Mac'teki LM Studio modeli: internet ve ücret yok, ders defterinden öğrenir. Kapalıysa ilk istekte açılır.",
    }[mod]
    yz_model_doldur()


# ---- anlık çalışma: tek zamanlayıcı (0.4 sn)
#  1) klip değişince panel kendiliğinden yenilenir, o klibe daha önce verdiğin stil ve ayarlar geri gelir
#  2) kaydırıcı / stil / karıştırma değişince, durduğun an seçili klibe yansır (klipte 9 node'luk ağaç varsa)
#  3) Canlı açıksa Claude'dan gelen işler kendiliğinden uygulanır
try:
    canli_t = ui.Timer({"ID": "canli_t", "Interval": 400, "SingleShot": False})
except Exception:
    canli_t = None


def klip_kimlik(item):
    if item is None:
        return None
    try:
        return item.GetUniqueId()
    except Exception:
        return f"{klip_adi(item)}@{item.GetStart()}"


OLCEK = {x[5]: x[4] for x in SL}  # kaydırıcı çözünürlüğü: imza yuvarlaması kaydırıcı adımına göre


def imza():
    """Uygulanan ayarın parmak izi. Kaydırıcı adımına yuvarlanır: panel açılırken kaydırıcılar değer alınca
    (yuvarlama farkı yüzünden) klip kendiliğinden yeniden uygulanmasın."""
    def q(k_, v):
        try:
            v = float(v)
        except (TypeError, ValueError):
            return v
        sc = OLCEK.get(k_)
        return round(v * sc) / sc if sc else round(v, 3)
    return json.dumps([STILLER[secili_stil()]["id"], DURUM["kar"], round(DURUM["kar_t"], 2),
                       sorted((k_, q(k_, v)) for k_, v in DURUM["P"].items())])


def klibe_ait_ayar(item):
    """Bu klibe daha önce verilen stil ve ayarları panele geri yükler (uygulamadan)."""
    K_ = hafiza_oku().get("klipler", {}).get(klip_adi(item))
    if not K_:  # bu klibe henüz dokunulmadı: önceki klibin elle ayarları taşınmaz, stil ve yoğunluk kalır
        DURUM["P"] = secimler(DURUM["P"])
        p_to_ui()
        return
    i = next((j for j, s_ in enumerate(STILLER) if s_["id"] == K_.get("stil")), None)
    if i is None:
        return
    I["kategori"].CurrentIndex = 0
    stil_listesi_doldur(i)
    DURUM["P"] = dict(M.VARSAYILAN, **K_.get("P", {}))
    if K_.get("surum", 0) < 2:
        DURUM["P"]["tenk"] = 0.0  # eski sürüm kendi ten ölçümünü elle ayar gibi kaydediyordu
    if K_.get("surum", 0) < 3:
        DURUM["P"]["parcali"] = 1  # eski kayıttaki 0, DCTL'li Parçalı içindi
    kar = K_.get("kar")
    j = next((x for x, s_ in enumerate(STILLER) if kar and s_["id"] == kar[0]), None)
    I["karistir"].CurrentIndex = 0 if j is None else j + 1
    I["s_kar"].Value = 0 if j is None else int(round(kar[1] * 100))
    kar_degisti()
    p_to_ui()


def proje_adi():
    try:
        p_ = resolve.GetProjectManager().GetCurrentProject()
        return p_.GetName() if p_ else None
    except Exception:
        return None


def zamanlayici(ev=None):
    if not kilit_bende():  # yeni bir panel açıldı: iki panel aynı klibe yazmasın
        kapat()
        return
    if DURUM.get("kucuk"):
        mini_esitle()
    if DURUM.get("toplu_is"):
        return
    guncelleme_bildir()
    baglama_yokla()
    ogren_zamanla()
    # Proje kapandı ya da başka projeye geçildi (Resolve'dan çıkış dahil): panel kendini kapatır.
    ad = proje_adi()
    if ad is None or ad != DURUM.get("proje_adi", ad):
        DURUM["proje_yok"] = DURUM.get("proje_yok", 0) + 1
        if DURUM["proje_yok"] >= 10:  # 10 × 0.4 sn: kaydetme, proje yöneticisi gibi anlık durumlar sayılmaz
            kapat()
        return
    DURUM["proje_yok"] = 0
    try:
        proj, tl = ctx()
        item = tl.GetCurrentVideoItem() if tl else None
    except Exception:
        return
    yerel_oneri_kontrol(proj, tl, item)
    nabiz()  # yapay zekâ önerisi arka planda hazırlanırken
    try:
        tarama_tik(tl)  # timeline'ın klipleri arka planda taranır: toplu iş başlarken gruplar hazır olur
    except Exception:
        pass
    if item:
        kid = klip_kimlik(item)
        if kid != DURUM["klip_id"]:  # 1) klip değişti
            klipten_ogren(DURUM["klip_id"], DURUM["P"])
            DURUM["klip_id"] = kid
            klip_bilgi()
            klibe_ait_ayar(item)
            DURUM["imza"] = imza()
            DURUM["uygulanan"][kid] = DURUM["imza"]  # klip değişimi kendi başına grade yazmasın
            return
        # Parçalı kutusu tıklama olayı gelmeden değişmişse (erişilebilirlik ya da klavye ile) yine de uygula
        if bool(I["parcali"].Checked) != bool(DURUM["P"].get("parcali", 1)):
            parcali_tik()
        sig = imza()  # 2) ayar değişti mi?
        simdi = time.time()
        if sig != DURUM["imza"]:
            DURUM["imza"], DURUM["imza_t"] = sig, simdi
        elif sig != DURUM["uygulanan"].get(kid) and simdi - DURUM["imza_t"] > 0.35:
            # Kullanıcı (18 Aralık): "ilk açıldığında direkt renk yapmasın". Panel açılırken ya da klip değişince kutular değer alır ve
            # ayar izi kendiliğinden değişebilir; kendiliğinden yazım yalnız panelin bu oturumda renk yazdığı klipte olur.
            agacli = claude_agaci(item.GetNodeGraph(1)) or klip_adi(item) in hafiza_oku().get("klipler", {})
            if agacli and kid in DURUM.get("oturumda_yazildi", ()):
                calisirken(klibe_uygula)(item, canli=True)
            else:
                DURUM["uygulanan"][kid] = sig
                I["durum"].Text = ("Ayar değişti, klibe yazılmadı: panel kendiliğinden renk yapmaz. Bu klipte bir kez 'Rengi oluştur'a bas, "
                                   "sonra değişiklikler anında yansır." if agacli else
                                   "Bu klibe henüz Claude uygulanmadı: bir kez 'Rengi oluştur'a bas, sonra değişiklikler anında yansır.")
    if I["canli"].Checked and glob.glob(os.path.join(KOMUT, "*.json")):  # 3)
        calisirken(gelen_uygula)(sessiz=True)


def canli_degisti(ev=None):
    if I["canli"].Checked:
        log("Canlı mod açık: Claude'a (sesli ya da yazılı) ne istediğini söyle, panel kendiliğinden uygular.")
    else:
        log("Canlı mod kapalı.")


ANA = {WID, "yenile", "mod_stil", "mod_klip", "kategori", "stil", "galeri_ac", "refyap", "refyukle", "mod_profil", "ajans", "musteri", "profil_ac", "kamera", "tarz", "s_guc", "devamli",
       "olustur", "orijinal", "temizle", "canli", "geri", "ileri", "yorum", "baglan", "hiz", "yz_ust", "yz_ust_caba", "yz_calisan", "yz_calisan_caba", "komut", "yaz", "yerel_uygula", "toplu", "ogren", "ogren_tl", "durdur", "gelismis",
       "kucult", "is_node", "is_beyaz", "is_isik", "is_look", "is_kapsam", "is_uygula", "gelistir_alan", "gelistir_yon", "gelistir", "rapor_ac"}


def referans_modu(i):
    DURUM["ref_modu"] = i
    try:
        I["referans_yigin"].CurrentIndex = i
    except Exception:
        pass
    for j, ad in enumerate(("mod_stil", "mod_klip", "mod_profil")):
        I[ad].StyleSheet = SEKME_SECILI if i == j else SEKME
    I["olustur"].Text = ("Rengi oluştur", "Referansa eşle", "Müşteri rengini uygula")[i]


def gelismis_sekme(i):
    try:
        I["g_yigin"].CurrentIndex = i
    except Exception:
        pass
    for j, (id_, _ad) in enumerate(GEL_SEKMELER):
        I[id_].StyleSheet = SEKME_SECILI if i == j else SEKME


def nodlari_temizle(ev=None):
    """İlk ekrandaki 'Node'ları temizle': klibin rengi Galeri'ye still olarak kaydedilir, node'lar sıfırlanır (stabilizasyon kalkanı
    eski_duzeni_sil içinde). Yedek alındığı için '↶ Geri al' eskisine döner."""
    proj, tl, item = secili()
    if not item:
        return
    if bos_grade(item.GetNodeGraph(1)):
        log(f"{klip_adi(item)}: node'lar zaten temiz.")
        return
    hata = eski_duzeni_sil(item)
    if hata:
        log(f"{klip_adi(item)}: node'lar temizlenemedi ({hata}).")
        return
    yedekten_hafiza(item, {})  # canlı mod klibi eski ayarlarla yeniden kurmasın
    kid = klip_kimlik(item)
    DURUM.pop("yenilendi", None)
    DURUM["imza"] = imza()
    DURUM["uygulanan"][kid] = DURUM["imza"]
    adim_goster(item)
    log(f"{klip_adi(item)}: node'lar temizlendi, eski renk Galeri'ye kaydedildi. '↶ Geri al' eskisine döner.")


def olustur_tik(ev=None):
    _, tl_, it_ = secili(log_yoksa=False)
    if it_:  # bu klibi elle düzelttiysen, üstüne yeniden kurmadan önce öğrenilir
        ogren_once(tl_, {klip_kimlik(it_)})
    mod = DURUM.get("ref_modu")
    if not mod:
        uygula_tik()
        return
    R = kaynak_renk()
    if isinstance(R, str):
        log(R)
        return
    if mod == 1:
        esle_tek()
        return
    E, P, ref, ad = R
    _, _, item = secili()
    if not item:
        return
    DURUM["temizle_zorla"] = True
    hata = kur(item, E, P, ref=ref)
    log(f"Müşteri rengi uygulanamadı: {hata}." if hata else f"Tamam: {klip_adi(item)} ← {ad}{DURUM.pop('yakin', None) or ''}. Beğenmezsen '↶ Geri al'.")
    DURUM["imza"] = imza()
    DURUM["uygulanan"][klip_kimlik(item)] = DURUM["imza"]
    adim_goster(item)


# ---- Seç ve öner penceresi (mantık: claude_renk_secim.py) ----
SECIM_DOSYASI = os.path.join(KIT, "secim_tercih.json")
SC_KAPSAM_AD = {"Film geneli": "Film geneli", "Sahne": "Sahne / sekans", "Klip": "Tek klip"}
SC_STATE = {"adaylar": [], "en": -1, "taban": None, "secili": -1, "ab": False, "isler": [], "klip": None}
SC_HAZIR_SIRA = list(SC.HAZIR)


def sc_durum(m):
    I["sc_durum"].Text = m


def sc_doldur():
    for ad in SC_KAPSAM_AD.values():
        I["sc_kapsam"].AddItem(ad)
    for kutu, sozluk in (("sc_duygu", SAHNE_DUYGU), ("sc_isik", SAHNE_ISIK), ("sc_renk", SC.RENK_TURU), ("sc_tarz", SC.TARZ)):
        I[kutu].AddItem("—")
        for ad in sozluk:
            if ad != "Yok":
                I[kutu].AddItem(ad)
    for ad_, _k in SC_SAHNE_SECENEK:
        I["sc_sahne"].AddItem(ad_)
    for h in SC_HAZIR_SIRA:
        I["sc_model"].AddItem(SC.HAZIR[h][0])
    for a_ in ("Claude", "Codex"):
        I["sc_sag"].AddItem(a_)
    for m_ in SC.MODELLER["Claude"]:
        I["sc_mod"].AddItem(m_)
    t = dict(SC.model_tercih_bos(), **SC.tercih_oku(SECIM_DOSYASI, "model|" + (proje_adi() or "")))
    DURUM["sc_yukleniyor"] = True
    try:
        I["sc_model"].CurrentIndex = SC_HAZIR_SIRA.index(t["hazir"]) if t["hazir"] in SC.HAZIR else 1
        I["sc_sag"].CurrentIndex = 1 if t["saglayici"] == "Codex" else 0
        mm = list(SC.MODELLER["Claude"])
        I["sc_mod"].CurrentIndex = mm.index(t["model"]) if t["model"] in mm else 2
        I["sc_kredi"].Checked = bool(t["en_az_kredi"])
        k_ = bool((SC.tercih_oku(SECIM_DOSYASI, "koyu_ten|" + (proje_adi() or "")) or {}).get("acik", 0))
        I["sc_koyuten"].Checked = k_
        GZ.koyu_ten_ayarla(k_)
        I["sc_paradesahne"].Checked = bool(DURUM.get("parade_sahneye_gore"))
        I["sc_matsiyah"].Checked = bool(DURUM.get("mat_siyah"))
        I["sc_sahne"].CurrentIndex = next((i_ for i_, (_a, k_) in enumerate(SC_SAHNE_SECENEK) if k_ == (DURUM.get("referans_sahne_secim") or "")), 0)
        I["sc_soguk"].Checked = bool(DURUM.get("referans_etiket"))
    finally:
        DURUM["sc_yukleniyor"] = False
    sc_durum("Bir duygu, ışık, renk türü ya da tarz seç; sonra '5 look öner'.")


def sc_model_oku():
    sag = "Codex" if I["sc_sag"].CurrentIndex == 1 else "Claude"
    mm = list(SC.MODELLER["Claude"])
    return {"hazir": SC_HAZIR_SIRA[max(0, I["sc_model"].CurrentIndex)], "saglayici": sag,
            "model": mm[max(0, I["sc_mod"].CurrentIndex)] if sag == "Claude" else None, "en_az_kredi": bool(I["sc_kredi"].Checked)}


def sc_model_degisti(ev=None):
    if DURUM.get("sc_yukleniyor"):
        return
    t = sc_model_oku()
    try:
        SC.tercih_yaz(SECIM_DOSYASI, "model|" + (proje_adi() or ""), t)
    except OSError:
        pass
    sag, mod = SC.model_sec(t, "revize")
    sc_durum(f"Model: {SC.HAZIR[t['hazir']][0]}. Kritik işte {sag}: {mod or 'aboneliğin varsayılanı'}.")


def sc_koyuten_degisti(ev=None):
    if DURUM.get("sc_yukleniyor"):
        return
    acik = bool(I["sc_koyuten"].Checked)
    GZ.koyu_ten_ayarla(acik)
    try:
        SC.tercih_yaz(SECIM_DOSYASI, "koyu_ten|" + (proje_adi() or ""), {"acik": int(acik)})
    except OSError:
        pass
    sc_durum("Koyu ten koruması " + ("açık: yüz yukarı çekilmez, siyah kaldırılmaz. Eşikler ölçülmedi, ilk denemede karede kontrol et."
                                     if acik else "kapalı: bugünkü davranış."))


def sc_paradesahne_degisti(ev=None):
    if DURUM.get("sc_yukleniyor"):
        return
    acik = bool(I["sc_paradesahne"].Checked)
    DURUM["parade_sahneye_gore"] = acik
    try:
        SC.tercih_yaz(SECIM_DOSYASI, "parade_sahne", {"acik": int(acik)})
    except OSError:
        pass
    sc_durum("Low-key gece look'u " + ("AÇIK: ölçüm low-key gece ailesindeyse ve sahne güvenle geceyse Parade tepesi esner (ışık kaynağı varsa >= 900, yoksa >= 650), gündüzde ve emin olunmayan karede 1022; "
                                      "sonraki 'Rengi oluştur'dan itibaren. Eşikler gerçek karede ölçülmedi: kopya timeline'da dene." if acik else "kapalı: Parade her karede 1022'ye oturur (eski kural)."))


def sc_matsiyah_degisti(ev=None):
    if DURUM.get("sc_yukleniyor"):
        return
    acik = bool(I["sc_matsiyah"].Checked)
    DURUM["mat_siyah"] = acik
    sc_durum("Mat look " + ("AÇIK: ölçüm mat look'a uyuyorsa (sahne belirsiz değil, koyu yüzeyler ayrışıyor) Parade siyahı 1'e değil 90'a (70–130) oturur; sonraki 'Rengi oluştur'dan itibaren. "
                            "Gerçek Resolve'da denenmedi: kopya timeline'da dene." if acik else "kapalı: Parade siyahı hep 1'e oturur (eski kural)."))


SC_SAHNE_SECENEK = [("Otomatik", ""), ("Gündüz", "gunduz"), ("Gece, ışık kaynaklı", "gece_kaynakli"), ("Gece, kaynaksız", "gece_kaynaksiz"),
                    ("İç mekân, röportaj", "ic_rontaj")]  # (listedeki ad, DURUM["referans_sahne_secim"]); "" = Otomatik (ölçüm karar verir)
SC_SOGUK_ETIKET = "soğuk ışık kaynağı"  # DURUM["referans_etiket"]; claude_renk_referans_look.SOGUK_ETIKETLER'deki "soğuk" ile eşleşir


def sc_sahne_degisti(ev=None):
    if DURUM.get("sc_yukleniyor"):
        return
    sira_ = max(0, I["sc_sahne"].CurrentIndex)
    ad_, kod_ = SC_SAHNE_SECENEK[min(sira_, len(SC_SAHNE_SECENEK) - 1)]
    DURUM["referans_sahne_secim"] = kod_
    sc_durum("Sahne " + (f"{ad_} seçildi: güven yüksek sayılır, ölçümün yerine geçer; panel açıkken her klip için geçerli, sonraki 'Rengi oluştur'dan itibaren. Karışık filmde Otomatik'e dön. "
                         "Gerçek Resolve'da denenmedi." if kod_ else "Otomatik: ölçüm karar verir (güven düşükse belirsiz: otomatik look yok, teal kapalı, ten 123°)."))


def sc_soguk_degisti(ev=None):
    if DURUM.get("sc_yukleniyor"):
        return
    acik = bool(I["sc_soguk"].Checked)
    if acik:
        DURUM["referans_etiket"] = SC_SOGUK_ETIKET
    else:
        DURUM.pop("referans_etiket", None)
    sc_durum("Soğuk ışık kaynağı " + ("işaretli: teal kuralına kanıt (gölgeye teal yalnız DURUM referans_teal açıksa, gece/loş sahnede ve güven yüksekse eklenir; varsayılan kapalı) ve günlükteki look önerisini etkiler."
                                      if acik else "işareti kalktı: kaynak kanıtı yalnız ölçülen gölge renginden gelir."))


def sc_oku():
    def sec(kutu):
        x = I[kutu].CurrentText
        return [] if x == "—" else [x]
    kap = [k for k, v in SC_KAPSAM_AD.items() if v == I["sc_kapsam"].CurrentText]
    return {"kapsam": kap[0] if kap else "Film geneli", "duygu": sec("sc_duygu"), "isik": sec("sc_isik"),
            "renk": sec("sc_renk"), "tarz": sec("sc_tarz")}


def sc_ac(ev=None):
    win5.Show()


def sc_kapat(ev=None):
    win5.Hide()


def sc_yapay_zeka(sistem, istem, is_turu):
    """Seçili modelle yanıt; yerel mod seçiliyse ya da hata olursa yerel çözüme düşülür (None)."""
    if I["yorum"].CurrentIndex == YORUM_YEREL:
        return ""
    if I["yorum"].CurrentIndex == YORUM_LMSTUDIO:
        return arkada_yz(YZ.panel_sor, sistem, istem, None, 300)
    sag, mod = SC.model_sec(sc_model_oku(), is_turu)
    if sag == "Codex":
        return arkada_yz(CX.sor, sistem, istem, None, 150, **yz_model_arg("codex", SC.rol_of(is_turu)))
    return arkada_yz(AB.sor, sistem, istem, None, 120, mod)


def sc_dene(ev=None):
    proj, tl, item = secili()
    if not item:
        return
    s = SC.secim_dogrula(sc_oku(), SAHNE_DUYGU, SAHNE_ISIK)
    if SC.secim_bos_mu(s):
        sc_durum("Önce en az bir seçim yap (duygu, ışık, renk türü ya da tarz).")
        return
    try:
        SC.tercih_yaz(SECIM_DOSYASI, "secim", s)
    except OSError:
        pass
    taban = dict(DURUM["P"])
    A = SC.adaylar(s, taban, SAHNE_DUYGU, SAHNE_ISIK, SAHNE_SINIR, koyu_ten=GZ.KOYU_TEN)
    yedek_al(item, "5 look denemesi")
    durdurma_temizle()
    try:
        yuzler = yuz_bul(kare_oku())
    except Exception:
        yuzler = []
    for i, a in enumerate(A):
        if durdurma_istendi():
            sc_durum("Durduruldu. Klip önceki haline döndürüldü.")
            break
        sc_durum(f"{i + 1}/5 deneniyor: {a['ad']}…")
        try:
            if not klibe_uygula(item, P=a["P"], sessiz=True, yedekli=True):
                a["puan"], a["notlar"] = 0, ["uygulanamadı"]
                continue
            dinlen(0.2)
            _, m = bitmis_olcu(yuzler)
            a["puan"] = max(0, min(100, round(100 - 12 * GZ.ceza(m))))
            a["notlar"] = [h[1] for h in GZ.hatalar(m)][:2]
        except Exception as e:
            a["notlar"] = [f"ölçülemedi ({e}); puan yalnız ayar sınırlarına göre"]
    # klip başladığı yere dönsün; kullanıcı kartla seçsin
    klibe_uygula(item, P=taban, sessiz=True, yedekli=True)
    p_to_ui()
    en = SC.en_iyi(A)
    SC_STATE.update(adaylar=A, en=en, taban=taban, secili=-1, ab=False, klip=klip_kimlik(item))
    for i, a in enumerate(A):
        I[f"sc_k{i}"].Text = f"{'★ ' if i == en else ''}{a['ad']} · {a['puan']}/100 · {a['neden']}"
        I[f"sc_k{i}"].Enabled = True
    sc_durum("Tavsiye: " + SC.tavsiye(A, en, s) + "\nBir karta tıkla, klipte gör. Beğenirsen 'Bunu tüm filme yay'.")


def sc_aday_uygula(i):
    A = SC_STATE["adaylar"]
    proj, tl, item = secili()
    if not item or i >= len(A):
        return
    if klibe_uygula(item, P=A[i]["P"], sessiz=True, yedekli=True):
        DURUM["P"] = dict(A[i]["P"])
        p_to_ui()
        SC_STATE.update(secili=i, ab=False)
        I["sc_ab"].Enabled = I["sc_yay"].Enabled = True
        sc_durum(f"Uygulandı: {A[i]['ad']} ({A[i]['puan']}/100). ↶ Geri al ile önceki hale dönülür.")


def sc_ab(ev=None):
    """Aynı yerde değişen önce/sonra: seçili look ile seçim öncesi ayar arasında geçiş (kaydırmalı sürüm sonra)."""
    proj, tl, item = secili()
    i = SC_STATE.get("secili", -1)
    if not item or i < 0 or not SC_STATE.get("taban"):
        return
    SC_STATE["ab"] = not SC_STATE["ab"]
    P = SC_STATE["taban"] if SC_STATE["ab"] else SC_STATE["adaylar"][i]["P"]
    if klibe_uygula(item, P=dict(P), sessiz=True, yedekli=True):
        DURUM["P"] = dict(P)
        p_to_ui()
        sc_durum("ÖNCE (seçim öncesi ayar)" if SC_STATE["ab"] else f"SONRA ({SC_STATE['adaylar'][i]['ad']})")


def sc_yay(ev=None):
    i = SC_STATE.get("secili", -1)
    if i < 0:
        return
    DURUM["P"] = dict(SC_STATE["adaylar"][i]["P"])
    p_to_ui()
    sc_durum(f"'{SC_STATE['adaylar'][i]['ad']}' tüm kliplere yayılıyor: kopya mı, bu timeline mı seç. Orijinale dokunmamak için kopyayı seç.")
    toplu_sec_ac()


def sc_klipler(tl):
    renkler, cikti = [], []
    for sira, it in enumerate(tum_klipler(tl)):
        r = ""
        try:
            r = it.GetClipColor() or ""
        except Exception:
            pass
        if r and r not in renkler:
            renkler.append(r)
        cikti.append({"sira": sira, "ad": klip_adi(it), "sahne": str(renkler.index(r) + 1) if r else ""})
    return cikti


def sc_rev_dosya(ev=None):
    try:
        c = arkada(subprocess.run, ["/usr/bin/osascript", "-e", 'POSIX path of (choose file with prompt "Revize dosyası (.txt .md .docx)")'],
                   capture_output=True, text=True, timeout=900)
    except Exception as e:
        sc_durum(f"Dosya penceresi açılamadı: {e}")
        return
    yol = (c.stdout or "").strip()
    if not yol:
        return
    try:
        I["sc_rev"].PlainText = belge_metni(yol)
        sc_durum(f"{os.path.basename(yol)} okundu. 'Anla'ya bas.")
    except Exception as e:
        sc_durum(f"{os.path.basename(yol)}: {e}")


def sc_rev_anla(ev=None):
    proj, tl = ctx()
    metin = (I["sc_rev"].PlainText or "").strip()
    if not tl or not metin:
        sc_durum("Önce bir timeline aç ve revize metnini yaz ya da yükle.")
        return
    klipler = sc_klipler(tl)
    isler = SC.revize_coz(metin, klipler, SAHNE_SINIR, sor_fn=lambda a, b: sc_yapay_zeka(a, b, "revize"))
    SC_STATE["isler"] = isler
    if not isler:
        I["sc_rev_uygula"].Enabled = False
        sc_durum("Renkle ilgili bir istek bulamadım. Metni biraz açar mısın?")
        return
    sat = []
    for x in isler:
        if x.get("genel"):
            hedef = "GENEL not (klip numarası yok) → tüm film"
        elif x["klipler"] and len(x["klipler"]) == len(klipler) and len(klipler) > 3:
            hedef = "tüm film"
        else:
            hedef = ("klip " + ", ".join(str(k + 1) for k in x["klipler"])) if x["klipler"] else "seçili klip (hedef belli değil)"
        bolge = {"gokyuzu": " · gökyüzü bölgesi", "yuz": " · yüz bölgesi"}.get(x.get("bolge"), "")
        sat.append(f"• {hedef}: {x['ad']}{bolge}" + (f"  ⚠ {x['uyari']}" if x.get("uyari") else ""))
    I["sc_rev_uygula"].Enabled = True
    sc_durum("Anladığım:\n" + "\n".join(sat) + "\n'Kopyada uygula' timeline'ın kopyasında yapar; orijinale dokunmaz."
             + ("\nNot: bölge (gökyüzü/yüz) ayrı node istiyor; şimdilik tüm kareye yarım güçle uygulanır." if any(x.get("bolge") for x in isler) else ""))


def sc_rev_uygula(ev=None):
    isler = SC_STATE.get("isler") or []
    if not isler:
        return
    proj, asil = ctx()
    secili_id = klip_kimlik(asil.GetCurrentVideoItem()) if asil and asil.GetCurrentVideoItem() else None
    kopya = guvenli_deneme("REVIZE")
    if not kopya:
        sc_durum("Timeline kopyalanamadı, hiçbir klibe dokunulmadı.")
        return
    klipler_ = tum_klipler(kopya)
    degisen = {}
    for x in isler:
        if not x["klipler"] and x.get("uyari"):
            log(f"Atlandı ({x.get('ad', '')}): {x['uyari']}")
            continue
        hedefler = x["klipler"] or [j for j, it in enumerate(klipler_) if klip_kimlik(it) == secili_id]
        for j in hedefler:
            if 0 <= j < len(klipler_):
                carpan = 0.5 if x.get("bolge") else 1.0
                degisen.setdefault(j, []).append((x["P"], carpan))
    yapildi = 0
    durdurma_temizle()
    for j, listesi in sorted(degisen.items()):
        if durdurma_istendi():
            break
        it = klipler_[j]
        sc_durum(f"Klip {j + 1} işleniyor ({yapildi + 1}/{len(degisen)})…")
        try:
            oynatma_klibe(kopya, it)
            klibe_ait_ayar(it)
            P = dict(DURUM["P"])
            for ayar, carpan in listesi:
                P = SC.revize_uygula_P(P, ayar, SAHNE_SINIR, carpan)
            if klibe_uygula(it, P=P, sessiz=True, yedekli=True):
                yapildi += 1
        except Exception as e:
            log(f"Revize klip {j + 1}: {e}")
    try:
        yaz = "\n".join(x["kaynak"] for x in isler if x.get("kaynak"))[:600]
        SC.tercih_yaz(SECIM_DOSYASI, "revize_son", {"zaman": datetime.datetime.now().isoformat(timespec="minutes"), "metin": yaz})
    except OSError:
        pass
    sc_durum(f"Revize kopya timeline'da {yapildi}/{len(degisen)} klibe uygulandı. Orijinal timeline değişmedi.")

def sc_sen_dosya(ev=None):
    try:
        c = arkada(subprocess.run, ["/usr/bin/osascript", "-e", 'POSIX path of (choose file with prompt "Senaryo (.txt .md .docx .fountain)")'],
                   capture_output=True, text=True, timeout=900)
    except Exception as e:
        sc_durum(f"Dosya penceresi açılamadı: {e}")
        return
    yol = (c.stdout or "").strip()
    if not yol:
        return
    try:
        I["sc_sen"].PlainText = belge_metni(yol)
        sc_durum(f"{os.path.basename(yol)} okundu. 'Yorumla'ya bas.")
    except Exception as e:
        sc_durum(f"{os.path.basename(yol)}: {e}")


def sc_sen_yorumla(ev=None):
    metin = (I["sc_sen"].PlainText or "").strip()
    if not metin:
        sc_durum("Önce senaryoyu yapıştır ya da dosyadan al.")
        return
    sc_durum("Senaryo yorumlanıyor…")
    S_ = SC.senaryo_coz(metin, SAHNE_DUYGU, SAHNE_ISIK, sor_fn=lambda a, b: sc_yapay_zeka(a, b, "senaryo"))
    SC_STATE["senaryo"] = S_
    I["sc_sen_sahne"].Clear()
    sat = []
    for x in S_:
        et = " · ".join(v for v in (x.get("duygu"), x.get("isik"), x.get("renk")) if v) or "öneri yok"
        I["sc_sen_sahne"].AddItem(f"Sahne {x['no']}: {et}")
        sat.append(f"• Sahne {x['no']}: {et}" + (f" — {x['neden']}" if x.get("neden") else ""))
    I["sc_sen_sec"].Enabled = bool(S_)
    sc_durum(f"{len(S_)} sahne yorumlandı:\n" + "\n".join(sat) + "\nBir sahne seç, 'Seçimlere al' kutuları doldurur; sonra '5 look öner'.")


def sc_sen_sec(ev=None):
    S_ = SC_STATE.get("senaryo") or []
    i = I["sc_sen_sahne"].CurrentIndex
    if not (0 <= i < len(S_)):
        return
    x = S_[i]
    sozlukler = {"sc_duygu": ["—"] + [k for k in SAHNE_DUYGU if k != "Yok"], "sc_isik": ["—"] + [k for k in SAHNE_ISIK if k != "Yok"],
                 "sc_renk": ["—"] + list(SC.RENK_TURU)}
    for kutu, deger in (("sc_duygu", x.get("duygu")), ("sc_isik", x.get("isik")), ("sc_renk", x.get("renk"))):
        L = sozlukler[kutu]
        I[kutu].CurrentIndex = L.index(deger) if deger in L else 0
    I["sc_kapsam"].CurrentIndex = 1
    sc_durum(f"Sahne {x['no']} seçimlere alındı (kapsam: Sahne). Şimdi klibi seçip '5 look öner'.")


# ---- Başla penceresi: altı giriş yolu (giriş ekranı) ----
GR_SISTEM = ("Sen bir renk düzenleme asistanısın. Verilen kareye ve/veya anlatıma bakıp bir renk yönü seç. Yalnızca JSON döndür: "
             "{\"duygu\": ad, \"isik\": ad, \"renk\": ad, \"tarz\": ad, \"neden\": \"bir cümle\"}. "
             "duygu yalnız: {duygu}. isik yalnız: {isik}. renk yalnız: {renk}. tarz yalnız: {tarz}. Listede olmayan ad yazma.")


def gr_listeler():
    return {"duygu": [k for k in SAHNE_DUYGU if k != "Yok"], "isik": [k for k in SAHNE_ISIK if k != "Yok"],
            "renk": list(SC.RENK_TURU), "tarz": list(SC.TARZ)}


def gr_durum(m):
    I["gr_durum"].Text = m


def gr_combo_ayarla(secim):
    """secim: {'duygu': ad, 'isik': ad, 'renk': ad, 'tarz': ad}; listede olmayan ya da boş '—' olur. Kaç tane dolduğunu döndürür."""
    n = 0
    for g_, L in gr_listeler().items():
        ad = secim.get(g_)
        I["sc_" + {"duygu": "duygu", "isik": "isik", "renk": "renk", "tarz": "tarz"}[g_]].CurrentIndex = (["—"] + L).index(ad) if ad in L else 0
        n += 1 if ad in L else 0
    return n


def gr_anahtar(metin):
    """Anlatımdaki duygu/ışık/renk/tarz adlarını kökünden bulur (hüzünlü → 'hüzü')."""
    t = (metin or "").lower()
    sonuc = {}
    for g_, L in gr_listeler().items():
        for ad in L:
            kok = ad.lower()[:max(4, len(ad) - 3)]
            if kok in t:
                sonuc[g_] = ad
                break
    return sonuc


def gr_yapay_zeka_secim(istem, kare=False):
    L = gr_listeler()
    sistem = GR_SISTEM
    for k_, v_ in L.items():
        sistem = sistem.replace("{" + k_ + "}", ", ".join(v_))
    png = None
    if kare:
        _, tl = ctx()
        t = thumb_ham(tl)
        if t:
            png = M.png_bytes(*t)
    txt = claude_metin(sistem, istem, png)
    j = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
    return {k_: j.get(k_) for k_ in L if j.get(k_) in L[k_]}, str(j.get("neden", ""))[:200]


def gr_ac(ev=None):
    win6.Show()


def gr_kapat(ev=None):
    win6.Hide()


def gr_1(ev=None):
    win6.Hide()
    sc_ac()


def gr_2(ev=None):
    galeri_ac()
    gr_durum("Stüdyo açıldı: bir karta tıklayınca klibe uygulanır.")


def gr_dene_ac():
    win6.Hide()
    sc_ac()
    sc_dene()


def gr_3(ev=None):
    metin = (I["gr_prompt"].PlainText or "").strip()
    if not metin:
        gr_durum("Önce kutuya bir cümle yaz.")
        return
    secim = gr_anahtar(metin)
    neden = ""
    if not secim:
        gr_durum("Anahtar sözcük bulamadım, yapay zekâya soruyorum…")
        try:
            secim, neden = gr_yapay_zeka_secim("Anlatım: " + metin)
        except Exception as e:
            gr_durum(f"Anlaşılamadı ({e}). 1. yoldan seçerek ilerleyebilirsin.")
            return
    if not gr_combo_ayarla(secim):
        gr_durum("Net bir yön çıkaramadım. Biraz daha açık yazar mısın?")
        return
    gr_dene_ac()


def gr_4(tum):
    for a_ in IS_ADLARI:
        I["is_" + a_].Checked = (a_ == "node")
    I["is_kapsam"].CurrentIndex = 1 if tum else 0
    gr_durum("Boş node ağacı kuruluyor (renk ayarına dokunulmaz)…")
    isler_tik()
    gr_durum("İşlem bitti: sonucu İşlem kaydında gör. Ağaç hazırsa rengi Color sayfasında kendin yaparsın.")


def gr_5(ev=None):
    ref_yukle()
    gr_durum("Referans yüklendiyse ana pencerede 'Rengi oluştur' ile uygulanır. Görünüm A/B/C önerileri sonraki sürümde.")


def gr_6(ev=None):
    proj, tl, item = secili()
    if not item:
        return
    gr_durum("Sistem klibe bakıyor…")
    try:
        secim, neden = gr_yapay_zeka_secim("Bu karedeki sahneye bak; mekân, ışık ve duyguya göre en uygun yönü seç.", kare=True)
    except Exception as e:
        gr_durum(f"Öneri alınamadı ({e}). Yapay zekâ modunu kontrol et.")
        return
    if not gr_combo_ayarla(secim):
        gr_durum("Net bir yön çıkaramadım.")
        return
    gr_dene_ac()
    sc_durum(("Sistem şöyle gördü: " + neden + "\n" if neden else "") + I["sc_durum"].Text)


def bagla(id_, olay, fn):
    if olay in ("Clicked", "ReturnPressed") and id_ not in ("mod_stil", "mod_klip", "mod_profil", "g_ayar", "g_sahne", "g_esleme", "g_yz", "g_arac", "profil_ac", "gelismis", "canli", "toplu", "tp_vazgec", "durdur", "kucult", "mn_ac", "mn_kenar", "rapor_ac", "rp_kapat"):
        fn = calisirken(fn)
    setattr(getattr((win if id_ in ANA else win7 if id_.startswith("mn_") or id_ == WID7 else win4 if id_.startswith("tp_") or id_ == WID4 else
                     win3 if id_.startswith("pr_") or id_ == WID3 else
                     win5 if id_.startswith("sc_") or id_ == WID5 else
                     win6 if id_.startswith("gr_") or id_ == WID6 else win8 if id_.startswith("rp_") or id_ == WID8 else win2).On, id_), olay, fn)


bagla(WID, "Close", kapat)
bagla(WID2, "Close", gelismis_kapat)
bagla("yenile", "Clicked", panel_yenile)
bagla("kamera", "CurrentIndexChanged", lambda ev: kamera_bilgi())
bagla("calisma", "CurrentIndexChanged", lambda ev: kamera_bilgi())
bagla("drt", "CurrentIndexChanged", lambda ev: kamera_bilgi())
bagla("kategori", "CurrentIndexChanged", kategori_degisti)
bagla("stil", "CurrentIndexChanged", stil_degisti)
bagla("karistir", "CurrentIndexChanged", kar_degisti)
bagla("s_kar", "ValueChanged", kar_degisti)
# Işık tipi ve duygu: yalnızca panel ayarlarına eklenen göreli düzeltmeler (kontrast, siyah, beyaz, doygunluk, sıcaklık, gölge/ışık miktarı).
# Değerler başlangıç noktasıdır; gerçek kliplerde bakıp ayarlanmalı. Bu ön ayarlar gölgeye teal vermez (kural 23 Aralık'ta yumuşadı: teal
# yalnız sahne gerçekten isterse, elle ya da yapay zekânın seçtiği Gölge tonuyla, hafif; bkz. DURUM["golge_teal_izin"]).
SAHNE_ISIK = {
    "Yok": {},
    # Yumuşak ve sert ışık: yalnız kontrast ve siyah; paket başlangıç değerleri, gözle ayarla.
    "Yumuşak ışık": {"kontrast": -0.15, "siyah": 0.02},
    "Sert ışık": {"kontrast": 0.20, "siyah": -0.02},
    "Ters ışık": {"kontrast": 0.15, "beyaz": -0.06, "sicaklik": 1.5, "imik": 0.3},
    "Siluet": {"kontrast": 0.50, "siyah": -0.04, "beyaz": -0.05, "doy": -0.10},
    "Üst ışık": {"kontrast": 0.20, "siyah": -0.02, "gmik": 0.2},
    "Alt ışık": {"kontrast": 0.25, "sicaklik": -1.0, "doy": -0.10},
    "Yan ışık": {"kontrast": 0.20, "siyah": -0.01},
    "Yüksek kontrast": {"kontrast": 0.35, "siyah": -0.04},
    "Düşük kontrast": {"kontrast": -0.35, "siyah": 0.04},
}
SAHNE_DUYGU = {
    "Yok": {},
    "Sıcak": {"sicaklik": 2.0, "doy": 0.05},
    "Hüzünlü": {"doy": -0.25, "kontrast": 0.10, "sicaklik": -1.0},
    "Gerilimli": {"kontrast": 0.30, "doy": -0.15, "siyah": -0.02},
    "Nostaljik": {"doy": -0.10, "sicaklik": 1.5, "siyah": 0.03},
    "Huzurlu": {"kontrast": -0.15, "doy": -0.05, "sicaklik": 0.5},
    "Umutlu": {"sicaklik": 1.0, "doy": 0.10, "beyaz": 0.0},
    "Gizemli": {"kontrast": 0.30, "siyah": -0.02, "doy": -0.20},
    "Coşkulu": {"doy": 0.30, "kontrast": 0.15},
    "Soğuk": {"sicaklik": -2.0},
}
SAHNE_OLCULU = ()  # pakette hiçbir ışık tipi ölçüme dayalı değil: hepsi başlangıç değeri
SAHNE_SINIR = {a[5]: (a[2] / a[4], a[3] / a[4]) for a in SL if a[5] not in ("guc", "sis")}
SAHNE_SINIR["doy"] = (0.0, 2.0)


def sahne_doldur():
    for kutu, sozluk in (("sahne_isik", SAHNE_ISIK), ("sahne_duygu", SAHNE_DUYGU)):
        I[kutu].Clear()
        for ad in sozluk:
            I[kutu].AddItem(("Işık: " if kutu == "sahne_isik" else "Duygu: ") + ad)
        I[kutu].CurrentIndex = 0


def sahne_etki_degisti(ev=None):
    I["sahne_etki_v"].Text = str(I["sahne_etki"].Value)


def sahne_uygula(ev=None):
    """Seçili ışık tipi ve duyguyu klibin ilk haline (ya da en son sahne öncesi ayarlara) ekler; yeniden basınca üst üste binmez."""
    proj, tl, item = secili()
    if not item:
        return
    isik, duygu = list(SAHNE_ISIK)[I["sahne_isik"].CurrentIndex], list(SAHNE_DUYGU)[I["sahne_duygu"].CurrentIndex]
    if isik == "Yok" and duygu == "Yok":
        log("Önce bir ışık tipi ya da duygu seç.")
        return
    kid = klip_kimlik(item)
    if DURUM.get("sahne_klip") != kid:
        DURUM["sahne_klip"], DURUM["sahne_taban"] = kid, dict(DURUM["P"])
    etki = I["sahne_etki"].Value / 100.0
    P = dict(DURUM["sahne_taban"])
    for sozluk in (SAHNE_ISIK[isik], SAHNE_DUYGU[duygu]):
        for anahtar, d in sozluk.items():
            if anahtar in P:
                a, b = SAHNE_SINIR.get(anahtar, (-99.0, 99.0))
                P[anahtar] = max(a, min(b, P[anahtar] + d * etki))
    DURUM["P"] = P
    p_to_ui()
    if klibe_uygula(item):
        DURUM["imza"] = imza()
        DURUM["uygulanan"][kid] = DURUM["imza"]
        log(f"Sahne eklendi: {klip_adi(item)} · {isik} + {duygu} · etki %{etki * 100:.0f}."
            + (" Işık tipi ölçüme dayalı." if isik in SAHNE_OLCULU else " Bu ışık tipi tahmini değer, gözle ayarla.") + " Beğenmezsen '↶ Geri al'.")


def uygula_tik(ev=None):
    sirayla()


def parcali_tik(ev=None):
    DURUM["P"]["parcali"] = 1 if I["parcali"].Checked else 0
    _, tl = ctx()
    item = tl.GetCurrentVideoItem() if tl else None
    if not item:
        return
    g = item.GetNodeGraph(1)
    if gercek(g):
        dal = dal_nodelari(g)
        for i in dal.values():
            g.SetNodeEnabled(i, bool(I["parcali"].Checked))
        if dal:
            log("Parçalı ışık açık (12 ÖZNE, 13 ARKA PLAN, 14 BİRLEŞTİR)." if I["parcali"].Checked else "Parçalı ışık kapalı; node'lar duruyor, kutuyu işaretleyince geri gelir.")
        elif I["parcali"].Checked:
            log("Parçalı ışık açık. 'Rengi oluştur' bu klipte gerekli görürse özne ve arka plan node'larını ekler.")
    elif g.GetNumNodes() == 10 and son_node(g) == 9:
        g.SetNodeEnabled(10, bool(I["parcali"].Checked))
        log("Parçalı " + ("açık: güneş yönünden hafif ışık, karşı taraf hafif koyu (10. node, Claude_Parcali)." if I["parcali"].Checked else "kapalı."))
    else:
        log("Bu klibin ağacında Parçalı efekti yok; 10. node parlaklık node'u olarak hep açık kalır. Parçalı için: 09'dan sonra seri bir node ekle, Effects › OpenFX › DCTL'i üstüne sürükle, "
            "DCTL List'ten Claude_Parcali'yi seç, sonra Gelişmiş › '9 node şablonunu kaydet' (10 node olarak kaydeder).")


bagla("uygula", "Clicked", uygula_tik)
bagla("sahne_uygula", "Clicked", sahne_uygula)
bagla("sahne_etki", "ValueChanged", sahne_etki_degisti)
bagla("secim_ac", "Clicked", sc_ac)
bagla(WID5, "Close", sc_kapat)
bagla("basla_ac", "Clicked", gr_ac)
bagla(WID6, "Close", gr_kapat)
bagla("gr_1", "Clicked", gr_1)
bagla("gr_2", "Clicked", gr_2)
bagla("gr_3", "Clicked", gr_3)
bagla("gr_4t", "Clicked", lambda ev: gr_4(True))
bagla("gr_4b", "Clicked", lambda ev: gr_4(False))
bagla("gr_5", "Clicked", gr_5)
bagla("gr_6", "Clicked", gr_6)
bagla("sc_dene", "Clicked", sc_dene)
for _i in range(5):
    bagla(f"sc_k{_i}", "Clicked", (lambda i_: lambda ev: sc_aday_uygula(i_))(_i))
bagla("sc_ab", "Clicked", sc_ab)
bagla("sc_yay", "Clicked", sc_yay)
bagla("sc_rev_dosya", "Clicked", sc_rev_dosya)
bagla("sc_rev_anla", "Clicked", sc_rev_anla)
bagla("sc_rev_uygula", "Clicked", sc_rev_uygula)
bagla("sc_sen_dosya", "Clicked", sc_sen_dosya)
bagla("sc_sen_yorumla", "Clicked", sc_sen_yorumla)
bagla("sc_sen_sec", "Clicked", sc_sen_sec)
for _id in ("sc_model", "sc_sag", "sc_mod"):
    bagla(_id, "CurrentIndexChanged", sc_model_degisti)
bagla("sc_kredi", "Clicked", sc_model_degisti)
bagla("sc_koyuten", "Clicked", sc_koyuten_degisti)
bagla("sc_paradesahne", "Clicked", sc_paradesahne_degisti)
bagla("sc_matsiyah", "Clicked", sc_matsiyah_degisti)
bagla("sc_sahne", "CurrentIndexChanged", sc_sahne_degisti)
bagla("sc_soguk", "Clicked", sc_soguk_degisti)
try:  # Parade tavanı sahneye göre: son durum (varsayılan KAPALI)
    DURUM["parade_sahneye_gore"] = bool((SC.tercih_oku(SECIM_DOSYASI, "parade_sahne") or {}).get("acik", 0))
except Exception:
    pass
bagla("olustur", "Clicked", olustur_tik)
try:  # Klipler arası devamlılık kutusunun son durumu (varsayılan açık)
    I["devamli"].Checked = bool((SC.tercih_oku(SECIM_DOSYASI, "devamli") or {}).get("acik", 1))
except Exception:
    pass
bagla("devamli", "Clicked", devamli_tik)
bagla("orijinal", "Clicked", orijinale_don)
bagla("temizle", "Clicked", nodlari_temizle)
bagla("mod_stil", "Clicked", lambda ev: referans_modu(0))
bagla("mod_klip", "Clicked", lambda ev: referans_modu(1))
bagla("mod_profil", "Clicked", lambda ev: referans_modu(2))
for _gi, (_gid, _gad) in enumerate(GEL_SEKMELER):
    bagla(_gid, "Clicked", lambda ev, _i=_gi: gelismis_sekme(_i))
bagla("refyukle", "Clicked", ref_yukle)
bagla("ajans", "CurrentIndexChanged", profil_ajans_degisti)
bagla("musteri", "CurrentIndexChanged", profil_goster)
bagla("profil_ac", "Clicked", profil_pencere)
bagla(WID3, "Close", lambda ev: win3.Hide())
bagla("pr_stil", "Clicked", lambda ev: profil_kaydet("stil"))
bagla("pr_ref", "Clicked", lambda ev: profil_kaydet("referans"))
bagla("pr_not_yaz", "Clicked", profil_not_yaz)
bagla("pr_sil", "Clicked", profil_sil)
bagla("pr_ver", "Clicked", profil_ver)
bagla("pr_al", "Clicked", profil_al)
bagla("toplu", "Clicked", toplu_sec_ac)
bagla("hiz", "CurrentIndexChanged", lambda ev: hiz_degisti("hiz"))
bagla("tp_hiz", "CurrentIndexChanged", lambda ev: hiz_degisti("tp_hiz"))
bagla("ogren", "Clicked", ogren_klip)
bagla("ogren_tl", "Clicked", ogren_timeline)
bagla("durdur", "Clicked", durdur_tik)
bagla("tp_kopya", "Clicked", lambda ev: toplu_sec(False))
bagla("tp_orijinal", "Clicked", lambda ev: toplu_sec(True))
bagla("tp_vazgec", "Clicked", lambda ev: win4.Hide())
bagla(WID4, "Close", lambda ev: win4.Hide())
bagla("script_grup", "CurrentIndexChanged", script_grup_degisti)
bagla("script_ac", "Clicked", script_ac)
bagla("a_sic", "Clicked", adim_sicaklik)
bagla("a_isik", "Clicked", adim_isik)
bagla("a_lut", "Clicked", adim_lut)
bagla("a_look", "Clicked", adim_look)
bagla("parcali", "Clicked", parcali_tik)
bagla("sifirla", "Clicked", sifirla)
bagla("ogren_sifirla", "Clicked", ogrenilenleri_sifirla)
bagla("kaydet", "Clicked", stil_kaydet)
bagla("geri", "Clicked", geri_al)
bagla("ileri", "Clicked", ileri_al)
bagla("keykaydet", "Clicked", key_kaydet)
bagla("openai_key_kaydet", "Clicked", openai_key_kaydet)
bagla("is_uygula", "Clicked", isler_tik)
bagla("kucult", "Clicked", kucult_tik)
if win7 is not None:
    bagla("mn_olustur", "Clicked", olustur_tik)
    bagla("mn_geri", "Clicked", geri_al)
    bagla("mn_ileri", "Clicked", ileri_al)
    bagla("mn_ac", "Clicked", kucult_tik)
    bagla("mn_kenar", "Clicked", mini_kenar_degistir)
    bagla(WID7, "Close", kapat)
    bagla("mn_kamera", "CurrentIndexChanged", mini_kamera_degisti)
    bagla("mn_stil", "CurrentIndexChanged", mini_stil_degisti)
    bagla("mn_guc", "ValueChanged", mini_guc_degisti)
bagla("yorum", "CurrentIndexChanged", yorum_degisti)
bagla("tarz", "CurrentIndexChanged", tarz_degisti)
bagla("yz_ust", "CurrentIndexChanged", lambda ev: yz_model_degisti("ust"))
bagla("yz_calisan", "CurrentIndexChanged", lambda ev: yz_model_degisti("calisan"))
bagla("yz_ust_caba", "CurrentIndexChanged", lambda ev: yz_caba_degisti("ust"))
bagla("yz_calisan_caba", "CurrentIndexChanged", lambda ev: yz_caba_degisti("calisan"))
bagla("yaz", "Clicked", komut_uygula)
bagla("komut", "ReturnPressed", komut_uygula)
bagla("yerel_uygula", "Clicked", yerel_oneriyi_uygula)
bagla("baglan", "Clicked", baglan_tikla)
bagla("claude_sor", "Clicked", lambda ev: komut_uygula(claude=True))
bagla("refyap", "Clicked", ref_yap)
bagla("esle", "Clicked", esle_tek)
bagla("esle_hepsi", "Clicked", lambda ev: esle_tum(ev, etiketli=False))
bagla("esletum", "Clicked", esle_tum)
bagla("kare", "Clicked", kare_gonder)
bagla("gelen", "Clicked", gelen_uygula)
bagla("galeri", "Clicked", galeri_kur)
bagla("sablon", "Clicked", sablon_kaydet)
bagla("kur", "Clicked", dctl_kur)
bagla("calistir", "Clicked", arac_calistir)
bagla("gelismis", "Clicked", gelismis_ac)
bagla("galeri_ac", "Clicked", galeri_ac)
bagla("canli", "Clicked", canli_degisti)
for s_ in SL:
    bagla(s_[0], "ValueChanged", ui_to_p)
if not SIS_DESTEK:  # Cinematic Haze bu Resolve'da yok (20.2'de geldi): kaydırıcı kapalı kalır
    try:
        I["s_sis"].Enabled = False
        I["s_sis"].ToolTip = "Sis (Cinematic Haze) için Resolve 20.2 ya da daha yenisi gerekir."
    except Exception:
        pass
try:
    disp.On.Timeout = zamanlayici
except Exception:
    pass

# ---- 85 Color Lab güncelleme (paket yaması): "Güncelle" düğmesi ve yeni sürüm bildirimi. Motor: claude_renk_guncelle.py
def _guncelleme_motoru():
    return globals().get("_g") or __import__("claude_renk_guncelle")


def guncelleme_bildir(yaz=True):
    """Arka planda (ya da düğmeyle) yeni sürüm indirildiyse düğmeyi işaretler ve bir kez haber verir. Zamanlayıcıdan çağrılır."""
    try:
        s = _guncelleme_motoru().HAZIR[0]
        if s and DURUM.get("guncelleme_bildirildi") != s:
            DURUM["guncelleme_bildirildi"] = s
            I["guncelle"].Text = "● Güncelle"
            I["guncelle"].ToolTip = f"Yeni sürüm {s} indirildi: paneli kapatıp aç, kurulur"
            if yaz:
                log(f"Yeni sürüm {s} indirildi. Paneli kapatıp aç, kurulur.")
    except Exception:
        pass


def guncelle_bas(ev=None):
    """Hemen bakar: yeni sürüm varsa indirir ve doğrular; program dosyaları panel yeniden açılırken değişir."""
    I["durum"].Text = "Güncelleme aranıyor…"
    cark_ac(True)
    try:
        sonuc = arkada(_guncelleme_motoru().simdi, KIT)
    except Exception as hata:
        sonuc = f"Güncelleme kontrolü olmadı: {hata}"
    finally:
        cark_ac(False)
    guncelleme_bildir(False)
    log(sonuc)


try:
    win.On.guncelle.Clicked = guncelle_bas
except Exception:
    pass

# ---- 85 Color Lab · Geliştir ve Puan/Rapor (paket yaması; GERÇEK RESOLVE'DA DENENMEDİ).
# Mantık claude_renk_gelistir.py ve claude_renk_geribildirim.py'de (saf Python, testli); burası yalnız panele bağlar.
import claude_renk_gelistir as GE  # noqa: E402
import claude_renk_geribildirim as GB  # noqa: E402

for _a in GE.ALAN_ADLARI:
    I["gelistir_alan"].AddItem(_a)
for _a in GE.YON_ADLARI:
    I["gelistir_yon"].AddItem(_a)
for _a in GB.PUAN_ADLARI:
    I["rp_puan"].AddItem(_a)
for _a in GB.ALAN_ADLARI:
    I["rp_alan"].AddItem(_a)
I["rp_puan"].CurrentIndex = 1


def _gb_durum(item=None):
    """Panelin şu anki durumundan yalnız sayı ve kimlik içeren özet (klip adı, dosya yolu, proje adı yok)."""
    d = {"P": dict(DURUM["P"])}
    for ad, fn in (("stil_id", lambda: STILLER[secili_stil()]["id"]), ("kamera", lambda: I["kamera"].CurrentIndex),
                   ("kamera_adi", lambda: KAMERALAR[I["kamera"].CurrentIndex]),
                   ("karistir", lambda: [STILLER[DURUM["kar"]]["id"], DURUM["kar_t"]] if DURUM["kar"] >= 0 and DURUM["kar_t"] > 0 else None),
                   ("node_sayisi", lambda: item.GetNodeGraph(1).GetNumNodes() if item else None),
                   ("klip_kaydi", lambda: {a: (kur_oku(item) or {}).get(a) for a in ("kamera", "nr", "ten", "egri", "cikis")} if item else None)):
        try:
            v = fn()
            if v is not None:
                d[ad] = v
        except Exception:
            pass
    return d


def gelistir_tik(ev=None):
    proj, tl, item = secili()
    if not item:
        return
    if not (claude_agaci(item.GetNodeGraph(1)) or klip_adi(item) in hafiza_oku().get("klipler", {})):
        log("Bu klipte panelin rengi yok: önce 'Rengi oluştur', sonra Geliştir.")
        return
    DURUM.setdefault("oturumda_yazildi", set()).add(klip_kimlik(item))   # Geliştir'e basmak, bu klibe yazılmasına izindir
    alan = GE.ALANLAR[max(0, I["gelistir_alan"].CurrentIndex)][0]
    yon = GE.YONLER[max(0, I["gelistir_yon"].CurrentIndex)][0]
    once = dict(DURUM["P"])

    def olc():
        time.sleep(0.5)                    # Resolve karesi yeni rengi göstersin
        return thumb_olc(tl)

    def uygula(P):
        DURUM["P"].update(P)
        p_to_ui()
        if not klibe_uygula(item, canli=True):
            raise RuntimeError("renk klibe yazılamadı")

    try:
        s = GE.gelistir(alan, yon, DURUM["P"], olc, uygula, log, sabitle_fn=lambda: seviye_sabitle(item, 5, coklu=False))   # Parade 1–1022'yi yeniden oturtur
    except Exception as hata:
        DURUM["P"].clear()
        DURUM["P"].update(once)
        p_to_ui()
        log(f"Geliştir olmadı ({hata}); ayarlar eski haline döndü. Beğenmediysen ↶ Geri al.")
        return
    try:
        GB.kayit_ekle(KIT, {"tur": "gelistir", "alan": alan, "yon": yon, "sonuc": GB.sayilari_ayikla(
            [{a: x.get(a) for a in ("ad", "once", "sonra", "ayar_once", "ayar_sonra", "adim")} for x in s["sonuclar"]]), **_gb_durum(item)})
    except Exception:
        pass
    if not s["sonuclar"]:
        log("Geliştir: " + s["mesaj"])
    elif s.get("degisti"):
        _d = "; ".join(GE.ozet_satiri(x) for x in s["sonuclar"] if x.get("adim"))
        log("Geliştirildi" + (": " + _d if _d else "") + ". Beğenmediysen ↶ Geri al; puan vermek için 'Puan / Rapor'.")
    DURUM["imza"] = imza()
    DURUM["uygulanan"][klip_kimlik(item)] = DURUM["imza"]


def rapor_ac_tik(ev=None):
    win8.Show()
    try:
        win8.Resize([470, 720])
    except Exception:
        pass


def rp_kapat(ev=None):
    win8.Hide()


def rp_puanla(ev=None):
    proj, tl, item = secili(log_yoksa=False)
    if not item:
        I["rp_onizle"].PlainText = "Önce Color sayfasında bir klip seç."
        return
    k = {"tur": "puan", "puan": GB.PUAN_DEGERLERI[max(0, I["rp_puan"].CurrentIndex)], "alan": GB.ALAN_ADLARI[max(0, I["rp_alan"].CurrentIndex)],
         "neden": I["rp_neden"].Text or ""}
    k.update(_gb_durum(item))
    try:
        k["olcum"] = GB.olcu_ozeti(thumb_olc(tl))
    except Exception:
        pass
    GB.kayit_ekle(KIT, k)
    I["rp_onizle"].PlainText = f"Puan kaydedildi: {k['puan']}/5" + (f" · {k['alan']}" if k["alan"] != GB.ALAN_ADLARI[0] else "") + \
        "\nRapora girmesi için 'Verdiğim puanlar' kutusu işaretli olsun, sonra 'Raporu hazırla'."
    I["rp_neden"].Text = ""


def rp_hazirla(ev=None):
    proj, tl, item = secili(log_yoksa=False)
    sec = {"ayar": bool(I["rp_ayar"].Checked), "puanlar": bool(I["rp_puanlar"].Checked), "profil": bool(I["rp_profil"].Checked),
           "kod": bool(I["rp_kod"].Checked)}
    bilgi = {}
    try:
        bilgi["resolve"] = str(resolve.GetVersionString())
    except Exception:
        pass
    d = _gb_durum(item)
    try:
        d["olcum"] = GB.olcu_ozeti(thumb_olc(tl)) if item else None
    except Exception:
        pass
    yol, liste = GB.rapor_hazirla(KIT, M.VARSAYILAN, d, I["rp_not"].PlainText or "", sec, bilgi)
    DURUM["son_rapor"] = yol
    I["rp_onizle"].PlainText = GB.onizleme_metni(liste, yol)
    log("Rapor hazır: " + os.path.basename(yol) + ". 'Puan / Rapor' penceresinden Finder'da göster, dosyayı ilet.")


def rp_ac(ev=None):
    yol = DURUM.get("son_rapor") or GB.klasor(KIT)
    subprocess.run(["open", "-R", yol] if os.path.exists(yol) else ["open", GB.klasor(KIT)], timeout=15)


bagla("gelistir", "Clicked", gelistir_tik)
bagla("rapor_ac", "Clicked", rapor_ac_tik)
bagla(WID8, "Close", rp_kapat)
bagla("rp_kapat", "Clicked", rp_kapat)
bagla("rp_puanla", "Clicked", rp_puanla)
bagla("rp_hazirla", "Clicked", rp_hazirla)
bagla("rp_ac", "Clicked", rp_ac)

kendini_guncelle()
kategori_doldur()
karistir_doldur()
_vs_id = AR.varsayilan(KIT).get("stil")  # tarif dosyası bir başlangıç stili önerebilir (sinematik); yoksa paketin tarafsız başlangıcı
_varsayilan_stil = next((i_ for i_, s_ in enumerate(STILLER) if _vs_id and s_["id"] == _vs_id), None)
if _varsayilan_stil is None:
    _varsayilan_stil = next((i_ for i_, s_ in enumerate(STILLER) if s_["id"] == "baslangic_belgesel"), 0)  # paket: tarafsız başlangıç
stil_listesi_doldur(_varsayilan_stil)
stil_degisti()
p_to_ui()
yorum_degisti()
scriptleri_yukle()
profil_doldur()
sahne_doldur()
sc_doldur()
referans_modu(0)
klip_bilgi()
hafizadan_baslat()
DURUM["proje_adi"] = proje_adi()
_, _tl = ctx()
_it = _tl.GetCurrentVideoItem() if _tl else None
if _it:
    DURUM["klip_id"] = klip_kimlik(_it)
    klibe_ait_ayar(_it)
    DURUM["imza"] = imza()
    DURUM["uygulanan"][DURUM["klip_id"]] = DURUM["imza"]
if canli_t is not None:
    canli_t.Start()
    I["durum"].Text = "Anlık: klip değişince panel yenilenir, ayar değişince klibe yansır."
else:
    I["durum"].Text = "Bu Resolve sürümünde zamanlayıcı yok: klip değişince Yenile'ye, ayar değişince 'Rengi oluştur'a bas."
try:
    baglama_acilis()
except Exception as e:
    log(f"Bağlama adımı açılamadı ({type(e).__name__}: {e}).")
gunluk_dosyaya("=" * 6 + f" panel açıldı {time.strftime('%Y-%m-%d %H:%M:%S')} · Resolve {RESOLVE_SURUM_HAM!r} · Python {sys.version.split()[0]} · zstd {X.ZSTD_YOL or 'yok'}")
if KENDI_LUT_OZET["look"] or KENDI_LUT_OZET["donusum"]:
    log(f"Bu Mac'in LUT'ları: {KENDI_LUT_OZET['look']} Rec.709 look LUT'u stil listesinde ('{KLU.KATEGORI}' kategorisi; kamera dönüşümünden sonra uygulanır)"
        + (f", {KENDI_LUT_OZET['donusum']} dönüşüm LUT'u (log → Rec.709 vb.) look olmadığı için listeye alınmadı." if KENDI_LUT_OZET["donusum"] else "."))
try:
    _arl = (AR.tarifler(KIT).get("looklar") or {})
    log(f"ARRI karışımı: {len(_arl)} look için tarif var; look ilk kullanılınca bu bilgisayardaki ARRI LUT'larından pişirilir (bulunamazsa araç tarifi)." if _arl
        else "ARRI karışımı: tarif dosyası yok, look'lar panelin araç tarifleriyle kurulur.")
except Exception:
    pass
if not sablon_yolu():
    log("PNG eşli bir şablon bulunmadı. Stil tek node'a uygulanır. Açık node ağacı için Gelişmiş ▸ '9 node şablonunu kaydet'.")
if not X.var():
    log("Gerçek araçlı ağaç KAPALI: .drx için zstd kitaplığı bulunamadı. Klipler eski LUT'lu ağaçla (09 KORUMA'lı) kurulur; Resolve'un kendi zstd'si ya da sistemin zstd'si gerekir.")
elif X.eski_mi():
    log(f"Gerçek araçlı ağaç hazır (zstd: {X.ZSTD_YOL}).")
if X.eski_mi():
    log(f"Resolve {'.'.join(str(x) for x in (RESOLVE_SURUM or ())[:3])} algılandı. Panel Resolve 21.1'de geliştirildi; 20 için uyum modu açık: .drx kayıtları bu sürümün biçiminde yazılır"
        + ("." if SIS_DESTEK else " ve Sis kapalı (Cinematic Haze 20.2 ile geldi).")
        + " Resolve 20'de henüz gerçek denemesi yok: ilk kullanımda kopya timeline'da dene.")
_baslangic = pencere_oku()
_basla_kucuk = win7 is not None and _baslangic.get("kucuk", False)  # paket: ilk açılışta tam pencere (Geliştir görünsün), sonra son hal
if _baslangic.get("kenar") in ("sag", "sol"):
    DURUM["mini_kenar"] = _baslangic["kenar"]
if globals().get("_guncelleme_notu"):  # sarmalayıcı bu açılışta yeni sürümü kurduysa
    log(_guncelleme_notu)
if not _basla_kucuk:
    win.Show()
try:  # çerçeve Geometry'yi izlemiyordu (18 Aralık): gösterdikten sonra boyutu açıkça ver
    win.Resize([430, 845])
    win.RecalcLayout()
except Exception:
    pass
if _basla_kucuk:
    kucult_tik()
# Kapanmış ya da yarıda kalmış eski bir panelin kuyrukta kalan olayı bu pencerede tanımsızdır; dağıtıcı KeyError
# verip paneli açılışta düşürüyordu (14 Aralık). Böyle olaylar yok sayılır.
try:
    _dagit = type(disp).Dispatch

    def _dagit_guvenli(self, *a):
        try:
            return _dagit(self, *a)
        except KeyError:
            return None
    type(disp).Dispatch = _dagit_guvenli
except AttributeError:
    pass
disp.RunLoop()
zamanlayici_dur()
for _w in (GALERI.get("win"), win8, win7, win6, win5, win4, win3, win2, win):
    try:
        _w.Hide()
    except Exception:
        pass
