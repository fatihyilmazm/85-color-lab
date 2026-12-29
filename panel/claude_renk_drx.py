"""Resolve .drx (PowerGrade) dosyasını okur ve yazar: node ağacı, node adları ve gerçek Resolve araçlarının değerleri.

Resolve'un script arayüzü node ekleyemez, ad yazamaz, eğri/NR/ResolveFX ayarlayamaz; ama .drx uygulayabilir. Dosyadaki <Body>
alanı 0x81 + zstd ile sıkıştırılmış protobuf'tur. Biçim belgeli değildir: Resolve 21.1 kayıtlarından çıkarıldı ve değerlerin
etkisi Resolve'da ölçüldü. Bilinmeyen alanlara dokunulmaz, oldukları gibi geri yazılır."""
import binascii
import ctypes
import ctypes.util
import hashlib
import math
import os
import re
import struct
import sys
import tempfile

SIS = "13 SİS"  # Cinematic Haze (derinlik haritalı sis): 11'den sonra, çıkışın önünde; yalnız Sis ilk açıldığında eklenir (sis_ekle), varsayılan kapalı
SIS_FX = "cinematichaze"  # Resolve'un kendi dosyasından: com.blackmagicdesign.resolvefx.cinematichaze (22 Aralık, Resolve 21.1 Resolve ikilisi)
SIS_SURUM = "1.0"  # resolvefxVersion: gerçek Resolve 21.1'de denendi (22 Aralık): .drx kabul edildi, efekt işledi; yanlışsa tek yer burası
SIS_PARAM = "atmStrength"  # arayüzde "Airlight": genel ortam sisinin miktarı; 22 Aralık ölçüm: etkili
SIS_ALT = 0.30  # panelde Sis hafifçe açık = atmStrength 0,30 (0,25 ve altı sis değil, görüntüyü hafif koyultur; 0,35 hafif sis)
SIS_UST = 0.75  # panelde Sis en çok = atmStrength 0,75 (0,8 ağır sis, 1,0 bembeyaz)
HALATION = "12 HALATION"  # 11 PARLAKLIK'tan sonra, her zaman ağaçta; varsayılan kapalı. Yumuşak kırpma kendi içinde (1–1022)
AGAC = ("01 CST IN", "02 DENGE", "03 ELLE", "04 DRT", "05 KONTRAST", "06 DOYGUNLUK", "07 RENK AYRIMI", "08 RENK TONU",
        "09 GLOW", "10 GREN", "11 PARLAKLIK")
DUZELTICI, ANAHTAR, NR = 1, 9, 15          # düzeltici türleri: renk, Key, Motion Effects
KEY_CIKIS = 0x0C30001D
# Renk düzelticisinin değerleri (Resolve 21.1'de tek tek yazılıp ExportLUT ile ölçüldü)
LUT_TUR, LUT_YOL = 0x860000A0, 0x860000A1
DOYGUNLUK, LUM_MIX = 0x06000005, 0x8600000B
EGRI_RGB = (0x86000506, 0x86000507, 0x86000508)
HUE_HUE, HUE_SAT, LUM_SAT, SAT_SAT = 0x86000400, 0x86000401, 0x86000403, 0x86000404
MIKSER = tuple(0x860000A7 + i for i in range(9))
KIRP_ALT, KIRP_UST = tuple(0x06000032 + i for i in range(3)), tuple(0x06000036 + i for i in range(3))
CDL = tuple(a + i for a in (0x06000018, 0x0600001D, 0x06000022, 0x0600007D) for i in range(3)) + (0x8600009B,)
# Panelin hangi node'da hangi araçları yönettiği: yalnız bunlar yazılır ya da silinir, kullanıcının öbür ayarları kalır
GRUP = {"lut": (LUT_TUR, LUT_YOL), "egri": (*EGRI_RGB, LUM_MIX), "doy": (DOYGUNLUK,), "ton_ton": (HUE_HUE,), "ton_doy": (HUE_SAT,),
        "isik_doy": (LUM_SAT,), "doy_doy": (SAT_SAT,), "mikser": MIKSER, "kirp": KIRP_ALT + KIRP_UST, "cdl": (*CDL, DOYGUNLUK)}
PANELIN = {"01 CST IN": ("lut", "egri"), "05 KONTRAST": ("lut", "egri", "kirp"), "07 RENK AYRIMI": ("lut", "egri"),
           "04 DRT": ("lut", "egri", "ton_ton", "ton_doy", "isik_doy", "doy_doy", "mikser", "kirp"),
           "06 DOYGUNLUK": ("lut", "doy", "ton_doy", "isik_doy", "doy_doy", "mikser"),
           "08 RENK TONU": ("lut", "ton_ton", "ton_doy", "isik_doy", "doy_doy"), "11 PARLAKLIK": ("lut", "egri", "kirp", "cdl"),
           HALATION: ("egri", "kirp")}
EGRI_OLCEK = 31 / 32  # Resolve eğri tablosunu x'in bu katından okur: ölçülen çıkış = x + eğri(olcek·x) − olcek·x
FX_AD, FX_BAGLAM, FX_ACIK, FX_DEGER = 0xC0000049, 0xC000005E, 0xC0000063, 0xC0000087
FX_KOK = "com.blackmagicdesign.resolvefx."
CST = "colorspacetransformv2"
GORUNMEZ = "\u200b\u200c"  # node adının sonuna yazılan işaret: ekranda görünmez, Resolve aynen saklar


# ------------------------------------------------------------------ zstd (Resolve'un kendi kitaplığı)

def _zstd_hazirla(z):
    boy, veri = ctypes.c_size_t, ctypes.c_char_p
    z.ZSTD_getFrameContentSize.restype = ctypes.c_ulonglong
    z.ZSTD_getFrameContentSize.argtypes = [veri, boy]
    z.ZSTD_decompress.restype = z.ZSTD_compress.restype = z.ZSTD_compressBound.restype = boy
    z.ZSTD_decompress.argtypes = [ctypes.c_void_p, boy, veri, boy]
    z.ZSTD_compress.argtypes = [ctypes.c_void_p, boy, veri, boy, ctypes.c_int]
    z.ZSTD_compressBound.argtypes = [boy]
    return z


ZSTD_YOL = ""  # yüklenen zstd kitaplığının yolu (tanı için)


