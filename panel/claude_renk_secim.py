"""Seç ekranı mantığı: kapsam, duygu, ışık, renk türü, tarz → 5 aday look; model seçimi; revize ve senaryo çözümü.

Saf Python, Resolve'a dokunmaz. Panel (govde) yalnız şunları çağırır; ayarlar panelin mevcut P sözlüğüdür
(kontrast, siyah, beyaz, doy, sicaklik, tend, imik, gmik ...). Yapay zekâ çağrısı dışarıdan verilir (sor_fn),
böylece testte taklit edilir ve uzun iş panelde parça parça çalıştırılır.
"""

import json
import os
import re

KAPSAMLAR = ("Film geneli", "Sahne", "Klip")

# Renk türü ve tarz: panel ayarlarına göreli eklemeler (SAHNE_ISIK / SAHNE_DUYGU ile aynı birim). Gölgeye teal verilmez.
RENK_TURU = {
    "Nötr": {},
    "Sıcak": {"sicaklik": 1.5, "doy": 0.05},
    "Soğuk": {"sicaklik": -1.5},
    "Soluk": {"doy": -0.30},
    "Doygun": {"doy": 0.30},
    "Teal-turuncu": {"sicaklik": 0.5, "doy": 0.15, "kontrast": 0.10},
    "Tek renk ağırlıklı": {"doy": -0.10, "sicaklik": 0.5},
}
TARZ = {
    "Doğal": {},
    "Sinematik": {"kontrast": 0.12, "doy": 0.05},
    "Belgesel": {"doy": -0.12, "kontrast": 0.05},
    "Film stoğu": {"doy": -0.08, "kontrast": 0.08, "siyah": 0.02},
    "Reklam parlak": {"doy": 0.20, "kontrast": 0.10},
    "Klip / stilize": {"doy": 0.25, "kontrast": 0.20},
}

# Aday "karakterleri": seçimin toplamına çarpan ve küçük ek. Hepsi seçimden türer, rastgele değil.
KARAKTER = (
    ("Doğal denge", 0.7, {}, "seçimleri en az zorlayarak uygular; ten ve Parade için en güvenlisi"),
    ("Sinematik sıcak", 1.0, {"kontrast": 0.10, "sicaklik": 0.5}, "gölgeyi korur, ışıkta sıcaklık verir"),
    ("Soğuk gölge, sıcak ten", 1.0, {"kontrast": 0.12, "sicaklik": -0.8}, "fonu soğutup tenle ayrım kurar"),
    ("Soluk film stoğu", 1.0, {"doy": -0.20, "siyah": 0.02, "kontrast": -0.05}, "doygunluğu kısıp siyahı kaldırır"),
    ("Cesur ve doygun", 1.35, {"doy": 0.20, "kontrast": 0.15}, "rengi öne çıkarır, dikkat çeker"),
)


# Duruş etiketi: Waqas Qazi'nin "yedi seviye" zevk çerçevesinden (15 Ara video araştırması). Ölçüm değil, kaba ve
# öznel etiket; puana girmez. Eşikler deneme değeridir: rengin ne kadar öne çıktığına bakar (kontrast, doygunluk, sıcaklık).
DURUS_ESIK = (0.25, 0.45)


def _guc(delta):
    return abs(delta.get("kontrast", 0.0)) + abs(delta.get("doy", 0.0)) + 0.2 * abs(delta.get("sicaklik", 0.0))


def durus(delta):
    g = _guc(delta)
    if g < DURUS_ESIK[0]:
        return "sinematografi önce (renk geri çekilir)"
    if g < DURUS_ESIK[1]:
        return "imza (renk kararı belli)"
    return "reklam / cesur (renk öne çıkar)"


def secim_bos():
    return {"kapsam": "Film geneli", "duygu": [], "isik": [], "renk": [], "tarz": [], "hazir": "", "ornek": []}


def secim_dogrula(s, duygular, isiklar):
    """Bozuk ya da bilinmeyen seçimi temizler. duygular/isiklar panelin SAHNE_DUYGU / SAHNE_ISIK sözlükleri."""
    s = dict(secim_bos(), **(s if isinstance(s, dict) else {}))
    if s["kapsam"] not in KAPSAMLAR:
        s["kapsam"] = "Film geneli"
    for ad, kume in (("duygu", duygular), ("isik", isiklar), ("renk", RENK_TURU), ("tarz", TARZ)):
        s[ad] = [x for x in (s[ad] if isinstance(s[ad], list) else []) if x in kume and x != "Yok"]
    return s


