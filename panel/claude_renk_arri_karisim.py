"""Kişinin KENDİ bilgisayarındaki ARRI Blockbuster Rec.709 LUT'larından look pişirir.
Pakette hiçbir LUT dosyası ya da LUT verisi yoktur: yalnızca bu hesap ve (isteğe bağlı) ~/Library/Application Support/85 Color Lab/
ARRI_tarifleri.json vardır. Tarif dosyası kişinin kendi katmanındadır (güncelleme ezmez, pakete girmez); içinde yalnız
"hangi numaralı LUT, ne kadar güçle" yazar. Dosya ya da LUT'lar yoksa hiçbir şey olmaz, panel eski yoluna döner.

Hesap (look_seti/look_lib.py ile aynı, numpy yerine saf Python: Resolve'un Python'unda numpy yok):
  zincir: x = x + güç·(LUT(x) − x), adım adım, sonda 0–1'e kırp   (LUT trilinear, [b][g][r], r en hızlı)
  isteğe bağlı boya: Lab a*/b* ile gölge/orta/ışık tonlaması (renk yönleri)
  temizle: gölgeye istenmeden teal katmaz (golge_teal ile kısılır), teni 123° çizgisinde tutar
Rec.709 gamma 2.4 girişe göre yapılmış look'tur; çıkış 33³ .cube."""
import hashlib
import json
import math
import os
import re

SURUM = 1  # hesap değişirse artır: eski pişmiş dosya kullanılmasın
TARIF_DOSYASI = "ARRI_tarifleri.json"
PISEN = "ARRI_karisim"  # kit içinde pişmiş look'lar (Resolve'a verilmez, yalnız panel okur)
ADIM_SAYISI = 33
_AD = re.compile(r"blockbuster\s*0*(\d+)\.cube$", re.I)
_TARIF = {"mtime": None, "veri": None}
_BUL = {}  # taranan klasörler → {numara: [yol]}
_MAT = ((.4124, .3576, .1805), (.2126, .7152, .0722), (.0193, .1192, .9505))


