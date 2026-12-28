"""Öğren (17 Aralık, kullanıcı: "ben de sonra onun algılayamadığını düzenlediğim zaman onu öğrenip neyi yanlış eksik gördüğünü anlar";
"karışık node açabilirim… hem teknikte ne yapmışım hem de görüntüde ne yapmışım onu anlasın").

Panelin bıraktığı renk ile kullanıcının düzelttiği hal iki yoldan karşılaştırılır:
  * Teknik: Resolve'un timeline dışa aktarımı (.drt) her klibin etkin renk sürümünü node node taşır (pLmVerTable › etkin LmVersion ›
    Body, .drx'teki biçimle aynı). Node'lar adlarına göre eşlenir; eklenen, silinen node'lar ve değişen araç değerleri çıkarılır.
    Panelin dışındaki (adsız, karışık) node'lar da okunur.
  * Görüntü: aynı karenin panelin bıraktığı andaki ölçüsü ile şimdiki ölçüsü (orta ton, kontrast, doygunluk, sıcaklık, ten, Parade).
Bu modül Resolve'a dokunmaz: dosya ve ölçü alır, karşılaştırma ve ders döndürür. Saf Python."""
import hashlib
import html
import json
import os
import re
import struct
import time
import zipfile

import claude_renk_drx as X

TUR_AD = {X.DUZELTICI: "renk", X.ANAHTAR: "Key", X.NR: "Motion Effects"}
BILINEN = {X.DOYGUNLUK: "Saturation", X.LUM_MIX: "Lum Mix", X.LUT_TUR: "LUT", X.LUT_YOL: "LUT", X.HUE_HUE: "Hue vs Hue",
           X.HUE_SAT: "Hue vs Sat", X.LUM_SAT: "Lum vs Sat", X.SAT_SAT: "Sat vs Sat", X.KEY_CIKIS: "Key Output"}
for _i, _k in enumerate(X.EGRI_RGB):
    BILINEN[_k] = "Custom Curves " + "RGB"[_i]
for _i, _k in enumerate(X.MIKSER):
    BILINEN[_k] = f"RGB Mixer {_i + 1}"
for _i, _k in enumerate(X.KIRP_ALT):
    BILINEN[_k] = "Soft Clip alt " + "RGB"[_i]
for _i, _k in enumerate(X.KIRP_UST):
    BILINEN[_k] = "Soft Clip üst " + "RGB"[_i]
# Primaries: panelin SetCDL'i (Slope, Offset, Power) .drt'de 0x18 (Offset, varsayılan 0), 0x1D (Gain, 1) ve 0x22 (Gamma, 0) olarak
# görünüyor (11 PARLAKLIK: Offset ~0.01, Gain ~0.96; Rec.709 02 DENGE: Gain kanal kanal, Gamma tek değer). 0x7D'nin Lift olduğu tahmin;
# Resolve'da elle değiştirip doğrulanacak.
for _a, _ad in ((0x06000018, "Offset"), (0x0600001D, "Gain"), (0x06000022, "Gamma"), (0x0600007D, "Lift")):
    for _i in range(3):
        BILINEN[_a + _i] = f"{_ad} " + "RGB"[_i]
ESIK = 0.002  # bundan küçük değer farkı (yuvarlama, Resolve'un kendi kayması) değişiklik sayılmaz


# ------------------------------------------------------------------ .drt okuma

def _govde_ac(b):
    return X._ac(b) if b[:1] == b"\x81" else (b[1:] if b[:1] == b"\x80" else b)


