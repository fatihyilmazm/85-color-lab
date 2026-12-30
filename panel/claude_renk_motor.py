"""claude_renk_motor — Claude Renk panelinin saf Python motoru (numpy gerekmez; Resolve'un Python'unda çalışır).

Skill'deki node motorunun ve Claude_Stil.dctl'in birebir aynısı: aynı stil tablosu, aynı kaydırıcılar.
Node LUT'larını (.cube) üretir; Resolve'da SetLUT ile klibin node'larına konur.
"""
import bisect
import colorsys
import hashlib
import json
import math
import os

BURASI = os.path.dirname(os.path.abspath(__file__))
X_CTRL = [0, .02, .05, .1, .16, .23, .31, .4, .5, .6, .7, .79, .87, .93, .97, 1.0]
HUE_C = [45.0, 100.0, 128.0, 168.0, 220.0, 270.0, 335.0]  # Magenta, Kırmızı, Ten, Sarı, Yeşil, Teal, Mavi
VARSAYILAN = {"guc": 1.0, "kontrast": 0.0, "siyah": 0.0, "beyaz": 0.0, "doy": 1.0, "gdoy": 1.0, "idoy": 1.0,
              "sicaklik": 0.0, "gaci": 255.0, "gmik": 0.0, "iaci": 150.0, "imik": 0.0, "tenk": 0.0, "tend": 1.0,
              "sarik": 0.0, "yesk": 0.0, "yesd": 1.0, "mavk": 0.0, "mavd": 1.0, "koruma": 1, "taban": 0.035, "tavan": 0.955,
              "tenkoru": 0.5, "gokkoru": 0.0, "pozlama": 0.0, "pivot": 0.435, "tint": 0.0, "cdl_mod": 1, "sv_gain": 1.0, "sv_lift": 0.0,
              "glow": 0.0, "gren": 0.25, "halation": 0.0, "nr": 1.0, "parcali": 1, "sis": 0.0}  # gerçek Resolve araçları: Glow, Film Grain, Noise Reduction

# Color Wheels'a (CDL) giden ayarlar: CDL modunda LUT'lardan çıkarılır, 03 ELLE node'una yazılır
CDL_ANAHTAR = {"kontrast": 0.0, "siyah": 0.0, "beyaz": 0.0, "doy": 1.0, "sicaklik": 0.0}


def p_lut(P):
    """CDL modunda LUT'lar için ayarlar: kontrast/siyah/beyaz/doygunluk/sıcaklık nötr (onlar Color Wheels'ta)."""
    P = dict(VARSAYILAN, **(P or {}))
    if P.get("cdl_mod", 1):
        P.update(CDL_ANAHTAR)
    return P


OTO_PIVOT = 0.435  # P["pivot"] bu değerdeyse "otomatik": log yolunda çalışma uzayının %18 orta grisi (eski kayıtlar da bu değerde)
ORTA_GRI = 0.18
calisma_uzayi_fn = None  # panel bağlar: () -> çalışma uzayı sırası (0 DaVinci Intermediate, 1 ARRI LogC3)


def orta_gri_pivot(ws=None, yedek=None):
    """Çalışma uzayının %18 orta gri kodu (ws_enc'ten; sayı gömülü değil). ws verilmediyse panelin bağladığı
    calisma_uzayi_fn'e bakılır; uzay bilinmiyorsa ya da 0/1 değilse yedek (yoksa eski OTO_PIVOT) döner."""
    if ws is None and calisma_uzayi_fn is not None:
        try:
            ws = calisma_uzayi_fn()
        except Exception:
            ws = None
    if ws not in (0, 1):
        return OTO_PIVOT if yedek is None else yedek
    return ws_enc(ws, ORTA_GRI)


def etkin_pivot(pivot, uzay="log", ws=None):
    """Kontrastın döndüğü nokta. Log yolunda pivot OTO_PIVOT ise (varsayılan ya da eski kayıt) çalışma uzayının orta grisi,
    başka her değer kullanıcının elle seçimidir ve aynen kalır. 'ekran' (Rec.709 görüntü) yolu eski pivotta kalır:
    orta gri kodu orada kameraya ve pozlamaya göre değişir (OETF 0.41, saf gama 2.4 ile 0.49), tek doğru sayı yok."""
    if uzay == "log" and abs(pivot - OTO_PIVOT) < 5e-4:
        return orta_gri_pivot(ws)
    return pivot


def cdl_hesapla(P, uzay="log", ws=None):
    """Panel kaydırıcılarından ASC CDL (Resolve Color Wheels: Gain/Offset/Gamma + Saturation).
    uzay='log': 03 ELLE log uzayında (pozlama = offset, 1 stop ≈ 0.073); 'ekran': Rec.709 görüntüde.
    ws: çalışma uzayı sırası (pivot otomatikken orta gri için); verilmezse calisma_uzayi_fn'den alınır."""
    P = dict(VARSAYILAN, **(P or {}))
    s = 1.0 + 0.5 * P["kontrast"]
    piv = etkin_pivot(P["pivot"], uzay, ws)
    slope, off = s, piv * (1.0 - s)
    b, w = P["siyah"], P["beyaz"]
    slope, off = slope * (1.0 - b), off * (1.0 - b) + b
    slope, off = slope * (1.0 + w), off * (1.0 + w)
    sl = [slope, slope, slope]
    of = [off, off, off]
    t, u = P["sicaklik"], P["tint"]
    if uzay == "log":
        e = 0.0733 * P["pozlama"]
        of = [of[0] + e + 0.0025 * t + 0.00125 * u, of[1] + e - 0.0025 * u, of[2] + e - 0.0025 * t + 0.00125 * u]
    else:
        m = 2.0 ** (P["pozlama"] / 2.4)
        sl = [v * m for v in sl]
        of = [v * m for v in of]
        sl = [sl[0] * (1 + 0.012 * t + 0.006 * u), sl[1] * (1 - 0.012 * u), sl[2] * (1 - 0.012 * t + 0.006 * u)]
    return {"s": sl, "o": of, "p": 1.0, "sat": max(0.0, P["doy"])}


def tablo_yukle(yol=None):
    with open(yol or os.path.join(BURASI, "stiller_tablo.json"), encoding="utf-8") as f:
        return json.load(f)


def c01(v):
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def luma(r, g, b):
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def from_ycc(Y, cb, cr):
    R = Y + 1.5748 * cr
    B = Y + 1.8556 * cb
    return R, (Y - 0.2126 * R - 0.0722 * B) / 0.7152, B


def aci_vec(aci, miktar):
    a = aci * 0.0174532925
    return miktar / 200.0 * math.cos(a), miktar / 200.0 * math.sin(a)


# ------------------------------------------------------------------ LOOK node'ları (05–09)

def curve1(x, cy, cm):
    x = c01(x)
    i = 0
    for j in range(15):
        if x >= X_CTRL[j]:
            i = j
    h = X_CTRL[i + 1] - X_CTRL[i]
    t = (x - X_CTRL[i]) / h
    t2, t3 = t * t, t * t * t
    y = ((2 * t3 - 3 * t2 + 1) * cy[i] + (t3 - 2 * t2 + t) * h * cm[i]
         + (-2 * t3 + 3 * t2) * cy[i + 1] + (t3 - t2) * h * cm[i + 1])
    return c01(y)


def scurve(x, k, p=0.42):
    x = c01(x)
    if x < p:
        return p * (x / p) ** k
    return 1.0 - (1.0 - p) * ((1.0 - x) / (1.0 - p)) ** k


def softfloor(x, F, k):
    if F <= 0:
        return x
    k = max(k, F)
    T = F + k
    if x >= T:
        return x
    a = 1.0 - F / k
    u = c01(x / T)
    return F + k * (a * u + (1 - a) * u * u)


def node05(x, E, P):
    """Kontrast: kanal başına (1D). P["uc_sabit"]: eğri uçlarda sabit (0→0, 1→1), biçim aynı. Grup/Timeline tarzında look 11 PARLAKLIK'tan
    sonra geldiği için eğrinin kendi tabanı/tavanı Parade'in ucunu belirler; uçları normalleştirmek 11'in ucu oturtmasına izin verir."""
    y = _node05_ham(x, E, P)
    if P.get("uc_sabit"):
        y0, y1 = _node05_ham(0.0, E, P), _node05_ham(1.0, E, P)
        if y1 - y0 > 0.2:
            y = c01((y - y0) / (y1 - y0))
    return y


def _node05_ham(x, E, P):
    g = P["guc"] * E["mix"][0]
    y = x + g * (curve1(x, E["cy"], E["cm"]) - x)
    if P["kontrast"] != 0:
        y = scurve(y, 1.0 + 0.5 * P["kontrast"])
    s = P["siyah"]
    y = s + y * (1 - s) if s >= 0 else max(0.0, (y + s) / (1 + s))
    return c01(y * (1 + P["beyaz"]))


def _ss(a, b, x):
    t = c01((x - a) / (b - a))
    return t * t * (3 - 2 * t)


def koruma(r, g, b, ten, gok):
    if ten <= 0 and gok <= 0:
        return 0.0
    Y = luma(r, g, b)
    cb, cr = (b - Y) / 1.8556, (r - Y) / 1.5748
    c = math.hypot(cb, cr)
    h = math.degrees(math.atan2(cr, cb)) % 360.0
    m = 0.0
    if ten > 0:
        d = abs((h - 123.0 + 180.0) % 360.0 - 180.0)
        m += ten * (1 - _ss(12, 30, d)) * _ss(0.02, 0.05, c) * (1 - _ss(0.25, 0.35, c)) * _ss(0.08, 0.2, Y) * (1 - _ss(0.85, 0.97, Y))
    if gok > 0:
        d = abs((h - 318.0 + 180.0) % 360.0 - 180.0)
        m += gok * (1 - _ss(25, 45, d)) * _ss(0.02, 0.04, c) * _ss(0.3, 0.5, Y)
    return c01(m)