def _kitaplik():
    global ZSTD_YOL
    aday = ["/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/libzstd.1.dylib",
            "/opt/resolve/libs/libzstd.so.1", r"C:\Program Files\Blackmagic Design\DaVinci Resolve\libzstd.dll",
            r"C:\Program Files\Blackmagic Design\DaVinci Resolve\zstd.dll"]
    for yol in aday:
        if os.path.exists(yol):
            try:
                z = _zstd_hazirla(ctypes.CDLL(yol))
                ZSTD_YOL = yol
                return z
            except (OSError, AttributeError):
                continue
    # Yedek (29 Aralık, Resolve 20 uyumu): Resolve'un kendi kitaplığı o sürümde bu yolda değilse sistemin zstd'si (aynı biçim). macOS'ta
    # /usr/lib/libzstd.1.dylib paylaşımlı önbellekte durur: dosya olarak görünmez ama CDLL açar, bu yüzden bu yollar varlık denetimi yapılmadan doğrudan denenir.
    for yol in ["/usr/lib/libzstd.1.dylib", "/opt/homebrew/lib/libzstd.dylib", "/usr/local/lib/libzstd.dylib", ctypes.util.find_library("zstd")]:
        if yol:
            try:
                z = _zstd_hazirla(ctypes.CDLL(yol))
                ZSTD_YOL = yol
                return z
            except (OSError, AttributeError):
                continue
    return None


_Z = _kitaplik()


def var():
    """Bu bilgisayarda .drx değerleri yazılabiliyor mu?"""
    return _Z is not None


def _ac(b):
    if b[:1] != b"\x81":
        raise ValueError("bilinmeyen .drx gövdesi")
    b = b[1:]
    n = _Z.ZSTD_getFrameContentSize(b, len(b))
    n = n if 0 < n < 1 << 28 else 1 << 24
    c = ctypes.create_string_buffer(n)
    r = _Z.ZSTD_decompress(c, n, b, len(b))
    if r > n:
        raise ValueError(".drx gövdesi açılamadı")
    return c.raw[:r]


def _kapa(b):
    n = _Z.ZSTD_compressBound(len(b))
    c = ctypes.create_string_buffer(n)
    r = _Z.ZSTD_compress(c, n, b, len(b), 3)
    if r > n:
        raise ValueError(".drx gövdesi sıkıştırılamadı")
    return b"\x81" + c.raw[:r]


# ------------------------------------------------------------------ protobuf

def _sayi_oku(b, i):
    r = s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 127) << s
        s += 7
        if c < 128:
            return r, i


def coz(b):
    """[(alan, tür, değer)]: tür 0 tam sayı, 1 ve 5 sabit 8/4 bayt, 2 bayt dizisi."""
    i, cikti = 0, []
    while i < len(b):
        k, i = _sayi_oku(b, i)
        f, w = k >> 3, k & 7
        if w == 0:
            v, i = _sayi_oku(b, i)
        elif w in (1, 5):
            n = 8 if w == 1 else 4
            v, i = b[i:i + n], i + n
        elif w == 2:
            n, i = _sayi_oku(b, i)
            v, i = b[i:i + n], i + n
        else:
            raise ValueError("bilinmeyen .drx alanı")
        if i > len(b):
            raise ValueError("eksik .drx alanı")
        cikti.append((f, w, v))
    return cikti


def _sayi(n):
    c = b""
    while True:
        a, n = n & 127, n >> 7
        c += bytes([a | (128 if n else 0)])
        if not n:
            return c


def I(f, n):
    return _sayi(f << 3) + _sayi(n)


def B(f, b):
    b = b.encode() if isinstance(b, str) else b
    return _sayi(f << 3 | 2) + _sayi(len(b)) + b


def F(f, x):
    return _sayi(f << 3 | 5) + struct.pack("<f", x)


def D(f, x):
    return _sayi(f << 3 | 1) + struct.pack("<d", x)


def yaz(alanlar):
    return b"".join(_sayi(f << 3 | w) + (_sayi(v) if w == 0 else v if w in (1, 5) else _sayi(len(v)) + v) for f, w, v in alanlar)


def _al(alanlar, f, yoksa=None):
    return next((v for a, _, v in alanlar if a == f), yoksa)


# ------------------------------------------------------------------ araç değerleri

def _bezier(n, dongu=False):
    """[(x, y, sol eğim, sağ eğim)] → tutamaklar h/3'te: Resolve'un bezier'i kübik Hermite'in aynısı olur."""
    if dongu:
        n = [(x + k, *d) for k in (-1, 0, 1) for x, *d in n if -0.4 <= x + k <= 1.4]
    cikti = [n[0][:2]]
    for (a, ya, _, ma), (b, yb, mb, _) in zip(n, n[1:]):
        h = (b - a) / 3
        cikti += [(a + h, ya + ma * h), (b - h, yb - mb * h), (b, yb)]
    return cikti


def _noktalar(n):
    return B(8, b"".join(B(1, (F(1, x) if x else b"") + (F(2, y) if y else b"")) for x, y in n))


def ozel_egri(n):
    """Custom Curves kanalı (0–1 → 0–1023)."""
    s = EGRI_OLCEK
    if s != 1:
        n = [(s * x, s * x + y - x, 1 + (a - 1) / s, 1 + (b - 1) / s) for x, y, a, b in n]
        x, y, _, m = n[-1]
        n.append((1.0, y + m * (1 - x), m, m))
    return _noktalar([(-1024.0, -1024.0)] + [(x * 1023, y * 1023) for x, y in _bezier(n)])


def _orta(n, birim, dongu):
    """Hue ve doygunluk eğrileri: 0.5 değişiklik yok. birim: y'nin çarpanı."""
    ilk, s = 0.5005 if birim == 1 else 1.0, 511 / 512  # bu eğrilerin tablosu 512 noktalı: x'in 511/512'sinden okunur
    return _noktalar([(s * x, min(1.0, max(0.0, y))) for x, y in _bezier([(x, ilk + birim * y, a * birim, b * birim) for x, y, a, b in n], dongu)])


def renk_degerleri(ad, N):
    """Motorun araç listesi (N) → bu node'un renk düzelticisine yazılacak değerler. Panelin bu node'da yönettiği ama N'de
    olmayan araçlar None'dır: silinir. N["lut"] varsa node'un LUT'una dokunulmaz (onu panel SetLUT ile koyar)."""
    d = {k: None for g in PANELIN[ad] if not (g == "lut" and N.get("lut")) for k in GRUP[g]}
    if N.get("egri"):
        e = [ozel_egri(v) for v in N["egri"]]
        d.update(zip(EGRI_RGB, e * 3 if len(e) == 1 else e))
        d[LUM_MIX] = F(1, 0.0)  # kanal eğrileri olduğu gibi işlesin
    if N.get("doy", 1.0) != 1.0:
        d[DOYGUNLUK] = F(1, N["doy"])
    for a, kimlik, birim, dongu in (("ton_ton", HUE_HUE, 1, True), ("ton_doy", HUE_SAT, -0.5, True),
                                    ("isik_doy", LUM_SAT, -0.5, False), ("doy_doy", SAT_SAT, -0.5, False)):
        if N.get(a):
            d[kimlik] = _orta(N[a], birim, dongu)
    if N.get("mikser"):
        d.update((k, F(1, v)) for k, v in zip(MIKSER, N["mikser"]))
    if N.get("kirp"):
        alt, ust = N["kirp"] if N["kirp"] is not True else (0.0, 1.0)
        # tam 0–1 varsayılan (kapalı) değerdir; aracın açılması için sınır yarım kod içeri alınır
        d.update(dict.fromkeys(KIRP_ALT, F(1, 0.5 + 2 * max(alt, 0.0003))))
        d.update(dict.fromkeys(KIRP_UST, F(1, 0.5 - 2 * (1 - min(ust, 0.9997)))))
    return d