def secim_bos_mu(s):
    return not any(s.get(k) for k in ("duygu", "isik", "renk", "tarz", "hazir", "ornek"))


def toplam(s, duygular, isiklar):
    """Seçilenlerin toplam göreli ayarı."""
    t = {}
    for ad, kume in (("duygu", duygular), ("isik", isiklar), ("renk", RENK_TURU), ("tarz", TARZ)):
        for n in s.get(ad, []):
            for k, v in kume.get(n, {}).items():
                t[k] = t.get(k, 0.0) + v
    return t


def _sinirla(P, sinir):
    for k, (a, b) in sinir.items():
        if k in P:
            P[k] = max(a, min(b, P[k]))
    return P


def _uyum(delta, t):
    """Adayın istenen yönü ne kadar gerçekleştirdiği (0-100): istenenin tamamı, başka yöne sapma olmadan. Seçim yoksa 100."""
    n2 = sum(v * v for v in t.values())
    if n2 < 1e-9:
        return 100.0
    gercek = sum(delta.get(k, 0.0) * v for k, v in t.items()) / n2          # istenenin kaçta kaçı (1 = tamamı)
    sapma = sum((delta.get(k, 0.0) - gercek * t.get(k, 0.0)) ** 2 for k in set(delta) | set(t)) ** 0.5 / (n2 ** 0.5 + 0.3)
    return max(0.0, 100.0 - 70.0 * abs(1.0 - gercek) - 40.0 * sapma)


def adaylar(s, taban, duygular, isiklar, sinir, puan_fn=None, koyu_ten=False):
    """5 aday: [{ad, P, delta, neden, puan, teknik, uyum, notlar, durus, klise}]. puan_fn(P) -> (teknik puan 0-100, [not]) panelin ölçümüyle.
    Son puan = yarı teknik (ten, Parade, ezik/patlak), yarı seçime uyum; böylece hiçbir şey yapmayan aday kazanmaz."""
    t = toplam(s, duygular, isiklar)
    cikti = []
    for ad, carpan, ek, neden in KARAKTER:
        delta = {k: v * carpan for k, v in t.items()}
        for k, v in ek.items():
            delta[k] = delta.get(k, 0.0) + v
        P = _sinirla({k: taban.get(k, 0.0) + delta.get(k, 0.0) for k in set(taban) | set(delta)}, sinir)
        koyu_not = ""
        if koyu_ten:  # video: kaldırılmış siyah koyu teni çalar, gölgede soğuk ton teni kirletir
            if P.get("siyah", 0.0) > taban.get("siyah", 0.0):
                P["siyah"], delta["siyah"] = taban.get("siyah", 0.0), 0.0
                koyu_not = "koyu ten: siyah kaldırılmadı"
            if ad == "Soğuk gölge, sıcak ten":
                koyu_not = "koyu tende gölge soğuyunca ten kirli görünebilir"
        if puan_fn:
            teknik, notlar = puan_fn(P)
        else:
            asiri = sum(abs(delta.get(k, 0.0)) for k in ("kontrast", "doy")) + 0.2 * abs(delta.get("sicaklik", 0.0))
            teknik, notlar = max(40, round(100 - 40 * max(0.0, asiri - 0.4))), []
        uyum = _uyum(delta, t)
        etiket = durus(delta)
        klise = "Teal-turuncu" in s.get("renk", []) and _guc(delta) >= DURUS_ESIK[1]
        neden_t = f"{neden}; duruş: {etiket}" + (f"; {koyu_not}" if koyu_not else "") + ("; klişe riski: turuncu-teal bu güçte hazır LUT paketi gibi durur" if klise else "")
        cikti.append({"ad": ad, "P": P, "delta": delta, "neden": neden_t, "puan": round(0.5 * teknik + 0.5 * uyum), "teknik": teknik, "uyum": round(uyum), "notlar": notlar,
                      "durus": etiket, "klise": klise})
    return cikti


def en_iyi(adaylar_):
    """En yüksek puan; eşitlikte seçime en yakın (doğal denge değil, ilk sıradaki)."""
    return max(range(len(adaylar_)), key=lambda i: (adaylar_[i]["puan"], -i)) if adaylar_ else -1