def node06(r, g, b, E, P):
    gg = P["guc"]
    S = E["sat"]
    Y = luma(r, g, b)
    y = c01(Y)
    ws, wm, wh = (1 - y) ** 2, 2 * y * (1 - y), y * y
    gen = (1 + gg * (S[0] - 1)) * P["doy"]
    k = (ws * (1 + gg * (S[1] - 1)) * P["gdoy"] + wm * (1 + gg * (S[2] - 1)) + wh * (1 + gg * (S[3] - 1)) * P["idoy"]) * gen
    m = E["mix"][1] * (1 - koruma(r, g, b, P["tenkoru"], P["gokkoru"]))
    o = (Y + k * (r - Y), Y + k * (g - Y), Y + k * (b - Y))
    return tuple(c01(a + m * (b_ - a)) for a, b_ in zip((r, g, b), o))


def node07(r, g, b, E, P):
    gg = P["guc"]
    D = E["spl"]
    Y = luma(r, g, b)
    cb, cr = (b - Y) / 1.8556, (r - Y) / 1.5748
    y = c01(Y)
    ws, wm, wh = (1 - y) ** 2, 2 * y * (1 - y), y * y
    sb, sr = aci_vec(140.0 if P["sicaklik"] >= 0 else 320.0, abs(P["sicaklik"]))
    gb, gr = aci_vec(P["gaci"], P["gmik"])
    ib, ir = aci_vec(P["iaci"], P["imik"])
    # Look gölgeye soğuk (mavi/teal) ton katmaz; kullanıcı gölge tonunu (gmik) kendisi verirse o uygulanır
    d0b, d0r = gg * min(0.0, D[0]) + gb + sb, gg * max(0.0, D[1]) + gr + sr
    d1b, d1r = gg * D[2] + sb, gg * D[3] + sr
    d2b, d2r = gg * D[4] + ib + sb, gg * D[5] + ir + sr
    o = from_ycc(Y, cb + ws * d0b + wm * d1b + wh * d2b, cr + ws * d0r + wm * d1r + wh * d2r)
    m = E["mix"][2] * (1 - koruma(r, g, b, P["tenkoru"], P["gokkoru"]))
    return tuple(c01(a + m * (b_ - a)) for a, b_ in zip((r, g, b), o))


def hue_tablo(E, P):
    gg = P["guc"]
    sh = [gg * v for v in E["hs"]]
    sg = [1 + gg * (v - 1) for v in E["hg"]]
    sh[2] += P["tenk"]
    sg[2] *= P["tend"]
    sh[3] += P["sarik"]
    sh[4] += P["yesk"]
    sg[4] *= P["yesd"]
    sh[6] += P["mavk"]
    sg[6] *= P["mavd"]
    return sh, sg


def node08(r, g, b, E, P, tab=None):
    sh, sg = tab or hue_tablo(E, P)
    Y = luma(r, g, b)
    cb, cr = (b - Y) / 1.8556, (r - Y) / 1.5748
    h = math.degrees(math.atan2(cr, cb))
    hh = h - HUE_C[0]
    hh = hh - 360.0 * math.floor(hh / 360.0) + HUE_C[0]
    k0 = 0
    for j in range(7):
        if hh >= HUE_C[j]:
            k0 = j
    k1 = (k0 + 1) % 7
    nxt = HUE_C[0] + 360.0 if k0 == 6 else HUE_C[k0 + 1]
    t = (hh - HUE_C[k0]) / (nxt - HUE_C[k0])
    s = t * t * (3 - 2 * t)
    a = math.radians((1 - s) * sh[k0] + s * sh[k1])
    gk = (1 - s) * sg[k0] + s * sg[k1]
    cs, sn = math.cos(a), math.sin(a)
    o = from_ycc(Y, gk * (cb * cs - cr * sn), gk * (cb * sn + cr * cs))
    m = E["mix"][3] * (1 - koruma(r, g, b, P["tenkoru"], P["gokkoru"]))
    o = tuple(c01(x + m * (y_ - x)) for x, y_ in zip((r, g, b), o))
    return ten_dondur(*o, P["ten_oto"]) if P.get("ten_oto") else o


TON_ACI = (0, 8, 16, 24, 32, 42, 60, 90, 120, 150, 180, 210, 240, 270, 300, 330)  # ten çevresi sık


def ten_dondur(r, g, b, derece):
    """Yüzden ölçülen ten sapmasını düzeltir: yalnız ten çevresindeki renkler döner, parlaklık ve doygunluk kalır."""
    Y = luma(r, g, b)
    cb, cr = (b - Y) / 1.8556, (r - Y) / 1.5748
    h = math.degrees(math.atan2(cr, cb)) % 360.0
    c = math.hypot(cb, cr)
    # kırmızı duvar ve kumaş (110°'nin altı ya da çok doygun) yerinde kalır; geçişler tonların sırasını bozmayacak kadar geniş
    m = _ss(98, 122, h) * (1 - _ss(145, 175, h)) * _ss(0.01, 0.03, c) * (1 - _ss(0.45, 0.8, c / max(Y, 0.05))) * _ss(0.08, 0.2, Y)
    if m <= 0:
        return r, g, b
    a = math.radians(derece * m)
    cs, sn = math.cos(a), math.sin(a)
    return tuple(c01(v) for v in from_ycc(Y, cb * cs - cr * sn, cb * sn + cr * cs))


PARADE_ALT = 1.0 / 1023.0
PARADE_UST = 1022.0 / 1023.0


def parade_cikis(x, aralik, golge=0.0, isik=0.0):
    """RGB'nin üçüne aynı eğriyi uygula. Ölçülen aralığın dışında da geçiş payı bırak."""
    taban, tavan = aralik
    x = c01(x)
    alt = PARADE_ALT + (1.0 / 1023.0 if taban > 0 else 0.0)
    ust = PARADE_UST - (1.0 / 1023.0 if tavan < 1 else 0.0)
    if x < taban:
        y = PARADE_ALT + (alt - PARADE_ALT) * x / taban
    elif x > tavan:
        y = ust + (PARADE_UST - ust) * (x - tavan) / (1 - tavan)
    else:
        y = alt + (ust - alt) * (x - taban) / (tavan - taban)
    z = (y - PARADE_ALT) / (PARADE_UST - PARADE_ALT)
    gecis = z * (1 - z)
    y = z + golge * gecis / (z + 0.025) - isik * gecis / (1 - z + 0.025)
    return PARADE_ALT + (PARADE_UST - PARADE_ALT) * y


def egim(z, t):
    """0 ve 1'i yerinde tutan, ortayı t'ye taşıyan artan eğri (t=0.5 düz). Uçlarda eğimi sınırlıdır."""
    return z / ((1.0 / t - 2.0) * (1.0 - z) + 1.0)


def cikis_egrisi(x, c):
    """Çıkış eğrisi (yalnız LUT'lu eski ağaç ve cikis_lut için; gerçek ağaçta son node'da eğri yok, 17 Aralık).
    c = [siyah giriş, beyaz giriş, siyah çıkış, beyaz çıkış, orta]. Artan bir eğridir; ölçülen aralığın dışındaki değerler de 1–1022 içinde kalır."""
    bi, wi, bo, wo, t = c
    x = c01(x)
    alt, ust = PARADE_ALT * 2, PARADE_UST - PARADE_ALT  # yuvarlama sınırın dışına taşırmasın
    if x < bi:
        return alt + (bo - alt) * x / bi
    if x > wi:
        return wo + (ust - wo) * (x - wi) / (1.0 - wi)
    return bo + (wo - bo) * egim((x - bi) / (wi - bi), t)


def node09(x, P):
    if "parade_araligi" in P:
        return parade_cikis(x, P["parade_araligi"])
    x = c01(x * P.get("sv_gain", 1.0) + P.get("sv_lift", 0.0))  # otomatik seviye (siyah/beyaz çizgilere oturtma)
    if not P["koruma"]:
        return x
    return c01(1.0 - softfloor(1.0 - softfloor(x, P["taban"], 0.08), 1.0 - P["tavan"], 0.10))


def look_pixel(r, g, b, E, P):
    r, g, b = (node05(c01(v), E, P) for v in (r, g, b))
    r, g, b = node06(r, g, b, E, P)
    r, g, b = node07(r, g, b, E, P)
    r, g, b = node08(r, g, b, E, P)
    return node09(r, P), node09(g, P), node09(b, P)


# ------------------------------------------------------------------ kamera / çalışma uzayı / DRT

def cam_dec(k, y):
    if k <= 2:
        if y >= 171.2102946929 / 1023:
            return 10 ** ((y * 1023 - 420) / 261.5) * 0.19 - 0.01
        return (y * 1023 - 95) * 0.01125 / (171.2102946929 - 95)
    if k == 3:
        return (10 ** ((y - 0.385537) / 0.24719) - 0.052272) / 5.555556 if y > 0.149658 else (y - 0.092809) / 5.367655
    if k == 4:
        return (2 ** (14 * (y - 0.0928641251) / 0.907135875 + 6) - 64) / 2231.82631 if y >= 0 else y * 0.113597209 - 0.0180569961
    if k == 5:
        return y / 15.1927 - 0.01 if y < 0 else (10 ** (y / 0.224282) - 1) / 155.975327 - 0.01
    if k == 6:
        return (y - 0.0924657534) / 8.28360593 if y < 8.28360593 * 0.005 + 0.0924657534 else math.exp((y - 0.530013339) / 0.0869287607) - 0.00549407243
    if k == 7:
        if y < 0.097465473:
            x = -(10 ** ((0.12783901 - y) / 0.36726845) - 1) / 14.98325
        elif y <= 0.15277891:
            x = (y - 0.12512219) / 1.9754798
        else:
            x = (10 ** ((y - 0.12240537) / 0.36726845) - 1) / 14.98325
        return x * 0.9
    if k == 8:
        if y < 0.092864125:
            x = -(10 ** ((0.092864125 - y) / 0.24136077) - 1) / 87.0993755
        else:
            x = (10 ** ((y - 0.092864125) / 0.24136077) - 1) / 87.0993755
        return x * 0.9
    if k == 9:
        return (y - 0.125) / 5.6 if y < 0.181 else 10 ** ((y - 0.598206) / 0.241514) - 0.00873
    if k == 10:
        return (y - 0.092864) / 8.735631 if y < 0.100537775 else 10 ** ((y - 0.790453) / 0.344676) / 0.555556 - 0.009468 / 0.555556
    if k == 11:
        return (y - 0.092864) / 8.799461 if y < 0.100686685 else 10 ** ((y - 0.384316) / 0.245281) / 5.555556 - 0.064829 / 5.555556
    if k == 12:
        if y < 0.441837732:
            q = y / 0.635386119
            return q * q * q - 0.0075
        return math.exp((y - 0.605083089) / 0.146627566)
    if k == 13:
        return (y - 0.0929) / 6.025 if y <= 0.14 else (10 ** (3.89616 * y - 2.27752) - 0.0108) / 0.9892
    if k == 14:
        Pt = 47.28711236 * (0.01 + 0.05641088) ** 2
        if y >= Pt:
            return 2 ** ((y - 0.69336945) / 0.08550479) - 0.00964052
        return math.sqrt(y / 47.28711236) - 0.05641088 if y >= 0 else -0.05641088
    if k in EK_DEC:
        return _ek_dec(k, y)
    return y