def isaretle(ad, kod):
    """Node adının sonuna 16 bitlik görünmez işaret koyar."""
    return ad + "".join(GORUNMEZ[kod >> i & 1] for i in range(16))


def ayir(ad):
    """(görünen ad, işaret ya da None)"""
    gorunen = (ad or "").rstrip(GORUNMEZ)
    bit = (ad or "")[len(gorunen):]
    return gorunen, sum(GORUNMEZ.index(c) << i for i, c in enumerate(bit)) if len(bit) == 16 else None


def nr_degerleri(esik):
    """Motion Effects: 2 kare temporal NR; eşik 0 ise hiçbir şey."""
    return {0x0C400007: I(2, 2), 0x0C40000B: F(1, esik), 0x0C40000C: F(1, esik)} if esik > 0 else {}


def _param(k, v):
    return B(3, I(1, k) + B(2, v))


def _duzelticiyi_yaz(govde, tur, degerler):
    """Node'un araç listesindeki (alan 9) bir düzelticide verilen değerleri değiştirir (None: siler); yoksa düzelticiyi ekler."""
    alanlar, bulundu = coz(govde), False
    for i, (f, w, v) in enumerate(alanlar):
        if f != 1:
            continue
        d = coz(v)
        if _al(d, 1) != tur:
            continue
        bulundu = True
        yeni = []
        for a, b, c in d:
            if a == 6 and b == 2:
                ic = []
                for a2, b2, c2 in coz(c):
                    if a2 == 2:
                        p = [(x, y, z) for x, y, z in coz(c2) if x != 3 or _al(coz(z), 1) not in degerler]
                        c2 = yaz(p) + b"".join(_param(k, v_) for k, v_ in degerler.items() if v_ is not None)
                    ic.append((a2, b2, c2))
                c = yaz(ic)
            yeni.append((a, b, c))
        alanlar[i] = (f, w, yaz(yeni))
    dolu = {k: v for k, v in degerler.items() if v is not None}
    if not bulundu and dolu:
        ek = I(1, tur) + I(3, 1) + B(6, B(2, I(1, 1) + b"".join(_param(k, v) for k, v in dolu.items())))
        alanlar.insert(0, (1, 2, ek))
    return yaz(alanlar)


def _duzelticiyi_sil(govde, tur):
    return yaz([(f, w, v) for f, w, v in coz(govde) if f != 1 or _al(coz(v), 1) != tur])


def _fx(ad, degerler, kimlik, surum):
    """ResolveFX node alanları (alan 10). Yazılmayan parametreler Resolve'un varsayılanında kalır."""
    sar = lambda v: D(2, v) if isinstance(v, float) else I(3, int(v)) if isinstance(v, (bool, int)) else B(5, v)
    p = b"".join(B(5, B(1, k) + B(2, sar(v))) for k, v in [("resolvefxVersion", surum)] + sorted(degerler.items()))
    govde = I(1, 0x4F4659) + B(2, FX_KOK + ad) + B(3, "OfxImageEffectContextFilter") + I(4, 1) + p
    return [(FX_AD, B(5, FX_KOK + ad)), (FX_BAGLAM, B(5, f"OfxImageEffectContextFilter_c1a0de00-0000-4000-8000-00000000{kimlik:04d}_{kimlik}")),
            (FX_ACIK, I(4, 1)), (FX_DEGER, B(21, govde))]


def _fx_adi(alan10):
    """Node'daki ResolveFX'in kısa adı ya da None."""
    for f, _, v in coz(alan10):
        p = coz(v)
        if f == 1 and _al(p, 1) == FX_AD:
            return (_al(coz(_al(p, 2)), 5) or b"").decode().replace(FX_KOK, "")
    return None


def _fx_koy(alan10, fx):
    """Node'un ResolveFX'ini verilenle değiştirir; fx boşsa kaldırır."""
    kalan = [(f, w, v) for f, w, v in coz(alan10) if f != 1 or _al(coz(v), 1) not in (FX_AD, FX_BAGLAM, FX_ACIK, FX_DEGER)]
    return yaz(kalan) + b"".join(B(1, I(1, k) + B(2, v)) for k, v in fx)


def _fx_yaz(alan10, ad, deger):
    """Node'daki ResolveFX'in (alan 10) adı verilen ondalık parametresini değiştirir; yoksa ekler."""
    yeni = []
    for f, w, v in coz(alan10):
        p = coz(v)
        if f == 1 and _al(p, 1) == FX_DEGER:
            ic = coz(_al(p, 2))
            efekt = [x for x in coz(_al(ic, 21)) if x[0] != 5 or _al(coz(x[2]), 1) != ad.encode()]
            efekt.append((5, 2, B(1, ad) + B(2, D(2, float(deger)))))
            ic = [(a, b, yaz(efekt)) if a == 21 else (a, b, c) for a, b, c in ic]
            v = yaz([(a, b, yaz(ic)) if a == 2 else (a, b, c) for a, b, c in p])
        yeni.append((f, w, v))
    return yaz(yeni)


def glow(guc):
    return ("glow", {"threshold": 0.72, "spread": 0.35}, "1.6", guc)


def halation_egri(guc):
    """Parlak bölgeyi ısıtan RGB eğrileri: kırmızı 0.9'da +0.04, mavi −0.04, ikisi de güçle çarpılır (güç 0 → düz çizgi).
    Orta ton (0.6'ya kadar) ve ten değişmez."""
    g = min(1.0, max(0.0, guc))
    nokta = lambda d: [(0.0, 0.0, 1.0, 1.0), (0.6, 0.6, 1.0, 1.0), (0.9, 0.9 + d * g, 1.0, 1.0), (1.0, 1.0, 1.0, 1.0)]
    return (nokta(0.04), [(0.0, 0.0, 1.0, 1.0), (1.0, 1.0, 1.0, 1.0)], nokta(-0.04))


def halation_fx(guc=None):
    """Halation = geniş ve yüksek eşikli Glow (ölçülmüş 'glow' ResolveFX). Gücü node'un Key çıkışıdır (halation_araclari)."""
    # 15 Aralık gerçek Resolve ölçümü: 0.86/0.9'da yüz yanındaki parlak yüzey yüzü de hafif sisliyordu (klip 10 yüz içi +3.5 kod,
    # klip 12 yüz çevresi +2.2; 8 bit ölçek); 0.90/0.7'de lamba ve pencere halesinin ~%70'i kalır, yüz sisi yarıdan fazla azalır.
    ad, deger, surum, _ = glow(0.0)
    return _fx(ad, dict(deger, threshold=0.90, spread=0.7), 12, surum)