def tavsiye(adaylar_, i, s):
    a = adaylar_[i]
    secim = " + ".join(x for k in ("duygu", "isik", "renk", "tarz") for x in s.get(k, [])) or "seçimin"
    uyarilar = (" Dikkat: " + "; ".join(a["notlar"]) + ".") if a["notlar"] else ""
    return f"{a['ad']} ({a['puan']}/100, teknik {a['teknik']}, seçime uyum {a['uyum']}): {secim} için {a['neden']}.{uyarilar}"


# ---- Model seçimi ----
MODELLER = {"Claude": ("claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"), "Codex": ()}


def model_adi(kimlik):
    """'claude-fable-5-2' -> 'Fable 5.2' (panelin model kutusunda görünen ad)."""
    p = str(kimlik).split("-")
    return (p[1].capitalize() + " " + ".".join(p[2:])).strip() if len(p) > 2 and p[0] == "claude" else str(kimlik)


HAZIR = {
    "dusuk": ("Düşük kullanım", "claude-haiku-5-5"),
    "denge": ("Dengeli", "claude-sonnet-5-5"),
    "yuksek": ("İyi performans", "claude-fable-5-2"),
    "otomatik": ("Otomatik (hibrit)", None),
    "elle": ("Elle seç", None),
}
KRITIK = {"senaryo", "neden", "revize", "son_bakis"}      # güçlü modele giden iş türleri
KUCUK = {"eslestir", "bicim", "aciklama"}                  # küçük modele giden iş türleri


# Ana penceredeki iki model seçimi: "ust" = üst akıl (yönlendiren, karar veren: son bakış, belgeden sahne planı),
# "calisan" = işi yapan (yazılı isteği renk ayarlarına çevirir, açıklar, eşleştirir).
ROLLER = ("ust", "calisan")


def rol_of(is_turu):
    """İş türünün hangi role gittiği: KRITIK işler üst akla, geri kalan çalışana."""
    return "ust" if is_turu in KRITIK else "calisan"


def rol_kayit(kayit):
    """Kayıtlı seçimi {'claude': {'ust': kimlik, 'calisan': kimlik}, 'codex': {...}} biçimine getirir (yok = None, yani Otomatik).
    Eski tek model biçimi ('claude': 'claude-fable-5-2') iki role de aynı modeli verir."""
    kayit = kayit if isinstance(kayit, dict) else {}
    sonuc = {}
    for sag in ("claude", "codex"):
        v = kayit.get(sag)
        if isinstance(v, str):
            v = {r: v for r in ROLLER}
        v = v if isinstance(v, dict) else {}
        sonuc[sag] = {r: (v[r] if isinstance(v.get(r), str) and v[r] else None) for r in ROLLER}
    return sonuc


# Çaba (efor): iki aracın da (claude --effort, codex model_reasoning_effort) kabul ettiği ortak seviyeler.
CABALAR = (("low", "Düşük"), ("medium", "Orta"), ("high", "Yüksek"), ("xhigh", "Ekstra yüksek"), ("max", "Maksimum"))


def caba_kayit(kayit):
    """{'claude': {'ust': seviye, 'calisan': seviye}, 'codex': {...}}; yok ya da bilinmeyen seviye = None (Otomatik: aracın varsayılanı)."""
    kayit = kayit if isinstance(kayit, dict) else {}
    gecerli = {k for k, _ in CABALAR}
    sonuc = {}
    for sag in ("claude", "codex"):
        v = kayit.get(sag)
        v = v if isinstance(v, dict) else {}
        sonuc[sag] = {r: (v[r] if isinstance(v.get(r), str) and v[r] in gecerli else None) for r in ROLLER}
    return sonuc


def model_tercih_bos():
    return {"hazir": "denge", "saglayici": "Claude", "model": "claude-sonnet-5-5", "en_az_kredi": False}


def model_sec(t, is_turu):
    """(saglayici, model) döner. model None ise Codex kendi varsayılanını kullanır."""
    t = dict(model_tercih_bos(), **(t if isinstance(t, dict) else {}))
    h = t["hazir"] if t["hazir"] in HAZIR else "denge"
    if h == "elle":
        sag, mod = t["saglayici"], t["model"]
    elif h == "otomatik":
        sag, mod = "Claude", ("claude-fable-5-2" if is_turu in KRITIK else
                              "claude-haiku-5-5" if is_turu in KUCUK else "claude-sonnet-5-5")
    else:
        sag, mod = "Claude", HAZIR[h][1]
    if t["en_az_kredi"] and sag == "Claude" and mod in ("claude-fable-5-2", "claude-opus-5-5"):
        mod = "claude-sonnet-5-5" if is_turu in KRITIK else "claude-haiku-5-5"
    return sag, mod


