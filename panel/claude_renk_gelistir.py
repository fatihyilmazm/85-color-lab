"""85 Color Lab · Geliştir: yapılmış rengi sıfırdan kurmadan, yalnız seçilen yönü düzeltir (24 Aralık 2026).

Gerçek Resolve'da DENENMEDİ. Mantık saf Python: Resolve'a dokunmaz; ölçüm ve uygulama dışarıdan verilen iki işlevle yapılır
(olc: klibin şimdiki küçük resminden ölçü sözlüğü, uygula: ayar sözlüğünü klibe yazar). Panel bunları kendi 'kaydırıcı değişince anında
yansıyan' yoluna bağlar (klibe_uygula canlı), yani Geliştir bir kaydırıcıyı oynatmakla aynı işi yapar; stil, look ve beğenilen
kısımlar yerinde kalır.

Nasıl karar verir: ölçü sınırlarda değilse (ör. ortalama parlaklık çok düşük) o yöne küçük bir adım atar, yeniden ölçer, ilerlediyse
sürdürür (en çok 3 adım), ilerlemediyse geri alıp ters yönü dener. Ayar işaretini (artırınca parlar mı?) önceden bilmek gerekmez:
ölçüm söyler. Ölçüm hiç değişmiyorsa (kare yenilenmemiş olabilir) doğal yönde tek adım bırakır ve bunu açıkça söyler."""

ALANLAR = [("oto", "Otomatik (panel bakar)"), ("isik", "Işık / pozlama"), ("kontrast", "Kontrast"), ("doygunluk", "Doygunluk"),
           ("sicaklik", "Sıcaklık / beyaz dengesi"), ("ten", "Ten"), ("uclar", "Siyah ve beyaz uçlar (Parade'i yeniden oturt)")]
YONLER = [("kendi", "Panel karar versin"), ("artir", "Daha fazla (açık, sıcak)"), ("azalt", "Daha az (koyu, soğuk)")]
ALAN_ADLARI = [a[1] for a in ALANLAR]
YON_ADLARI = [y[1] for y in YONLER]

MAKS_TUR = 3          # ölçüme göre kendi karar verirken en çok bu kadar adım
TEN_CIZGISI = 123.0   # panelin ten çizgisi (vektöroskop derecesi)


def _luma(r, g, b):
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _sicaklik_olcusu(t):
    n = t.get("n")
    if not n:
        return None
    return (n[0] - n[2]) / max(_luma(*n), 1e-3)


# Her ölçü: ad (kullanıcıya), anahtar (panel ayarı), adim, sinir, dogal (+1: ayarı artırınca ölçü artar; 0: bilinmiyor),
# deger(t) → ölçü, bant (otomatik karar için "yeterince iyi" aralık; None: yalnız kullanıcı yönü), kucuk (ilerleme sayılan en az değişim),
# goster(v) → metin, carpan (True: adım çarpımla)
OLCULER = {
    "isik": dict(ad="ışık", anahtar="pozlama", adim=0.35, sinir=(-2.0, 2.0), dogal=1, deger=lambda t: t.get("q50"),
                 bant=(0.42, 0.56), oto_bant=(0.27, 0.62), kucuk=0.01, goster=lambda v: f"orta ton parlaklığı {v:.2f}"),
    "kontrast": dict(ad="kontrast", anahtar="kontrast", adim=0.25, sinir=(-0.8, 0.8), dogal=1,
                     deger=lambda t: (t["q90"] - t["q10"]) if "q90" in t and "q10" in t else None,
                     bant=(0.40, 0.78), oto_bant=(0.371, 0.80), kucuk=0.015, goster=lambda v: f"kontrast aralığı {v:.2f}"),
    "doygunluk": dict(ad="doygunluk", anahtar="doy", adim=0.12, sinir=(0.4, 1.6), dogal=1, carpan=True, deger=lambda t: t.get("sat"),
                      bant=None, oto_bant=None, kucuk=0.003, goster=lambda v: f"ortalama renk yoğunluğu {v:.3f}"),
    "sicaklik": dict(ad="sıcaklık", anahtar="sicaklik", adim=1.0, sinir=(-6.0, 6.0), dogal=1, deger=_sicaklik_olcusu,
                     bant=None, oto_bant=None, kucuk=0.008, goster=lambda v: f"nötr bölge sıcaklığı {v:+.3f}"),
    "ten": dict(ad="ten", anahtar="tenk", adim=1.5, sinir=(-12.0, 12.0), dogal=0, deger=lambda t: t.get("ten_aci"),
                bant=(TEN_CIZGISI - 3.0, TEN_CIZGISI + 3.0), oto_bant=(TEN_CIZGISI - 6.0, TEN_CIZGISI + 6.0), kucuk=0.8,
                goster=lambda v: f"ten açısı {v:.0f}° (çizgi {TEN_CIZGISI:.0f}°)"),
}
SIRA_OTO = ("isik", "kontrast", "ten")   # otomatik: bu sırayla bakılır. Uçlar (siyah/beyaz) burada yok: onları 11 PARLAKLIK yönetir, sabitle_fn ile yeniden oturtulur


