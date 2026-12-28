"""Referans: video ya da fotoğraflardan kare alır, renk kartını çıkarır, look katmanını karta yaklaştırır.
Resolve'a dokunmaz; saf Python. Kare çözümü macOS'un kendi araçlarıyla (AVFoundation, sips) yapılır."""
import json
import math
import os
import subprocess
import sys

import claude_renk_goz as GZ

VIDEO = (".mp4", ".mov", ".m4v")
FOTO = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".webp", ".bmp", ".gif")
HUE_C = (45.0, 100.0, 128.0, 168.0, 220.0, 270.0, 335.0)  # motorun ton merkezleri: magenta, kırmızı, ten, sarı, yeşil, teal, mavi
TON_AD = ("magenta", "kırmızı", "ten", "sarı", "yeşil", "teal", "mavi")
Q_YER = (0.002, 0.02, 0.06, 0.12, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.88, 0.94, 0.98, 0.998)
KARE_JS = """ObjC.import('AVFoundation'); ObjC.import('CoreMedia'); ObjC.import('AppKit');
function run(a){
  $.NSBundle.bundleWithPath('/System/Library/Frameworks/AVFoundation.framework').load;
  var v=$.NSClassFromString('AVURLAsset').URLAssetWithURLOptions($.NSURL.fileURLWithPath(a[0]),$());
  var g=$.NSClassFromString('AVAssetImageGenerator').assetImageGeneratorWithAsset(v);
  g.appliesPreferredTrackTransform=true; g.maximumSize=$.NSMakeSize(640,640);
  var t=v.duration, d=parseInt(t.value), o=t.timescale, n=parseInt(a[2]), say=0;
  if(!(d>0)) return '0';
  for(var i=0;i<n;i++){
    var c=g.copyCGImageAtTimeActualTimeError($.CMTimeMake(Math.floor(d*(i+0.5)/n),o),null,null);
    if(!c) continue;
    var r=$.NSBitmapImageRep.alloc.initWithCGImage(c), p=r.representationUsingTypeProperties(4,$());
    if(p.writeToFileAtomically(a[1]+'/k'+('0'+i).slice(-2)+'.png',true)) say++;
  }
  return ''+say; }"""


class ReferansHatasi(Exception):
    """Panelde gösterilebilen hata."""


def kareler(yollar, klasor, adet=6):
    """Verilen video ve fotoğraflardan kareler: klasöre sRGB, sıkıştırmasız TIFF yazar ve yollarını döner."""
    if sys.platform != "darwin":
        raise ReferansHatasi("Dosyadan referans şimdilik yalnız Mac'te çalışıyor.")
    ham = []
    for no, y in enumerate(yollar[:24]):
        uz = os.path.splitext(y)[1].lower()
        if uz in VIDEO:
            d = os.path.join(klasor, f"v{no}")
            os.makedirs(d)
            c = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", KARE_JS, y, d, str(adet)], capture_output=True, text=True, timeout=120)
            k = sorted(os.path.join(d, f) for f in os.listdir(d))
            if not k:
                raise ReferansHatasi(f"{os.path.basename(y)} açılamadı. MP4 ya da MOV (H.264, HEVC, ProRes) kullan." + (f" {c.stderr.strip()[:120]}" if c.stderr.strip() else ""))
            ham += k
        elif uz in FOTO:
            ham.append(y)
        else:
            raise ReferansHatasi(f"{os.path.basename(y)} desteklenmiyor. Video: MP4, MOV. Fotoğraf: JPG, PNG, HEIC, TIFF.")
    cikti = []
    for i, y in enumerate(ham):
        t = os.path.join(klasor, f"t{i:02d}.tif")
        subprocess.run(["/usr/bin/sips", "-s", "format", "tiff", "-s", "formatOptions", "none", "--matchTo",
                        "/System/Library/ColorSync/Profiles/sRGB Profile.icc", "--resampleHeightWidthMax", "640", y, "--out", t],
                       capture_output=True, timeout=60)
        if os.path.exists(t):
            cikti.append(t)
    if not cikti:
        raise ReferansHatasi("Dosyadan kare okunamadı.")
    return cikti