def tercih_oku(yol, anahtar="secim"):
    try:
        return json.load(open(yol, encoding="utf-8")).get(anahtar) or {}
    except (OSError, ValueError, AttributeError):
        return {}


def tercih_yaz(yol, anahtar, deger):
    try:
        j = json.load(open(yol, encoding="utf-8"))
        j = j if isinstance(j, dict) else {}
    except (OSError, ValueError):
        j = {}
    j[anahtar] = deger
    gecici = yol + ".tmp"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(j, f, ensure_ascii=False, indent=1)
    os.replace(gecici, yol)


# ---- Revize ----
YON = (  # (kalıp, ad, ayar)
    (r"daha sıcak|sıcak olsun|sıcaklaştır", "daha sıcak", {"sicaklik": 0.8}),
    (r"daha soğuk|soğut|soğuk (olsun|yap)|soğuklaş|mavi\w* (çok|fazla)", "soğut", {"sicaklik": -0.8}),
    (r"daha doygun|doygunlaştır|renkler? (soluk|sönük)|soluk", "doygunluğu artır", {"doy": 0.15}),
    (r"doygunluğu (azalt|düşür)|çok doygun|fazla doygun", "doygunluğu azalt", {"doy": -0.15}),
    (r"koyu|karanlık|aç\b|parlat", "pozu aç", {"siyah": 0.02, "kontrast": -0.05}),
    (r"fazla parlak|patlak|kıs\b", "parlaklığı kıs", {"beyaz": -0.05}),
    (r"kontrast\w* (artır|yüksel|fazla az)|daha kontrast", "kontrastı artır", {"kontrast": 0.15}),
    (r"kontrast\w* (azalt|düşür)|daha yumuşak", "kontrastı azalt", {"kontrast": -0.15}),
)


def _numaralar(parca):
    """Cümledeki klip numaraları (1'den başlar): '19. klip', '19 ve 36. klipte', '10-15. klip', 'klip 7', '19 numaralı', "19'da"."""
    sayilar = []
    for m in re.finditer(r"((?:\d+\s*(?:-|–|,|ve|ile)\s*)*\d+)\s*\.?\s*(?:numaral\w*\s*)?klip", parca, re.I):
        sayilar += _liste(m.group(1))
    for m in re.finditer(r"klip\s*(?:no\.?|numara\w*)?\s*(\d+)", parca, re.I):
        sayilar.append(int(m.group(1)))
    for m in re.finditer(r"(?<![\d.])(\d+)\s*['’](?:da|de|ta|te|dan|den|ta)\b", parca, re.I):
        sayilar.append(int(m.group(1)))
    return sorted(set(sayilar))


def _liste(metin):
    cikti = []
    parcalar = re.split(r"\s*(?:,|ve|ile)\s*", metin)
    for x in parcalar:
        r = re.match(r"(\d+)\s*[-–]\s*(\d+)$", x.strip())
        if r and 0 <= int(r.group(2)) - int(r.group(1)) <= 200:
            cikti += list(range(int(r.group(1)), int(r.group(2)) + 1))
        else:
            cikti += [int(n) for n in re.findall(r"\d+", x)]
    return cikti


def hedef_bul(parca, klipler, onceki=None):
    """Cümleden hedef: (tür, [klip sırası 0'dan], uyarı). tür: klip | sahne | gece | tum | genel.
    Hedefsiz ama önceki cümle klip hedefliyse ve bu cümle 'genel/tüm' demiyorsa önceki hedef sürer (dikte: '19. klipte şu var. Yüz de koyu.')."""
    var = {k["sira"] for k in klipler}
    num = _numaralar(parca)
    if num:
        gecerli = [n - 1 for n in num if n - 1 in var]
        yok = [n for n in num if n - 1 not in var]
        return "klip", gecerli, (f"klip {', '.join(map(str, yok))} timeline'da yok" if yok else "")
    m = re.search(r"(\d+)\s*\.?\s*sahne", parca, re.I)
    if m:
        n = m.group(1)
        return "sahne", [k["sira"] for k in klipler if str(k.get("sahne", "")) == n], ""
    if re.search(r"gece", parca, re.I):
        return "gece", [k["sira"] for k in klipler if "gece" in str(k.get("ad", "")).lower()], ""
    if re.search(r"genel|tüm|bütün|hepsi|her yer|film\b", parca, re.I):
        return "tum", [k["sira"] for k in klipler], ""
    if onceki and onceki[0] == "klip" and onceki[1]:
        return "klip", list(onceki[1]), ""
    return "genel", [k["sira"] for k in klipler], ""


