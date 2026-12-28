"""Renk ve duygu seçerek look üretir (saf Python). Her üretilen look: MFY kütüphanesinden bir taban + seçilen rengin
orta ton / ışık tonu (07'nin eğrileri) + o rengin doygunluğu (Hue eğrisi) + duygunun kontrast, doygunluk ve siyah ayarı.
Gölgeye soğuk renk konmaz, ten koruması yüksek tutulur."""
import hashlib
import json
import math
import os
import random

# ad: (vectorscope açısı, motorun 7 tonundan öne çıkanlar, gölgeye de girer mi)
# 7 ton sırası: magenta, kırmızı, ten, sarı, yeşil, teal, mavi
RENKLER = {
    "Sarı": (170.0, (3,), True), "Turuncu": (137.0, (1, 3), True), "Kırmızı": (103.0, (1,), True),
    "Pembe": (62.0, (0, 1), False), "Mor": (22.0, (0, 6), False), "Mavi": (350.0, (6,), False), "Yeşil": (228.0, (4,), False),
}

# ad: (tabanda aranan {ölçü: hedef}, ayarlar)
DUYGULAR = {
    "Umutlu": ({"parlaklik": 0.0, "sicak": 0.025, "kontrast": 1.05}, {"siyah": 0.01, "doy": 1.06}),
    "Huzurlu": ({"kontrast": 0.98, "doy": 1.0}, {"kontrast": -0.12, "doy": 0.96}),
    "Romantik": ({"kontrast": 0.97, "sicak": 0.025}, {"kontrast": -0.10, "siyah": 0.015}),
    "Sıcak aile": ({"sicak": 0.04, "kontrast": 1.0}, {"sicaklik": 1.0, "kontrast": -0.05}),
    "Nostaljik": ({"doy": 0.95, "sicak": 0.02}, {"doy": 0.86, "siyah": 0.03, "beyaz": -0.03}),
    "Hüzünlü": ({"doy": 0.9, "parlaklik": -0.05, "sicak": -0.005}, {"doy": 0.80, "kontrast": -0.05}),
    "Yalnız": ({"doy": 0.88, "sicak": -0.008}, {"doy": 0.78, "kontrast": -0.08, "siyah": 0.015}),
    "Gizemli": ({"parlaklik": -0.065, "kontrast": 1.08}, {"kontrast": 0.10, "doy": 0.92}),
    "Gergin": ({"kontrast": 1.2, "doy": 0.95}, {"kontrast": 0.18, "doy": 0.90}),
    "Güçlü": ({"kontrast": 1.22, "sicak": 0.02}, {"kontrast": 0.22, "doy": 1.04}),
    "Coşkulu": ({"doy": 1.28, "parlaklik": -0.01}, {"doy": 1.18, "kontrast": 0.05}),
}
OLCEK = {"kontrast": 0.08, "doy": 0.10, "sicak": 0.018, "parlaklik": 0.025}   # ölçülerin birbirine göre ağırlığı
NOTR_P = {"kontrast": 0.0, "doy": 1.0, "siyah": 0.0, "beyaz": 0.0, "sicaklik": 0.0, "guc": 1.0}


def ozellikler(kit):
    """MFY_Ozellik.json: her kütüphane look'unun ölçülen kontrastı, doygunluğu, sıcaklığı, parlaklığı."""
    try:
        with open(os.path.join(kit, "MFY_Ozellik.json"), encoding="utf-8") as fh:
            return json.load(fh)["looklar"]
    except (OSError, ValueError, KeyError):
        return {}


def _tohum(*parca):
    return int(hashlib.md5("|".join(map(str, parca)).encode("utf-8")).hexdigest()[:12], 16)


def _uzaklik(o, duygular):
    if not o or not duygular:
        return 0.0
    return sum(sum(((o[k] - h) / OLCEK[k]) ** 2 for k, h in DUYGULAR[d][0].items()) for d in duygular) / len(duygular)


def _ten_ornekleri():
    """Koyudan açığa, soluktan doyguna cilt renkleri (vectorscope 119-127)."""
    out = []
    for y in (0.30, 0.45, 0.60, 0.72):
        for c, aci in ((0.055, 123), (0.085, 119), (0.11, 127), (0.14, 122)):
            cb, cr = c * math.cos(math.radians(aci)), c * math.sin(math.radians(aci))
            r, b = y + 1.5748 * cr, y + 1.8556 * cb
            out.append((r, (y - 0.2126 * r - 0.0722 * b) / 0.7152, b))
    return out


