"""Referans look kararları (23 Aralık 2026): sahne sınıfı + güven, ten açısı, teal, look aileleri, kalkık siyah.
Saf Python, Resolve'a ve panele dokunmaz; panel (gövde) yalnız karar_ver / ten_hedefi / teal_karari / siyah_hedefi çağırır.

Kaynak: ekip "Referans look toplantısı" yanıtı (23 Aralık 03:55) ve 34 referans karenin ölçümü (0–1023 ölçeği; küçük örnek, aynı karelerde ayarlandı:
aşırı uyum riski, kullanıcının kendi kliplerinde ÖLÇÜLMEDİ, gerçek Resolve'da DENENMEDİ). Sayılar yalnız kural ve istem içindir.
  siyah p1 medyan 30, orta p50 183, parlak p99 712; gündüz p50 >= 265, gündüz gövde p99 medyan 810; gece kaynaksız gövde 450–700, kaynaklı 700–900 (uç 1000+);
  gecede p99,9 >= 900 kaynak işareti (31/34, aşırı uyum riski: tek başına karar vermez); yüz röportajda 260–390; ten ortalama 127,5° (kuralımız 123°).
İLKE: bu modülün sahne sınıfı YALNIZ ÖNERİ sinyalidir. Güven eşiğin altındaysa otomatik look seçilmez, teal kapalı kalır, ten 123°'de kalır, siyah ≈ 1'de kalır ve
sahneyi kullanıcı seçer. Hiçbir ayar kendiliğinden eskisinden "fazla" yapmaz: yeni davranışların hepsi DURUM bayrağıyla kapatılır (VARSAYILAN, aşağıda).
Açı sistemi (tek standart): panelin vectorscope açısı, Cb/Cr düzleminde atan2(Cr, Cb), derece; ten çizgisi 123°, teal 255°, camgöbeği 283°, mavi 352° (gaci/iaci aynı sistem)."""
import json
import math
import os

KOD = 1023.0

# ------------------------------------------------------------------------------------------------------------------ ayarlar (gövdenin DURUM sözlüğü)
AYAR = {}   # gövde kendi DURUM sözlüğünü buraya bağlar (RL.AYAR = DURUM); anahtar yoksa VARSAYILAN geçerli
VARSAYILAN = {
    "referans_sahne": True,          # A: sahne sınıfı ve güven ölçülür, günlüğe yazılır (yalnız öneri; hiçbir ayarı kendiliğinden değiştirmez). False: hiç ölçülmez.
    "referans_guven_esik": 0.60,     # A: güven bunun altındaysa sahne "belirsiz": otomatik look yok, teal kapalı, ten 123°, kullanıcı sahneyi seçer
    "referans_sahne_secim": "",      # A: kullanıcının seçtiği sahne ("gunduz", "gece_kaynakli", "gece_kaynaksiz", "ic_rontaj"); boş = ölçüm
    "ten_sahneye_gore": False,       # B: True: sıcak sahne/look'ta ten çizgisi 123–133° arasında esner (güven yüksekse); False: ten hep 123°
    "referans_teal": False,          # C: True: gece/loş + soğuk kaynak + yüksek güvende gölgeye hafif teal (240–300°, %2–4, en çok %6) kendiliğinden eklenir
    "mat_siyah": False,              # E: True: "mat look" bilinçle seçildi; ölçüm uygunsa siyah tabanı 70–130'a kalkar (otomatik kaldırma YOK)
    "mat_siyah_kod": 90,             # E: mat look'ta siyah tabanı (10 bit kod; 70–130 arasına sıkıştırılır)
}


def ayar(ad):
    return AYAR.get(ad, VARSAYILAN[ad])


# ------------------------------------------------------------------------------------------------------------------ A: sahne sınıfı ve güven
SINIFLAR = ("gunduz", "gece_kaynakli", "gece_kaynaksiz", "ic_rontaj")
SINIF_AD = {"gunduz": "gündüz / açık", "gece_kaynakli": "ışık kaynaklı gece", "gece_kaynaksiz": "kaynaksız loş gece",
            "ic_rontaj": "iç mekân / röportaj", "belirsiz": "belirsiz"}
GUNDUZ_ORTA = 265.0 / KOD      # p50 bunun üstü gündüz/açık, altı gece/loş (referans: gündüz p50 >= 265)
ORTA_MARJ = 96.0 / KOD         # eşikten bu kadar uzak = tam güven (parade_sahne'deki güven payının 3 katı)
KAYNAK_P999 = 880.0 / KOD      # gecede p99,9 bunun üstü "kaynak var" işareti (referans 900; işaret tek başına karar vermez)
KAYNAK_P999_MARJ = 90.0 / KOD
KAYNAK_GOVDE = 685.0 / KOD     # gövde (p99) bunun üstü kaynaklı gece (referans: kaynaklı 700–900, kaynaksız 450–700)
KAYNAK_GOVDE_MARJ = 100.0 / KOD
GELIS_GENIS = 0.60             # gecede p90 bunun üstüyse geniş parlak alan var: parlak gece ya da low-key gündüz riski
GELIS_GOLGE_AZ = 0.20          # gecede p10 bunun üstüyse gölge payı çok az: düz ışıklı sahne
GUNDUZ_P99_ALT = 0.50          # gündüzde p99 bunun altındaysa parlak uç düşük: gündüz kuşkulu
RONTAJ_ORTA = (0.17, 0.42)     # iç mekân/röportaj: yüz var + p50 bu aralıkta + belirgin ışık kaynağı yok
RONTAJ_P99, RONTAJ_P999 = 0.80, 0.88
RONTAJ_YUZ = (0.20, 0.70)      # yüz parlaklığı (node 11 öncesi); referans röportajda 260–390, panelin hedefi 583–655
KAPASITE = {1: 0.75, 2: 0.85}  # kare sayısı başına güven tavanı (3 ve üstü: 1.0): tek karede emin olmak zor
ISIK_YONU_YOK_TAVAN = 0.90     # ışık yönü ölçülemediyse güven en çok bu
GUVEN_ESIK = 0.60


