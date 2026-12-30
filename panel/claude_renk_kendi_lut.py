"""Bu bilgisayardaki kendi LUT'ları look olarak listeler (Resolve'un LUT klasörü ve alt klasörleri; paket hiçbir LUT taşımaz).
Rec.709 look LUT'ları listelenir: panel onları kamera dönüşümünden SONRA (05'te) uygular. Log → Rec.709 gibi dönüşüm LUT'ları
look değildir (üstüne ikinci kez dönüşüm bindirir), listeye alınmaz; kamera dönüşümünü panelin kendi CST'si yapar."""
import hashlib
import os
import re

KATEGORI = "Bu Mac'in LUT'ları"
ATLA_KLASOR = {"Claude", "ARRI_karisim", "ARRI_LUT_yedek"}  # panelin kendi ürettikleri
SINIR = 2000

# Dönüşüm LUT'ları: "… to Rec709", "Rec709 to …", kamera log adları, renk uzayı/HDR adları. Adı ve üst klasörü okunur.
_DONUSUM = re.compile(
    r"(?i)(\bto[ _-]?(rec\.?\s?709|709|bt\.?709|srgb|rec\.?\s?2020|2020|p3|aces|linear|extended|legal|full|video)"
    r"|(709|srgb|rec\.?\s?2020|p3|aces)[ _-]*(to|2)[ _-]"
    r"|\bs-?log\d?|\bv-?log|\bd-?log|\bc-?log\d?|\bf-?log2?|\bn-?log|\bslog|\bvlog|\bdlog|\bclog|\bflog|\bnlog"
    r"|log ?c ?[34]?(?!\s*and)|log3g10|redlog|\bbmd\b|film ?gen ?\d|gen ?\d? ?film|canon ?log|acescc|acescct|\baces\b"
    r"|\bdwg\b|intermediate|\bidt\b|\bodt\b|\bcst\b|gamut|\bhdr\b|\bhlg\b|\bpq\b|rec\.?\s?2020|bt\.?2020|\b2100\b)")


def donusum_mu(rel):
    """rel: LUT klasörüne göre yol. Dosya adı ve içinde bulunduğu klasör adı bakılır; 'Rec 709 Luts' gibi klasörler tek başına dönüşüm saymaz."""
    ad = os.path.splitext(os.path.basename(rel))[0]
    ust = os.path.basename(os.path.dirname(rel))
    return bool(_DONUSUM.search(ad) or _DONUSUM.search(ust) and "709" not in ust)


def _uc_boyutlu(yol):
    """Dosyanın ilk satırlarında LUT_3D_SIZE var mı (1D LUT ve başka biçimler listeye girmez)."""
    try:
        with open(yol, encoding="utf-8", errors="ignore") as fh:
            bas = fh.read(4096)
    except OSError:
        return False
    return "LUT_3D_SIZE" in bas


def kimlik(rel):
    return "kl_" + hashlib.md5(rel.replace(os.sep, "/").encode("utf-8")).hexdigest()[:10]


def tara(kok, derinlik=6):
    """(looklar, donusum_sayisi): looklar = [(kimlik, görünen ad, yol)], sıralı. Dönüşüm LUT'ları look sayılmaz."""
    looklar, donusum = [], 0
    if not kok or not os.path.isdir(kok):
        return looklar, donusum
    taban = kok.rstrip(os.sep).count(os.sep)
    for d, alt, dosyalar in os.walk(kok):
        if d.count(os.sep) - taban >= derinlik:
            alt[:] = []
        alt[:] = sorted(a for a in alt if a not in ATLA_KLASOR and not a.startswith("."))
        for f in sorted(dosyalar):
            if not f.lower().endswith(".cube") or f.startswith("."):
                continue
            yol = os.path.join(d, f)
            rel = os.path.relpath(yol, kok)
            if not _uc_boyutlu(yol):
                continue
            if donusum_mu(rel):
                donusum += 1
                continue
            ust = os.path.basename(d) if d != kok.rstrip(os.sep) else ""
            ad = os.path.splitext(f)[0] + (f"  ({ust})" if ust else "")
            looklar.append((kimlik(rel), ad, yol))
            if len(looklar) >= SINIR:
                return looklar, donusum
    return looklar, donusum