def halation_araclari(guc):
    """12 HALATION'ın renk düzelticisi: yalnız parlak bölgeyi sıcağa (kırmızı artı, mavi eksi) çeken RGB eğrileri ve 1–1022 yumuşak
    kırpma; Key çıkışı = güç (0–1). Orta ton ve ten eğrilerde değişmez."""
    N = {"kirp": (0.001, 0.999), "egri": halation_egri(guc)}
    a = _duzelticiyi_yaz(B(2, bytes([3, 4, 5, 6, 18])), DUZELTICI, renk_degerleri(HALATION, N))
    return _duzelticiyi_yaz(a, ANAHTAR, {KEY_CIKIS: F(1, min(1.0, max(0.0, guc)))})


def sis_param(guc):
    """Panel gücü 0–1 → efektin atmStrength'i. 0 = 0 (node zaten kapalı); >0 = SIS_ALT..SIS_UST doğrusal (ölçüm: 0,35 hafif, 0,5 orta, 0,65 güçlü, 0,8 ağır, 1,0 bembeyaz)."""
    g = min(1.0, max(0.0, float(guc)))
    return 0.0 if g <= 0 else round(SIS_ALT + (SIS_UST - SIS_ALT) * g, 3)


def sis_fx(guc):
    """13 SİS'in ResolveFX'i (Cinematic Haze). Yazılmayan parametreler Resolve'un varsayılanında kalır; güç atmStrength'tir (sis_param eşler). Resolve 21.1'de denendi."""
    return _fx(SIS_FX, {SIS_PARAM: sis_param(guc)}, 13, SIS_SURUM)


def gren_opaklik(guc):
    """Film Grain, node'un Key çıkışını dikkate almaz (21.1'de ölçüldü); güç efektin kendi Opacity ayarıdır. 0.25 → 0.6."""
    return round(min(1.0, max(0.0, guc)) ** 0.37, 3)


def gren(guc):
    return ("filmgrain", {"filmGrainPresets": "GRAIN_PRE_CUSTOM", "GrainStrength": 0.17, "GrainSize": 0.26, "softness": 0.22,
                          "saturation": 0.0, "Opacity": gren_opaklik(guc)}, "3.2", None)


# ------------------------------------------------------------------ Resolve sürümü uyumu (29 Aralık 2026)
# 85 Color Lab Resolve 21.1'de ölçülüp geliştirildi. 20.x'e inildiğinde .drx kayıtlarının (üçüncü taraf, gerçek 20.x ve 21.x dosyalarından
# sayıldı: 44 + 31 dosya) şu farkları var; bunlar burada karşılanır. Çalışan sürüm bilinmiyorsa ya da 21+ ise HİÇBİR şey değişmez.
#   1) Başlık: <!--DbAppVer="21.1.0.0017" DbPrjVer="17"-->. DbPrjVer: 19.x=14, 20.x=15, 21.x=17. 20'nin daha yeni bir kaydı kabul edeceği belli
#      değil; 20'de yazılan kayıt çalışan sürümün başlığını taşır.
#   2) Gövde: 21.x kayıtlarının ikisinde de (klip ve track gövdesi) 3. alanın içinde 15. alan (36 bayt, birim 3x3 matris) var; 20.x kayıtlarının
#      hiçbirinde yok. 21'e özgü bu alanlar (3/15, 3/23, düğümde 15) 20 için yazılmaz.
#   3) ResolveFX: Cinematic Haze 20.2 ile geldi (20.0 ve 20.1'de efekt yok); CST efektinin sürüm dizesi 20.1.1 kayıtlarında "1.3", 20.2.2'den sonra
#      "1.4": çalışan sürümün yazdığı dize yazılır.
# GERÇEK RESOLVE 20.x'TE DENENMEDİ: Resolve'suz taklit testle (testler/test_uyum20.py) ve gerçek kayıtlarla karşılaştırıldı.
HEDEF = [None]            # çalışan Resolve'un sürüm sayıları (büyük, küçük, yama, yapı); None = bilinmiyor ya da 21+ gibi davran
DB_SURUM = {19: 14, 20: 15}   # .drx başlığındaki DbPrjVer
YENI_ALANLAR = {3: (15, 23), 7: (15,)}   # 21'e özgü alanlar: {üst alan: (silinecek alt alanlar)} (gövdenin 1. alanının içinde)
DB_KABUL = [None]         # Resolve'un reddetmeden uyguladığı DbPrjVer (ilk başarıdan sonra); None = tablodaki
SIS_ILK = (20, 2)         # Cinematic Haze'in geldiği sürüm
CST_YENI = (20, 2)        # CST efektinin "1.4" olduğu ilk sürüm (öncesi "1.3")


def hedef_ayarla(surum):
    """resolve.GetVersion() sonucunu (liste ya da '20.0.0.49' dizesi) alır; anlaşılmazsa None. Dönen: kaydedilen sürüm sayıları ya da None."""
    try:
        if isinstance(surum, str):
            sayilar = [int(x) for x in re.findall(r"\d+", surum)[:4]]
        else:
            sayilar = [int(x) for x in list(surum)[:4]]
        HEDEF[0] = tuple(sayilar) if len(sayilar) >= 2 and sayilar[0] >= 1 else None
    except (TypeError, ValueError):
        HEDEF[0] = None
    return HEDEF[0]


def eski_mi():
    """Çalışan Resolve 21'den eski mi? (Bilinmiyorsa False: 21 gibi davranılır.)"""
    h = HEDEF[0]
    return bool(h) and h[0] < 21


def sis_destek():
    """Cinematic Haze (13 SİS) bu Resolve'da var mı? Bilinmiyorsa True."""
    h = HEDEF[0]
    return not h or tuple(h[:2]) >= SIS_ILK


def _cst_surum():
    h = HEDEF[0]
    return "1.3" if h and tuple(h[:2]) < CST_YENI else "1.4"


def _db(db=None):
    """Yazılacak başlığın DbPrjVer'i: verilmişse o, yoksa Resolve'un onayladığı (DB_KABUL), yoksa sürüm tablosundaki."""
    h = HEDEF[0]
    return db or DB_KABUL[0] or (DB_SURUM.get(h[0]) if h else None)


def _baslik(metin, db=None):
    h = HEDEF[0]
    if not h or h[0] >= 21 or h[0] not in DB_SURUM:
        return metin
    yeni = '<!--DbAppVer="%d.%d.%d.%04d" DbPrjVer="%d"-->' % (h[0], h[1], h[2] if len(h) > 2 else 0, h[3] if len(h) > 3 else 0, _db(db))
    return re.sub(r'<!--DbAppVer="[\d.]+" DbPrjVer="\d+"-->', lambda _: yeni, metin, count=1)