def drt_renkleri(yol):
    """{(kanal, başlangıç karesi, klip adı): etkin renk sürümünün ham gövdesi (bytes)}. Birden çok sekans varsa (bileşik klip)
    en çok klibi olan ana timeline sayılır. Okunamayan klip atlanır."""
    with zipfile.ZipFile(yol) as z:
        en, metin = -1, ""
        for n in z.namelist():
            if n.startswith("SeqContainer/"):
                t = z.read(n).decode("utf-8", "replace")
                say = t.count("<Sm2TiVideoClip ")
                if say > en:
                    en, metin = say, t
    if "<VideoTrackVec>" not in metin:
        return {}
    vs = metin[metin.index("<VideoTrackVec>"):metin.index("</VideoTrackVec>")]
    H = {}
    for kanal, m in enumerate(re.finditer(r"<Sm2TiTrack DbId=.*?</Sm2TiTrack>", vs, re.S), 1):
        for c in re.finditer(r"<Sm2TiVideoClip DbId=.*?</Sm2TiVideoClip>", m.group(0), re.S):
            c = c.group(0)
            ad = re.search(r"<Name>(.*?)</Name>", c, re.S)
            bas = re.search(r"<Start>(\d+)</Start>", c)
            aktif = re.search(r"<pActive>(.*?)</pActive>", c)
            if not ad or not bas or not aktif:
                continue
            v = re.search(r'<ListMgt::LmVersion DbId="%s">.*?<Body>([0-9a-fA-F]*)</Body>' % re.escape(aktif.group(1)), c, re.S)
            if v and v.group(1):
                H[(kanal, int(bas.group(1)), html.unescape(ad.group(1)))] = bytes.fromhex(v.group(1))
    return H


def _deger(v):
    """Parametre değeri: tek ondalıklıysa sayı, değilse içeriğin kısa özeti (eğri, LUT yolu…)."""
    try:
        p = X.coz(v)
        f = [struct.unpack("<f", q)[0] for _, w, q in p if w == 5]
        if len(p) == 1 and f:
            return round(f[0], 5)
        s = [q for _, w, q in p if w == 2]
        if len(p) == 1 and s and all(32 <= c < 127 for c in s[0][:80]):
            return s[0].decode("ascii", "replace")[-60:]
    except Exception:
        pass
    return "#" + hashlib.sha1(v).hexdigest()[:10]


def parametreler(arac):
    """Node'un araç listesi (alan 9) → {"tür:kimlik": değer}."""
    P = {}
    for f, _, v in X.coz(arac or b""):
        if f != 1:
            continue
        d = X.coz(v)
        tur = X._al(d, 1)
        for a, b, c in d:
            if a != 6 or b != 2:
                continue
            for a2, _, c2 in X.coz(c):
                if a2 != 2:
                    continue
                for x, _, z in X.coz(c2):
                    if x == 3:
                        p = X.coz(z)
                        k, val = X._al(p, 1), X._al(p, 2)
                        if k is not None:
                            P[f"{tur}:{k:#x}"] = _deger(val or b"")
    return P


def dugumler(govde):
    """Renk sürümünün node'ları: [{"sira", "ad", "isaret", "tur" (44 düzeltici, 90 Layer Mixer…), "param", "fx"}]."""
    ust = X.coz(_govde_ac(govde))
    agac = X.coz(X._al(ust, 1) or b"")
    L = []
    for f, _, v in agac:
        if f != 7:
            continue
        d = X.coz(v)
        ad, isaret = X.ayir((X._al(d, 6) or b"").decode("utf-8", "replace"))
        try:
            fx = X._fx_adi(X._al(d, 10) or b"")
        except Exception:
            fx = None
        L.append({"sira": X._al(d, 1), "ad": ad, "isaret": isaret, "tur": X._al(d, 8), "param": parametreler(X._al(d, 9)), "fx": fx})
    return L