def ws_enc(w, L):
    if w == 0:
        return L * 10.44426855 if L <= 0.00262409 else 0.07329248 * (math.log2(L + 0.0075) + 7.0)
    return 0.24719 * math.log10(5.555556 * L + 0.052272) + 0.385537 if L > 0.010591 else 5.367655 * L + 0.092809


def ws_dec(w, V):
    if w == 0:
        return V / 10.44426855 if V <= 0.02740668 else 2 ** (V / 0.07329248 - 7.0) - 0.0075
    return (10 ** ((V - 0.385537) / 0.24719) - 0.052272) / 5.555556 if V > 0.149658 else (V - 0.092809) / 5.367655


def _rgc1(ach, a, c, thr, scl):
    d = (ach - c) / a if abs(ach) > 1e-9 else 0.0
    if d < thr:
        return c
    u = (d - thr) / scl
    return ach - (thr + scl * u / (1 + u ** 1.2) ** (1 / 1.2)) * a


def drt_pixel(r, g, b, w, T, d):
    lr, lg, lb = ws_dec(w, r), ws_dec(w, g), ws_dec(w, b)
    M = T["w709"][w]
    x = [M[0] * lr + M[1] * lg + M[2] * lb, M[3] * lr + M[4] * lg + M[5] * lb, M[6] * lr + M[7] * lg + M[8] * lb]
    ach = max(x)
    a = abs(ach) if abs(ach) > 1e-9 else 1.0
    x = [_rgc1(ach, a, x[i], T["rgc_t"][i], T["rgc_s"][i]) for i in range(3)]
    s0, s1, p = T["drt"][d]
    out = []
    for v in x:
        v = max(v, 0.0)
        y = s1 * (v / (v + s0)) ** p
        y = y * y / (y + 0.01)
        out.append(c01(c01(y) ** (1 / 2.4)))
    return out


def cst_pixel(r, g, b, k, w, T):
    M = T["camm"][k][w]
    l = (cam_dec(k, r), cam_dec(k, g), cam_dec(k, b))
    x = (M[0] * l[0] + M[1] * l[1] + M[2] * l[2], M[3] * l[0] + M[4] * l[1] + M[5] * l[2], M[6] * l[0] + M[7] * l[1] + M[8] * l[2])
    return [c01(ws_enc(w, v)) for v in x]


# ------------------------------------------------------------------ ek kameralar (kamera_ek.json)
# Tablodaki 15 kameranın (0–14) dışında, Resolve'da ölçülüp kamera_ek.json'a yazılan loglar. İndeks 15 (D-Log M) ve 16 (Rec.709) panelde
# özeldir; ek kameralar 17'den başlar. Satır: kod, ad, dosya (LUT adı), cst [Resolve uzayı, gamma] ya da null (LUT yolu), ofset [w0, w1]
# (isteğe bağlı: Canon'daki gibi okuma kayması), dec (log kodu 0–1 eşit aralıklı → sahne doğrusal, ≥ 64 nokta), camm (2 çalışma uzayı × 9).
EK_DEC, EK_OFSET = {}, {}


def _ek_dec(k, y):
    tb = EK_DEC[k]
    n = len(tb) - 1
    x = y * n
    if x <= 0:
        return tb[0] + (tb[1] - tb[0]) * x
    if x >= n:
        return tb[n] + (tb[n] - tb[n - 1]) * (x - n)
    i = int(x)
    return tb[i] + (tb[i + 1] - tb[i]) * (x - i)


def ek_dogrula(veri, mevcut_adlar=()):
    """kamera_ek.json içeriğini denetler; geçerli satırların listesini döndürür. Tek satır bile bozuksa ValueError (sıra kayması olmasın)."""
    if not isinstance(veri, dict) or not isinstance(veri.get("kameralar"), list):
        raise ValueError("kamera_ek.json: {'kameralar': [...]} bekleniyordu")
    ad_lar, kod_lar, cikis = set(mevcut_adlar), set(), []
    for i, s in enumerate(veri["kameralar"]):
        n = f"kameralar[{i}]"
        if not isinstance(s, dict):
            raise ValueError(f"{n}: nesne değil")
        for a in ("kod", "ad", "dosya"):
            if not isinstance(s.get(a), str) or not s[a].strip():
                raise ValueError(f"{n}: '{a}' yok")
        if s["ad"] in ad_lar or s["kod"] in kod_lar:
            raise ValueError(f"{n}: ad ya da kod başka bir kamerayla aynı")
        ad_lar.add(s["ad"])
        kod_lar.add(s["kod"])
        dec = s.get("dec")
        if not isinstance(dec, list) or len(dec) < 64 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in dec):
            raise ValueError(f"{n}: 'dec' en az 64 sayı olmalı")
        if any(b < a - 1e-9 for a, b in zip(dec, dec[1:])):
            raise ValueError(f"{n}: 'dec' artan olmalı")
        camm = s.get("camm")
        if not (isinstance(camm, list) and len(camm) == 2 and all(isinstance(m, list) and len(m) == 9 and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in m) for m in camm)):
            raise ValueError(f"{n}: 'camm' 2 çalışma uzayı × 9 sayı olmalı")
        cst = s.get("cst")
        if cst is not None and not (isinstance(cst, list) and len(cst) == 2 and all(isinstance(v, str) and v for v in cst)):
            raise ValueError(f"{n}: 'cst' [uzay, gamma] ya da null olmalı")
        of = s.get("ofset")
        if of is not None and not (isinstance(of, list) and len(of) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in of)):
            raise ValueError(f"{n}: 'ofset' 2 sayı olmalı")
        cikis.append(s)
    return cikis


def ek_ekle(T, satirlar, k0):
    """satirlar'ı (ek_dogrula'dan geçmiş) k0'dan başlayarak T'ye ekler. k0 = K_REC709 + 1. 15 ve 16 için yer tutucu konur ki
    T["kameralar"][k] ve T["camm"][k] her indekste çalışsın. İkinci çağrıda bir şey yapmaz."""
    global CST_AD
    if len(T["kameralar"]) >= k0 or not satirlar:
        return
    while len(T["kameralar"]) < k0:
        T["kameralar"].append(["K_OZEL", "-", "ozel", ["-", "-"]])
        T["camm"].append(None)
    ad = list(CST_AD)
    while len(ad) < k0:
        ad.append(None)
    for s in satirlar:
        k = len(T["kameralar"])
        T["kameralar"].append([s["kod"], s["ad"], s["dosya"], list(s["cst"]) if s.get("cst") else ["-", "-"]])
        T["camm"].append([list(map(float, m)) for m in s["camm"]])
        ad.append(tuple(s["cst"]) if s.get("cst") else None)
        EK_DEC[k] = [float(v) for v in s["dec"]]
        if s.get("ofset"):
            EK_OFSET[k] = [float(v) for v in s["ofset"]]
    CST_AD = tuple(ad)


# ------------------------------------------------------------------ LUT yazıcılar

def yaz_1d(path, f, n=1024, baslik="Claude"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f'TITLE "{baslik}"\nLUT_1D_SIZE {n}\nDOMAIN_MIN 0.0 0.0 0.0\nDOMAIN_MAX 1.0 1.0 1.0\n')
        for i in range(n):
            v = f(i / (n - 1))
            fh.write(f"{v:.6f} {v:.6f} {v:.6f}\n")


def NABIZ():
    """Panel buraya çalışma yuvarlağını döndüren işlevi koyar."""


def yaz_3d(path, f, n=25, baslik="Claude"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    s = 1.0 / (n - 1)
    rows = []
    for bi in range(n):
        NABIZ()
        b = bi * s
        for gi in range(n):
            g = gi * s
            for ri in range(n):
                o = f(ri * s, g, b)
                rows.append(f"{c01(o[0]):.6f} {c01(o[1]):.6f} {c01(o[2]):.6f}")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f'TITLE "{baslik}"\nLUT_3D_SIZE {n}\nDOMAIN_MIN 0.0 0.0 0.0\nDOMAIN_MAX 1.0 1.0 1.0\n')
        fh.write("\n".join(rows) + "\n")


NOTR = {"cy": list(X_CTRL), "cm": [1.0] * 16, "sat": [1.0] * 4, "spl": [0.0] * 6, "hs": [0.0] * 7, "hg": [1.0] * 7,
        "mix": [1.0] * 4, "koruma": [1, 0.035, 0.955]}
_LUTC = {}