def _eskiye_cevir(ust):
    """Gövdenin üst alanlarından (1. alan = klip/track bilgisi) 21'e özgü alanları atar. Gerisi bayt bayt aynı kalır."""
    cikti = []
    for f, w, v in ust:
        if f == 1 and w == 2:
            ic = []
            for x, y, z in coz(v):
                if x in YENI_ALANLAR and y == 2:
                    z = yaz([(a, b, c) for a, b, c in coz(z) if a not in YENI_ALANLAR[x]])
                ic.append((x, y, z))
            v = yaz(ic)
        cikti.append((f, w, v))
    return cikti


def _metni_eskiye(metin, db=None):
    """Yazılacak .drx metnini çalışan Resolve 21'den eskiyse onun biçimine çevirir (başlık + iki gövde). Aksi halde metin aynen döner.
    Çevrilemeyen gövdeye dokunulmaz (kayıt Resolve'dan çıktığı gibi kalır)."""
    h = HEDEF[0]
    if not h or h[0] >= 21 or _Z is None:
        return metin

    def govde(m):
        try:
            ham = binascii.unhexlify(m.group(1))
            if ham[:1] != b"\x81":
                return m.group(0)
            return "<Body>" + _kapa(yaz(_eskiye_cevir(coz(_ac(ham))))).hex() + "</Body>"
        except (ValueError, IndexError, binascii.Error):
            return m.group(0)
    return _baslik(re.sub(r"<Body>([0-9a-fA-F]+)</Body>", govde, metin), db)


def uyumlu(yol, db=None):
    """ApplyGradeFromDRX'e verilecek yol: .drx ya da yanında .drx olan .png. Çalışan Resolve 21'den eskiyse ve dosya daha yeni bir Resolve'dan
    çıkmışsa (başlıktaki DbPrjVer büyük), uyumlu bir kopya üretip onun yolunu döndürür; başka her durumda yolu aynen döndürür. Hata olursa da aynen."""
    try:
        h = HEDEF[0]
        if not yol or not h or h[0] >= 21 or h[0] not in DB_SURUM or _Z is None:
            return yol
        kok, uz = os.path.splitext(yol)
        drx = kok + ".drx" if uz.lower() != ".drx" else yol
        if not os.path.isfile(drx):
            return yol
        with open(drx, encoding="utf-8") as fh:
            metin = fh.read()
        m = re.search(r'<!--DbAppVer="[\d.]+" DbPrjVer="(\d+)"-->', metin)
        if not m or int(m.group(1)) <= _db(db):
            return yol
        st = os.stat(drx)
        anahtar = hashlib.sha1(f"{os.path.abspath(drx)}|{st.st_mtime_ns}|{st.st_size}|{h[0]}|{_db(db)}".encode()).hexdigest()[:16]
        klasor = os.path.join(tempfile.gettempdir(), "85_color_lab_uyum", anahtar)
        os.makedirs(klasor, exist_ok=True)
        hedef = os.path.join(klasor, os.path.basename(drx))
        yeni = _metni_eskiye(metin, db)
        if yeni == metin:
            return yol
        with open(hedef, "w", encoding="utf-8") as fh:
            fh.write(yeni)
        if uz.lower() == ".png":
            import shutil
            shutil.copyfile(yol, os.path.join(klasor, os.path.basename(yol)))
            return os.path.join(klasor, os.path.basename(yol))
        return hedef
    except (OSError, ValueError, IndexError):
        return yol


def drx_uygula(g, yol, mod=0, gunluk=None):
    """g.ApplyGradeFromDRX(uyumlu(yol), mod). Resolve 20'nin beta ve ara derlemeleri başlıktaki DbPrjVer'i tablodan farklı isteyebilir ve
    uyumsuz kaydı reddeder (False döner). 21+ ve bilinmeyen sürümde tek çağrı (eskisi gibi); 21'den eskide ret gelirse sırayla bir ve iki
    basamak eski DbPrjVer, en son kaydın kendi hali denenir. Kabul edilen basamak DB_KABUL'a yazılır, sonraki yazımlar onunla yapılır."""
    h = HEDEF[0]
    ilk = uyumlu(yol)
    if g.ApplyGradeFromDRX(ilk, mod):
        return True
    if not h or h[0] >= 21 or h[0] not in DB_SURUM or _Z is None:
        return False
    taban = _db()
    for db in (taban - 1, taban - 2):
        yeni = uyumlu(yol, db)
        if yeni != ilk and g.ApplyGradeFromDRX(yeni, mod):
            DB_KABUL[0] = db
            if gunluk:
                gunluk(f"Resolve {'.'.join(str(x) for x in h[:4])}: .drx DbPrjVer {taban} yerine {db} ile kabul edildi, bundan sonra o kullanılacak.")
            return True
    if yol != ilk and g.ApplyGradeFromDRX(yol, mod):  # dönüştürülmemiş kayıt (Resolve başlığa değil gövdeye bakıyorsa)
        if gunluk:
            gunluk(f"Resolve {'.'.join(str(x) for x in h[:4])}: .drx yalnız dönüştürülmemiş haliyle kabul edildi.")
        return True
    return False


# ------------------------------------------------------------------ dosya

def _oku(yol):
    with open(yol, encoding="utf-8") as fh:
        metin = fh.read()
    m = re.search(r"<pClipFullVer>.*?<Body>([0-9a-fA-F]+)</Body>", metin, re.S)
    if not m:
        raise ValueError("dosyada klip rengi yok")
    return metin, m.start(1), m.end(1), coz(_ac(binascii.unhexlify(m.group(1))))


def _kaydet(metin, a, b, ust, yol):
    with open(yol, "w", encoding="utf-8") as fh:
        fh.write(_metni_eskiye(metin[:a] + _kapa(yaz(ust)).hex() + metin[b:]))  # 21+ ya da bilinmiyorsa metin aynen yazılır


def nodelar(yol):
    """{node sırası: ad}"""
    agac = coz(_al(_oku(yol)[3], 1))
    return {_al(n, 2): (_al(n, 6) or b"").decode() for n in (coz(v) for f, _, v in agac if f == 7)}