def revize_yerel(metin, klipler):
    """Yapay zekâsız kaba çözüm (yedek ve çevrimdışı). Cümle cümle bakar; klip numarası olmayan not genel sayılır."""
    isler, onceki = [], None
    for parca in re.split(r"(?<!\d\.)(?<=[.!?\n])\s+(?!klip)", metin or ""):
        if not parca.strip():
            continue
        tur, hedef, uyari = hedef_bul(parca, klipler, onceki)
        if tur == "klip" and not re.search(r"genel|tüm|bütün|hepsi", parca, re.I):
            onceki = (tur, hedef)
        yalniz = "gokyuzu" if re.search(r"gökyüz", parca, re.I) else "yuz" if re.search(r"yüz|ten", parca, re.I) else ""
        for kalip, ad, ayar in YON:
            if re.search(kalip, parca, re.I):
                isler.append({"hedef_tur": tur, "klipler": hedef, "ad": ad, "P": dict(ayar), "bolge": yalniz,
                              "belirsiz": not hedef, "genel": tur == "genel", "uyari": uyari, "kaynak": parca.strip()[:140]})
    return isler


REVIZE_SISTEM = ("Sen bir renk düzenleme asistanısın. Müşteri revizesini, verilen klip listesine göre JSON'a çevir. "
                 "Yalnızca JSON dizisi döndür. Her öğe: {\"hedef\": \"tum\"|\"sahne\"|\"klip\"|\"gece\"|\"secili\", "
                 "\"klipler\": [klip sırası], \"ad\": \"kısa Türkçe\", \"P\": {ayar: değişim}, \"bolge\": \"\"|\"gokyuzu\"|\"yuz\", "
                 "\"kaynak\": \"revizedeki cümle\"}. Ayar adları yalnız: {anahtarlar}. Değişimler küçük ve göreli olsun. "
                 "Klip numarası verilmemiş genel notlar için hedef \"genel\" yaz. Emin değilsen klipler boş bırak.")


def revize_coz(metin, klipler, sinir, sor_fn=None):
    """sor_fn(sistem, istem) -> metin. Cevap bozuksa ya da sor_fn yoksa yerel çözüme düşer. Ayarlar sınırlandırılır."""
    isler = None
    if sor_fn:
        try:
            sistem = REVIZE_SISTEM.replace("{anahtarlar}", ", ".join(sorted(sinir)))
            liste = "\n".join(f"{k['sira'] + 1}: {k.get('ad', '')} (sahne {k.get('sahne', '?')})" for k in klipler)
            ham = sor_fn(sistem, f"Klipler:\n{liste}\n\nRevize:\n{metin}")
            m = re.search(r"\[.*\]", ham, re.S)
            ham_j = json.loads(m.group(0)) if m else []
            isler = []
            for o in ham_j if isinstance(ham_j, list) else []:
                if not isinstance(o, dict) or not isinstance(o.get("P"), dict):
                    continue
                P = {k: float(v) for k, v in o["P"].items() if k in sinir and isinstance(v, (int, float))}
                kl = [x - 1 for x in o.get("klipler", []) if isinstance(x, int) and any(x - 1 == k["sira"] for k in klipler)]
                genel = str(o.get("hedef", "")) in ("genel", "tum") and not kl
                if genel:
                    kl = [k["sira"] for k in klipler]
                if P:
                    isler.append({"hedef_tur": str(o.get("hedef", "secili")), "klipler": kl, "ad": str(o.get("ad", ""))[:60],
                                  "P": P, "bolge": o.get("bolge", "") if o.get("bolge") in ("gokyuzu", "yuz") else "",
                                  "belirsiz": not kl, "genel": genel, "uyari": "", "kaynak": str(o.get("kaynak", ""))[:140]})
        except Exception:
            isler = None
    if not isler:
        isler = revize_yerel(metin, klipler)
    var = {k["sira"] for k in klipler}
    for x in isler:  # timeline'da olmayan klip numarası: sessizce başka klibe uygulanmasın
        yok = [n for n in _numaralar(x.get("kaynak", "")) if n - 1 not in var]
        if yok and not x["uyari"]:
            x["uyari"] = f"klip {', '.join(map(str, yok))} timeline'da yok"
        if yok and not x["klipler"]:
            x["belirsiz"] = True
    return isler