def _yon_bandan(v, bant):
    """Ölçü banttaysa 0, altındaysa +1 (artırmalı), üstündeyse -1."""
    if bant is None or v is None:
        return 0
    if v < bant[0]:
        return 1
    if v > bant[1]:
        return -1
    return 0


def _kisit(x, sinir):
    return max(sinir[0], min(sinir[1], x))


def _yeni_deger(o, eski, isaret):
    if o.get("carpan"):
        return _kisit(eski * ((1.0 + o["adim"]) if isaret > 0 else 1.0 / (1.0 + o["adim"])), o["sinir"])
    return _kisit(eski + isaret * o["adim"], o["sinir"])


def _olc_oku(olc):
    try:
        return olc()
    except Exception:
        return None


def olcu_duzelt(ad, P, olc, uygula, hedef=None, t0=None):
    """Tek ölçüyü düzeltir. P yerinde değişir.
    hedef: +1 / -1 → kullanıcının yönü, tek adım; None → dar banta göre karar, en çok MAKS_TUR adım; "oto" → geniş banta göre karar.
    Döner: {"ad", "anahtar", "once", "sonra", "ayar_once", "ayar_sonra", "adim", "not"}"""
    o = OLCULER[ad]
    k = o["anahtar"]
    ilk = 1.0 if o.get("carpan") else 0.0
    t = t0 if t0 is not None else _olc_oku(olc)
    v = o["deger"](t) if t else None
    sonuc = {"ad": ad, "anahtar": k, "once": v, "sonra": v, "ayar_once": P.get(k, ilk), "ayar_sonra": P.get(k, ilk), "adim": 0, "not": ""}
    if v is None:
        sonuc["not"] = f"{o['ad']}: ölçülemedi"
        return sonuc
    kullanici_yonu = hedef in (1, -1)
    bant = o["oto_bant"] if hedef == "oto" else o["bant"]
    turlar = 1 if kullanici_yonu else MAKS_TUR
    dogru_isaret, degisim_gordu = None, False
    for _ in range(turlar):
        h = hedef if kullanici_yonu else _yon_bandan(v, bant)
        if not h:
            break
        adaylar = [dogru_isaret] if dogru_isaret is not None else ([o["dogal"] * h, -o["dogal"] * h] if o["dogal"] else [1, -1])
        kabul = False
        for isr in adaylar:
            eski = P.get(k, ilk)
            yeni = _yeni_deger(o, eski, isr)
            if abs(yeni - eski) < 1e-9:
                continue                           # sınırda: bu yöne daha gidilmez
            P[k] = yeni
            uygula(dict(P))
            t1 = _olc_oku(olc)
            v1 = o["deger"](t1) if t1 else None
            if v1 is None:
                P[k] = eski
                uygula(dict(P))
                continue
            if abs(v1 - v) > 1e-9:
                degisim_gordu = True
            if (v1 - v) * h >= o["kucuk"]:         # ölçü istenen yönde ilerledi
                v, kabul, dogru_isaret = v1, True, isr
                sonuc["adim"] += 1
                break
            P[k] = eski                            # ilerlemedi: geri al, ters yönü dene
            uygula(dict(P))
        if not kabul:
            if not degisim_gordu and o["dogal"] and sonuc["adim"] == 0:
                # ölçü hiç oynamadı: kare yenilenmemiş olabilir; doğal yönde tek adım bırak ve bunu açıkça söyle
                P[k] = _yeni_deger(o, P.get(k, ilk), o["dogal"] * h)
                uygula(dict(P))
                sonuc["adim"] += 1
                sonuc["not"] = "etkisi ölçülemedi (kare yenilenmemiş olabilir), yön doğal sıraya göre verildi"
            break
        if not kullanici_yonu and _yon_bandan(v, bant) == 0:
            break
    sonuc["sonra"], sonuc["ayar_sonra"] = v, P.get(k, ilk)
    if sonuc["adim"] and not kullanici_yonu and _yon_bandan(v, bant) != 0 and not sonuc["not"]:
        sonuc["not"] = "hâlâ uygun aralığın dışında, istersen Geliştir'e tekrar bas"
    if sonuc["adim"] == 0 and not sonuc["not"]:
        sonuc["not"] = "zaten uygun aralıkta" if not kullanici_yonu and _yon_bandan(sonuc["once"], bant) == 0 else "ölçü ilerlemedi, ayar değişmedi"
    return sonuc