def agac_kur(temiz, hedef, nodlar=None):
    """Gerçek araçlı 11 node'luk ağacı nötr değerlerle sıfırdan üretir. `temiz`: kabuğu kullanılacak, Resolve'dan çıkmış
    herhangi bir .drx. Değerleri degistir() yazar."""
    metin, a, b, ust = _oku(temiz)
    metin2 = metin[b:]
    metin2 = re.sub(r"<Buffer>[0-9a-fA-F]*</Buffer>", "<Buffer></Buffer>", metin2)
    metin2 = re.sub(r"<(Clip|Track)Thumbnails>[0-9a-fA-F]*</\1Thumbnails>", r"<\1Thumbnails/>", metin2)
    eski = coz(_al(ust, 1))
    zaman = _al(coz(_al(eski, 7)), 12, 1)
    tum = tuple(nodlar) if nodlar else AGAC + (HALATION,)  # nodlar: çalışma tarzı profili (claude_renk_yontem); boşsa tam ağaç
    son = len(tum)
    dugum = []
    for no, ad in enumerate(tum, 1):
        araclar = B(2, bytes([3, 4, 5, 6, 18]))
        fx = []
        if ad == HALATION:
            fx = halation_fx()
            araclar = halation_araclari(0.5)
        if ad in (AGAC[8], AGAC[9]):
            fx_ad, deger, surum, guc = glow(0.0) if ad == AGAC[8] else gren(0.0)
            fx = _fx(fx_ad, deger, no, surum)
            if guc is not None:
                araclar = _duzelticiyi_yaz(araclar, ANAHTAR, {KEY_CIKIS: F(1, guc)})
        x, y = (190 + 328 * ((no - 1) % 6), 180 + 232 * ((no - 1) // 6))
        dugum.append((7, 2, I(1, no) + I(2, no) + I(4, x) + I(5, y) + B(6, ad) + I(7, 1) + I(8, 44) + B(9, araclar)
                      + B(10, _fx_koy(B(1, I(1, 0xC0000001) + B(2, I(2, 2))), fx)) + I(12, zaman)))
    baglar = [(8, 2, I(1, i) + I(3, i + 1) + I(5, 64) + I(6, 64) + I(7, i)) for i in range(1, son)]
    giris = (9, 2, I(1, 101) + I(2, 80) + B(3, I(1, 101) + I(2, 64) + I(3, 101) + I(4, 1)))
    cikis = (10, 2, I(1, 102) + I(2, 64) + B(3, I(1, 110) + I(2, 64) + I(3, 102) + I(4, son)))
    yeni = [x for x in eski if x[0] < 7] + dugum + baglar + [giris, cikis] + [x for x in eski if x[0] > 10]
    ust = [(f, w, yaz(yeni)) if f == 1 else (f, w, v) for f, w, v in ust]
    _kaydet(metin[:b] + metin2, a, b, ust, hedef)


def degistir(kaynak, hedef, degerler):
    """Klibin şu anki renginin .drx'inde yalnız verilen node'ların panel araçlarını değiştirir. Gerisi (elle eklenen pencereler,
    wheels, 02/03'ün CDL'i, ek node'lar) aynen kalır. degerler: {node adı: {
      "arac": motorun araç listesi (CST, eğriler, Hue eğrileri, RGB Mixer, Soft Clip); node'un LUT'unu kaldırır,
      "nr": Noise Reduction eşiği, "guc": Glow ya da Gren gücü, "isaret": node adının görünmez işareti}}.
    Döndürdüğü: efekt yeri kullanıcının kendi efektiyle dolu olduğu için CST'si yazılamayan node'lar."""
    metin, a, b, ust = _oku(kaynak)
    dolu = []

    def node(v):
        n = coz(v)
        ad = ayir((_al(n, 6) or b"").decode())[0]
        d = degerler.get(ad)
        if d is None:
            return v
        arac, fx, etiket = _al(n, 9) or b"", _al(n, 10) or b"", _al(n, 6)
        if "arac" in d:
            N, eski = d["arac"], _fx_adi(fx)
            if eski in (None, CST):
                fx = _fx_koy(fx, _fx(CST, N["cst"], _al(n, 2), _cst_surum()) if N.get("cst") else [])
            elif N.get("cst"):
                dolu.append(ad)
                N = {}
            arac = _duzelticiyi_yaz(arac, DUZELTICI, renk_degerleri(ad, N))
        if "nr" in d:
            arac = _duzelticiyi_yaz(arac, NR, nr_degerleri(d["nr"])) if d["nr"] > 0 else _duzelticiyi_sil(arac, NR)
        if "guc" in d and ad == HALATION:
            fx = _fx_koy(fx, halation_fx())  # Film Look Creator'lı ya da eski eşikli node da güncel Glow ayarını alır
            arac = _duzelticiyi_yaz(arac, DUZELTICI, renk_degerleri(HALATION, {"kirp": (0.001, 0.999), "egri": halation_egri(d["guc"])}))
            arac = _duzelticiyi_yaz(arac, ANAHTAR, {KEY_CIKIS: F(1, min(1.0, max(0.0, d["guc"])))})
        elif "guc" in d and ad == SIS:
            fx = _fx_yaz(fx, SIS_PARAM, sis_param(d["guc"]))  # Cinematic Haze'in gücü efektin kendi ayarı (Key çıkışı değil)
        elif "guc" in d and ad == AGAC[8]:
            arac = _duzelticiyi_yaz(arac, ANAHTAR, {KEY_CIKIS: F(1, d["guc"])})
        elif "guc" in d:
            fx = _fx_yaz(fx, "Opacity", gren_opaklik(d["guc"]))
        if "isaret" in d:
            etiket = isaretle(ad, d["isaret"]).encode()
        yeni = {6: etiket, 9: arac, 10: fx}
        n = [(x, y, yeni.pop(x)) if x in yeni else (x, y, z) for x, y, z in n]
        return yaz(n + [(x, 2, z) for x, z in yeni.items() if z])

    ust = [(f, w, yaz([(x, y, node(z)) if x == 7 else (x, y, z) for x, y, z in coz(v)])) if f == 1 else (f, w, v) for f, w, v in ust]
    _kaydet(metin, a, b, ust, hedef)
    return dolu


# ------------------------------------------------------------------ parçalı dal (11'den sonra)

DAL = ("12 ÖZNE", "13 ARKA PLAN", "14 BİRLEŞTİR")
LAYER_MIXER = 90   # bilinmeyen node türü kodu Resolve'u çökertir (14 Aralık): yalnız 44 ve 90 yazılır
QUALIFIER, DAIRE = 2, 4
_TON_KAYMA = 0.306                  # Qualifier'ın ton sıfırı: HSV tonu + 0.306
_DOY_K = (0.2156, 0.2015, 0.1916, 0.1843, 0.1819, 0.1819, 0.1843)  # HSV tonu 0, .02 … .12: (max − min) → Qualifier doygunluğu


def daire(x, y, rx, ry, yumusak, ters=False):
    """Circle Power Window. x, y: kare ortasından piksel (sağ ve yukarı artı). Maske kenardan ±0.88·yumusak içinde erir."""
    d = {0x88500008: I(2, 2), 0x08500001: F(1, 0.0), 0x08500004: F(1, 0.5 * math.log2(max(ry, 1.0) / max(rx, 1.0))),
         0x08500005: F(1, float(yumusak)), 0x08500006: F(1, 1.0), 0x0850000B: F(1, float(x)), 0x0850000C: F(1, float(y)),
         0x8850000D: F(1, float(rx)), 0x8850000E: F(1, 0.0), 0x8850000F: F(1, 0.0)}
    if ters:
        d[0x88500009] = I(2, 2)
    return d


# Circle penceresinin gerçek Resolve'daki ölçüsü (23 Aralık 2026, parcali_veri2): boyut alanı elipsin BÜKÜLMEMİŞ (küçük) eksenidir.
# Dik elipste (ry>rx) yatay yarıçap = boyut, dikey = boyut·k(oran); yatay elipste (rx>ry) dikey = boyut, yatay = boyut·k(oran). k kodlanan orana (q) göre
# ölçüldü (_K_TAB). Geçişin yarı-ağırlık noktası ayrıca yumuşaklığın ~%26'sı kadar içeri kayar. daire_kalibre yarı-ağırlık yarıçaplarını (hx, hy) alır,
# kodlanacak boyutu ve oranı bunlardan bulur; yumuşaklık ölçülen aralıkta (en çok büyük yarıçap) tutulur.
_K_TAB = ((1.0, 1.0), (1.4286, 1.326), (1.75, 1.60), (2.5, 2.567))  # (kodlanan oran q, ölçülen eksen oranı k)
_K_KAYMA = 0.26
K_EKSEN_EN_COK = _K_TAB[-1][1]


def _k_ters(r):
    """Ölçülen eksen oranı r için kodlanacak oran q (k(q) = r); ölçülen aralığın dışı kırpılır."""
    r = min(max(r, 1.0), K_EKSEN_EN_COK)
    for (q0, k0), (q1, k1) in zip(_K_TAB, _K_TAB[1:]):
        if r <= k1:
            return q0 + (q1 - q0) * (r - k0) / (k1 - k0)
    return _K_TAB[-1][0]


def kalibre_kodu(hx, hy, yumusak):
    """(rx, ry, yumusak): daire()'ye verilecek değerler; Resolve'da yarı-ağırlık yarıçapları hx, hy olan pencere çıkar."""
    yumusak = min(float(yumusak), max(hx, hy))
    Rx, Ry = hx + _K_KAYMA * yumusak, hy + _K_KAYMA * yumusak
    if Ry >= Rx:
        return Rx, Rx * _k_ters(Ry / Rx), yumusak
    return Ry, Ry / _k_ters(Rx / Ry), yumusak


def daire_kalibre(x, y, hx, hy, yumusak, ters=False):
    """Circle Power Window; hx, hy yarı-ağırlık yarıçapı (piksel), yumusak geçiş genişliği. Ölçülen Resolve davranışına göre kodlanır."""
    rx, ry, yumusak = kalibre_kodu(hx, hy, yumusak)
    return daire(x, y, rx, ry, yumusak, ters)


def ten_secici(ton, genis, yumusak, doy, isik):
    """HSL Qualifier. ton: HSV tonu (0–1), genis ve yumusak aynı ölçekte; doy: (alt, üst) max−min; isik: (alt, üst) luma 0–1."""
    i = min(5.999, max(0.0, (ton if ton < 0.5 else 0.0) / 0.02))
    k = _DOY_K[int(i)] + (_DOY_K[int(i) + 1] - _DOY_K[int(i)]) * (i - int(i))
    d = {0x0830000E: (ton + _TON_KAYMA) % 1.0, 0x0830000F: genis, 0x08300010: 0.5, 0x08300011: yumusak, 0x08300012: min(1.0, doy[1] * k),
         0x08300013: doy[0] * k, 0x08300014: 0.02, 0x08300015: 0.015, 0x08300016: 0.5 + isik[1] / 4, 0x08300017: 0.5 + isik[0] / 4,
         0x08300018: 0.025, 0x08300019: 0.025, 0x08300025: genis, 0x08300026: yumusak}
    d = {a: F(1, v) for a, v in d.items()}
    d[0x88300001] = I(2, 0)  # açık
    return d


def _dal_sok(ag):
    """Ağaçtan panelin parçalı dalını çıkarır: birleştiriciden beslenenler 11'e (ya da dalın bağlı olduğu node'a) döner."""
    N = {_al(coz(v), 1): coz(v) for f, _, v in ag if f == 7}
    ad = lambda n: ayir((_al(n, 6) or b"").decode())[0]
    mik = next((k for k, n in N.items() if ad(n) == DAL[2] and _al(n, 8) == LAYER_MIXER), None)
    if mik is None:
        return ag
    bag = [(_al(b, 1), _al(b, 3), _al(b, 4, 0)) for b in (coz(v) for f, _, v in ag if f == 8)]
    taban = next((a for a, h, g_ in bag if h == mik and g_ == 0), None)
    if taban is None:
        raise ValueError("parçalı dal tanınmadı")
    ust = lambda k: {k}.union(*[ust(a) for a, h, _ in bag if h == k])
    sil = ust(mik) - ust(taban)
    cikti, no = [], 0
    for f, w, v in ag:
        a = coz(v) if f in (7, 8, 10) else None
        if f == 7:
            if _al(a, 1) in sil:
                continue
            no += 1
            v = yaz([(x, y, no if x == 2 else z) for x, y, z in a])
        elif f == 8:
            if _al(a, 3) in sil:
                continue
            v = yaz([(x, y, taban if x == 1 and z == mik else z) for x, y, z in a])
        elif f == 10:
            v = yaz([(x, y, yaz([(p, q, taban if p == 4 and r == mik else r) for p, q, r in coz(z)]) if x == 3 else z) for x, y, z in a])
        cikti.append((f, w, v))
    return cikti


def dal_yaz(kaynak, hedef, dal):
    """Ağacın sonuna parçalı dalı ekler (dal None ise kaldırır): taban → 12 ÖZNE ve 13 ARKA PLAN → 14 Layer Mixer.
    dal: {"ozne": düzelticiler, "arka": düzelticiler}, düzeltici = {tür: {kimlik: değer}}. Öbür node'lara dokunulmaz."""
    metin, a, b, ust = _oku(kaynak)
    ag = _dal_sok(coz(_al(ust, 1)))
    if dal:
        D = [coz(v) for f, _, v in ag if f == 7]
        cikis = next(coz(v) for f, _, v in ag if f == 10)
        taban = _al(coz(_al(cikis, 3)), 4)
        son = next(n for n in D if _al(n, 1) == taban)
        x, y, zaman = _al(son, 4, 0), _al(son, 5, 0), _al(son, 12, 1)
        kim = max([_al(n, 1) for n in D] + [_al(cikis, 1, 0), *[_al(coz(v), 1, 0) for f, _, v in ag if f == 9]]) + 1
        dugum = []
        for i, (ad, duz) in enumerate(((DAL[0], dal["ozne"]), (DAL[1], dal["arka"]), (DAL[2], None))):
            arac = B(2, bytes([3, 4, 5, 6, 18])) if duz is not None else b""
            for tur, deg in sorted((duz or {}).items(), reverse=True):
                arac = _duzelticiyi_yaz(arac, tur, deg)
            dugum.append((7, 2, I(1, kim + i) + I(2, len(D) + 1 + i) + I(4, x + (328, 328, 656)[i]) + I(5, y + (0, 232, 116)[i]) + B(6, ad)
                          + I(7, 1) + I(8, 44 if duz is not None else LAYER_MIXER) + B(9, arac) + B(10, B(1, I(1, 0xC0000001) + B(2, I(2, 2))))
                          + I(12, zaman)))
        bk = max([_al(coz(v), 7, 0) for f, _, v in ag if f == 8] + [0]) + 1
        bag = [(8, 2, I(1, s) + I(3, h) + (I(4, g_) if g_ else b"") + I(5, 64) + I(6, 64) + I(7, bk + i)) for i, (s, h, g_) in enumerate(
            ((taban, kim + 2, 0), (taban, kim, 0), (kim, kim + 2, 1), (taban, kim + 1, 0), (kim + 1, kim + 2, 2)))]
        cikis = yaz([(p, q, yaz([(r, s, kim + 2 if r == 4 else t) for r, s, t in coz(z)]) if p == 3 else z) for p, q, z in cikis])
        ag = ([z for z in ag if z[0] <= 7] + dugum + [z for z in ag if z[0] == 8] + bag
              + [(f, w, cikis) if f == 10 else (f, w, v) for f, w, v in ag if f > 8])
    _kaydet(metin, a, b, [(f, w, yaz(ag)) if f == 1 else (f, w, v) for f, w, v in ust], hedef)


def halation_var(yol):
    """Ağaçta 12 HALATION node'u var mı?"""
    return HALATION in {ayir(ad)[0] for ad in nodelar(yol).values()}


def halation_ekle(kaynak, hedef, guc=0.5):
    """Eski bir ağaca (halation'sız) 12 HALATION'ı çıkışın hemen önüne ekler; öbür node'lara dokunulmaz. Zaten varsa hiçbir şey yapmaz.
    Node açık gelir: çağıran SetNodeEnabled ile kapatır."""
    metin, a, b, ust = _oku(kaynak)
    ag = coz(_al(ust, 1))
    D = [coz(v) for f, _, v in ag if f == 7]
    if any(ayir((_al(n, 6) or b"").decode())[0] == HALATION for n in D):
        return False
    cikis = next(coz(v) for f, _, v in ag if f == 10)
    taban = _al(coz(_al(cikis, 3)), 4)
    son = next(n for n in D if _al(n, 1) == taban)
    kim = max([_al(n, 1) for n in D] + [_al(cikis, 1, 0), *[_al(coz(v), 1, 0) for f, _, v in ag if f == 9]]) + 1
    arac = halation_araclari(guc)
    dugum = (7, 2, I(1, kim) + I(2, len(D) + 1) + I(4, _al(son, 4, 0) + 328) + I(5, _al(son, 5, 0)) + B(6, HALATION) + I(7, 1) + I(8, 44)
             + B(9, arac) + B(10, _fx_koy(B(1, I(1, 0xC0000001) + B(2, I(2, 2))), halation_fx(guc))) + I(12, _al(son, 12, 1)))
    bk = max([_al(coz(v), 7, 0) for f, _, v in ag if f == 8] + [0]) + 1
    bag = (8, 2, I(1, taban) + I(3, kim) + I(5, 64) + I(6, 64) + I(7, bk))
    cikis = yaz([(p, q, yaz([(r, s, kim if r == 4 else t) for r, s, t in coz(z)]) if p == 3 else z) for p, q, z in cikis])
    ag = ([z for z in ag if z[0] <= 7] + [dugum] + [z for z in ag if z[0] == 8] + [bag]
          + [(f, w, cikis) if f == 10 else (f, w, v) for f, w, v in ag if f > 8])
    _kaydet(metin, a, b, [(f, w, yaz(ag)) if f == 1 else (f, w, v) for f, w, v in ust], hedef)
    return True


def sis_var(yol):
    """Ağaçta 13 SİS node'u var mı?"""
    return SIS in {ayir(ad)[0] for ad in nodelar(yol).values()}


def sis_ekle(kaynak, hedef, guc=0.5):
    """Ağacın çıkışının hemen önüne 13 SİS'i (Cinematic Haze) ekler; öbür node'lara dokunulmaz. Zaten varsa hiçbir şey yapmaz. Yalnız Sis ilk
    açıldığında çağrılır: sis hiç kullanılmayan klibin ağacında bu node yoktur. Node açık gelir: çağıran SetNodeEnabled ile durumunu ayarlar."""
    if not sis_destek():
        return False  # Cinematic Haze 20.2 ile geldi; eski Resolve'da efekt yok, node eklenmez
    metin, a, b, ust = _oku(kaynak)
    ag = coz(_al(ust, 1))
    D = [coz(v) for f, _, v in ag if f == 7]
    if any(ayir((_al(n, 6) or b"").decode())[0] == SIS for n in D):
        return False
    cikis = next(coz(v) for f, _, v in ag if f == 10)
    taban = _al(coz(_al(cikis, 3)), 4)
    son = next(n for n in D if _al(n, 1) == taban)
    kim = max([_al(n, 1) for n in D] + [_al(cikis, 1, 0), *[_al(coz(v), 1, 0) for f, _, v in ag if f == 9]]) + 1
    dugum = (7, 2, I(1, kim) + I(2, len(D) + 1) + I(4, _al(son, 4, 0) + 328) + I(5, _al(son, 5, 0)) + B(6, SIS) + I(7, 1) + I(8, 44)
             + B(9, B(2, bytes([3, 4, 5, 6, 18]))) + B(10, _fx_koy(B(1, I(1, 0xC0000001) + B(2, I(2, 2))), sis_fx(guc))) + I(12, _al(son, 12, 1)))
    bk = max([_al(coz(v), 7, 0) for f, _, v in ag if f == 8] + [0]) + 1
    bag = (8, 2, I(1, taban) + I(3, kim) + I(5, 64) + I(6, 64) + I(7, bk))
    cikis = yaz([(p, q, yaz([(r, s, kim if r == 4 else t) for r, s, t in coz(z)]) if p == 3 else z) for p, q, z in cikis])
    ag = ([z for z in ag if z[0] <= 7] + [dugum] + [z for z in ag if z[0] == 8] + [bag]
          + [(f, w, cikis) if f == 10 else (f, w, v) for f, w, v in ag if f > 8])
    _kaydet(metin, a, b, [(f, w, yaz(ag)) if f == 1 else (f, w, v) for f, w, v in ust], hedef)
    return True


if __name__ == "__main__":
    for ad_ in sys.argv[1:]:
        print(ad_, nodelar(ad_))