def look_temizle(i, o):
    """LUT'un gölgeye kattığı mavi/teal tonu ve tende yaptığı renk kaymasını geri alır; parlaklığına dokunmaz."""
    Y0, Y = luma(*i), luma(*o)
    b0, r0 = (i[2] - Y0) / 1.8556, (i[0] - Y0) / 1.5748
    b1, r1 = (o[2] - Y) / 1.8556, (o[0] - Y) / 1.5748
    c0 = math.hypot(b0, r0)
    w = (1 - _ss(0.35, 0.70, Y)) * (1 - _ss(0.05, 0.15, c0))
    if w > 0:
        b1 -= w * max(0.0, b1 - b0)
        r1 -= w * min(0.0, r1 - r0)
    m = 0.85 * koruma(i[0], i[1], i[2], 1.0, 0.0)
    if m > 0:
        k = min(1.25 * c0, max(0.75 * c0, math.hypot(b1, r1))) / c0
        b1, r1 = b1 + m * (b0 * k - b1), r1 + m * (r0 * k - r1)
    return from_ycc(Y, b1, r1)


def on_lut(E, P):
    """LUT'lu stil (MFY Special) ise: LUT'u güç kadar karıştıran fonksiyon; değilse None."""
    yol = E.get("lut_yol")
    if not yol or not os.path.exists(yol):
        return None
    if yol not in _LUTC:
        _LUTC[yol] = cube_fn(yol)
    L, g = _LUTC[yol], P["guc"]
    temiz = bool(E.get("lut_temiz"))  # LUT kendi temizliğini taşıyor (kişinin ARRI'sinden pişen Look Seti): ikinci kez temizlenmez

    def f(r, g_, b):
        o = L(r, g_, b) if temiz else look_temizle((r, g_, b), L(r, g_, b))
        return r + g * (o[0] - r), g_ + g * (o[1] - g_), b + g * (o[2] - b)
    return f


LOOK_SURUM = 3  # look hesabı değişince artır: eski önbellek kullanılmasın


def look_lutleri(klasor, E, P, n3=25):
    """05–08 look LUT'larını yazar, {anahtar: yol} döner. Dosya adı içeriğin özetidir: aynı look başka klipte
    yeniden hesaplanmaz ve Resolve değişen ayarda eski dosyayı hafızasından okumaz."""
    P = dict(VARSAYILAN, **(P or {}))
    tab = hue_tablo(E, P)
    pre = on_lut(E, P)
    g, kor = P["guc"], [P["tenkoru"], P["gokkoru"], E["mix"]]
    stil = {"05": [E["cy"], E["cm"], E.get("lut_yol") if pre else None, g, P["kontrast"], P["siyah"], P["beyaz"], E["mix"]],
            "06": [[1 + g * (v - 1) for v in E["sat"]], P["doy"], P["gdoy"], P["idoy"], kor],
            "07": [[g * v for v in E["spl"]], P["sicaklik"], P["gaci"], P["gmik"], P["iaci"], P["imik"], kor],
            "08": [tab, kor, P.get("ten_oto") or 0]}
    fn = {"06": lambda r, g, b: node06(r, g, b, E, P), "07": lambda r, g, b: node07(r, g, b, E, P),
          "08": lambda r, g, b: node08(r, g, b, E, P, tab)}
    ad = {"05": "05_KONTRAST", "06": "06_DOYGUNLUK", "07": "07_RENK_AYRIMI", "08": "08_RENK_TONU"}
    yol = {}
    for k in ("05", "06", "07", "08"):
        kod = hashlib.md5(json.dumps([LOOK_SURUM, n3, stil[k]]).encode()).hexdigest()[:12]
        yol[k] = os.path.join(klasor, f"{ad[k]}_{kod}.cube")
        if os.path.exists(yol[k]):
            continue
        gec = yol[k] + ".yaziliyor"
        if k == "05" and pre:  # MFY Special: LUT + kontrast 05'te (3D), sonrası aynı
            yaz_3d(gec, lambda r, g, b: [node05(c01(v), E, P) for v in pre(r, g, b)], 33, "05 LUT+KONTRAST")
        elif k == "05":
            yaz_1d(gec, lambda x: node05(x, E, P), baslik="05 KONTRAST")
        else:
            yaz_3d(gec, fn[k], 33 if k == "08" and P.get("ten_oto") else n3, ad[k])
        os.replace(gec, yol[k])
    return yol


def cst_lut(path, k, w, T, n=33):
    if not os.path.exists(path):
        yaz_3d(path, lambda r, g, b: cst_pixel(r, g, b, k, w, T), n, f"Claude CST {T['kameralar'][k][1]}")
    return path


def drt_lut(path, w, T, d=1, n=65):
    if not os.path.exists(path):
        yaz_3d(path, lambda r, g, b: drt_pixel(r, g, b, w, T, d), n, "Claude Film DRT")
    return path


# ------------------------------------------------------------------ gerçek Resolve araçları (LUT yerine)
# 01, 04–08 ve 11'in aynı rengi Custom Curves, Saturation, Hue eğrileri ve RGB Mixer ile kurulur. Node içindeki sıra ve her
# aracın hesabı Resolve 21.1'de ölçüldü: Custom Curves → Saturation → Hue eğrileri → RGB Mixer → Soft Clip.
# Eğri: [(x, y, soldaki eğim, sağdaki eğim)], 0–1. Hue ve doygunluk eğrilerinin y'si çarpan, Hue vs Hue'nunki turdur.

SAT_LUMA = (0.21, 0.70, 0.09)  # Primaries Saturation'ın parlaklık ağırlıkları
K3_X = (0, .03, .08, .16, .27, .4, .55, .7, .85, 1)
T_X = (0, .08, .2, .35, .5, .65, .8, .92, 1)
L_X = (0, .06, .15, .3, .45, .6, .75, .9, 1)
S_X = (0, .2, .4, .6, .8, 1)
H_X = tuple(i / 16 for i in range(16))
DJI_X = (0, .06, .12, .2, .3, .4, .5, .62, .8, 1)
# Resolve'un Color Space Transform efektindeki adlar (T["kameralar"] sırasıyla). Sony Venice'in S-Gamut3.Cine'si efektte yok.
CST_AD = (("SGAMUT3CINE", "SONY_SLOG3"), ("SGAMUT3", "SONY_SLOG3"), None, ("ALEXA3", "LOGC_EI800"), ("ARRI_LOGC4", "LOGC4_EI800"),
          ("RWG", "RED_LOG3G10"), ("BMDPOCKET4KFILM", "BMDFILMV5"), ("CANONLOG2", "CANONLOG3"), ("CANONLOG2", "CANONLOG2"),
          ("VLOG", "PANASONIC_VLOG"), ("REC2020", "FLOG_OETF"), ("REC2020", "FLOG2_OETF"), ("REC2020", "NLOG_OETF"),
          ("DGAMUT", "DJI_DLOG"), ("REC2020", "APPLE_LOG"))
CST_UZAY = (("DWG", "DAV_INTER_OETF"), ("ALEXA3", "LOGC_EI800"))


def yumusak(xs, ys, dongu=False):
    """Noktalardan geçen yumuşak eğri (kübik Hermite)."""
    X_, Y_ = list(xs), list(ys)
    if dongu:
        X_, Y_ = [X_[-1] - 1] + X_ + [X_[0] + 1], [Y_[-1]] + Y_ + [Y_[0]]
    dx = [b - a for a, b in zip(X_, X_[1:])]
    s = [(b - a) / h for a, b, h in zip(Y_, Y_[1:], dx)]
    m = [s[0]] + [(s[i - 1] * dx[i] + s[i] * dx[i - 1]) / (dx[i] + dx[i - 1]) for i in range(1, len(s))] + [s[-1]]
    n = [(x, y, e, e) for x, y, e in zip(X_, Y_, m)]
    return n[1:-1] if dongu else n


def egri_fn(n, dongu=False):
    """Eğriyi hesaplayan fonksiyon. Uçların dışında uçtaki eğimle düz devam eder (Resolve da böyle yapar)."""
    if dongu:
        n = [(n[-1][0] - 1, *n[-1][1:])] + list(n) + [(n[0][0] + 1, *n[0][1:])]
    xs, son = [a[0] for a in n], len(n) - 2

    def f(x):
        if dongu:
            x %= 1.0
        elif x <= xs[0] or x >= xs[-1]:
            a, m = (n[0], n[0][2]) if x <= xs[0] else (n[-1], n[-1][3])
            return a[1] + m * (x - a[0])
        i = min(max(bisect.bisect_right(xs, x) - 1, 0), son)
        (x0, y0, _, m0), (x1, y1, m1, _) = n[i], n[i + 1]
        h = x1 - x0
        t = (x - x0) / h
        t2, t3 = t * t, t * t * t
        return (2 * t3 - 3 * t2 + 1) * y0 + (t3 - 2 * t2 + t) * h * m0 + (3 * t2 - 2 * t3) * y1 + (t3 - t2) * h * m1
    return f


def egri_kur(f, kir=(), hata=0.6 / 1023, en_cok=18):
    """f'i (0–1) olabildiğince az noktalı eğriye çevirir. kir: f'in eğiminin kırıldığı yerler."""
    e = 1e-4
    xs = sorted({0.0, 1.0, *(v for v in kir if 0.0 < v < 1.0)})
    ornek = [(i / 400, f(i / 400)) for i in range(401)]

    def nokta(x):
        y = f(x)
        a, b = (y - f(x - e)) / e if x > 0 else None, (f(x + e) - y) / e if x < 1 else None
        a, b = b if a is None else a, a if b is None else b
        return (x, y, a, b) if abs(a - b) > 0.02 else (x, y, (a + b) / 2, (a + b) / 2)
    while True:
        n = [nokta(x) for x in xs]
        g = egri_fn(n)
        en, yer = max((abs(g(x) - y), x) for x, y in ornek)
        if en <= hata or len(xs) >= en_cok:
            return n
        i = bisect.bisect_right(xs, yer)
        a, b = xs[i - 1], xs[min(i, len(xs) - 1)]
        xs.insert(i, min(max(yer, a + 0.3 * (b - a)), b - 0.3 * (b - a)))


def _hsl(r, g, b):
    """(ton 0–1, L, Resolve'un Sat vs Sat ekseni)"""
    mx, mn = max(r, g, b), min(r, g, b)
    d, L = mx - mn, (mx + mn) / 2
    if d <= 1e-9:
        return 0.0, L, 0.0
    h = (g - b) / d % 6 if mx == r else (b - r) / d + 2 if mx == g else (r - g) / d + 4
    return h / 6, L, min(1.0, 2 * d / max(1 - abs(2 * L - 1), 1e-6))