def imza(dugum):
    """Node listesinin kısa özeti: iki hal aynı mı."""
    return hashlib.sha1(json.dumps(dugum, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def param_adi(anahtar):
    tur, k = anahtar.split(":")
    ad = BILINEN.get(int(k, 16))
    return ad or f"{TUR_AD.get(int(tur), 'araç ' + tur)} {k}"


def _ayni(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= ESIK
    return a == b


def _kok(ad):
    return ad[:-2] if ad[-2:] in (" R", " G", " B") else ad


def varsayilanlar(*listeler):
    """Her parametrenin en sık görülen değeri (bütün node'larda): eğri, anahtar gibi sayı olmayan değerlerin varsayılanı yerine."""
    S = {}
    for L in listeler:
        for n in L:
            for p, v in n["param"].items():
                S.setdefault(p, {}).setdefault(json.dumps(v), 0)
                S[p][json.dumps(v)] += 1
    return {p: json.loads(max(d.items(), key=lambda x: x[1])[0]) for p, d in S.items()}


def araclar(n, vars_=None):
    """Node'da varsayılandan farklı görünen araçlar (bilinen adlarla). Yeni node'da her araç kayıtlı olduğundan yalnız değeri
    varsayılan olmayanlar sayılır: sayıda Gain/Saturation 1, diğerleri 0; sayı olmayanda en sık görülen değer."""
    L = set()
    for p, v in n["param"].items():
        ad = param_adi(p)
        if isinstance(v, float):
            if abs(v - (1.0 if ad.startswith(("Gain", "Saturation")) else 0.0)) <= ESIK:
                continue
        elif vars_ is None or vars_.get(p) == v:
            continue
        L.add(_kok(ad))
    return sorted(L)[:12]


def _al(n, p, V):
    """Parametrenin değeri; node'da kayıtlı değilse varsayılanı (en sık görülen değer, o da yoksa Gain/Saturation 1, diğerleri 0)."""
    if p in n["param"]:
        return n["param"][p]
    if p in V:  # en sık görülen değer: bütün node'larda çoğunlukla Resolve'un varsayılanı
        return V[p]
    return 1.0 if param_adi(p).startswith(("Gain", "Saturation")) else 0.0


def node_adi(n):
    return n["ad"] or f"adsız node {n['sira']}"


def fark(panel, kullanici):
    """Teknik fark: {"eklenen": [...], "silinen": [...], "degisen": [{"node", "param": [(ad, panel, kullanıcı)], "fx"}]}.
    Node'lar görünen adlarıyla eşlenir; adsız ya da adı tekrar eden node'lar sırasıyla."""
    def anahtar(L):
        say, out = {}, {}
        for n in L:
            a = n["ad"] or f"#{n['sira']}"
            say[a] = say.get(a, 0) + 1
            out[(a, say[a])] = n
        return out
    P, K = anahtar(panel), anahtar(kullanici)
    V = varsayilanlar(panel, kullanici)
    sonuc = {"eklenen": [], "silinen": [], "degisen": []}
    for a, n in K.items():
        if a not in P:
            G = {}
            for p, v in n["param"].items():
                if isinstance(v, float) and param_adi(p).startswith(("Gain", "Offset", "Gamma", "Lift")):
                    G.setdefault(_kok(param_adi(p)), []).append((1.0 if param_adi(p).startswith("Gain") else 0.0, v))
            sonuc["eklenen"].append({"node": node_adi(n), "tur": n["tur"], "fx": n["fx"], "araclar": araclar(n, V), "param_sayisi": len(n["param"]),
                                     "kanal_ayri": any(_ayri(L) for L in G.values())})
    for a, n in P.items():
        if a not in K:
            sonuc["silinen"].append({"node": node_adi(n)})
    for a, n in P.items():
        m = K.get(a)
        if not m:
            continue
        D = [(param_adi(p), _al(n, p, V), _al(m, p, V)) for p in sorted(set(n["param"]) | set(m["param"]))]
        D = [d for d in D if not _ayni(d[1], d[2])]
        if D or n["fx"] != m["fx"]:
            sonuc["degisen"].append({"node": node_adi(n), "param": D[:40], "fx": [n["fx"], m["fx"]] if n["fx"] != m["fx"] else None})
    return sonuc


# ------------------------------------------------------------------ görüntü ölçüsü

def olc(kare, ten=None):
    """Bitmiş karenin kısa ölçüsü (0–1): orta ton, %5 ve %95 parlaklık, doygunluk, kırmızı ve mavi payı, Parade uçları, ten ve
    grafiğin (Parade) şekli: her kanalın %1, %10, %50, %90 ve %99 noktası, kod (0–1023)."""
    if not kare:
        return None
    w, h, b = kare[0], kare[1], kare[2]
    adim = max(1, (w * h) // 2500)
    Y, S, R, B = [], 0.0, 0.0, 0.0
    K = ([], [], [])
    for i in range(0, w * h, adim):
        r, g, bb = b[3 * i] / 255.0, b[3 * i + 1] / 255.0, b[3 * i + 2] / 255.0
        K[0].append(r)
        K[1].append(g)
        K[2].append(bb)
        Y.append(0.2126 * r + 0.7152 * g + 0.0722 * bb)
        S += max(r, g, bb) - min(r, g, bb)
        t = (r + g + bb) or 1e-6
        R += r / t
        B += bb / t
    n = len(Y) or 1
    Y.sort()
    o = {"orta": round(Y[n // 2], 4), "p05": round(Y[int(0.05 * (n - 1))], 4), "p95": round(Y[int(0.95 * (n - 1))], 4),
         "doy": round(S / n, 4), "kirmizi": round(R / n, 4), "mavi": round(B / n, 4)}
    if len(kare) > 3 and kare[3]:
        o["uc"] = [round(kare[3][0] * 1023, 1), round(kare[3][1] * 1023, 1)]
    o["parade"] = {}
    for ad, L in zip("RGB", K):
        L.sort()
        o["parade"][ad] = [round(L[int(q * (len(L) - 1))] * 1023) for q in PARADE_NOKTA] if L else []
    if ten:
        o["ten"] = {"aci": round(ten["aci"], 1), "luma": round(ten["luma"], 4), "doy": round(ten.get("doy", 0.0), 4)}
    return o


PARADE_NOKTA = (0.01, 0.10, 0.50, 0.90, 0.99)  # grafiğin şekli: en alt, gölge, orta, aydınlık, en üst


def gorsel_fark(once, sonra):
    """Görüntüdeki fark (kod 0–1023 ve oran). Ölçülerden biri yoksa None."""
    if not once or not sonra:
        return None
    d = {"orta": round((sonra["orta"] - once["orta"]) * 1023, 1),
         "kontrast": round(((sonra["p95"] - sonra["p05"]) - (once["p95"] - once["p05"])) * 1023, 1),
         "doy_oran": round(sonra["doy"] / max(once["doy"], 1e-4) - 1, 3),
         "sicak": round((sonra["kirmizi"] - sonra["mavi"]) - (once["kirmizi"] - once["mavi"]), 4),
         "durak": round(_durak(once["orta"], sonra["orta"]), 2),
         "kontrast_oran": round((sonra["p95"] - sonra["p05"]) / max(once["p95"] - once["p05"], 1e-3) - 1, 3)}
    if once.get("ten") and sonra.get("ten"):
        d["ten_aci"] = round(sonra["ten"]["aci"] - once["ten"]["aci"], 1)
        d["ten_luma"] = round((sonra["ten"]["luma"] - once["ten"]["luma"]) * 1023, 1)
    if once.get("uc") and sonra.get("uc"):
        d["uc"] = [once["uc"], sonra["uc"]]
    P0, P1 = once.get("parade") or {}, sonra.get("parade") or {}
    if all(len(P0.get(c, [])) == 5 and len(P1.get(c, [])) == 5 for c in "RGB"):
        d["parade"] = {bolge: [P1[c][j] - P0[c][j] for c in "RGB"] for j, bolge in enumerate(("alt", "golge", "orta", "isik", "ust"))}
    return d


def _durak(a, b):
    """Ekran parlaklığındaki farkın yaklaşık durak karşılığı (1 durak ≈ parlaklığın %30'u, panelin fon eşitlemesiyle aynı)."""
    return (b - a) / max(0.3 * (a + b) / 2, 0.02)


def ders_cumleleri(teknik, gorsel):
    """Kullanıcının düzeltmesinden okunanlar, Türkçe kısa cümleler: önce görüntüde ne oldu (ölçü), sonra teknikte ne yapıldı (node'lar).
    Görüntüdeki her değişiklik ayrı bir istek değildir (log'da pozlama kontrastı ve doygunluğu da artırır); niyet teknikten okunur."""
    S, V = [], []
    g = gorsel or {}
    if abs(g.get("orta", 0)) >= 12:
        V.append(f"orta tonlar {'aydınlandı' if g['orta'] > 0 else 'karardı'} ({g['orta']:+.0f} kod, yaklaşık {g['durak']:+.1f} durak)")
    if abs(g.get("kontrast", 0)) >= 20:
        V.append(f"kontrast {'arttı' if g['kontrast'] > 0 else 'azaldı'} (aydınlık–gölge aralığı {g['kontrast']:+.0f} kod)")
    if abs(g.get("doy_oran", 0)) >= 0.06:
        V.append(f"doygunluk {'arttı' if g['doy_oran'] > 0 else 'azaldı'} (%{g['doy_oran'] * 100:+.0f})")
    if abs(g.get("sicak", 0)) >= 0.006:
        V.append("renk " + ("ısındı" if g["sicak"] > 0 else "soğudu"))
    if abs(g.get("ten_aci", 0)) >= 3:
        V.append(f"ten {'sarıya' if g['ten_aci'] > 0 else 'kırmızıya'} kaydı ({g['ten_aci']:+.0f}°)")
    if abs(g.get("ten_luma", 0)) >= 15:
        V.append(f"yüz {'aydınlandı' if g['ten_luma'] > 0 else 'karardı'} ({g['ten_luma']:+.0f} kod)")
    if g.get("uc"):
        (a0, a1), (b0, b1) = g["uc"]
        if abs(b0 - a0) >= 8 or abs(b1 - a1) >= 8:
            V.append(f"Parade {a0:.0f}–{a1:.0f} → {b0:.0f}–{b1:.0f}")
    V += parade_cumleleri(g.get("parade"))
    if V:
        S.append("görüntüde " + ", ".join(V))
    for e in (teknik or {}).get("eklenen", []):
        S.append(f"yeni node: {e['node']}" + (f" ({', '.join(e['araclar'][:5])})" if e["araclar"] else "") + (f" · {e['fx']}" if e["fx"] else ""))
    for e in (teknik or {}).get("silinen", []):
        S.append(f"node'u kaldırdın: {e['node']}")
    for e in (teknik or {}).get("degisen", []):
        G = {}
        for a, p, k in e["param"]:
            G.setdefault(_kok(a), []).append((p, k))
        parca = []
        for a, L in list(G.items())[:5]:
            P_, K_ = [p for p, _ in L], [k for _, k in L]
            if all(isinstance(v, float) for v in P_ + K_):
                o1, o2 = sum(P_) / len(P_), sum(K_) / len(K_)
                parca.append(f"{a} {o1:.3f} → {o2:.3f}" + (" (kanallar ayrı)" if _ayri(L) else ""))
            else:
                parca.append(f"{a} değişti")
        ozet = ", ".join(parca) + (f" ve {len(G) - 5} araç daha" if len(G) > 5 else "")
        S.append(f"{e['node']}: {ozet}" + (f" · efekt {e['fx'][0]} → {e['fx'][1]}" if e.get("fx") else ""))
    return S


def parade_cumleleri(P):
    """Grafikteki (Parade) değişim, bölge bölge: üç kanal birlikte kaydıysa ışık, biri ayrıldıysa renk kayması."""
    T = []
    for bolge, ad in (("golge", "gölgeler"), ("orta", "orta ton"), ("isik", "aydınlıklar")):
        D = (P or {}).get(bolge)
        if not D:
            continue
        if max(D) - min(D) < 8:
            m = sum(D) / 3
            T.append((ad, f"{m:+.0f} kod" if abs(m) >= 10 else None))
        else:
            t = ", ".join(f"{dict(R='kırmızı', G='yeşil', B='mavi')[c]} {v:+.0f}" for c, v in zip("RGB", D) if abs(v) >= 8)
            if min(D) >= 8 or max(D) <= -8:  # üçü aynı yöne: ışık değişimi, kanallar farklı ölçüde (Gain her kanalı kendi seviyesiyle çarpar)
                T.append((ad, f"{sum(D) / 3:+.0f} kod ({t})"))
            else:
                T.append((ad, t + " kod" if t else None))
    T = [(a, t) for a, t in T if t]
    if len(T) == 3 and len({t for _, t in T}) == 1:
        return [f"Parade'de bütün grafik {T[0][1]}"]
    return [f"Parade'de {a} {t}" for a, t in T]


def _ayri(L):
    """R, G, B değişimleri birbirinden farklı mı (renk ayarı), yoksa üçü birlikte mi (ışık)."""
    d = [k - p for p, k in L if isinstance(p, float) and isinstance(k, float)]
    return len(d) > 1 and max(d) - min(d) > 0.004


DOYGUNLUK_ARAC = ("Saturation", "Hue vs Sat", "Lum vs Sat", "Sat vs Sat", "Color Boost")
RENK_ARAC = ("RGB Mixer", "Hue vs Hue")


def turler(teknik):
    """Kullanıcının hangi tür ayara dokunduğu (niyet): "doygunluk", "renk" (kanallar ayrı ya da renk araçları), "kontrast" (eğri,
    Soft Clip ya da KONTRAST node'u). Yalnız ışık (üç kanal birlikte) boş küme döner: parlaklık her düzeltmeden öğrenilir."""
    T = set()
    for e in (teknik or {}).get("degisen", []):
        G = {}
        for a, p, k in e["param"]:
            G.setdefault(_kok(a), []).append((p, k))
            if a.startswith(DOYGUNLUK_ARAC):
                T.add("doygunluk")
            if a.startswith(RENK_ARAC):
                T.add("renk")
            if a.startswith(("Custom Curves", "Soft Clip")) or "KONTRAST" in e["node"]:
                T.add("kontrast")
        if any(_ayri(L) for a, L in G.items() if a.startswith(("Gain", "Offset", "Gamma", "Lift"))):
            T.add("renk")
        if any(len({str(k) for _, k in L}) > 1 for a, L in G.items() if a.startswith("Custom Curves") and len(L) == 3):
            T.add("renk")
    for e in (teknik or {}).get("eklenen", []):
        for a in e["araclar"]:
            if a.startswith(DOYGUNLUK_ARAC):
                T.add("doygunluk")
            if a.startswith(RENK_ARAC):
                T.add("renk")
            if a.startswith(("Custom Curves", "Soft Clip")):
                T.add("kontrast")
        if e.get("kanal_ayri"):
            T.add("renk")
    return T


# ------------------------------------------------------------------ proje dersleri

def ders_oku(yol):
    try:
        with open(yol, encoding="utf-8") as fh:
            D = json.load(fh)
        return D if isinstance(D.get("klip"), dict) else {"surum": 2, "klip": {}}
    except (OSError, ValueError, AttributeError):
        return {"surum": 2, "klip": {}}


def ders_ekle(yol, anahtar, kamera, gorsel, teknik, imza_=None, ad=None, neden=None, kimlik=None):
    """Projenin ders dosyasına bir klibin düzeltmesi yazılır. Klip başına yalnız son düzeltme tutulur (aynı klip yeniden öğretilirse
    eskisinin yerine geçer, ortalama iki kez saymaz)."""
    D = ders_oku(yol)
    D["klip"][anahtar] = {"ad": ad, "kamera": kamera or "?", "imza": imza_,
                          "gorsel": {a: v for a, v in (gorsel or {}).items() if a != "uc"}, "turler": sorted(turler(teknik)),
                          "node": sorted({e["node"] for e in (teknik or {}).get("degisen", [])}),
                          "eklenen": sorted({a for e in (teknik or {}).get("eklenen", []) for a in (e["araclar"] or ["(araçsız)"])})}
    if neden:  # 19 Aralık: düzeltmenin nedeni (claude_renk_ders.neden_cikar), klibin kaynak kimliği ve zamanı: aynı klibe ve benzerlerine yorumlayarak uygulanır
        D["klip"][anahtar].update(neden=neden, kimlik=kimlik, zaman=time.strftime("%Y-%m-%dT%H:%M:%S"))
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    with open(yol, "w", encoding="utf-8") as fh:
        json.dump(D, fh, ensure_ascii=False, indent=1)
    return D


AYAR_BIRIM = {"parlak": ("durak", 0.4, None), "kontrast": ("kontrast_oran", 0.10, "kontrast"), "doygunluk": ("doy_oran", 0.15, "doygunluk"),
              "isi": ("sicak", 0.02, "renk")}
# GZ.denge_ekle birimleri: parlak 1 = 0.4 durak (PARLAK_DURAK), kontrast 1 = %10, doygunluk 1 = %15; isi 1 ≈ kırmızı–mavi payı farkında
# 0.02 (yaklaşık, temkinli). Üçüncü alan: o ayarı öğrenmek için kullanıcının dokunmuş olması gereken tür (turler); yoksa görüntüdeki
# değişim başka bir ayarın yan etkisidir (log'da pozlama kontrastı ve doygunluğu da artırır) ve öğrenilmez.


def ders_birlestir(L):
    """Birden çok projenin dersleri tek ders dosyası gibi (projeler arası öğrenme için)."""
    D = {"surum": 2, "klip": {}}
    for i, x in enumerate(L):
        for a, k in (x or {}).get("klip", {}).items():
            D["klip"][f"{i}|{a}"] = k
    return D


def ders_ayari(D, kamera, en_az=3, yarim=0.5, sinir=0.6):
    """Bu kameradaki düzeltmelerden öğrenilen ölçülü ayar (GZ.denge_ekle biçiminde: parlak, kontrast, doygunluk, isi). Her ayar için en az
    3 klip (kontrast, doygunluk ve ısıda kullanıcının o türe gerçekten dokunduğu klipler) aynı yöne gitmeli: üçte ikisi (ısıda hepsi).
    Ortalamanın yarısı alınır, her biri ±0.6'da kalır: tek tük düzeltme ya da kararsızlık kalıcı alışkanlığa dönmesin. Yetersizse {}."""
    L = [k for k in (D or {}).get("klip", {}).values() if k.get("kamera") == (kamera or "?") and k.get("gorsel")]
    A = {}
    for ad, (alan, birim, tur) in AYAR_BIRIM.items():
        V = [k["gorsel"][alan] for k in L if alan in k["gorsel"] and (tur is None or tur in k.get("turler", []))]
        if len(V) < en_az:
            continue
        ayni = max(sum(v > 0 for v in V), sum(v < 0 for v in V))
        if ayni * 3 < 2 * len(V) or (ad == "isi" and ayni < len(V)):
            continue
        v = yarim * (sum(V) / len(V)) / birim
        if abs(v) >= 0.06:
            A[ad] = round(max(-sinir, min(sinir, v)), 2)
    return A


def isik_kaydir(A):
    """Öğrenilen parlaklığın durak karşılığı: panelin ışık hedef bandı bu kadar kaydırılır (yoksa ölçüm turları dersi geri alır)."""
    return 0.4 * (A or {}).get("parlak", 0.0)


def ayar_yaz(A):
    ad = {"parlak": ("biraz aydınlık", "biraz karanlık"), "kontrast": ("kontrast artı", "kontrast eksi"),
          "doygunluk": ("doygunluk artı", "doygunluk eksi"), "isi": ("biraz sıcak", "biraz soğuk")}
    return ", ".join(f"{ad[a][0 if v > 0 else 1]} ({v:+.2f})" for a, v in A.items() if a in ad)


def ders_ozeti(D):
    """Proje derslerinin kısa özeti (günlük ve yerel yapay zekâ için). Kontrast, doygunluk ve sıcaklık yalnız o türe dokunulan
    kliplerden yazılır."""
    K = {}
    for k in (D or {}).get("klip", {}).values():
        K.setdefault(k.get("kamera", "?"), []).append(k)
    S = []
    for kam, L in sorted(K.items()):
        p = []
        for alan, tur, fmt, esik, kat in (("durak", None, "orta ton ortalama {:+.1f} durak", 0.1, 1), ("kontrast_oran", "kontrast", "kontrast %{:+.0f}", 0.04, 100),
                                          ("doy_oran", "doygunluk", "doygunluk %{:+.0f}", 0.04, 100)):
            V = [k["gorsel"][alan] for k in L if k.get("gorsel") and alan in k["gorsel"] and (tur is None or tur in k.get("turler", []))]
            if V and abs(sum(V) / len(V)) >= esik:
                p.append(fmt.format(sum(V) / len(V) * kat))
        V = [k["gorsel"]["sicak"] for k in L if k.get("gorsel") and "sicak" in k["gorsel"] and "renk" in k.get("turler", [])]
        if V and abs(sum(V) / len(V)) >= 0.004:
            p.append("daha sıcak" if sum(V) > 0 else "daha soğuk")
        S.append(f"{kam}: {len(L)} klip düzeltildi" + (" · " + ", ".join(p) if p else ""))
    E, N = {}, {}
    for k in (D or {}).get("klip", {}).values():
        for a in k.get("eklenen", []):
            E[a] = E.get(a, 0) + 1
        for a in k.get("node", []):
            N[a] = N.get(a, 0) + 1
    if N:
        S.append("en çok dokunduğun node'lar: " + ", ".join(f"{a} ({n})" for a, n in sorted(N.items(), key=lambda x: -x[1])[:5]))
    if E:
        S.append("elle eklediğin node'larda en çok: " + ", ".join(f"{a} ({n})" for a, n in sorted(E.items(), key=lambda x: -x[1])[:5]))
    return S