def revize_uygula_P(P, ayar, sinir, carpan=1.0):
    """Bir klibin P'sine revize ayarını ekler, sınırların içinde tutar."""
    yeni = dict(P)
    for k, v in ayar.items():
        if k in sinir:
            a, b = sinir[k]
            yeni[k] = max(a, min(b, yeni.get(k, 0.0) + v * carpan))
    return yeni


# ---- Senaryo ----
SAHNE_KURAL = (
    (r"gece|karanlık", {"duygu": "Gizemli", "renk": "Soğuk"}),
    (r"gün doğumu|şafak|sabah", {"duygu": "Umutlu", "renk": "Sıcak"}),
    (r"floresan|hastane|gergin|bekleyiş", {"duygu": "Gerilimli", "renk": "Soluk"}),
    (r"neşe|canlı|kalabalık|çarşı", {"duygu": "Coşkulu", "renk": "Doygun"}),
    (r"hüzün|veda|yalnız|sessiz|fotoğraf", {"duygu": "Nostaljik", "renk": "Soluk"}),
)


def senaryo_bol(metin):
    """Senaryoyu 'N. SAHNE' ya da 'SAHNE N' başlıklarına göre sahnelere böler."""
    parca = re.split(r"\n\s*(?=\d+\s*\.?\s*SAHNE|SAHNE\s*\d+|(?:İÇ|DIŞ|INT|EXT)\.)", (metin or "").strip(), flags=re.I)
    return [p.strip() for p in parca if p.strip()]


def senaryo_yerel(metin):
    """Her sahne için {no, ozet, duygu, renk} (yerel kural). Yapay zekâ yorumu bunun üstüne yazar."""
    cikti = []
    for i, s in enumerate(senaryo_bol(metin), 1):
        o = {"no": i, "ozet": s[:90], "duygu": "Huzurlu", "renk": "Nötr"}
        for kalip, v in SAHNE_KURAL:
            if re.search(kalip, s, re.I):
                o.update(v)
        cikti.append(o)
    return cikti


SENARYO_SISTEM = ("Sen bir renk düzenleme asistanısın. Senaryoyu sahnelere böl ve her sahne için renk önerisi ver. Yalnızca JSON dizisi döndür: "
                  "[{\"no\": 1, \"ozet\": \"kısa\", \"duygu\": ad, \"isik\": ad, \"renk\": ad, \"neden\": \"bir cümle\"}]. "
                  "duygu yalnız: {duygular}. isik yalnız: {isiklar}. renk yalnız: {renkler}. Listede olmayan ad yazma.")


def senaryo_coz(metin, duygular, isiklar, sor_fn=None):
    """Sahne başına {no, ozet, duygu, isik, renk, neden}. Yapay zekâ cevabı doğrulanır; bozuksa yerel kurala düşer."""
    yerel = senaryo_yerel(metin)
    if not sor_fn or not yerel:
        return [dict(x, isik="", neden="yerel kural") for x in yerel]
    try:
        d = [k for k in duygular if k != "Yok"]
        i = [k for k in isiklar if k != "Yok"]
        sistem = (SENARYO_SISTEM.replace("{duygular}", ", ".join(d)).replace("{isiklar}", ", ".join(i))
                  .replace("{renkler}", ", ".join(RENK_TURU)))
        ham = sor_fn(sistem, (metin or "")[:12000])
        m = re.search(r"\[.*\]", ham, re.S)
        j = json.loads(m.group(0)) if m else []
        cikti = []
        for o in j if isinstance(j, list) else []:
            if not isinstance(o, dict):
                continue
            cikti.append({"no": int(o.get("no", len(cikti) + 1)), "ozet": str(o.get("ozet", ""))[:90],
                          "duygu": o.get("duygu") if o.get("duygu") in d else "",
                          "isik": o.get("isik") if o.get("isik") in i else "",
                          "renk": o.get("renk") if o.get("renk") in RENK_TURU else "",
                          "neden": str(o.get("neden", ""))[:160]})
        if cikti:
            return cikti
    except Exception:
        pass
    return [dict(x, isik="", neden="yerel kural") for x in yerel]