def arac_fn(N):
    """Bir node'un gerçek araçlarının Resolve'daki hesabı. N: look_araclari'nın bir node'u."""
    e = [egri_fn(v) for v in N["egri"]] if N.get("egri") else None
    e = e * 3 if e and len(e) == 1 else e
    sat, m = N.get("doy", 1.0), N.get("mikser")
    hh, hs = (egri_fn(N[a], True) if N.get(a) else None for a in ("ton_ton", "ton_doy"))
    ls, ss = (egri_fn(N[a]) if N.get(a) else None for a in ("isik_doy", "doy_doy"))

    def f(r, g, b):
        if e:
            r, g, b = e[0](r), e[1](g), e[2](b)
        if sat != 1.0:
            y = SAT_LUMA[0] * r + SAT_LUMA[1] * g + SAT_LUMA[2] * b
            r, g, b = y + sat * (r - y), y + sat * (g - y), y + sat * (b - y)
        if hh or hs or ls or ss:
            r, g, b = c01(r), c01(g), c01(b)  # Hue eğrileri girişini 0–1'e keser
            h, L, x = _hsl(r, g, b)
            mn, d = min(r, g, b), max(r, g, b) - min(r, g, b)
            S = S0 = d / max(1 - abs(2 * L - 1), 1e-6)
            for e_, v in ((ss, x), (ls, L), (hs, h)):  # HSL doygunluğu her adımda 1'de durur
                if e_:
                    S = min(1.0, S * min(2.0, max(0.0, e_(v))))
            if hh:
                t = (h + hh(h)) % 1.0 * 6
                r, g, b = (mn + d * c01(abs((t + a) % 6 - 3) - 1) for a in (0, 4, 2))
            k = S / S0 if S0 > 1e-9 else 1.0
            r, g, b = L + k * (r - L), L + k * (g - L), L + k * (b - L)
        if m:
            o = [m[i] * r + m[i + 1] * g + m[i + 2] * b for i in (0, 3, 6)]
            y = luma(r, g, b) - luma(*o)
            r, g, b = o[0] + y, o[1] + y, o[2] + y
        return (c01(r), c01(g), c01(b)) if N.get("kirp") else (r, g, b)
    return f


def ten_dondur_hsl(r, g, b, derece):
    """ten_dondur'un Hue vs Hue hali: ton aynı kadar döner ama en büyük ve en küçük kanal yerinde kalır."""
    h, mn = _hsl(r, g, b)[0], min(r, g, b)
    d, t = max(r, g, b) - mn, _hsl(*ten_dondur(r, g, b, derece))[0] * 6 if max(r, g, b) > mn else h
    return tuple(mn + d * c01(abs((t + a) % 6 - 3) - 1) for a in (0, 4, 2))


def _satir(m):
    """RGB Mixer satırları: her satırın toplamı 1, grilere dokunmaz."""
    return [1 - m[0] - m[1], m[0], m[1], m[2], 1 - m[2] - m[3], m[3], m[4], m[5], 1 - m[4] - m[5]]


def mfy_araclari(p):
    """MFY look'unun Resolve araçlarına uydurulmuş 141 değeri → node'lar."""
    al = iter(p)
    L = lambda n: [next(al) for _ in range(n)]
    k3, ls, ss_, hs6, m, t = [L(10) for _ in range(3)], L(9), L(6), L(16), L(6), [L(9) for _ in range(3)]
    hh, hs, ls8, ss8 = L(16), L(16), L(9), L(6)
    return {"05": {"egri": [yumusak(K3_X, v) for v in k3], "kirp": True},
            "06": {"isik_doy": yumusak(L_X, ls), "doy_doy": yumusak(S_X, ss_), "ton_doy": yumusak(H_X, hs6, True),
                   "mikser": _satir(m)},
            "07": {"egri": [yumusak(T_X, [x + v for x, v in zip(T_X, k)]) for k in t]},
            "08": {"ton_ton": yumusak(H_X, hh, True), "ton_doy": yumusak(H_X, hs, True), "isik_doy": yumusak(L_X, ls8),
                   "doy_doy": yumusak(S_X, ss8)}}


DUZ_MFY = [*K3_X * 3, *[1.0] * 31, *[0.0] * 6, *[0.0] * 27, *[0.0] * 16, *[1.0] * 31]


def mfy_deger(kayit, g):
    """Yoğunluğa göre MFY değerleri: düz + a·g + b·g² + c·g³ (bütün yoğunluklar birlikte uydurulmuş)."""
    ek, g = max(0.0, g - 1.0), c01(g)  # 100'ün üstünde son eğimle doğrusal devam
    v1 = [d + (a + b + c) for d, a, b, c in zip(DUZ_MFY, *kayit)]
    v = [d + g * (a + g * (b + g * c)) for d, a, b, c in zip(DUZ_MFY, *kayit)]
    return [x + ek * (x1 - d) for x, x1, d in zip(v, v1, DUZ_MFY)] if ek else v


def dji_araclari(p):
    """DJI'nin D-Log M → Rec.709 LUT'unun tek node'un araçlarına uydurulmuş 83 değeri (04 DRT)."""
    al = iter(p)
    L = lambda n: [next(al) for _ in range(n)]
    k3, hh, hs, ls, ss_, m = [L(10) for _ in range(3)], L(16), L(16), L(9), L(6), L(6)
    return {"egri": [yumusak(DJI_X, v) for v in k3], "ton_ton": yumusak(H_X, hh, True), "ton_doy": yumusak(H_X, hs, True),
            "isik_doy": yumusak(L_X, ls), "doy_doy": yumusak(S_X, ss_), "mikser": _satir(m), "kirp": True}


def zincir(*fn):
    def f(r, g, b):
        for h in fn:
            r, g, b = h(r, g, b)
        return r, g, b
    return f


def _carp(*egriler):
    """Çarpan eğrilerini tek eğride birleştirir (aynı x noktaları)."""
    xs = [a[0] for a in egriler[0]]
    return yumusak(xs, [math.prod(e[i][1] for e in egriler) for i in range(len(xs))])


# 08'in, 05–07'nin araçlarla tam tutmayan kısmını da kapatırken baktığı renkler: ton başına (doygunluk, parlaklık, ağırlık)
TON_ORNEK = ((0.25, 0.75, 1.0), (0.45, 0.7, 1.0), (0.45, 0.45, 1.0), (0.7, 0.6, 0.6))


def look_araclari(E, P, mfy=None):
    """05–08'in LUT'suz hali: {"05": araçlar, …}. mfy: E bir MFY look'uysa uydurulmuş değerleri."""
    P = dict(VARSAYILAN, **(P or {}))
    tab, g = hue_tablo(E, P), P["guc"]
    A = mfy_araclari(mfy_deger(mfy, g)) if mfy else {"05": {}, "06": {}, "07": {}, "08": {}}
    on = zincir(*(arac_fn(A[k]) for k in ("05", "06", "07", "08"))) if mfy else None
    kon = lambda x: node05(c01(x), E, P)
    if mfy:
        A["05"]["egri"] = [egri_kur(lambda x, f=egri_fn(v): kon(f(x)), K3_X[1:-1]) for v in A["05"]["egri"]]
    else:
        A["05"] = {"egri": [egri_kur(kon)], "kirp": True}
    # 06: bölge doygunluğu. Genel kısım Saturation'a, koyudan açığa değişen kısım Lum vs Sat'a gider
    S = E["sat"]
    gen = (1 + g * (S[0] - 1)) * P["doy"]
    bolge = [(1 + g * (S[1] - 1)) * P["gdoy"], 1 + g * (S[2] - 1), (1 + g * (S[3] - 1)) * P["idoy"]]
    kat = lambda y: 1 + E["mix"][1] * (((1 - y) ** 2 * bolge[0] + 2 * y * (1 - y) * bolge[1] + y * y * bolge[2]) * gen - 1)
    doy = A["06"]["doy"] = round(max(0.02, kat(0.5)), 4)  # tam 0 olursa 08'in geri getireceği renk (korunan ten) kalmaz
    if doy > 0.02 and max(abs(kat(x) / doy - 1) for x in L_X) > 0.004:
        ls = yumusak(L_X, [min(2.0, max(0.0, kat(x) / doy)) for x in L_X])
        A["06"]["isik_doy"] = _carp(ls, A["06"]["isik_doy"]) if mfy else ls
    # 07: gölge/orta/ışık tonu kanal eğrilerinde
    ek = [[node07(x, x, x, E, dict(P, tenkoru=0.0, gokkoru=0.0))[i] - x for x in T_X] for i in range(3)]
    if mfy or max(abs(v) for c in ek for v in c) > 0.0003:
        eski = [[a[1] for a in c] for c in A["07"]["egri"]] if mfy else [T_X] * 3
        A["07"]["egri"] = [yumusak(T_X, [y + v for y, v in zip(a, c)]) for a, c in zip(eski, ek)]
    if doy < 0.3 or min(tab[1]) < 0.3:
        # rengi silip bir tonu (korunan ten, Sin City'nin kırmızısı) bırakan look: seçim 07'nin tonundan önce, 06'da yapılır
        kroma = lambda c: max(1e-4, max(c) - min(c))
        kal = []
        for h in TON_ACI:
            R = [tuple(kon(v) for v in colorsys.hsv_to_rgb(h / 360.0, s, v_)) for s, v_, _ in TON_ORNEK]
            kal.append(math.exp(sum(math.log(kroma(node08(*node06(*c, E, P), E, P, tab)) / kroma(c)) for c in R) / len(R)))
        A["06"].pop("isik_doy", None)
        A["06"]["doy"] = round(max(0.02, max(kal) / 1.9), 4)
        A["06"]["ton_doy"] = yumusak([h / 360.0 for h in TON_ACI], [v / A["06"]["doy"] for v in kal], True)
    A["08"] = _ton_araclari(A, E, P, tab, on)
    return A