def sec(baslik):
    """macOS dosya penceresi; seçilen yollar. Vazgeçilirse []."""
    s = ('on run a\nset L to choose file with prompt (item 1 of a) of type {"public.movie", "public.image"} with multiple selections allowed\n'
         'set o to ""\nrepeat with f in L\nset o to o & POSIX path of f & linefeed\nend repeat\nreturn o\nend run')
    c = subprocess.run(["/usr/bin/osascript", "-e", s, baslik], capture_output=True, text=True, timeout=900)
    return [y for y in c.stdout.splitlines() if y]


# ------------------------------------------------------------------ renk kartı

def _sektor(a):
    return min(range(7), key=lambda i: abs((a - HUE_C[i] + 180) % 360 - 180))


def kart(px, ten):
    """Tek karenin renk kartı. px: (r, g, b) listesi; ten: yüzden ölçülen ten ya da None."""
    Y = sorted(GZ.luma(p) for p in px)
    n = len(Y) - 1
    S = [[0.0, 0.0, 0.0, 0.0] for _ in range(7)]  # ağırlık, cos, sin, doygunluk
    doy = []
    for p in px:
        y, (cb, cr) = GZ.luma(p), GZ.kroma(p)
        c = math.hypot(cb, cr)
        doy.append(c / max(y, 0.12))
        if c > 0.03 and y > 0.05:
            s, a = S[_sektor(math.degrees(math.atan2(cr, cb)) % 360)], math.atan2(cr, cb)
            s[0] += 1
            s[1] += math.cos(a)
            s[2] += math.sin(a)
            s[3] += c / max(y, 0.12)
    bolge = []
    for a, b in ((0.02, 0.25), (0.25, 0.65), (0.65, 0.97)):
        c = [k for k in (GZ.kroma(p) for p in px if a <= GZ.luma(p) < b) if math.hypot(*k) < 0.07]
        bolge.append([sum(v[i] for v in c) / len(c) for i in (0, 1)] if len(c) >= 0.02 * len(px) else None)
    return {"q": [Y[int(f * n)] for f in Q_YER], "siyah": sorted(min(p) for p in px)[int(0.002 * n)], "orta": Y[n // 2],
            "beyaz": sorted(max(p) for p in px)[int(0.998 * n)], "ten": ten, "bolge": bolge,
            "doy": [GZ.orta(doy, 0.5), GZ.orta(doy, 0.8)],
            "sektor": [{"pay": s[0] / len(px), "ton": math.degrees(math.atan2(s[2], s[1])) % 360, "doy": s[3] / s[0]} if s[0] else None for s in S]}


def birlestir(K):
    """Karelerin kartlarından ortak kart: uç kareler sonucu kaydırmasın diye ortancalar."""
    med = lambda L: GZ.orta([v for v in L if v is not None]) if any(v is not None for v in L) else None
    tenler = [k["ten"] for k in K if k["ten"]]
    bolge = []
    for j in range(3):
        L = [k["bolge"][j] for k in K if k["bolge"][j]]
        bolge.append([med([v[i] for v in L]) for i in (0, 1)] if L else None)
    sek = []
    for j in range(7):
        L = [k["sektor"][j] for k in K if k["sektor"][j]]
        t = sum(s["pay"] for s in L)
        if not t:
            sek.append(None)
            continue
        a = math.atan2(sum(s["pay"] * math.sin(math.radians(s["ton"])) for s in L), sum(s["pay"] * math.cos(math.radians(s["ton"])) for s in L))
        sek.append({"pay": t / len(K), "ton": math.degrees(a) % 360, "doy": sum(s["pay"] * s["doy"] for s in L) / t})
    return {"q": [med([k["q"][i] for k in K]) for i in range(len(Q_YER))], "siyah": med([k["siyah"] for k in K]), "orta": med([k["orta"] for k in K]),
            "beyaz": med([k["beyaz"] for k in K]), "ten": {a: med([t[a] for t in tenler]) for a in ("aci", "luma", "doy")} if tenler else None,
            "bolge": bolge, "doy": [med([k["doy"][i] for k in K]) for i in (0, 1)], "sektor": sek}


def palet(px, adet=6):
    """Görüntünün ana renkleri, koyudan açığa: [(hex, pay)] (k-means)."""
    ornek = px[::max(1, len(px) // 1500)]
    S = sorted(ornek, key=GZ.luma)
    M = [S[int((i + 0.5) * len(S) / adet)] for i in range(adet)]
    sayi = [1] * adet
    for _ in range(10):
        T = [[0.0, 0.0, 0.0, 0] for _ in M]
        for p in ornek:
            t = T[min(range(adet), key=lambda i: sum((a - b) ** 2 for a, b in zip(p, M[i])))]
            for i in range(3):
                t[i] += p[i]
            t[3] += 1
        M = [tuple(t[i] / t[3] for i in range(3)) if t[3] else m for t, m in zip(T, M)]
        sayi = [t[3] for t in T]
    L = sorted(zip(M, sayi), key=lambda v: GZ.luma(v[0]))
    return [("#" + "".join(f"{int(GZ.sinirla(v, 0, 1) * 255 + .5):02x}" for v in m), round(s / len(ornek), 3)) for m, s in L if s]


def log_gibi(k):
    """Referans renklendirilmemiş log görüntüye mi benziyor?"""
    return k["q"][0] > 0.07 and k["q"][-1] < 0.80 and k["doy"][1] < 0.16


def kart_yazisi(k):
    s = [f"siyah {k['siyah'] * 1023:.0f}", f"orta {k['orta'] * 1023:.0f}", f"beyaz {k['beyaz'] * 1023:.0f}"]
    if k["ten"]:
        s.append(f"yüz {k['ten']['luma'] * 1023:.0f}, ten {k['ten']['aci']:.0f}°")
    if k["bolge"][0]:
        cb, cr = k["bolge"][0]
        s.append("gölge " + ("nötr" if math.hypot(cb, cr) < 0.008 else "sıcak" if cr > cb else "soğuk"))
    if k["bolge"][2]:
        cb, cr = k["bolge"][2]
        s.append("ışık " + ("nötr" if math.hypot(cb, cr) < 0.008 else "sıcak" if cr > cb else "soğuk"))
    s.append("doygunluk " + ("düşük" if k["doy"][1] < 0.14 else "orta" if k["doy"][1] < 0.32 else "yüksek"))
    return " · ".join(s)


def mozaik(L, en=640):
    """Karelerden tek görsel (yapay zekâ ve kart için): [(w, h, raw)] → (w, h, raw), en çok 4 kare 2×2."""
    L = L[:1] if len(L) == 1 else [L[int((i + 0.5) * len(L) / min(4, len(L)))] for i in range(min(4, len(L)))]
    kol = 1 if len(L) == 1 else 2
    w = en // kol
    h = max(1, min(int(w * k[1] / k[0]) for k in L))
    sat = -(-len(L) // kol)
    out = bytearray(w * kol * h * sat * 3)
    for n, (kw, kh, raw) in enumerate(L):
        for y in range(h):
            sy = min(kh - 1, int(y * kw / w))
            o = ((n // kol * h + y) * w * kol + n % kol * w) * 3
            for x in range(w):
                i = (sy * kw + x * kw // w) * 3
                out[o + 3 * x:o + 3 * x + 3] = raw[i:i + 3]
    return w * kol, h * sat, bytes(out)


def kart_gorseli(moz, pal, serit=64):
    """Mozaiğin altına renk şeridi: paylaşılabilir renk kartı görseli."""
    w, h, raw = moz
    satir, x = bytearray(), 0
    top = sum(max(p, 0.04) for _, p in pal)
    for i, (hx, p) in enumerate(pal):
        s = w - x if i == len(pal) - 1 else int(w * max(p, 0.04) / top)
        satir += bytes.fromhex(hx[1:]) * s
        x += s
    return w, h + serit, raw + bytes(satir) * serit


# ------------------------------------------------------------------ karta yaklaştırma

def _yumusat(L):
    return [L[0]] + [(a + 2 * b + c) / 4 for a, b, c in zip(L, L[1:], L[2:])] + [L[-1]]


def ton_egrisi(ref, simdi, xler, oran=0.65):
    """Referansın kontrast biçimi: iki görüntünün parlaklık dağılımı uçlarına göre hizalanır, aradaki biçim farkının bir kısmı
    uygulanır. Yüzün parlaklığını 02 DENGE'nin pozlaması tutar (son node'da eğri yok, 17 Aralık). (y'ler, eğimler) döner."""
    u = lambda k: [(q - k["q"][0]) / max(0.2, k["q"][-1] - k["q"][0]) for q in k["q"]]
    a, b = u(simdi), u(ref)
    s0, s1 = simdi["q"][0], simdi["q"][-1]
    tut = 0.5  # genel parlaklık farkı 02 DENGE'nin işi (son node'da eğri yok): yalnız biçim kalsın
    c = math.log(tut) / math.log(GZ.sinirla(a[7], 0.08, 0.92)), math.log(tut) / math.log(GZ.sinirla(b[7], 0.08, 0.92))
    N = [(0.0, 0.0)]
    for i in range(1, len(a) - 1):
        x, hedef = a[i], (GZ.sinirla(b[i], 0, 1) ** c[1]) ** (1 / c[0])
        if x > N[-1][0] + 0.02 and x < 0.98:
            N.append((x, GZ.sinirla(x + oran * (hedef - x), N[-1][1] + 0.35 * (x - N[-1][0]), N[-1][1] + 2.2 * (x - N[-1][0]))))
    N.append((1.0, max(1.0, N[-1][1] + 0.01)))

    def f(x):
        z = (x - s0) / max(0.2, s1 - s0)
        if z <= 0 or z >= 1:
            return x
        for (x0, y0), (x1, y1) in zip(N, N[1:]):
            if z <= x1:
                return s0 + (s1 - s0) * min(1.0, y0 + (y1 - y0) * (z - x0) / (x1 - x0))
    Y = [x + v for x, v in zip(xler, _yumusat(_yumusat([f(x) - x for x in xler])))]  # fark yumuşar: noktalar eşit aralıklı değil
    for i in range(1, len(Y)):
        Y[i] = max(Y[i], Y[i - 1] + 0.25 * (xler[i] - xler[i - 1]))
    d = [(y1 - y0) / (x1 - x0) for x0, x1, y0, y1 in zip(xler, xler[1:], Y, Y[1:])]
    M = [d[0]] + [2 * p * q / (p + q) if p * q > 0 else 0.0 for p, q in zip(d, d[1:])] + [d[-1]]
    return Y, M


def look(E, ref, simdi, xler, guc=1.0, ilk=True):
    """Look katmanını (kontrast biçimi, doygunluk, gölge/orta/ışık tonu, ton ton renk) referans kartına yaklaştırır."""
    E = dict(E, spl=list(E["spl"]), sat=list(E["sat"]), hs=list(E["hs"]), hg=list(E["hg"]))
    guc = max(0.3, guc)
    if ilk:
        E["cy"], E["cm"] = ton_egrisi(ref, simdi, xler)
    for j, (a, b) in enumerate(zip(ref["bolge"], simdi["bolge"])):
        if a and b:
            for i in (0, 1):
                d = a[i] - b[i]
                if j == 0 and ((i == 0 and d > 0 and a[0] > 0) or (i == 1 and d < 0 and a[1] < 0)):
                    d = 0.0  # gölgeye mavi/teal taşınmaz (kullanıcının kuralı)
                E["spl"][2 * j + i] += 0.85 * d / guc
            # Soluk renklerin ortalamasına referansın duvarı, ağacı da girer: yeşile çekme en çok hafif bir iz bırakır, yoksa ten hastalıklı durur
            b_, r_ = E["spl"][2 * j:2 * j + 2]
            c, yesil = math.hypot(b_, r_), b_ < 0.004 and r_ < 0.002
            k = min(1.0, (0.010 if yesil else 0.035 if j < 2 else 0.05) / max(c, 1e-6))
            E["spl"][2 * j:2 * j + 2] = [b_ * k, r_ * k]
    oran = GZ.sinirla((ref["doy"][1] + 0.03) / (simdi["doy"][1] + 0.03), 0.6, 1.5) ** 0.6
    if ref["ten"] and simdi["ten"]:
        a, b = ref["ten"], simdi["ten"]
        ten = GZ.sinirla(a["doy"] * b["luma"] / max(a["luma"] * b["doy"], 1e-4), 0.7, 1.35)
        oran = (oran * ten * ten) ** (1 / 3)
    E["sat"][0] = GZ.sinirla(E["sat"][0] * (1 + (oran - 1) / guc), 0.35, 1.35)
    for j, (a, b) in enumerate(zip(ref["sektor"], simdi["sektor"])):
        if j == 2 or not a or not b or a["pay"] < 0.03 or b["pay"] < 0.02:
            continue
        E["hs"][j] = GZ.sinirla(E["hs"][j] + 0.6 * ((a["ton"] - b["ton"] + 180) % 360 - 180) / guc, -18, 18)
        g = GZ.sinirla(a["doy"] / max(b["doy"] * oran, 0.02), 0.6, 1.6) ** 0.5
        E["hg"][j] = GZ.sinirla(E["hg"][j] * (1 + (g - 1) / guc), 0.55, 1.4)
        E["hg"][j] = min(E["hg"][j], max(1.0, 1.65 / E["sat"][0]))  # ikisi birden yükselince renk neona döner
    return E


def ortak_look(L):
    """Birkaç klipte ayrı ayrı bulunan look'ların ortancası: klibin kendi içeriği look'u değiştirmesin."""
    med = lambda a: [GZ.orta(v) for v in zip(*(e[a] for e in L))]
    E = dict(L[0], **{a: med(a) for a in ("cy", "cm", "sat", "spl", "hs", "hg")})
    E["cy"] = [max(E["cy"][:i + 1]) for i in range(len(E["cy"]))]
    return E


def yakinlik(a, b):
    """İki kart ne kadar yakın (0–100) ve en büyük farklar. İçerik farklı olduğu için yalnız ton, doygunluk ve renk eğilimi sayılır."""
    F = []
    q = sum(abs(x - y) for x, y in zip(a["q"], b["q"])) / len(a["q"])
    F.append((min(30.0, 160 * q), "ışık dağılımı"))
    F.append((min(20.0, 60 * abs(a["doy"][1] - b["doy"][1])), "doygunluk"))
    for j, ad in enumerate(("gölge tonu", "orta ton rengi", "ışık tonu")):
        if a["bolge"][j] and b["bolge"][j]:
            F.append((min(15.0, 350 * math.hypot(*(x - y for x, y in zip(a["bolge"][j], b["bolge"][j])))), ad))
    if a["ten"] and b["ten"]:
        F.append((min(20.0, 80 * abs(a["ten"]["luma"] - b["ten"]["luma"]) + abs(a["ten"]["aci"] - b["ten"]["aci"])), "ten"))
    return max(0.0, 100 - sum(f for f, _ in F)), [ad for f, ad in sorted(F, reverse=True) if f > 5][:2]


# ------------------------------------------------------------------ klipler arası tutarlılık

def sahneler(K, esik=72):
    """Aynı sahneye ait klipler (son görüntüleri birbirine yakın ve aynı kamera): [[kimlik, …], …], yalnız 2 ve üstü."""
    G = []
    for kid, k in K.items():
        for g in G:
            if K[g[0]]["kamera"] == k["kamera"] and bool(K[g[0]]["kart"]["ten"]) == bool(k["kart"]["ten"]) and yakinlik(birlestir([K[x]["kart"] for x in g]), k["kart"])[0] >= esik:
                g.append(kid)
                break
        else:
            G.append([kid])
    return [g for g in G if len(g) > 1]


def sapma(k, ort):
    """Klibin kartı sahnesinin ortancasından ne kadar ayrı: (toplam puan, son bakış biçiminde küçük düzeltme)."""
    A, p = {}, 0.0
    if k["ten"] and ort["ten"]:
        d = ort["ten"]["luma"] - k["ten"]["luma"]
        p += abs(d) / 0.03
        if abs(d) > 0.015:
            A["parlak"] = GZ.sinirla(d / 0.045, -1.2, 1.2)
        q = [t["doy"] / max(t["luma"], 0.05) for t in (ort["ten"], k["ten"])]
        p += abs(q[0] - q[1]) / 0.04
        if abs(q[0] / q[1] - 1) > 0.12:
            A["doygunluk"] = GZ.sinirla((q[0] / q[1] - 1) / 0.3, -0.7, 0.7)
    c = [(a, b) for a, b in zip(ort["bolge"][1:], k["bolge"][1:]) if a and b]
    if c:
        cb, cr = (sum(a[i] - b[i] for a, b in c) / len(c) for i in (0, 1))
        p += math.hypot(cb, cr) / 0.012
        if abs(cr - cb) > 0.014:
            A["isi"] = GZ.sinirla((cr - cb) / 0.05, -0.6, 0.6)
    return p, A


# ------------------------------------------------------------------ ajans ve müşteri profilleri

PROFIL_SURUM = 1


def profil_oku(klasor):
    """{ajans: {müşteri: profil}}"""
    out = {}
    if os.path.isdir(klasor):
        for a in sorted(os.listdir(klasor)):
            d = os.path.join(klasor, a)
            for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
                try:
                    with open(os.path.join(d, f), encoding="utf-8") as fh:
                        p = profil_denetle(json.load(fh))
                    p["dosya"] = os.path.join(d, f)
                    out.setdefault(p["ajans"], {})[p["musteri"]] = p
                except (OSError, ValueError, KeyError, TypeError):
                    continue
    return out


def _sayilar(v, n):
    if not isinstance(v, list) or len(v) != n or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in v):
        raise ValueError("profil dosyası bozuk")
    return [float(x) for x in v]


def profil_denetle(p):
    """Başkasından gelen profil dosyası: yalnız bilinen alanlar, sınırlı metin ve sayı."""
    if not isinstance(p, dict) or p.get("tur") not in ("referans", "stil") or int(p.get("surum", 0)) > PROFIL_SURUM:
        raise ValueError("85 Color Lab profili değil ya da daha yeni bir sürümden")
    o = {"surum": PROFIL_SURUM, "tur": p["tur"], "ajans": str(p["ajans"]).strip()[:60], "musteri": str(p["musteri"]).strip()[:60],
         "not": str(p.get("not") or "")[:600], "palet": []}
    if not o["ajans"] or not o["musteri"]:
        raise ValueError("ajans ya da müşteri adı yok")
    for h in (p.get("palet") or [])[:8]:
        if isinstance(h, list) and len(h) == 2 and isinstance(h[0], str) and len(h[0]) == 7 and h[0][0] == "#":
            int(h[0][1:], 16)
            o["palet"].append([h[0], float(h[1])])
    if p.get("P"):
        o["P"] = {str(k)[:20]: float(v) for k, v in p["P"].items() if isinstance(v, (int, float)) and math.isfinite(v)}
    if p["tur"] == "referans":
        k = p["kart"]
        ikili = lambda v: None if v is None else _sayilar(v, 2)
        sek = [None if s is None else {a: float(s[a]) for a in ("pay", "ton", "doy")} for s in k["sektor"]]
        if len(sek) != 7 or len(k["bolge"]) != 3:
            raise ValueError("profil dosyası bozuk")
        o["kart"] = {"q": _sayilar(k["q"], len(Q_YER)), "siyah": float(k["siyah"]), "orta": float(k["orta"]), "beyaz": float(k["beyaz"]),
                     "ten": {a: float(k["ten"][a]) for a in ("aci", "luma", "doy")} if k.get("ten") else None,
                     "bolge": [ikili(v) for v in k["bolge"]], "doy": _sayilar(k["doy"], 2), "sektor": sek}
    else:
        o["stil"] = str(p["stil"])[:80]
        if p.get("E"):
            e = p["E"]
            o["E"] = {"ad": str(e.get("ad", o["musteri"]))[:80], **{a: _sayilar(e[a], n) for a, n in
                                                                    (("cy", 16), ("cm", 16), ("sat", 4), ("spl", 6), ("hs", 7), ("hg", 7), ("mix", 4))}}
    return o


# ------------------------------------------------------------------ öğrenilen zevk

TERCIH_P = {"kontrast": (0.0, "kontrast"), "doy": (1.0, "doygunluk"), "sicaklik": (0.0, "sıcaklık"), "siyah": (0.0, "siyah seviyesi"),
            "guc": (1.0, "stil gücü"), "tend": (1.0, "ten doygunluğu")}


def tercih_ogren(T, kimlik, P, taban):
    """Kullanıcının bir klipte elle bıraktığı son ayarlar. Aynı klibin kaydı yenilenir; son 80 klip tutulur.
    taban: o klip kurulurken zevkten zaten eklenmiş düzeltme."""
    K = [k for k in T.get("klipler", []) if k["id"] != kimlik]
    K.append({"id": kimlik, "P": {a: round(float(P.get(a, v)) - v, 4) for a, (v, _) in TERCIH_P.items()}, "taban": taban or {}})
    T["klipler"] = K[-80:]


def tercih_ayar(T):
    """Öğrenilen zevkin ölçülü karşılığı (son bakış ayarı biçiminde). En az 4 klipten sonra ve farkın yarısı kadar."""
    K = T.get("klipler", [])
    if len(K) < 4:
        return {}
    ort = lambda a: sum(k["P"].get(a, 0.0) for k in K) / len(K)
    top = lambda a: sum(k.get("taban", {}).get(a, 0.0) for k in K) / len(K)
    A = {"isi": top("isi") + 0.5 * ort("sicaklik") * 0.0025 / 0.012, "kontrast": top("kontrast") + 0.5 * ort("kontrast") * 5,
         "doygunluk": top("doygunluk") + 0.5 * ort("doy") / 0.15}
    return {a: round(GZ.sinirla(v, -0.6, 0.6), 2) for a, v in A.items() if abs(v) >= 0.06}


def tercih_yaz(T):
    """Yapay zekâya giden kısa zevk özeti."""
    s = [str(n)[:160] for n in T.get("notlar", [])[-8:]]
    K = T.get("klipler", [])
    if len(K) >= 4:
        for a, (v, ad) in TERCIH_P.items():
            o = sum(k["P"].get(a, 0.0) for k in K) / len(K)
            if abs(o) > (0.3 if a == "sicaklik" else 0.04):
                s.append(f"{ad} ayarını genelde {'artırıyor' if o > 0 else 'azaltıyor'}")
    if T.get("istekler"):
        s.append("son istekleri: " + " / ".join(str(i)[:80] for i in T["istekler"][-6:]))
    return "; ".join(s)