def ozet_satiri(s):
    o = OLCULER[s["ad"]]
    if s["adim"] == 0:
        return f"{o['ad']}: {s['not'] or 'değişmedi'}"
    g = o["goster"]
    bas = f"{o['ad']}: {g(s['once'])} → {g(s['sonra'])}" if s["once"] is not None and s["sonra"] is not None else f"{o['ad']}: ayarlandı"
    return bas + f" ({o['anahtar']} {s['ayar_once']:.2f} → {s['ayar_sonra']:.2f})" + (f" · {s['not']}" if s["not"] else "")


def _bos(alan, yon, once, P, mesaj, log):
    log(mesaj)
    return {"alan": alan, "yon": yon, "sonuclar": [], "mesaj": mesaj, "degisti": False, "P_once": {}, "P_sonra": {}}


def gelistir(alan, yon, P, olc, uygula, log=lambda m: None, sabitle_fn=None):
    """alan: ALANLAR kimliği; yon: 'kendi' | 'artir' | 'azalt'; P: panel ayar sözlüğü (yerinde değişir).
    sabitle_fn: Parade'i 1–1022'ye yeniden oturtan panel işlevi (11 PARLAKLIK). Ayar değiştiyse ya da 'uclar' seçildiyse sonda bir kez çağrılır;
    siyah ve beyaz uçları bu işlev yönetir, burada ayrıca oynatılmaz. Döner: {"alan","yon","sonuclar","mesaj","degisti","parade","P_once","P_sonra"}"""
    once = dict(P)
    sonuclar = []
    h = {"kendi": None, "artir": 1, "azalt": -1}.get(yon)
    if alan == "oto":
        t0 = _olc_oku(olc)
        if not t0:
            return _bos(alan, yon, once, P, "Klibin görüntüsü ölçülemedi.", log)
        eksikler = [a for a in SIRA_OTO if _yon_bandan(OLCULER[a]["deger"](t0), OLCULER[a]["oto_bant"])]
        if not eksikler:
            return _bos(alan, yon, once, P, "Ölçülen hiçbir yönde belirgin eksik yok (ışık, kontrast, ten). Bir alan seçip yön verirsen yine değiştiririm.", log)
        for a in eksikler:
            sonuclar.append(olcu_duzelt(a, P, olc, uygula, hedef="oto", t0=t0 if not sonuclar else None))   # ilk düzeltmeden sonra yeniden ölç
    elif alan == "uclar":
        if sabitle_fn is None:
            return _bos(alan, yon, once, P, "Parade sabitleme bu sürümde bağlı değil.", log)
    elif alan in OLCULER:
        o = OLCULER[alan]
        if h is None and o["bant"] is None:
            return _bos(alan, yon, once, P, f"{o['ad'].capitalize()} için ölçü tek başına karar vermez: 'Daha fazla' ya da 'Daha az' seç.", log)
        sonuclar.append(olcu_duzelt(alan, P, olc, uygula, hedef=h))   # h None ise banta göre, +1/-1 ise kullanıcının yönü
    else:
        return _bos(alan, yon, once, P, "Bilinmeyen alan.", log)
    degisti = any(s["adim"] for s in sonuclar)
    satirlar = [ozet_satiri(s) for s in sonuclar]
    parade = None
    if sabitle_fn is not None and (degisti or alan == "uclar"):
        try:
            r = sabitle_fn()
            parade = str(r[0]) if isinstance(r, (tuple, list)) and r else (str(r) if r is not None else "yapılmadı")
        except Exception as hata:
            parade = f"olmadı ({hata})"
        satirlar.append("Parade yeniden 1–1022'ye oturtuldu: " + parade if parade == "tam" else "Parade sabitleme: " + parade)
        degisti = degisti or alan == "uclar"
    for s in satirlar:
        log("Geliştir · " + s)
    return {"alan": alan, "yon": yon, "sonuclar": sonuclar, "mesaj": " | ".join(satirlar), "degisti": degisti, "parade": parade,
            "P_once": {k: once.get(k) for k in P if P.get(k) != once.get(k)}, "P_sonra": {k: P[k] for k in P if P.get(k) != once.get(k)}}