def _ton_araclari(A, E, P, tab, on):
    """08: look'un ton kaymaları, ten düzeltmesi ve ten/gök koruması. 05–08'in aradığı renk ile 05–07'nin araçlarla verdiği
    renk, ton ton karşılaştırılır; fark Hue vs Hue ve Hue vs Sat noktaları olur."""
    once = zincir(*(arac_fn(A[k]) for k in ("05", "06", "07")))
    taban = arac_fn(A["08"]) if on else None
    P0 = dict(P, ten_oto=0)

    def hedef(c, P_):
        c = on(*c) if on else c
        c = tuple(node05(c01(v), E, P_) for v in c)
        return node08(*node07(*node06(*c, E, P_), E, P_), E, P_, tab)
    fark = lambda a, b: (a - b + 0.5) % 1.0 - 0.5
    noktalar = []
    for h in TON_ACI:
        th = tk = tw = tx = 0.0
        for s, v, w in TON_ORNEK:
            c = colorsys.hsv_to_rgb(h / 360.0, s, v)
            o = once(*c)
            x, _, _ = _hsl(*o)
            d = max(o) - min(o)
            if taban:
                o = taban(*o)
            r0 = hedef(c, P0)
            if d < 0.002 or max(d, max(r0) - min(r0)) < 0.015:  # iki tarafta da renksiz
                continue
            kay = fark(_hsl(*r0)[0], _hsl(*o)[0])
            if P.get("ten_oto"):
                # eğri doygunluğa bakmaz: ten düzeltmesi kırmızı duvar ve kumaşa yaklaşırken sıfıra iner
                kay += fark(_hsl(*hedef(c, P))[0], _hsl(*r0)[0]) * {0: 0.0, 8: 0.35, 16: 0.8, 330: 0.0}.get(h, 1.0)
            w *= d
            th, tw, tx = th + w * kay, tw + w, tx + w * fark(x, h / 360.0)
            tk += w * math.log(max(0.02, min(100.0, max(1e-4, max(r0) - min(r0)) / max(1e-4, max(o) - min(o)))))
        if tw:
            noktalar.append(((h / 360.0 + tx / tw) % 1.0, th / tw, math.exp(tk / tw)))
    noktalar.sort()
    sec = []
    for n in noktalar:
        if not sec or n[0] - sec[-1][0] > 0.008:
            sec.append(n)
    if len(sec) < 3:
        return dict(A["08"])
    N = dict(A["08"])
    hh, hs = (egri_fn(N[a], True) if on else None for a in ("ton_ton", "ton_doy"))
    xs = [n[0] for n in sec]
    if on:  # MFY'nin kendi noktaları da kalsın
        xs = sorted(xs + [x for x in H_X if min(abs(fark(x, y)) for y in xs) > 0.012])
    dt, dk = egri_fn(yumusak([n[0] for n in sec], [n[1] for n in sec], True), True), egri_fn(yumusak([n[0] for n in sec], [n[2] for n in sec], True), True)
    N["ton_ton"] = yumusak(xs, [dt(x) + (hh(x) if hh else 0.0) for x in xs], True)
    N["ton_doy"] = yumusak(xs, [min(2.0, max(0.0, dk(x) * (hs(x) if hs else 1.0))) for x in xs], True)
    return N


def _cst(giris, cikis, **ek):
    return dict({"inputColorSpace": giris[0] + "_COLORSPACE", "inputGamma": giris[1] + "_GAMMA", "outputColorSpace": cikis[0] + "_COLORSPACE",
                 "outputGamma": cikis[1] + "_GAMMA", "tmType": "TM_NONE", "gmType": "GM_NONE"}, **ek)


def cst_araci(k, w):
    """01 CST IN: kamera → çalışma uzayı. Efektte karşılığı yoksa None (LUT kalır)."""
    if not CST_AD[k]:
        return None
    N = {"cst": _cst(CST_AD[k], CST_UZAY[w])}
    o = 0.0
    if k in (7, 8):  # Canon: motor yansıtmayı Canon'un 0.9 ölçeğiyle okur, efekt okumaz
        o = 0.01114 if w == 0 else 0.01131
    elif k in EK_OFSET:  # ek kameralar: kamera_ek.json'da ölçülmüş aynı tür kayma
        o = EK_OFSET[k][w]
    if o:
        N["egri"] = [[(0.0, -o, 1.0, 1.0), (1.0, 1.0 - o, 1.0, 1.0)]]
    return N


def drt_araci(w, d, T, gamut=None):
    """04 DRT: çalışma uzayı → Rec.709 (CST), film tonu (Custom Curves). gamut: klibe özel renk sığdırma düzeltmesi
    {"diz": CST'nin Saturation Knee'si, "ton": [(ton, kayma, çarpan)]}."""
    s0, s1, p = T["drt"][d]

    def ton(V):
        v = max(0.0, ws_dec(0, V))
        y = s1 * (v / (v + s0)) ** p
        return c01(c01(y * y / (y + 0.01)) ** (1 / 2.4))
    N = {"cst": _cst(CST_UZAY[w], ("REC709", "DAV_INTER_OETF"), gmType="GM_RCM_1", satKnee=float((gamut or {}).get("diz", 1.0)), satMax=1.0),
         "egri": [egri_kur(ton)], "kirp": True}
    if gamut:
        xs = [n[0] for n in gamut["ton"]]
        N["ton_ton"], N["ton_doy"] = (yumusak(xs, [n[i] for n in gamut["ton"]], True) for i in (1, 2))
    return N


GAMUT_DIZ = 0.8


def gamut_farki(arac, hedef, n=24):
    """04'ün gerçek çıkışı ile aranan renk, ton ton: [(ton, kayma, doygunluk çarpanı)]. İkisi de aynı piksellerin RGB'si."""
    top = [[0.0, 0.0, 0.0, 0] for _ in range(n)]
    for a, b in zip(arac, hedef):
        da, db = max(a) - min(a), max(b) - min(b)
        if da > 0.06:
            ha, hb = _hsl(*a)[0], _hsl(*b)[0]
            t = top[int(ha * n + 0.5) % n]
            t[0] += da
            t[1] += da * ((hb - ha + 0.5) % 1.0 - 0.5)
            t[2] += da * math.log(max(db, 0.01) / da)
            t[3] += 1
    return [(i / n, t[1] / t[0], min(2.0, math.exp(t[2] / t[0]))) if t[3] > 0.004 * len(arac) else (i / n, 0.0, 1.0)
            for i, t in enumerate(top)]


def cikis_araci(c):
    """11 PARLAKLIK'ın DRX ile yazılan araçları: YOK (boş liste). Custom Curves ve Soft Clip ikisi de Curves paletindedir; kullanıcı 17 Aralık'ta
    node'da eğri istemedi ("11. node son ışık ayarı olsun, tek işlem, Curves kullanma"). Seviye ayarı Primaries'te (CDL) yapılır: seviye_cdl.
    claude_renk_drx.renk_degerleri araç listesinde olmayan grubun node'daki parametrelerini siler: eski klipler de bununla temizlenir."""
    return {}


SEVIYE_TAVAN = 1.0 - 1.5 / 1023.0   # seviye ayarından sonra en parlak girişin çıkışı: Parade 1022'yi aşmasın (Soft Clip yok)
SEVIYE_ALT = 1.5 / 1023.0           # en koyu girişin çıkışı: Parade 1'in altına inmesin


def seviye_cdl(c, uc=(0.0, 1.0)):
    """11 PARLAKLIK'ın tek işlemi: son ışık ayarı. Grafiğe göre siyah (bi→bo) ve beyaz (wi→wo) çizgilerine oturtma, YALNIZ Primaries
    (CDL Slope ve Offset, üç kanalda aynı; Gamma ve doygunluk nötr). Eğri yok. Aynı değer üç kanala gittiği için ton dönmez; siyah noktayı
    oynattığı için koyu renklerin doygunluğu biraz değişebilir (17 Aralık ölçümü: düz doğruda +%10–27, koyu kliplerde).
    uc: node 11 kapalıyken karenin ölçülen (en koyu, en parlak) değeri (0–1; bilinmiyorsa 0 ve 1). Soft Clip olmadığı için eğim ve
    kayma, bu iki uç da SEVIYE_ALT..SEVIYE_TAVAN içinde kalacak (Parade 1–1022) kadar kısılır; ölçüm ne kadar dar olursa ayar o kadar
    serbest olur. Dönen: cdl_yaz sözlüğü."""
    bi, wi, bo, wo = c[:4]
    alt, tavan = min(uc), max(uc)
    s = (wo - bo) / max(wi - bi, 0.05)
    s = min(s, (SEVIYE_TAVAN - SEVIYE_ALT) / max(tavan - alt, 0.05))
    s = min(1.6, max(0.6, s))
    o = bo - s * bi
    o = min(max(o, SEVIYE_ALT - s * alt), SEVIYE_TAVAN - s * tavan)
    return {"s": [round(s, 5)] * 3, "o": [round(o, 5)] * 3, "p": 1.0, "sat": 1.0}


SEVIYE_SABIT_ALT = 1.2 / 1023.0      # parade sabitleme: ölçülen en koyu kod 10 bitte 1'e,
SEVIYE_SABIT_TAVAN = 1021.8 / 1023.0  # en parlak kod 1022'ye yuvarlanır (±0,5 kod payı)
SEVIYE_S_TAVAN = 2.0                 # çok düz (sisli) karede bile Slope en çok 2: daha fazlası görüntüyü bozar, kısıtlı diye bildirilir