def _ters(m):
    (a, b, c), (d, e, f), (g, h, i) = m
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    return ((e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det), \
           ((f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det), \
           ((d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det)


_MAT_TERS = _ters(_MAT)


# ------------------------------------------------------------------ tarif dosyası
def tarif_dosyasi(kit):
    return os.path.join(kit, TARIF_DOSYASI)


def tarifler(kit):
    """ARRI_tarifleri.json (yoksa boş sözlük). Dosya değişirse yeniden okunur."""
    yol = tarif_dosyasi(kit)
    try:
        mt = os.path.getmtime(yol)
    except OSError:
        _TARIF.update(mtime=None, veri={})
        return {}
    if _TARIF["mtime"] != mt:
        try:
            with open(yol, encoding="utf-8") as fh:
                v = json.load(fh)
            _TARIF["veri"] = v if isinstance(v, dict) else {}
        except (OSError, ValueError):
            _TARIF["veri"] = {}
        _TARIF["mtime"] = mt
    return _TARIF["veri"]


def tarif(kit, ad):
    """Bir look'un tarifi ({'adim': [[no, güç], ...], 'ten': .., 'golge_teal': .., 'renk': ..}) ya da None."""
    t = (tarifler(kit).get("looklar") or {}).get(ad)
    if not isinstance(t, dict) or not t.get("adim"):
        return None
    try:
        for no, s in t["adim"]:
            int(no), float(s)
    except (TypeError, ValueError):
        return None
    return t


def varsayilan(kit):
    """Tarif dosyasının önerdiği başlangıç ayarları ({'stil': id, 'guc': 1.2}); yoksa boş sözlük."""
    v = tarifler(kit).get("varsayilan")
    return v if isinstance(v, dict) else {}


# ------------------------------------------------------------------ ARRI dosyalarını bul
def kokler(lut_koku, kit):
    """ARRI LUT'larının aranacağı klasörler (alt klasörler dahil)."""
    r = [lut_koku, os.path.join(kit, "ARRI_LUT")]
    r.append(os.path.expanduser("~/Library/Application Support/Blackmagic Design/DaVinci Resolve/LUT"))
    out = []
    for k in r:
        if k and os.path.isdir(k) and k not in out:
            out.append(k)
    return out


def ara(klasorler, derinlik=6):
    """{numara: [yol, ...]} (en iyi aday başta). 'Blockbuster NN.cube' adlı dosyalar; 709 ve 'Arri' geçen yol öne alınır;
    panelin kendi ürettiği klasörler (Claude, ARRI_karisim) atlanır."""
    bulunan = {}
    for kok in klasorler:
        taban = kok.rstrip(os.sep).count(os.sep)
        for d, alt, dosyalar in os.walk(kok):
            if d.count(os.sep) - taban >= derinlik:
                alt[:] = []
            alt[:] = [a for a in alt if a not in ("Claude", PISEN)]
            for f in dosyalar:
                m = _AD.search(f)
                if m:
                    yol = os.path.join(d, f)
                    u = yol.lower()
                    puan = (2 if "709" in u else 0) + (1 if "arri" in u else 0) + (1 if "standard" in u else 0)
                    bulunan.setdefault(int(m.group(1)), []).append((-puan, len(yol), yol))
    return {n: [y for _, _, y in sorted(v)] for n, v in bulunan.items()}


# ------------------------------------------------------------------ renk hesabı (look_lib.py'nin saf Python karşılığı)
def _c01(v):
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def _ss(a, b, x):
    t = _c01((x - a) / (b - a))
    return t * t * (3 - 2 * t)


def _luma(r, g, b):
    return .2126 * r + .7152 * g + .0722 * b


def _ycc(r, g, b):
    y = _luma(r, g, b)
    return y, (b - y) / 1.8556, (r - y) / 1.5748


def _rgb(y, cb, cr):
    r, b = y + 1.5748 * cr, y + 1.8556 * cb
    return r, (y - .2126 * r - .0722 * b) / .7152, b


def _koruma(r, g, b):
    """Ten çizgisine (123°) yakın orta tonlar: 1'e yakın = korunacak."""
    y, cb, cr = _ycc(r, g, b)
    c = math.hypot(cb, cr)
    d = abs((math.degrees(math.atan2(cr, cb)) % 360 - 123 + 180) % 360 - 180)
    return (1 - _ss(12, 30, d)) * _ss(.02, .05, c) * (1 - _ss(.25, .35, c)) * _ss(.08, .2, y) * (1 - _ss(.85, .97, y))


def _temizle(i, o, golge_teal=0.0, ten=0.85):
    y0, b0, r0 = _ycc(*i)
    y, b1, r1 = _ycc(*o)
    c0 = math.hypot(b0, r0)
    w = (1 - _ss(.35, .7, y)) * (1 - _ss(.05, .15, c0)) * (1 - golge_teal)
    b1 -= w * max(0.0, b1 - b0)
    r1 -= w * min(0.0, r1 - r0)
    m = ten * _koruma(*i)
    k = min(1.25 * c0, max(.75 * c0, math.hypot(b1, r1))) / max(c0, 1e-9)
    return _rgb(y, b1 + m * (b0 * k - b1), r1 + m * (r0 * k - r1))


def _lab(r, g, b):
    lin = [_c01(v) ** 2.4 for v in (r, g, b)]
    xyz = [sum(m_ * v for m_, v in zip(satir, lin)) for satir in _MAT]
    xn = (xyz[0] / .9505, xyz[1], xyz[2] / 1.089)
    f = [x ** (1 / 3) if x > .008856 else 7.787 * x + 16 / 116 for x in xn]
    return 116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])


def _lab2rgb(L, a, b):
    fy = (L + 16) / 116
    fx, fz = fy + a / 500, fy - b / 200
    g = lambda f: f ** 3 if f ** 3 > .008856 else (f - 16 / 116) / 7.787
    xyz = (g(fx) * .9505, g(fy), g(fz) * 1.089)
    lin = [_c01(sum(m_ * v for m_, v in zip(satir, xyz))) for satir in _MAT_TERS]
    return tuple(v ** (1 / 2.4) for v in lin)


def _boya(o, renk):
    """Gölge/orta/ışık tonlaması: renk = {'g': (a,b), 'o': (a,b), 'i': (a,b)} Lab a*/b* kaydırması; parlaklık değişmez."""
    L, a, b = _lab(*o)
    wg = 1 - _ss(12, 45, L)
    wi = _ss(50, 85, L)
    wo = _c01(1 - wg - wi)
    for w, k in ((wg, "g"), (wo, "o"), (wi, "i")):
        da, db = renk.get(k) or (0, 0)
        a += w * da
        b += w * db
    return _lab2rgb(L, a, b)


def look_fn(adim, fnler, ten=None, golge_teal=0.0, renk=None):
    """f(r,g,b) → (r,g,b). adim: [(numara, güç), ...]; fnler: {numara: LUT fonksiyonu}.
    ten None ise yalnız zincir (panelin kendi look_temizle'si sonradan eklenir: Divriği gibi saf karışımlar);
    ten verilirse boya + temizle de uygulanır (85 Look Seti)."""
    adim = [(int(n), float(s)) for n, s in adim]
    renk = {k: tuple(v) for k, v in (renk or {}).items()} or None

    def f(r, g, b):
        x = (r, g, b)
        for n, s in adim:
            o = fnler[n](*x)
            x = (x[0] + s * (o[0] - x[0]), x[1] + s * (o[1] - x[1]), x[2] + s * (o[2] - x[2]))
        o = tuple(_c01(v) for v in x)
        if ten is None:
            return o
        if renk:
            o = _boya(o, renk)
        o = _temizle((r, g, b), o, golge_teal, ten)
        return tuple(_c01(v) for v in o)
    return f


# ------------------------------------------------------------------ pişir
def _kod(t, yollar):
    ozet = [SURUM, ADIM_SAYISI, t.get("adim"), t.get("ten"), t.get("golge_teal", 0.0), t.get("renk")]
    for y in yollar:
        try:
            ozet.append([os.path.basename(y), os.path.getsize(y)])
        except OSError:
            ozet.append([y, 0])
    return hashlib.md5(json.dumps(ozet, sort_keys=True, default=str).encode()).hexdigest()[:10]


def temiz_ad(ad):
    return re.sub(r"[^0-9A-Za-zÇĞİÖŞÜçğıöşü _.-]+", "_", ad).strip() or "look"


def pisir(kit, ad, lut_koku, motor, log=None):
    """Bir look'u kişinin kendi ARRI LUT'larından pişirir.
    Döner: (cube yolu, saf_karisim_mi, mesaj). Tarif ya da LUT'lar yoksa yol None, mesaj nedenini söyler.
    motor: claude_renk_motor (cube_fn ve yaz_3d buradan: bu modül motoru içe aktarmaz)."""
    t = tarif(kit, ad)
    if t is None:
        return None, False, ""
    gerekli = sorted({int(n) for n, _ in t["adim"]})
    kl = tuple(kokler(lut_koku, kit))
    bul = _BUL.get(kl)
    if bul is None or any(not os.path.exists(y[0]) for y in bul.values()):  # klasör taranır; kayıt, dosya silinmedikçe kullanılır
        bul = _BUL[kl] = ara(kl)
    eksik = [n for n in gerekli if n not in bul]
    if eksik:
        return None, False, f"ARRI Blockbuster {', '.join('%02d' % n for n in eksik)} bu bilgisayarda bulunamadı (aranan: {', '.join(kokler(lut_koku, kit)) or 'LUT klasörü yok'}) → panelin araç tarifi kullanıldı"
    fnler, yollar = {}, []
    for n in gerekli:
        for y in bul[n]:
            try:
                boyut, veri = motor.cube_oku(y)
                if boyut < 2 or len(veri) != boyut ** 3:  # eksik ya da bozuk dosya: sonradan IndexError olmasın
                    continue
                fnler[n] = motor.cube_fn(y)
                yollar.append(y)
                break
            except (OSError, ValueError, ZeroDivisionError, IndexError):
                continue
        else:
            return None, False, f"ARRI Blockbuster {n:02d} okunamadı ({bul[n][0]}) → panelin araç tarifi kullanıldı"
    saf = t.get("ten") is None
    hedef = os.path.join(kit, PISEN, f"{temiz_ad(ad)}_{_kod(t, yollar)}.cube")
    kullanilan = ", ".join(f"{n:02d}=%{round(s * 100)}" for n, s in t["adim"])
    if os.path.exists(hedef):
        return hedef, saf, f"ARRI karışımı hazır ({kullanilan}; kendi LUT'ların: {os.path.dirname(yollar[0])})"
    f = look_fn(t["adim"], fnler, None if saf else float(t["ten"]), float(t.get("golge_teal") or 0.0), t.get("renk"))
    gec = hedef + ".yaziliyor"
    os.makedirs(os.path.dirname(hedef), exist_ok=True)
    motor.yaz_3d(gec, f, ADIM_SAYISI, ad)
    os.replace(gec, hedef)
    return hedef, saf, f"ARRI karışımı pişirildi ({kullanilan}; kendi LUT'ların: {os.path.dirname(yollar[0])})"