TEN_ORNEK = _ten_ornekleri()
TEN_ORTA, TEN_EN = 6.0, 20.0    # derece: ortancanın ve en kötü örneğin 123'ten izin verilen uzaklığı


def ten_sapmasi(f):
    """Look'tan geçen cilt örneklerinin (ortanca - 123, en büyük |açı - 123|)."""
    d = []
    for c in TEN_ORNEK:
        r, g, b = f(*c)
        y = 0.2126 * r + 0.7152 * g + 0.0722 * b
        a = math.degrees(math.atan2((r - y) / 1.5748, (b - y) / 1.8556))
        d.append((a - 123 + 180) % 360 - 180)
    s = sorted(d)
    return (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2, max(map(abs, d))


def ten_uydur(taban, spl, hg, P, kur):
    """Cilt kayıyorsa rengin ve ayarın gücünü %20'şer azaltır. kur(E) -> look fonksiyonu.
    (spl, hg, P, uygun mu, puan) döner."""
    en_iyi = None
    for k in (1.0, 0.8, 0.64, 0.5, 0.4):
        s = [round(v * k, 5) for v in spl]
        h = [round(1 + (v - 1) * k, 3) for v in hg]
        Q = dict(P)
        if k < 1:
            Q.update(doy=round(1 + (P.get("doy", 1.0) - 1) * k, 3), kontrast=round(P.get("kontrast", 0.0) * k, 3),
                     sicaklik=round(P.get("sicaklik", 0.0) * k, 3))
        orta, en = ten_sapmasi(kur(dict(taban, spl=s, hg=h, P=Q)))
        puan = abs(orta) + 0.3 * en
        if en_iyi is None or puan < en_iyi[4]:
            en_iyi = (s, h, Q, False, puan)
        if abs(orta) <= TEN_ORTA and en <= TEN_EN:
            return s, h, Q, True, puan
    return en_iyi


def _ton(renkler, guc, rng, kast=(0.0, 0.0)):
    """spl (gölge, orta, ışık için Cb, Cr) ve 7 tonun doygunluk çarpanı. kast: taban look'un ışıklardaki kendi tonu."""
    spl, hg = [0.0] * 6, [1.0] * 7
    if not renkler:
        return spl, hg
    # iki renk: ilki ışıklara, ikincisi orta tonlara (sıcaksa gölgeye de)
    for sira, ad in enumerate(renkler[:2]):
        aci, tonlar, sicak = RENKLER[ad]
        a = math.radians(aci + rng.uniform(-5, 5))
        b, r = math.cos(a), math.sin(a)
        if len(renkler) == 1:
            golge, orta, isik = (0.006, 0.012, 0.030) if sicak else (0.0, 0.008, 0.034)
        elif sira == 0:
            golge, orta, isik = 0.0, 0.0, 0.032
        else:
            golge, orta, isik = (0.010, 0.016, 0.0) if sicak else (0.0, 0.008, 0.0)
        spl[0] += guc * golge * b
        spl[1] += guc * golge * r
        spl[2] += guc * orta * b
        spl[3] += guc * orta * r
        if isik:    # taban look sıcaksa seçilen renk kaybolmasın: ışıklardaki kendi tonu kadar geri alınır
            db, dr = guc * isik * b - kast[0], guc * isik * r - kast[1]
            boy = math.hypot(db, dr)
            k = min(1.0, (0.048 if sicak else 0.056) / boy) if boy else 1.0
            spl[4] += db * k
            spl[5] += dr * k
        for t in tonlar:
            hg[t] = 1.0 + (0.25 if sicak else 0.45) * guc
    spl[0], spl[1] = min(0.0, spl[0]), max(0.0, spl[1])     # gölgeye mavi / teal yok
    for t in (0, 3, 4, 5, 6):   # seçilmeyen tonlar biraz geri çekilir; kırmızı ve ten yerinde kalır
        if hg[t] == 1.0:
            hg[t] = 1.0 - 0.10 * guc
    return [round(v, 5) for v in spl], [round(v, 3) for v in hg]


def _ayar(duygular, rng, renkler=()):
    P = dict(NOTR_P, tenkoru=0.95 if any(not RENKLER[r][2] for r in renkler) else 0.85)
    if duygular:
        for k in NOTR_P:
            P[k] = sum(DUYGULAR[d][1].get(k, NOTR_P[k]) for d in duygular) / len(duygular)
    P["kontrast"] += rng.uniform(-0.04, 0.04)
    P["doy"] *= rng.uniform(0.96, 1.04)
    return {k: round(v, 3) for k, v in P.items()}


def _tabanlar(tabanlar, oz, duygular, adet, rng, parlaklik=None, renkler=()):
    """Duyguya en yakın kütüphane look'larından adet tanesi."""
    aday = [s for s in tabanlar if s["id"] in oz] or list(tabanlar)
    if parlaklik is not None and parlaklik < 0.3:     # karanlık klip: en koyu tabanlar elenir
        aday = [s for s in aday if oz.get(s["id"], {}).get("parlaklik", 0) > -0.055] or aday
    def ters(s):    # seçilen rengin tersine kaçan taban geri sıraya
        kb, kr = oz.get(s["id"], {}).get("isik", (0.0, 0.0))
        ceza = 0.0
        for ad in renkler[:1]:
            a = math.radians(RENKLER[ad][0])
            ceza = max(0.0, 0.02 - (kb * math.cos(a) + kr * math.sin(a))) / 0.008
        return ceza
    aday = sorted(aday, key=lambda s: (_uzaklik(oz.get(s["id"]), duygular) + ters(s) ** 2, s["id"]))
    havuz = aday[:max(adet * 5, 30)] if duygular or renkler else aday
    return rng.sample(havuz, min(adet, len(havuz)))


def _sec(adaylar, adet, renkler, kur, taslak):
    """Adaylardan cildi bozmayan adet tanesi: (taban, spl, hg, P). Yetmezse en az bozanlarla tamamlar."""
    iyi, kalan = [], []
    for n, taban in enumerate(adaylar):
        spl, hg, P = taslak(n, taban)
        uygun, puan = True, 0.0
        if kur:
            spl, hg, P, uygun, puan = ten_uydur(taban, spl, hg, P, kur)
        (iyi if uygun else kalan).append((puan, n, (taban, spl, hg, P)))
        if len(iyi) == adet:
            break
    return [x[2] for x in (iyi + sorted(kalan, key=lambda x: x[:2]))[:adet]]


def uret(tabanlar, oz, renkler=(), duygular=(), film="", tur=0, adet=6, parlaklik=None, kur=None):
    """adet farklı tarif döndürür: {id, ad, temel, spl, hg, P, tarif}. Aynı seçim, film ve tur hep aynı sonucu verir.
    kur(E) -> look fonksiyonu verilirse cilt ölçülür, bozan tarif kısılır ya da elenir."""
    renkler, duygular = list(renkler)[:2], list(duygular)[:2]
    rng = random.Random(_tohum(film, renkler, duygular, tur))
    etiket = " ".join(duygular[:1] + renkler[:1]) or "Özgün"

    def taslak(n, taban):
        guc = rng.uniform(0.8, 1.2)
        spl, hg = _ton(renkler, guc, rng, oz.get(taban["id"], {}).get("isik", (0.0, 0.0)))
        return spl, hg, _ayar(duygular, rng, renkler)
    out = []
    adaylar = _tabanlar(tabanlar, oz, duygular, adet * 3, rng, parlaklik, renkler)
    for n, (taban, spl, hg, P) in enumerate(_sec(adaylar, adet, renkler, kur, taslak)):
        kimlik = "ur_%010x" % (_tohum(taban["id"], spl, hg, P) % 16 ** 10)
        ad = f"{film.strip()[:24] or 'Filmim'} · {etiket} {tur + 1}.{n + 1}"
        tarif = " + ".join(duygular + renkler) + f"  ·  taban: {taban['ad']}"
        out.append({"id": kimlik, "ad": ad, "temel": taban["id"], "spl": spl, "hg": hg, "P": P, "tarif": tarif.strip(" ·")})
    return out


def renk_tarifleri(tabanlar, oz, adet=12, kur=None):
    """Stüdyo'nun 'Renge göre' sekmeleri: her renk için hazır, sabit look'lar. Panel bunları MFY_Renk.json'dan okur
    (kaynak/mfy_kutuphane/renk_hazir.py yazar)."""
    out = []
    for renk in RENKLER:
        rng = random.Random(_tohum("hazir", renk))

        def taslak(n, taban):
            spl, hg = _ton([renk], 0.8 + 0.4 * (n % 4) / 3, rng, oz.get(taban["id"], {}).get("isik", (0.0, 0.0)))
            return spl, hg, _ayar([], random.Random(0), [renk]) | {"kontrast": 0.0, "doy": 1.0}
        adaylar = _tabanlar(tabanlar, oz, [], adet * 3, rng, renkler=[renk])
        for n, (taban, spl, hg, P) in enumerate(_sec(adaylar, adet, [renk], kur, taslak)):
            out.append({"id": "renk_%s_%02d" % (hashlib.md5(renk.encode()).hexdigest()[:4], n + 1), "kategori": "Renk · " + renk,
                        "ad": "%s %02d" % (renk, n + 1), "temel": taban["id"], "spl": spl, "hg": hg, "P": P,
                        "tarif": f"{renk} tonlu · taban: {taban['ad']}"})
    return out


def hazir(kit):
    try:
        with open(os.path.join(kit, "MFY_Renk.json"), encoding="utf-8") as fh:
            return json.load(fh)["stiller"]
    except (OSError, ValueError, KeyError):
        return []


def dp(kit):
    """DP_Tarifleri.json: film ve görüntü yönetmeni tarifleri (kaynak/stil_tarifleri/cevir.py yazar)."""
    try:
        with open(os.path.join(kit, "DP_Tarifleri.json"), encoding="utf-8") as fh:
            return json.load(fh)["stiller"]
    except (OSError, ValueError, KeyError):
        return []


# teni bozmadan eğriyle görünmeyen renkler: Parçalı ışık bunları yalnız arka plan node'una verir (CDL slope)
ARKA_TON = {"Mor": (1.03, 0.94, 1.10), "Mavi": (0.93, 0.99, 1.10), "Pembe": (1.07, 0.95, 1.02)}


def arka_rengi(tarif):
    """Tarifin renklerinden arka plana verilecek olanı: parlaklığı 1'de tutulmuş (R, G, B) çarpanı ya da None."""
    yazi = tarif.get("kategori", "") + " " + tarif.get("tarif", "").split("·")[0]
    for ad, s in ARKA_TON.items():
        if ad in yazi:
            y = 0.2126 * s[0] + 0.7152 * s[1] + 0.0722 * s[2]
            return [round(v / y, 4) for v in s]
    return None


def stil(tarif, by, kategori):
    """Tariften panelin stil kaydı. Tabanı yoksa None."""
    taban = by.get(tarif.get("temel"))
    if not taban:
        return None
    E = dict(taban)
    E.update(id=tarif["id"], ad=tarif["ad"], etiket=tarif["ad"], kategori=tarif.get("kategori", kategori), tarif=tarif.get("tarif", ""),
             kaynak="üretildi", spl=tarif["spl"], hg=tarif["hg"], P=tarif["P"], kutuphane=True, arka_renk=arka_rengi(tarif))
    return E


def oku(kit):
    try:
        with open(os.path.join(kit, "uretilen.json"), encoding="utf-8") as fh:
            return json.load(fh)["stiller"]
    except (OSError, ValueError, KeyError):
        return []


def sakla(kit, tarif):
    """Uygulanan üretilmiş look kalıcı olur (Ürettiklerim)."""
    D = [t for t in oku(kit) if t["id"] != tarif["id"]] + [tarif]
    yol = os.path.join(kit, "uretilen.json")
    with open(yol + ".yeni", "w", encoding="utf-8") as fh:
        json.dump({"stiller": D}, fh, ensure_ascii=False, indent=1)
    os.replace(yol + ".yeni", yol)


# ------------------------------------------------------------------ pencere

class Pencere:
    """Renk üret penceresi. ortam: ui, disp, onizle(stil) -> (png yolu, en, boy), sec(tarif) -> bool, uret_fn(renkler, duygular,
    film, tur) -> [(tarif, stil)], film, calisirken, stiller (KOYU, KART, KART_SECILI, GRUP, GRUP_SECILI, BASLIK, MAVI)."""

    def __init__(self, ortam):
        self.o = ortam
        self.renkler, self.duygular, self.sonuc = [], [], []
        self.tur, self.secili, self.win, self.n = 0, None, None, 0
        self.film = ortam["film"]

    def goster(self):
        o, ui, st = self.o, self.o["ui"], self.o["stiller"]
        if self.win is not None:
            self.win.Hide()
        self.n += 1
        wid = f"Uretici{self.n}"

        def dugmeler(onek, adlar, secili, satir):
            d = [ui.Button({"ID": f"{onek}{i}", "Text": ("✓ " if a in secili else "") + a, "MinimumSize": [0, 30],
                            "StyleSheet": st["GRUP_SECILI"] if a in secili else st["GRUP"]}) for i, a in enumerate(adlar)]
            return [ui.HGroup({"Weight": 0, "Spacing": 4}, d[r:r + satir]) for r in range(0, len(d), satir)]

        def baslik(yazi):
            return ui.Label({"Text": yazi, "Weight": 0, "StyleSheet": st["BASLIK"]})
        hucre = []
        for j, (t, E) in enumerate(self.sonuc):
            yol, w, h = o["onizle"](E)
            hucre.append(ui.VGroup({"Weight": 0, "Spacing": 4}, [
                ui.Button({"ID": f"u{j}", "Icon": ui.Icon({"File": yol}), "IconSize": [w, h], "MinimumSize": [w + 8, h + 8],
                           "MaximumSize": [w + 8, h + 8], "Flat": True, "ToolTip": t["tarif"],
                           "StyleSheet": st["KART_SECILI"] if t["id"] == self.secili else st["KART"]}),
                ui.Label({"Text": t["ad"], "MaximumSize": [w + 8, 22], "StyleSheet": "color: #e6e6e6; font-size: 12px;"})]))
        kartlar = [ui.HGroup({"Weight": 0, "Spacing": 10}, hucre[r:r + 3]) for r in range(0, len(hucre), 3)]
        ust = ([baslik("RENK (en çok 2)")] + dugmeler("r", list(RENKLER), self.renkler, 7)
               + [baslik("DUYGU (en çok 2)")] + dugmeler("d", list(DUYGULAR), self.duygular, 6)
               + [ui.HGroup({"Weight": 0}, [baslik("FİLMİNİN ADI"), ui.LineEdit({"ID": "film", "Text": self.film})]),
                  ui.Button({"ID": "uret", "Text": "Başka üret" if self.sonuc else "Üret", "Weight": 0, "StyleSheet": st["MAVI"]}),
                  ui.Label({"ID": "udurum", "Weight": 0, "WordWrap": True, "StyleSheet": "color: #9a9a9a; font-size: 11px;",
                            "Text": "Karta tıkla: klibe uygulanır ve Ürettiklerim'e kaydedilir." if self.sonuc else ""})])
        self.win = o["disp"].AddWindow({"ID": wid, "WindowTitle": "85 Color Lab · Renk üret", "Geometry": [120, 80, 760, 780],
                                        "StyleSheet": st["KOYU"]}, [ui.VGroup({"Spacing": 8}, ust + kartlar + [ui.VGap(0, 1)])])
        G, on = self.win.GetItems(), self.win.On

        def bas(kimlik, fn):
            getattr(on, kimlik).Clicked = o["calisirken"](lambda ev: fn())

        def sec_cip(liste, ad):
            self.film = G["film"].Text
            if ad in liste:
                liste.remove(ad)
            else:
                liste.append(ad)
                del liste[:-2]
            self.sonuc, self.tur = [], 0
            self.goster()

        def uret_bas():
            self.film = G["film"].Text
            self.tur = self.tur + 1 if self.sonuc else 0
            G["udurum"].Text = "Üretiliyor..."
            self.sonuc = o["uret_fn"](self.renkler, self.duygular, self.film, self.tur)
            self.goster()

        def kart(j):
            t = self.sonuc[j][0]
            self.film = G["film"].Text
            if o["sec"](t):
                self.secili = t["id"]
                self.goster()
            else:
                G["udurum"].Text = "Uygulanamadı. Ayrıntı ana penceredeki kayıtta."
        for i, ad in enumerate(RENKLER):
            bas(f"r{i}", lambda ad=ad: sec_cip(self.renkler, ad))
        for i, ad in enumerate(DUYGULAR):
            bas(f"d{i}", lambda ad=ad: sec_cip(self.duygular, ad))
        for j in range(len(self.sonuc)):
            bas(f"u{j}", lambda j=j: kart(j))
        bas("uret", uret_bas)
        getattr(on, wid).Close = lambda ev: self.win.Hide()
        self.win.Show()