def _kisit(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def olcum_yap(p1, p10, p50, p90, p99, p999, yuz=None, isik_lr=None, isik_ud=None, golge=None, sicak=None):
    """Bir karenin ölçüsü (hepsi node 11 ÖNCESİ gerçek değer, luma 0–1). yuz: yüzün parlaklığı ya da None; isik_lr/isik_ud: sağ−sol ve üst−alt parlaklık farkı
    (ortalamaya oranla, ışık yönü); golge: gölgenin ortalama (Cb, Cr) sapması ya da None; sicak: ışıkların sıcaklığı (140° eksenine izdüşüm, MFY 'sicak' ile aynı birim)."""
    return {"p1": p1, "p10": p10, "p50": p50, "p90": p90, "p99": p99, "p999": p999, "yuz": yuz, "isik_lr": isik_lr, "isik_ud": isik_ud,
            "golge": golge, "sicak": sicak}


def olcum_sekilden(sekil, p999, yuz=None, golge=None, sicak=None, isik_lr=None, isik_ud=None):
    """gövdenin tiff_oku çıktısından: sekil = kanal başına [uç, %1, %10, orta, %90, %99, uç] (0–1), p999 = kanal başına %99,9."""
    def ly(i):
        return 0.2126 * sekil[0][i] + 0.7152 * sekil[1][i] + 0.0722 * sekil[2][i]
    return olcum_yap(ly(1), ly(2), ly(3), ly(4), ly(5), 0.2126 * p999[0] + 0.7152 * p999[1] + 0.0722 * p999[2], yuz, isik_lr, isik_ud, golge, sicak)


def olcum_pikselden(kare, yuz=None, adet=24000):
    """Bir kareden (genişlik, yükseklik, 8 bit RGB baytları) ölçü çıkarır: yüzdelikler, ışık yönü, gölge sapması, ışık sıcaklığı. Saf Python; ~24 bin pikselden örnek."""
    w, h, px = kare[0], kare[1], kare[2]
    n = w * h
    if n <= 0 or len(px) < n * 3:
        return None
    adim = max(1, n // adet)
    Y, sol, sag, ust, alt, golge_, isik_ = [], [], [], [], [], [], []
    for i in range(0, n, adim):
        r, g, b = px[3 * i] / 255.0, px[3 * i + 1] / 255.0, px[3 * i + 2] / 255.0
        y = 0.2126 * r + 0.7152 * g + 0.0722 * b
        Y.append(y)
        x_, y_ = i % w, i // w
        (sag if x_ >= w // 2 else sol).append(y)
        (alt if y_ >= h // 2 else ust).append(y)
        cb, cr = (b - y) / 1.8556, (r - y) / 1.5748
        if 0.03 < y < 0.25 and math.hypot(cb, cr) < 0.05:   # renkli eşya sayılmaz (GZ.olcu ile aynı)
            golge_.append((cb, cr))
        isik_.append((y, cb, cr))
    Y.sort()
    N = len(Y)

    def yz(q):
        return Y[min(N - 1, int(q * N))]
    ort = max(sum(Y) / N, 0.05)
    lr = (sum(sag) / max(1, len(sag)) - sum(sol) / max(1, len(sol))) / ort if sol and sag else None
    ud = (sum(ust) / max(1, len(ust)) - sum(alt) / max(1, len(alt))) / ort if ust and alt else None
    gl = [sum(c[i] for c in golge_) / len(golge_) for i in (0, 1)] if len(golge_) > 0.04 * N else None
    # ışıkların rengi: en parlak %25 (ve y > 0.25), doygun olmayanlar; 140° eksenine (turuncu) izdüşüm: pozitif sıcak
    isik_.sort(key=lambda t: t[0])
    ust25 = [t for t in isik_[int(0.75 * N):] if t[0] > 0.25 and math.hypot(t[1], t[2]) < 0.12]
    ax, ay = math.cos(math.radians(140.0)), math.sin(math.radians(140.0))
    sicak = sum(ax * t[1] + ay * t[2] for t in ust25) / len(ust25) if len(ust25) > 0.04 * N else None
    return olcum_yap(yz(0.01), yz(0.10), yz(0.50), yz(0.90), yz(0.99), yz(0.999), yuz, lr, ud, gl, sicak)


def golge_payi(k, seviye=0.08):
    """Karenin luma'sı `seviye`nin altında kalan oranı (yüzdelik eğrisinden doğrusal aradeğerle; ışığın sağ üst köşesinden bağımsız basit gölge payı)."""
    nok = [(0.0, 0.0), (k["p1"], 0.01), (k["p10"], 0.10), (k["p50"], 0.50), (k["p90"], 0.90), (k["p99"], 0.99), (1.0, 1.0)]
    for (x0, q0), (x1, q1) in zip(nok, nok[1:]):
        if seviye <= x1:
            return q0 if x1 <= x0 else q0 + (q1 - q0) * (seviye - x0) / (x1 - x0)
    return 1.0


def _kare_sinifla(k):
    """Tek karenin (sınıf, güven 0–1, notlar). Güven = eşiklere uzaklıktan (marj) ve çelişki kontrollerinden gelir; ışık yönü varsa ek kanıttır."""
    notlar = []
    p50, p99, p999, p90, p10 = k["p50"], k["p99"], k["p999"], k["p90"], k["p10"]
    yuz = k.get("yuz")
    isik = max(abs(k["isik_lr"]), abs(k["isik_ud"])) if k.get("isik_lr") is not None and k.get("isik_ud") is not None else None
    # iç mekân / röportaj: yüz var, ortanca orta aralıkta, belirgin ışık kaynağı yok
    if yuz is not None and RONTAJ_YUZ[0] <= yuz <= RONTAJ_YUZ[1] and RONTAJ_ORTA[0] <= p50 <= RONTAJ_ORTA[1] and p99 <= RONTAJ_P99 and p999 <= RONTAJ_P999:
        marj = min((p50 - RONTAJ_ORTA[0]) / 0.04, (RONTAJ_ORTA[1] - p50) / 0.04, (RONTAJ_P99 - p99) / 0.08, (RONTAJ_P999 - p999) / 0.06, 1.0)
        return "ic_rontaj", _kisit(marj), ["yüz var, orta pozlu iç mekân (röportaj): yüz pozu korunur"]
    if p50 >= GUNDUZ_ORTA:
        g = _kisit((p50 - GUNDUZ_ORTA) / ORTA_MARJ)
        if p99 < GUNDUZ_P99_ALT:
            g *= 0.6
            notlar.append("gündüz için parlak uç düşük (düz/loş gündüz olabilir)")
        return "gunduz", g, notlar
    # gece / loş: ışık kaynağı var mı? p99,9 ve gövde (p99) birlikte; ikisi çelişirse güven düşer
    s999 = _kisit((p999 - KAYNAK_P999) / KAYNAK_P999_MARJ, -1.0, 1.0)
    s99 = _kisit((p99 - KAYNAK_GOVDE) / KAYNAK_GOVDE_MARJ, -1.0, 1.0)
    skor = 0.6 * s999 + 0.4 * s99
    kaynakli = skor > 0
    g = min(_kisit((GUNDUZ_ORTA - p50) / ORTA_MARJ), _kisit(abs(skor) / 0.6))
    if s999 * s99 < 0 and min(abs(s999), abs(s99)) > 0.3:
        g *= 0.5
        notlar.append("p99,9 ile gövde (p99) çelişiyor: küçük ışık kaynağı ya da geniş sönük alan, kaynak belirsiz")
    if p90 >= GELIS_GENIS:
        g *= 0.6
        notlar.append("gece için geniş parlak alan (p90 yüksek): parlak gece ya da low-key gündüz olabilir")
    if p10 >= GELIS_GOLGE_AZ:
        g *= 0.7
        notlar.append("gölge payı az (düz ışıklı sahne): low-key gece değil olabilir")
    if isik is not None:   # ışık yönü ek kanıt: kaynaklı gece yönlü olur, kaynaksız loş gece yönsüz olur
        if kaynakli and isik < 0.04:
            g *= 0.85
            notlar.append("ışık kaynağı var ama ışık yönsüz (kaynak kadraj dışı ya da küçük olabilir)")
        elif not kaynakli and isik >= 0.20:
            g *= 0.85
            notlar.append("kaynaksız denildi ama ışık güçlü yönlü")
    return ("gece_kaynakli" if kaynakli else "gece_kaynaksiz"), _kisit(g), notlar


def sahne_sinifla(olcumler, kullanici_sahne=None):
    """Klip boyunca ölçülen karelerden sahne sınıfı ve güven. Dönen sözlük: sinif, guven (0–1), belirsiz (güven < eşik), yuz (yüz pozu korunur), kaynak
    (gecede ışık kaynağı), kaynak_adi ("olcum" | "kullanici"), olc (p1/p50/p99/gölge payı), notlar, kare_sayisi.
    Kareler aynı sınıfta olmalı (ayrışırsa belirsiz). Kullanıcı sahne seçtiyse sınıf odur, güven 1.0 (hâlâ ölçüm notları verilir)."""
    esik = float(ayar("referans_guven_esik"))
    olc = [k for k in (olcumler or []) if k]
    S = {"sinif": "belirsiz", "guven": 0.0, "belirsiz": True, "yuz": False, "kaynak": None, "kaynak_adi": "olcum", "olc": None, "notlar": [], "kare_sayisi": len(olc),
         "esik": esik, "soguk": None, "sicak": None, "golge": None}
    if olc:
        S["yuz"] = any(k.get("yuz") is not None for k in olc)
        med = lambda a: sorted(k[a] for k in olc)[len(olc) // 2]   # klip boyunca ortanca
        S["olc"] = {"p1": med("p1"), "p10": med("p10"), "p50": med("p50"), "p99": med("p99"), "golge_payi": sum(golge_payi(k) for k in olc) / len(olc),
                    "detay": min(k["p10"] - k["p1"] for k in olc)}
        sic = [k["sicak"] for k in olc if k.get("sicak") is not None]
        S["sicak"] = sum(sic) / len(sic) if sic else None
        gl = [k["golge"] for k in olc if k.get("golge")]
        S["golge"] = [sum(g[i] for g in gl) / len(gl) for i in (0, 1)] if gl else None
    if kullanici_sahne in SINIFLAR:
        S.update(sinif=kullanici_sahne, guven=1.0, belirsiz=False, kaynak_adi="kullanici")
        S["kaynak"] = kullanici_sahne == "gece_kaynakli" if kullanici_sahne.startswith("gece") else None
        S["notlar"].append(f"sahne kullanıcı tarafından seçildi: {SINIF_AD[kullanici_sahne]}")
        return S
    if not olc:
        S["notlar"].append("ölçü yok")
        return S
    per = [_kare_sinifla(k) for k in olc]
    if len({s for s, _, _ in per}) != 1:
        S["notlar"].append("kareler farklı sınıflara düşüyor: " + ", ".join(sorted({SINIF_AD[s] for s, _, _ in per})))
        return S
    sinif = per[0][0]
    g = min(p[1] for p in per) * KAPASITE.get(len(per), 1.0)
    if all(k.get("isik_lr") is None or k.get("isik_ud") is None for k in olc):
        g = min(g, ISIK_YONU_YOK_TAVAN)
        S["notlar"].append("ışık yönü ölçülmedi (güven tavanı %d%%)" % round(ISIK_YONU_YOK_TAVAN * 100))
    for p in per:
        for n_ in p[2]:
            if n_ and n_ not in S["notlar"]:
                S["notlar"].append(n_)
    S.update(sinif=sinif, guven=round(_kisit(g), 3))
    S["belirsiz"] = S["guven"] < esik
    if sinif.startswith("gece"):
        S["kaynak"] = sinif == "gece_kaynakli"
    return S


# ------------------------------------------------------------------------------------------------------------------ C: soğuk kaynak kanıtı ve teal
TEAL_ACI = (240.0, 300.0)        # tek açı standardı: vectorscope açısı (ten 123°, teal 255°, camgöbeği 283°)
TEAL_ACI_VARSAYILAN = 255.0      # ölçülü soğuk sapma yoksa (yalnız etiket) panelin "teal" açısı
TEAL_GUC = (2.0, 4.0)            # güç, gmik biriminde = yüzde (gmik 1 ≈ Cb/Cr kayması 0,005; "gmik en çok 6" kuralıyla aynı ölçek)
TEAL_GUC_TAVAN = 6.0
SOGUK_ACI = (230.0, 355.0)       # gölge sapması bu açı aralığındaysa soğuk (yeşil-camgöbeği-mavi); sıcak gölge 90–200°
SOGUK_MIN = 0.008                # gölge sapmasının en az büyüklüğü (Cb/Cr düzleminde)
SOGUK_GUCLU = 0.016              # bu ve üstü: güç aralığının üst ucu
GOLGE_TEAL_TAVAN = 0.022         # gölgenin Cb'si bunu geçtiyse zaten teal (claude_renk_goz.GOLGE_TEAL_TAVAN ile aynı)
SOGUK_ETIKETLER = ("soğuk", "soguk", "neon", "ay ışığı", "ay isigi", "ay ışığı", "yağmurlu cam", "yagmurlu cam", "teal duvar", "mavi ışık", "mavi isik", "mavi saat", "cold")


def aci_derece(cb, cr):
    return math.degrees(math.atan2(cr, cb)) % 360.0


def soguk_kaynak(S, etiket=None):
    """Teal için 'görünür soğuk kaynak' kanıtı (ölçümle tanımlı): (var mı, ölçülü açı ya da None, büyüklük, neden).
    Kanıt = sahne etiketi (kullanıcı ya da yapay zekâ: neon, ay ışığı, yağmurlu cam, teal duvar...) VEYA gölge renk sapmasının soğuk yöne ölçümü."""
    et = (etiket or "").lower() if isinstance(etiket, str) else " ".join(map(str, etiket or [])).lower()
    gl = S.get("golge") if S else None
    olculu = None
    if gl:
        b = math.hypot(gl[0], gl[1])
        a = aci_derece(gl[0], gl[1])
        if b >= SOGUK_MIN and SOGUK_ACI[0] <= a <= SOGUK_ACI[1]:
            olculu = (a, b)
    etiketli = [e for e in SOGUK_ETIKETLER if e in et]
    if olculu:
        return True, olculu[0], olculu[1], f"gölge sapması soğuk yönde ({olculu[0]:.0f}°, {olculu[1]:.3f})"
    if etiketli:
        return True, None, 0.0, f"sahne etiketi: {etiketli[0]}"
    return False, None, 0.0, "görünür soğuk kaynak kanıtı yok (etiket yok, gölge sapması soğuk değil)"


def teal_karari(S, etiket=None, mevcut_gmik=0.0, ayar_=None):
    """Gölgeye hafif teal verilsin mi? Dönen: {"izin": bool, "aci": 240–300 ya da None, "guc": 2–4 (gmik) ya da 0, "neden": str, "kod": ret kodu}.
    TÜM koşullar birlikte: bayrak açık (varsayılan KAPALI) + sınıf gece/loş (gündüz, röportaj ve belirsizde asla) + güven eşiğin üstünde + soğuk kaynak kanıtı +
    gölge zaten teal değil + kullanıcı/yapay zekâ gölge tonu (gmik) vermemiş. Güç %2–4, en çok %6 (toplam)."""
    acik = ayar("referans_teal") if ayar_ is None else ayar_
    ret = lambda kod, neden: {"izin": False, "aci": None, "guc": 0.0, "kod": kod, "neden": neden}
    if not acik:
        return ret("kapali", "teal kapalı (varsayılan; açmak: DURUM['referans_teal'])")
    if S["belirsiz"] or S["sinif"] == "belirsiz":
        return ret("belirsiz", f"sahne belirsiz (güven {S['guven']:.2f} < {S['esik']:.2f}): teal kapalı, sahneyi kullanıcı seçer")
    if S["sinif"] not in ("gece_kaynakli", "gece_kaynaksiz"):
        return ret("sahne", f"{SINIF_AD[S['sinif']]} sahnesinde teal yok (yalnız gece/loş)")
    var, aci, buyukluk, neden = soguk_kaynak(S, etiket)
    if not var:
        return ret("kaynak_yok", neden)
    gl = S.get("golge")
    if gl and gl[0] > GOLGE_TEAL_TAVAN:
        return ret("zaten_teal", f"gölge zaten teal (Cb {gl[0]:+.3f} > {GOLGE_TEAL_TAVAN}): eklenmez")
    if mevcut_gmik and mevcut_gmik > 0:
        return ret("golge_tonu_var", f"gölge tonu zaten verilmiş (gmik {mevcut_gmik:g}): dokunulmaz")
    a = TEAL_ACI_VARSAYILAN if aci is None else _kisit(aci, TEAL_ACI[0], TEAL_ACI[1])
    guc = TEAL_GUC[0] + (TEAL_GUC[1] - TEAL_GUC[0]) * _kisit((buyukluk - SOGUK_MIN) / (SOGUK_GUCLU - SOGUK_MIN)) if buyukluk else TEAL_GUC[0]
    guc = min(guc, TEAL_GUC[1], TEAL_GUC_TAVAN)
    # kendi eklediğimiz teal gölge ölçüsünün 'fazla teal' sınırını (Cb 0,022) aşırmasın: gölgenin Cb kalan payına sığdır (0,75: gölge ağırlığı)
    cb_birim = 0.75 / 200.0 * math.cos(math.radians(a))
    if gl and cb_birim > 0:
        kalan = GOLGE_TEAL_TAVAN - max(0.0, gl[0])
        guc = min(guc, kalan / cb_birim)
        if guc < TEAL_GUC[0]:
            return ret("pay_yok", f"gölge Cb'sinde teal için pay kalmadı (Cb {gl[0]:+.3f}, sınır {GOLGE_TEAL_TAVAN}): eklenmez")
    guc = round(guc, 1)
    return {"izin": True, "aci": round(a, 1), "guc": guc, "kod": "izin", "neden": f"{SINIF_AD[S['sinif']]}, güven {S['guven']:.2f}, {neden}: gölgeye hafif teal {a:.0f}°, güç %{guc:g}"}


# ------------------------------------------------------------------------------------------------------------------ B: ten çizgisi sahneye bağlı
TEN_VARSAYILAN = 123.0
TEN_ESNEK_TAVAN = 133.0          # sıcak sahne/look'ta çizgi en çok bu kadar kayar (referans ortalaması 127,5°)
TEN_KROMA_TABAN = 0.08           # ten kroması (Cb/Cr büyüklüğü) bunun altındaysa esneme yok; ten kroması %8'in altına inmesin
SICAK_ALT, SICAK_UST = 0.012, 0.040   # sıcaklık (MFY 'sicak' birimi) bu aralıkta 0 → tam esneme


def ten_hedefi(S, look_sicak=0.0, ten_kroma=None, ayar_=None):
    """Ten çizgisinin hedefi (derece) ve nedeni. Varsayılan 123°. YALNIZ bayrak açıkken, sahne belirsiz değilken (güven >= eşik) ve sahne/look sıcakken
    123–133° arasında esner; ten kroması 0,08'in altındaysa esnemez. Gündüz de esner (sıcak ışık = altın saat); belirsizde ve kapalıyken 123."""
    acik = ayar("ten_sahneye_gore") if ayar_ is None else ayar_
    if not acik:
        return TEN_VARSAYILAN, "kapalı: ten çizgisi 123°"
    if S["belirsiz"] or S["sinif"] == "belirsiz":
        return TEN_VARSAYILAN, f"sahne belirsiz (güven {S['guven']:.2f}): ten çizgisi 123°"
    if ten_kroma is not None and ten_kroma < TEN_KROMA_TABAN:
        return TEN_VARSAYILAN, f"ten kroması düşük ({ten_kroma:.3f} < {TEN_KROMA_TABAN}): ten çizgisi 123°"
    w = max(S.get("sicak") or 0.0, look_sicak or 0.0)
    s = _kisit((w - SICAK_ALT) / (SICAK_UST - SICAK_ALT))
    if s <= 0:
        return TEN_VARSAYILAN, f"sahne/look sıcak değil (sıcaklık {w:+.3f}): ten çizgisi 123°"
    h = round(TEN_VARSAYILAN + (TEN_ESNEK_TAVAN - TEN_VARSAYILAN) * s, 1)
    return h, f"sıcak sahne/look (sıcaklık {w:+.3f}, güven {S['guven']:.2f}): ten çizgisi {h:g}° (123–133 arası)"


# ------------------------------------------------------------------------------------------------------------------ E: kalkık siyah (yalnız bilinçli mat look)
SIYAH_VARSAYILAN = 1.2           # Parade'in siyahı (10 bit kod): motorun SEVIYE_SABIT_ALT'ı; "varsayılan siyah sıfıra yakın (<= 40)"
SIYAH_HEDEF_TAVAN = 40.0
MAT_SIYAH = (70, 130)
MAT_DETAY_FARK = 10.0 / KOD      # mat look'ta koyu yüzeyler ayrışmalı: p10 − p1 en az bu (yoksa kalkık siyah gölgeyi düzleştirir)
TEPE_TABAN = {"gunduz": 950.0, "ic_rontaj": 950.0, "gece_kaynakli": 900.0, "gece_kaynaksiz": 650.0, "belirsiz": 1022.0}   # parlak ucun en alt sınırı (parade_sahne ile uyumlu)
TEPE_VARSAYILAN = 1022.0


def siyah_hedefi(S, olc=None, ayar_=None, kod=None):
    """Parade siyahının gideceği kod ve nedeni. Varsayılan 1,2 (≈ 1). YALNIZ kullanıcı mat look'u bilinçle seçtiyse (bayrak) VE sahne belirsiz değilse VE ölçüm
    o look'a uyuyorsa (koyu yüzeyler ayrışıyor: p10 − p1 >= 10 kod; gündüzde ya da gecede fark etmez) 70–130 arasına kalkar. Otomatik kaldırma YOK."""
    acik = ayar("mat_siyah") if ayar_ is None else ayar_
    if not acik:
        return SIYAH_VARSAYILAN, "mat look seçilmedi: siyah ≈ 1"
    if S["belirsiz"] or S["sinif"] == "belirsiz":
        return SIYAH_VARSAYILAN, f"sahne belirsiz (güven {S['guven']:.2f}): siyah ≈ 1"
    o = olc or S.get("olc") or {}
    fark = o.get("detay")   # klibin en düz karesinde p10 − p1 (koyu yüzeylerin ayrışması)
    if fark is None or fark < MAT_DETAY_FARK:
        return SIYAH_VARSAYILAN, "ölçüm mat look'a uymuyor (koyu yüzeyler ayrışmıyor): siyah ≈ 1"
    k = int(round(_kisit(float(ayar("mat_siyah_kod") if kod is None else kod), MAT_SIYAH[0], MAT_SIYAH[1])))
    return float(k), f"mat look seçili ve ölçüm uygun (koyu yüzeyler ayrışıyor): siyah tabanı {k}"


def tepe_taban(S):
    """Parlak ucun (Parade tepesi) en alt sınırı: kaynaklı gecede 900'ün, kaynaksız low-key gecede 650'nin, gündüz/röportajda 950'nin altına inmez; belirsizde 1022 (esneme yok)."""
    return TEPE_TABAN.get(S["sinif"], TEPE_VARSAYILAN) if not S["belirsiz"] else TEPE_VARSAYILAN


# ------------------------------------------------------------------------------------------------------------------ D: look aileleri (6 → 5)
# Eski altı aile: zeytin-yeşil araba gecesi, tek renk amber, sıcak tungsten/mum gecesi, teal soğuk, doğal mat, doygun renk ayrımı.
# Amber + tungsten/mum TEK "sıcak gece" ailesi, iki varyant. Kodda bu adlarla kayıtlı ayar/DRX/profil bulunamadı (profiller/ boş); eşleme tablosu yine de eski ad → yeni aile.
AILELER = {
    "sicak_gece": {"ad": "Sıcak gece", "varyantlar": {"amber": "Amber (tek renk)", "tungsten_mum": "Tungsten / mum"}, "sahne": ("gece_kaynakli", "gece_kaynaksiz"),
                   "aciklama": "sıcak tek ışık kaynağı gecesi; amber varyantı tek renk, tungsten/mum varyantı daha yumuşak ve çok tonlu"},
    "zeytin_gece": {"ad": "Zeytin-yeşil gece", "varyantlar": {}, "sahne": ("gece_kaynakli", "gece_kaynaksiz"), "aciklama": "zeytin-yeşil araba gecesi: düşük doygunluk, yeşilimsi gölge-orta ton"},
    "teal_soguk": {"ad": "Teal soğuk", "varyantlar": {}, "sahne": ("gece_kaynakli", "gece_kaynaksiz"), "aciklama": "soğuk kaynaklı gece/loş sahne; gölgede hafif teal (yalnız soğuk kaynak kanıtıyla)"},
    "dogal_mat": {"ad": "Doğal mat", "varyantlar": {}, "sahne": SINIFLAR, "aciklama": "yumuşak kontrast, düşük doygunluk; siyah tabanı yalnız bilinçli seçimle 70–130"},
    "doygun_ayrim": {"ad": "Doygun renk ayrımı", "varyantlar": {}, "sahne": ("gunduz", "gece_kaynakli", "ic_rontaj"), "aciklama": "renkleri ayıran doygun look; neon ve gündüz renkli sahne"},
}
ESKI_AD = {   # eski ad (normalize) → (yeni aile, varyant)
    "zeytin-yeşil araba gecesi": ("zeytin_gece", None), "zeytin yesil araba gecesi": ("zeytin_gece", None), "zeytin": ("zeytin_gece", None), "zeytin_gece": ("zeytin_gece", None),
    "tek renk amber": ("sicak_gece", "amber"), "amber": ("sicak_gece", "amber"), "tek_renk_amber": ("sicak_gece", "amber"),
    "sıcak tungsten/mum gecesi": ("sicak_gece", "tungsten_mum"), "sicak tungsten/mum gecesi": ("sicak_gece", "tungsten_mum"), "tungsten": ("sicak_gece", "tungsten_mum"),
    "mum": ("sicak_gece", "tungsten_mum"), "tungsten_mum": ("sicak_gece", "tungsten_mum"), "sicak_tungsten_mum": ("sicak_gece", "tungsten_mum"),
    "teal soğuk": ("teal_soguk", None), "teal soguk": ("teal_soguk", None), "teal_soguk": ("teal_soguk", None),
    "doğal mat": ("dogal_mat", None), "dogal mat": ("dogal_mat", None), "dogal_mat": ("dogal_mat", None),
    "doygun renk ayrımı": ("doygun_ayrim", None), "doygun renk ayrimi": ("doygun_ayrim", None), "doygun_ayrim": ("doygun_ayrim", None),
    "sıcak gece": ("sicak_gece", None), "sicak gece": ("sicak_gece", None), "sicak_gece": ("sicak_gece", None),
}


def aile_coz(ad):
    """Eski ya da yeni aile adı → (aile_id, varyant) ya da None. Büyük/küçük harf ve boşluk/altçizgi farkı önemsenmez."""
    if not isinstance(ad, str):
        return None
    t = " ".join(ad.strip().replace("İ", "i").replace("I", "ı").lower().split())
    for anahtar in (t, t.replace(" ", "_"), t.replace("_", " ")):
        if anahtar in ESKI_AD:
            return ESKI_AD[anahtar]
    return None


def look_oner(S, etiket=None):
    """Sahne sınıfına uyan look aileleri (yalnız öneri, sıralı). Güven eşiğin altındaysa BOŞ: otomatik look seçilmez, sahneyi kullanıcı seçer."""
    if S["belirsiz"] or S["sinif"] == "belirsiz":
        return []
    sira = {"gunduz": ["dogal_mat", "doygun_ayrim"], "ic_rontaj": ["dogal_mat", "doygun_ayrim"],
            "gece_kaynakli": ["sicak_gece", "zeytin_gece", "doygun_ayrim"], "gece_kaynaksiz": ["zeytin_gece", "sicak_gece", "dogal_mat"]}[S["sinif"]]
    if S["sinif"].startswith("gece") and soguk_kaynak(S, etiket)[0]:
        sira = sira[:1] + ["teal_soguk"] + sira[1:]   # soğuk kaynak kanıtı varsa teal soğuk ikinci sırada
    return [a for a in sira if S["sinif"] in AILELER[a]["sahne"]]


def otomatik_look_izni(S):
    """Otomatik look seçilebilir mi: yalnız güven eşiğin üstündeyse. Altındaysa (False, neden): sahneyi kullanıcı seçer."""
    if S["belirsiz"] or S["sinif"] == "belirsiz":
        return False, f"sahne belirsiz (güven {S['guven']:.2f} < {S['esik']:.2f}): otomatik look seçilmedi, teal kapalı, sahneyi sen seç"
    return True, ""


# MFY look'larını (Altın Taş, Sert Sinema...) ailelere ölçüm sayılarından eşler (kare kullanılmaz): MFY_Ozellik.json (kontrast, doy, sicak, parlaklik, isik) + tarif metni.
def _bant(x, merkez, yari):
    return _kisit(1.0 - abs(x - merkez) / yari)


def aile_puanlari(f, tarif=""):
    """f: MFY_Ozellik girdisi {kontrast, doy, sicak, parlaklik, isik: [Cb, Cr]}. Dönen {(aile, varyant): puan 0–1}. Kaba, kanıtı sayıdan alan bir eşleme;
    tarif metni yalnız veto için kullanılır (pastel/solmuş look'a 'doygun ayrım' dememek gibi)."""
    t = (tarif or "").lower()
    k, d, s = f.get("kontrast", 1.0), f.get("doy", 1.0), f.get("sicak", 0.0)
    isik = f.get("isik") or [0.0, 0.0]
    yesil = _bant(aci_derece(isik[0], isik[1]), 190.0, 40.0) * _kisit(math.hypot(*isik) / 0.02) if math.hypot(*isik) > 1e-6 else 0.0
    P = {
        ("dogal_mat", None): _kisit(1.0 - max(0.0, k - 0.99) / 0.06) * _kisit(1.0 - max(0.0, d - 1.0) / 0.12),
        ("doygun_ayrim", None): _kisit((d - 1.05) / 0.12),
        ("sicak_gece", "amber"): _kisit((s - 0.02) / 0.02) * _kisit((d - 1.0) / 0.1),
        ("sicak_gece", "tungsten_mum"): _bant(s, 0.025, 0.012) * (1.0 if k >= 0.98 else 0.5),
        ("teal_soguk", None): _kisit(-s / 0.01) if s <= 0 else (0.5 if "teal" in t else 0.0),
        ("zeytin_gece", None): yesil * (1.0 if d <= 1.0 and k >= 1.0 else 0.5),
    }
    if any(w in t for w in ("pastel", "solmuş", "soluk", "nostalji", "arşiv")):
        P[("doygun_ayrim", None)] *= 0.3
    if s >= 0.03:   # sıcaklık baskınsa (tek renk) doygunluk "renk ayrımı" değil, tek renk amber'dir
        P[("doygun_ayrim", None)] *= 0.6
    return P


def mfy_aileleri(kit, esik=0.5):
    """MFY Special look'larını ailelere eşler: [(look id, ad, aile, varyant, puan, ikinci)] ve eşleşmeyenler. Yalnız kod/veri (MFY_Ozellik.json + MFY_Special.json)."""
    try:
        with open(os.path.join(kit, "MFY_Ozellik.json"), encoding="utf-8") as fh:
            oz = json.load(fh)["looklar"]
        with open(os.path.join(kit, "MFY_Special.json"), encoding="utf-8") as fh:
            sp = json.load(fh)["stiller"]
    except (OSError, ValueError, KeyError):
        return [], []
    eslesen, yok = [], []
    for st in sp:
        f = oz.get(st.get("id"))
        if not f:
            yok.append((st.get("id"), st.get("ad"), "ölçü yok"))
            continue
        P = sorted(aile_puanlari(f, st.get("tarif", "")).items(), key=lambda kv: -kv[1])
        (a, v), p = P[0]
        ikinci = P[1] if len(P) > 1 and P[1][1] >= esik else None
        if p >= esik:
            eslesen.append((st["id"], st.get("ad"), a, v, round(p, 2), (ikinci[0], round(ikinci[1], 2)) if ikinci else None))
        else:
            yok.append((st["id"], st.get("ad"), f"en yakın {a}{'/' + v if v else ''} puanı {p:.2f} < {esik}"))
    return eslesen, yok


# ------------------------------------------------------------------------------------------------------------------ hepsi bir arada
def karar_ver(olcumler, kullanici_sahne=None, etiket=None, look_sicak=0.0, ten_kroma=None, mevcut_gmik=0.0):
    """Ölçülerden (olcum_yap/olcum_sekilden/olcum_pikselden) tek karar: sahne, otomatik look izni, öneri aileler, ten çizgisi, teal, siyah, tepe tabanı.
    Hiçbir şeyi uygulamaz; panel kararı okuyup bayrakları kendi bakar (teal_karari / ten_hedefi / siyah_hedefi bayrak kapalıysa eski değeri döndürür)."""
    S = sahne_sinifla(olcumler, kullanici_sahne if kullanici_sahne else (ayar("referans_sahne_secim") or None))
    ten, ten_n = ten_hedefi(S, look_sicak, ten_kroma)
    teal = teal_karari(S, etiket, mevcut_gmik)
    siyah, siyah_n = siyah_hedefi(S)
    izin, izin_n = otomatik_look_izni(S)
    aileler = look_oner(S, etiket)
    return {"sahne": S, "otomatik_look": izin, "otomatik_look_neden": izin_n, "aileler": aileler, "ten_aci": ten, "ten_neden": ten_n,
            "teal": teal, "siyah": siyah, "siyah_neden": siyah_n, "tepe_taban": tepe_taban(S), "ozet": ozet_yaz(S, teal, ten, siyah, aileler)}


def ozet_yaz(S, teal=None, ten=None, siyah=None, aileler=None):
    """Günlük ve yapay zekâ istemi için tek satır (Türkçe)."""
    if S["sinif"] == "belirsiz":
        s = f"Sahne önerisi: belirsiz (güven {S['guven']:.2f} < {S['esik']:.2f}); otomatik look yok, teal kapalı, ten 123°, siyah ≈ 1: sahneyi sen seç"
    else:
        o = S.get("olc") or {}
        s = (f"Sahne önerisi: {SINIF_AD[S['sinif']]}, güven {S['guven']:.2f} ({S['kare_sayisi']} kare"
             + (f", p1 {o['p1'] * KOD:.0f} / p50 {o['p50'] * KOD:.0f} / p99 {o['p99'] * KOD:.0f}" if o else "") + ")")
        if S["yuz"]:
            s += "; yüz var (yüz pozu korunur)"
        if S.get("kaynak_adi") == "kullanici":
            s = s.replace("Sahne önerisi:", "Sahne (senin seçimin):", 1)
    if teal and teal.get("izin"):
        s += f"; teal {teal['aci']:.0f}° %{teal['guc']:g}"
    if ten is not None and abs(ten - TEN_VARSAYILAN) > 0.05:
        s += f"; ten çizgisi {ten:g}°"
    if siyah is not None and siyah > SIYAH_VARSAYILAN + 0.05:
        s += f"; siyah tabanı {siyah:.0f}"
    if aileler:
        s += "; uyan look aileleri: " + ", ".join(AILELER[a]["ad"] for a in aileler)
    return s + ". Yalnız öneri."