def seviye_sabit_cdl(uc, hedef_tavan=None, hedef_alt=None):
    """hedef_tavan: en parlak ucun gideceği seviye (0–1); None = SEVIYE_SABIT_TAVAN (kod 1022, eski kural). Sahneye göre Parade tavanı için (DURUM["parade_sahneye_gore"]).
    11 PARLAKLIK'ın görevi: Parade'i 1–1022'ye sabitlemek. uc: node 11 kapalıyken karenin TAM ölçülen (en koyu, en parlak) değeri
    (0–1, üç kanalın en küçüğü ve en büyüğü). Üç kanalda aynı Slope ve Offset (renk oynamaz): en koyu kod 1'e, en parlak kod 1022'ye
    gider; fazla yayılmış karede (örn. 0–1023) hafifçe sıkışır, düz karede açılır. Dönen: (cdl_yaz sözlüğü, "tam" | "kisitli") ya da
    ölçüm anlamsızsa (kare düz ya da boşsa) (None, "dar"). "kisitli": Slope sınıra dayandı, en koyu 1'de ama en parlak 1022'ye varmadı."""
    alt, tavan = min(uc), max(uc)
    if tavan - alt < 0.05:
        return None, "dar"
    a_ = SEVIYE_SABIT_ALT if hedef_alt is None else hedef_alt  # hedef_alt: en koyu ucun gideceği seviye (0–1); None = SEVIYE_SABIT_ALT (kod 1,2). Yalnız bilinçli mat look'ta (DURUM["mat_siyah"]) 70–130 kod
    s_tam = ((SEVIYE_SABIT_TAVAN if hedef_tavan is None else hedef_tavan) - a_) / (tavan - alt)
    s = min(SEVIYE_S_TAVAN, s_tam)
    o = a_ - s * alt
    return {"s": [round(s, 5)] * 3, "o": [round(o, 5)] * 3, "p": 1.0, "sat": 1.0}, ("tam" if s_tam <= SEVIYE_S_TAVAN else "kisitli")


# ------------------------------------------------------------------ stil karıştırma, dışa aktarım, PNG

def karistir(E1, E2, t):
    """İki stili karıştırır (t=0 → E1, t=1 → E2). Eğri Hermite olduğu için cy/cm karışımı eğrilerin karışımıdır."""
    t = c01(t)
    E = dict(E1)
    for k in ("cy", "cm", "sat", "spl", "hs", "hg", "mix"):
        E[k] = [a + (b - a) * t for a, b in zip(E1[k], E2[k])]
    E["ad"] = f"{E1['ad']} + %{t * 100:.0f} {E2['ad']}"
    return E


def look_fn(E, P):
    """Hızlı LOOK fonksiyonu (ton tablosu bir kez hesaplanır)."""
    P = dict(VARSAYILAN, **(P or {}))
    tab = hue_tablo(E, P)
    pre = on_lut(E, P)

    def f(r, g, b):
        if pre:
            r, g, b = pre(r, g, b)
        r, g, b = (node05(c01(v), E, P) for v in (r, g, b))
        r, g, b = node06(r, g, b, E, P)
        r, g, b = node07(r, g, b, E, P)
        r, g, b = node08(r, g, b, E, P, tab)
        return node09(r, P), node09(g, P), node09(b, P)
    return f


def tam_lut(path, E, P, T, k=None, w=0, d=1, n=33, baslik="Claude look"):
    """Set/monitör için tek parça LUT: (kamera log →) CST → DRT → LOOK. k=None: Rec.709 giriş."""
    lf = look_fn(E, P)
    if k is None:
        f = lf
    else:
        def f(r, g, b):
            x = cst_pixel(r, g, b, k, w, T)
            return lf(*drt_pixel(x[0], x[1], x[2], w, T, d))
    yaz_3d(path, f, n, baslik)
    return path


def cikis_lutleri(klasor):
    """Rec.709 Gamma 2.4'te yapılan grade için çıkış LUT'ları (Deliver öncesi son node ya da timeline node'u)."""
    os.makedirs(klasor, exist_ok=True)
    yol = {}
    yol["web"] = os.path.join(klasor, "Cikis_Web_YouTube_g2.4_to_g2.2.cube")
    yaz_1d(yol["web"], lambda x: c01(x) ** (2.4 / 2.2), baslik="Rec709 2.4 -> 2.2 (web, YouTube)")

    def srgb(x):
        L = c01(x) ** 2.4
        return 12.92 * L if L <= 0.0031308 else 1.055 * L ** (1 / 2.4) - 0.055
    yol["srgb"] = os.path.join(klasor, "Cikis_sRGB_bilgisayar.cube")
    yaz_1d(yol["srgb"], srgb, baslik="Rec709 2.4 -> sRGB")

    def sosyal(r, g, b):
        r, g, b = (c01(v) ** (2.4 / 2.2) for v in (r, g, b))
        Y = luma(r, g, b)
        return [c01(Y + 1.06 * (v - Y)) for v in (r, g, b)]
    yol["sosyal"] = os.path.join(klasor, "Cikis_Instagram_telefon.cube")
    yaz_3d(yol["sosyal"], sosyal, 33, "Rec709 2.4 -> telefon (2.2, doygunluk +6%)")
    return yol


# ------------------------------------------------------------------ HDR çıkış (aynı grade'in HDR versiyonu)
# Grade Rec.709 Gamma 2.4'te kalır; bu LUT'lar son adımda onu HDR kabına taşır.
# PQ: BT.2408 ölçeği (doğrusal 1.0 = 203 nit) orta tonlarda korunur, en üst ışıklar 600 nite yumuşakça açılır;
#     tipik beyaz (sinyal ~0.9) ~185 nit, %18 gri ~31 nit olur. HLG: beyaz %75 sinyal, genişletme yok (en güvenli).
M709_2020 = ((0.6274, 0.3293, 0.0433), (0.0691, 0.9195, 0.0114), (0.0164, 0.0880, 0.8956))
HDR_BEYAZ = 203.0   # nit, BT.2408 referans beyaz
HDR_TEPE = 600.0    # nit, ışıkların en çok çıkacağı yer (çoğu HDR ekran ve YouTube için güvenli)
HDR_DIZ = 0.7       # ekran-doğrusal değerde, ışık genişletmenin başladığı nokta


def _709_2020_lin(r, g, b):
    lin = [c01(v) ** 2.4 for v in (r, g, b)]
    return [sum(M709_2020[i][j] * lin[j] for j in range(3)) for i in range(3)]


def _y2020(c):
    return 0.2627 * c[0] + 0.6780 * c[1] + 0.0593 * c[2]


def hdr_nit(y):
    """Ekran-doğrusal parlaklık (0–1) → nit. Beyaz 203 nit; HDR_DIZ'den sonra ışıklar yumuşakça HDR_TEPE'ye açılır
    (eğim kesintisiz, tekdüze artan)."""
    y = max(y, 0.0)
    k = (HDR_TEPE - HDR_BEYAZ) / (1.0 - HDR_DIZ) ** 2
    return HDR_BEYAZ * y + (k * (y - HDR_DIZ) ** 2 if y > HDR_DIZ else 0.0)


def pq_kodla(nit):
    """SMPTE ST 2084 (PQ) ters EOTF: nit → 0–1 sinyal."""
    m1, m2 = 2610 / 16384, 2523 / 4096 * 128
    c1, c2, c3 = 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32
    yp = (max(nit, 0.0) / 10000.0) ** m1
    return ((c1 + c2 * yp) / (1 + c3 * yp)) ** m2


def hlg_oetf(e):
    """ARIB STD-B67 / BT.2100 HLG OETF: sahne-doğrusal (0–1) → sinyal."""
    a, b, c = 0.17883277, 0.28466892, 0.55991073
    e = max(e, 0.0)
    return math.sqrt(3 * e) if e <= 1 / 12 else a * math.log(12 * e - b) + c


def hdr_pq(r, g, b):
    c = _709_2020_lin(r, g, b)
    y = _y2020(c)
    f = hdr_nit(y) / y if y > 1e-6 else HDR_BEYAZ
    return [pq_kodla(v * f) for v in c]


def hdr_hlg(r, g, b):
    # beyaz → HLG %75 (sahne 0.265); ekran → sahne için HLG OOTF'nin tersi (gamma 1.2) parlaklıkta uygulanır
    c = _709_2020_lin(r, g, b)
    y = _y2020(c)
    f = 0.26497 * y ** (1 / 1.2) / y if y > 1e-6 else 0.26497
    return [hlg_oetf(v * f) for v in c]


def hdr_lutleri(klasor, n=33):
    os.makedirs(klasor, exist_ok=True)
    yol = {"pq": os.path.join(klasor, "Cikis_HDR10_PQ_Rec2020_203nit_isik600.cube"),
           "hlg": os.path.join(klasor, "Cikis_HDR_HLG_Rec2020_beyaz75.cube")}
    yaz_3d(yol["pq"], hdr_pq, n, "Rec709 2.4 -> Rec.2100 PQ (BT.2408 olcegi 203 nit, isiklar 600 nite acilir)")
    yaz_3d(yol["hlg"], hdr_hlg, n, "Rec709 2.4 -> Rec.2100 HLG (BT.2408, beyaz %75)")
    return yol


def png_bytes(w, h, rgb):
    """8-bit RGB baytlarından PNG (numpy/PIL olmadan)."""
    import struct
    import zlib

    def parca(tip, veri):
        return struct.pack(">I", len(veri)) + tip + veri + struct.pack(">I", zlib.crc32(tip + veri) & 0xFFFFFFFF)
    satir = w * 3
    ham = b"".join(b"\x00" + bytes(rgb[y * satir:(y + 1) * satir]) for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + parca(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + parca(b"IDAT", zlib.compress(ham, 6)) + parca(b"IEND", b""))


# ------------------------------------------------------------------ ölçüm (thumbnail) ve açıklama

def olc(px):
    """px: [(r,g,b)] 0–1 ekran değerleri → kontrol için ölçüler."""
    Y = sorted(luma(*p) for p in px)
    n = len(Y)
    q = lambda f: Y[min(n - 1, max(0, int(f * (n - 1))))]
    ic = [p for p in px if luma(*p) > 0.008] or px  # letterbox / boş kenar (tam siyah) sayılmaz
    kan = [sorted(p[i] for p in ic) for i in range(3)]
    nk = len(ic)
    qk = lambda i, f: kan[i][min(nk - 1, max(0, int(f * (nk - 1))))]
    cs, ten, nr, ng, nb, cnt = [], [], 0.0, 0.0, 0.0, 0.0
    for r, g, b in px:
        y = luma(r, g, b)
        cb, cr = (b - y) / 1.8556, (r - y) / 1.5748
        c = math.hypot(cb, cr)
        cs.append(c)
        h = math.degrees(math.atan2(cr, cb)) % 360.0
        if 0.03 < c < 0.3 and 0.15 < y < 0.85 and abs((h - 123.0 + 180.0) % 360.0 - 180.0) < 25:
            ten.append(h)
    medc = sorted(cs)[len(cs) // 2]
    uc = [sum(p[i] <= 1 / 255 for p in px) / n for i in range(3)]
    uc += [sum(p[i] >= 254 / 255 for p in px) / n for i in range(3)]
    for (r, g, b), c in zip(px, cs):
        y = luma(r, g, b)
        if c <= medc and 0.12 < y < 0.88:
            nr, ng, nb, cnt = nr + r, ng + g, nb + b, cnt + 1
    cnt = cnt or 1.0
    return {"q005": q(0.005), "q10": q(0.10), "q50": q(0.5), "q90": q(0.9), "q995": q(0.995),
            "taban": [qk(i, 0.002) for i in range(3)], "tavan": [qk(i, 0.998) for i in range(3)],
            "n": [nr / cnt, ng / cnt, nb / cnt], "sat": sum(cs) / len(cs),
            "ten_aci": (sum(ten) / len(ten)) if len(ten) > 0.01 * len(px) else None, "ten_oran": len(ten) / len(px),
            "rgb_uclar": uc}


RENK_ADI = [(15, "mor"), (50, "magenta/pembe"), (103, "kirmizi"), (135, "turuncu"), (150, "amber/altin"), (172, "sari"),
            (230, "yesil"), (255, "teal"), (283, "camgobegi"), (330, "mavi"), (352, "mavi")]


def renk_adi(aci):
    return min(RENK_ADI, key=lambda a: abs((aci - a[0] + 180) % 360 - 180))[1]


def acikla(E, P):
    """Ders modu: her node'un bu ayarlarla ne yaptığını sade Türkçe anlatır."""
    P = dict(VARSAYILAN, **(P or {}))
    g = P["guc"]
    L = [f"Stil: {E['ad']} (guc {g:.2f}). {E.get('tarif', '')}"]
    if E.get("lut_yol"):
        L.append(f"Look tarifi ({E.get('kaynak', '')}), %{g * 100:.0f} güçle 05–08. node'larda; Rec.709 girişe göre yapılmış. "
                 "85 Look Seti: panelin kendi araçlarına uydurulmuş tarif, LUT dosyası yok.")
    orta = curve1(0.5, E["cy"], E["cm"])
    sy, by = curve1(0.0, E["cy"], E["cm"]), curve1(1.0, E["cy"], E["cm"])
    L.append(f"05 KONTRAST: egri siyahi {sy * 1023:.0f}'e, beyazi {by * 1023:.0f}'e, ortayi {orta * 1023:.0f}'e tasiyor (10-bit)"
             + (f"; ustune kontrast {P['kontrast']:+.2f}" if P["kontrast"] else "")
             + (f", siyah {P['siyah']:+.3f}" if P["siyah"] else "") + (f", beyaz {P['beyaz']:+.3f}" if P["beyaz"] else "")
             + ". Resolve'da: Curves > Custom.")
    S = E["sat"]
    L.append(f"06 DOYGUNLUK: genel x{(1 + g * (S[0] - 1)) * P['doy']:.2f}, golge x{(1 + g * (S[1] - 1)) * P['gdoy']:.2f}, "
             f"isik x{(1 + g * (S[3] - 1)) * P['idoy']:.2f}. Resolve'da: Color Warper ya da Lum vs Sat.")
    D = E["spl"]
    par = []
    for ad, (cb, cr), (ak, mk) in (("golge", (D[0], D[1]), ("gaci", "gmik")), ("orta", (D[2], D[3]), (None, None)), ("isik", (D[4], D[5]), ("iaci", "imik"))):
        cb, cr = g * cb, g * cr
        if ak and P[mk]:
            b_, r_ = aci_vec(P[ak], P[mk])
            cb, cr = cb + b_, cr + r_
        m = math.hypot(cb, cr) * 200
        if m > 0.3:
            par.append(f"{ad} {renk_adi(math.degrees(math.atan2(cr, cb)) % 360)} %{m:.1f}")
    if P["sicaklik"]:
        par.append(f"genel {'sicak' if P['sicaklik'] > 0 else 'soguk'} %{abs(P['sicaklik']):.1f}")
    L.append("07 RENK AYRIMI: " + (", ".join(par) if par else "yok (notr)") + ". Resolve'da: Color Wheels (Lift/Gamma/Gain) ya da Log wheels.")
    sh, sg = hue_tablo(E, P)
    ad7 = ["magenta", "kirmizi", "ten/turuncu", "sari", "yesil", "teal", "mavi"]
    hp = [f"{ad7[i]} {sh[i]:+.0f}°" + (f" doy x{sg[i]:.2f}" if abs(sg[i] - 1) > 0.02 else "") for i in range(7)
          if abs(sh[i]) > 0.5 or abs(sg[i] - 1) > 0.02]
    L.append("08 RENK TONU: " + (", ".join(hp) if hp else "degisiklik yok") + ". Resolve'da: Hue vs Hue ve Hue vs Sat.")
    L.append(f"09 KORUMA: parade tabani {P['taban'] * 1023:.0f}, tavani {P['tavan'] * 1023:.0f} (yumusak). "
             f"Ten koruma {P['tenkoru']:.2f}, gokyuzu koruma {P['gokkoru']:.2f}: 06-08 bu bolgelere daha az dokunur.")
    return L


def cube_oku(path):
    """3D .cube okur → (n, [(r,g,b), ...]) (r en hızlı değişen)."""
    n, veri = 0, []
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for satir in fh:
            t = satir.strip().split()
            if not t or t[0].startswith("#"):
                continue
            if t[0] == "LUT_3D_SIZE":
                n = int(t[1])
            elif len(t) == 3:
                try:
                    veri.append((float(t[0]), float(t[1]), float(t[2])))
                except ValueError:
                    pass
    return n, veri


def cube_fn(path):
    """Okunan 3D LUT'u trilinear örnekleyen fonksiyon."""
    n, D = cube_oku(path)
    m = n - 1

    def f(r, g, b):
        x, y, z = c01(r) * m, c01(g) * m, c01(b) * m
        i, j, k = min(int(x), m - 1), min(int(y), m - 1), min(int(z), m - 1)
        fx, fy, fz = x - i, y - j, z - k
        out = [0.0, 0.0, 0.0]
        for dk, wk in ((0, 1 - fz), (1, fz)):
            for dj, wj in ((0, 1 - fy), (1, fy)):
                for di, wi in ((0, 1 - fx), (1, fx)):
                    w_ = wi * wj * wk
                    if w_:
                        v = D[(k + dk) * n * n + (j + dj) * n + (i + di)]
                        out[0] += w_ * v[0]
                        out[1] += w_ * v[1]
                        out[2] += w_ * v[2]
        return out
    return f


def tek_lut(path, E, P, T, k=None, w=0, d=1, giris_lut=None, n=33):
    """Tek node için hepsi bir arada LUT: (kamera CST → DRT | giriş LUT'u) → LOOK."""
    lf = look_fn(E, P)
    if giris_lut:
        gf = cube_fn(giris_lut)
        f = lambda r, g, b: lf(*gf(r, g, b))
    elif k is not None:
        def f(r, g, b):
            x = cst_pixel(r, g, b, k, w, T)
            return lf(*drt_pixel(x[0], x[1], x[2], w, T, d))
    else:
        f = lf
    yaz_3d(path, f, n, f"Claude tek node: {E['ad']}")
    return path


# ------------------------------------------------------------------ önizleme (stil galerisi)

def lut_fn(f, n=13):
    """f'i n³ ızgarada örnekler, trilinear örnekleyici döner (önizleme için hızlı)."""
    s = 1.0 / (n - 1)
    D = [f(ri * s, gi * s, bi * s) for bi in range(n) for gi in range(n) for ri in range(n)]
    m = n - 1

    def g(r, g_, b):
        x, y, z = c01(r) * m, c01(g_) * m, c01(b) * m
        i, j, k = min(int(x), m - 1), min(int(y), m - 1), min(int(z), m - 1)
        fx, fy, fz = x - i, y - j, z - k
        o0 = o1 = o2 = 0.0
        for dk, wk in ((0, 1 - fz), (1, fz)):
            for dj, wj in ((0, 1 - fy), (1, fy)):
                base = (k + dk) * n * n + (j + dj) * n + i
                w0, w1 = (1 - fx) * wj * wk, fx * wj * wk
                a, c = D[base], D[base + 1]
                o0 += w0 * a[0] + w1 * c[0]
                o1 += w0 * a[1] + w1 * c[1]
                o2 += w0 * a[2] + w1 * c[2]
        return o0, o1, o2
    return g


def kucult(w, h, raw, W=128, H=72):
    """8-bit RGB'yi W×H'ye küçültür (en yakın komşu)."""
    out = bytearray(W * H * 3)
    for y in range(H):
        sy = min(h - 1, int((y + 0.5) * h / H))
        for x in range(W):
            sx = min(w - 1, int((x + 0.5) * w / W))
            i, o = 3 * (sy * w + sx), 3 * (y * W + x)
            out[o:o + 3] = raw[i:i + 3]
    return W, H, bytes(out)


def onizleme(path, w, h, raw, f):
    """raw (8-bit RGB) → f uygulanmış PNG."""
    out = bytearray(len(raw))
    for i in range(0, w * h * 3, 3):
        if not i % (w * 30):
            NABIZ()
        r, g, b = f(raw[i] / 255.0, raw[i + 1] / 255.0, raw[i + 2] / 255.0)
        out[i], out[i + 1], out[i + 2] = int(c01(r) * 255 + 0.5), int(c01(g) * 255 + 0.5), int(c01(b) * 255 + 0.5)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(png_bytes(w, h, out))
    return path
