"""Öğren, ikinci adım: düzeltmenin NEDENİ (19 Aralık 2026).

Kullanıcı: "birebir kopyalayıp hatasını yapmasın, yorumlayabilsin"; "neyi anlamadığını anlasın"; "ha bu yüzdenmiş deyip grafikte ne
değişmiş, görüntüde ne değişmiş algılasın"; "aynı klibe de uygulasın, tekrar basınca gerçekten öğrendiğini ve uyguladığını görelim".

Bir düzeltme dersi artık yalnız "orta ton +12 kod" sayıları değil, nedeni taşır: panel neyi yanlış bıraktı (yüz karanlık, renk soğuk…),
grafikte ve görüntüde ne değişti, hangi yönde ve ne kadar ayar gerekir, kullanıcının sonuçta ulaştığı ölçü (hedef). Dersin uygulanışı:
  * aynı klip (aynı kaynak dosya ve yer): kapalı döngü; panelin şimdiki sonucundan kullanıcının sonucuna kalan fark kadar ayar, tam güç;
  * benzer durum (aynı kamera, panelin bıraktığı ölçü o dersteki ölçüye yakın): dersin yönü %70 güçle;
  * bunlar yoksa eski kamera dersi (en az 3 klip, yarım ölçü) değişmeden sürer.
Uygulanan ders görüntü ve grafikle denetlenir (denetle): yeni teknik hata, ters yön ya da aynı klipte hedeften uzaklaşma varsa geri alınır.
Bu modül Resolve'a dokunmaz; ölçü alır, ayar döndürür. Saf Python."""
import claude_renk_ogren as OG

BENZER_ESIK = 0.6   # iki karenin ölçü uzaklığı (durum_mesafe) bundan küçükse "benzer durum"
BENZER_GUC = 0.7    # benzer klibe dersin gücü (aynı klibe 1.0)
SINIR = {"ayni": {"parlak": 2.5, "kontrast": 2.0, "doygunluk": 2.0, "isi": 2.0},      # ayar birimi: parlak 1 = 0.4 durak, kontrast 1 = %10, doygunluk 1 = %15
         "benzer": {"parlak": 1.2, "kontrast": 1.0, "doygunluk": 1.0, "isi": 1.0}}
KRITIK_HATA = ("patlak", "siyah_ezik", "golge_teal", "ten_sari", "ten_pembe", "ten_soluk", "parade")  # ışık tercihi (yüz karanlık/parlak) hata sayılmaz: ders tam onu öğretir
YON_ESIK = {"parlak": 0.03, "kontrast": 0.02, "doygunluk": 0.02, "isi": 0.003}  # uygulamadan sonra ölçülen etkinin "ters" sayılması için en az büyüklük
YOK = "ölçülür bir değişiklik yok"
EKSIK_AD = {"yuz_karanlik": "yüzü fazla karanlık bırakmak", "yuz_parlak": "yüzü fazla parlak bırakmak",
            "orta_karanlik": "orta tonları fazla karanlık bırakmak", "orta_parlak": "orta tonları fazla parlak bırakmak",
            "kontrast_az": "kontrastı az bırakmak", "kontrast_fazla": "kontrastı fazla bırakmak",
            "doygunluk_az": "doygunluğu az bırakmak", "doygunluk_fazla": "doygunluğu fazla bırakmak",
            "isi_soguk": "rengi fazla soğuk bırakmak", "isi_sicak": "rengi fazla sıcak bırakmak", "ten_acisi": "ten tonunu kaçırmak"}


def _kod(v, k=1023):
    return f"{v * k:.0f}"


def neden_cikar(teknik, gorsel, once, sonra):
    """Düzeltmenin nedeni. teknik: OG.fark, gorsel: OG.gorsel_fark, once: panelin bıraktığı ölçü, sonra: kullanıcının ölçüsü (OG.olc).
    {"eksik": [kod], "neden": [cümle], "grafik": [cümle], "yon": {ayar: değer (tam ölçü)}, "once", "hedef", "elle": [node]} ya da çıkarılacak bir şey yoksa None."""
    g = gorsel or {}
    T = OG.turler(teknik)
    E, N, Y = [], [], {}
    olcu_var = bool(g and once and sonra)
    if olcu_var:
        on_t, so_t = once.get("ten"), sonra.get("ten")
        if on_t and so_t and abs(g.get("ten_luma", 0.0)) >= 15:
            yukari = g["ten_luma"] > 0
            d = OG._durak(on_t["luma"], so_t["luma"])
            E.append("yuz_karanlik" if yukari else "yuz_parlak")
            N.append(f"panel yüzü {'fazla karanlık' if yukari else 'fazla parlak'} bıraktı (yüz {_kod(on_t['luma'])} → {_kod(so_t['luma'])} kod); "
                     f"sen ışığı yüze göre {abs(d):.1f} durak {'kaldırdın' if yukari else 'indirdin'}")
            Y["parlak"] = d / 0.4
        elif abs(g.get("orta", 0.0)) >= 12:
            yukari = g["orta"] > 0
            E.append("orta_karanlik" if yukari else "orta_parlak")
            N.append(f"panel orta tonları {'fazla karanlık' if yukari else 'fazla parlak'} bıraktı (orta ton {_kod(once['orta'])} → {_kod(sonra['orta'])} kod, "
                     f"yaklaşık {g['durak']:+.1f} durak); sen {'kaldırdın' if yukari else 'indirdin'}")
            Y["parlak"] = g["durak"] / 0.4
        if "kontrast" in T and abs(g.get("kontrast_oran", 0.0)) >= 0.06:
            artti = g["kontrast_oran"] > 0
            E.append("kontrast_az" if artti else "kontrast_fazla")
            N.append(f"panel kontrastı {'az' if artti else 'fazla'} bıraktı (aydınlık–gölge aralığı %{g['kontrast_oran'] * 100:+.0f}); sen {'artırdın' if artti else 'azalttın'}")
            Y["kontrast"] = g["kontrast_oran"] / 0.10
        if "doygunluk" in T and abs(g.get("doy_oran", 0.0)) >= 0.06:
            artti = g["doy_oran"] > 0
            E.append("doygunluk_az" if artti else "doygunluk_fazla")
            N.append(f"panel doygunluğu {'az' if artti else 'fazla'} bıraktı (%{g['doy_oran'] * 100:+.0f}); sen {'artırdın' if artti else 'azalttın'}")
            Y["doygunluk"] = g["doy_oran"] / 0.15
        if "renk" in T and abs(g.get("sicak", 0.0)) >= 0.006:
            isindi = g["sicak"] > 0
            E.append("isi_soguk" if isindi else "isi_sicak")
            N.append(f"panel rengi {'fazla soğuk' if isindi else 'fazla sıcak'} bıraktı (grafikte kırmızı–mavi dengesi kaydı); sen {'ısıttın' if isindi else 'soğuttun'}")
            Y["isi"] = g["sicak"] / 0.02
        if abs(g.get("ten_aci", 0.0)) >= 3:
            E.append("ten_acisi")
            N.append(f"yüzün tonu {'sarıya' if g['ten_aci'] > 0 else 'kırmızıya'} {abs(g['ten_aci']):.0f}° kaydırıldı (ten çizgisi 123°)")
    elle = [f"{e['node']} ({', '.join(e['araclar'][:3])})" if e.get("araclar") else e["node"] for e in (teknik or {}).get("eklenen", [])][:4]
    if elle:
        N.append("elle node ekledin (" + ", ".join(elle) + "); panel bunu birebir kopyalamaz, yalnız ışık ve renk etkisini ölçüyle uygular")
    grafik = OG.parade_cumleleri(g.get("parade")) if g else []
    if not (E or N or Y):
        return None
    return {"eksik": E, "neden": N, "grafik": grafik[:3], "yon": {a: round(v, 2) for a, v in Y.items() if abs(v) >= 0.06},
            "once": once if olcu_var else None, "hedef": sonra if olcu_var else None, "elle": elle}


def durum_mesafe(a, b):
    """İki karenin ölçüsü (OG.olc) ne kadar benzer: 0 aynı, 1 ≈ her ölçüde bir tolerans fark. Ölçü yoksa büyük sayı."""
    if not a or not b:
        return 9.9
    t = [abs(a["orta"] - b["orta"]) / 0.12,
         abs((a["p95"] - a["p05"]) - (b["p95"] - b["p05"])) / 0.20,
         abs(a["doy"] - b["doy"]) / max(0.5 * (a["doy"] + b["doy"]), 0.04) / 0.5,
         abs((a["kirmizi"] - a["mavi"]) - (b["kirmizi"] - b["mavi"])) / 0.04]
    ta, tb = a.get("ten"), b.get("ten")
    if bool(ta) != bool(tb):
        t.append(2.0)
    elif ta:
        t.append(abs(ta["luma"] - tb["luma"]) / 0.12)
    return sum(t) / len(t)


def hedefe_ayar(simdi, hedef, turler, sinir):
    """Aynı klip, kapalı döngü: panelin şimdiki sonucundan kullanıcının sonucuna kalan fark, ayar birimiyle (OG.AYAR_BIRIM). Yalnız kullanıcının
    dokunduğu türler (kontrast, doygunluk, renk); parlaklık her zaman."""
    if not simdi or not hedef:
        return {}
    A = {}
    st, ht = simdi.get("ten"), hedef.get("ten")
    if st and ht and abs((ht["luma"] - st["luma"]) * 1023) >= 8:
        A["parlak"] = OG._durak(st["luma"], ht["luma"]) / 0.4
    elif abs((hedef["orta"] - simdi["orta"]) * 1023) >= 8:
        A["parlak"] = OG._durak(simdi["orta"], hedef["orta"]) / 0.4
    if "kontrast" in turler:
        A["kontrast"] = ((hedef["p95"] - hedef["p05"]) / max(simdi["p95"] - simdi["p05"], 1e-3) - 1) / 0.10
    if "doygunluk" in turler:
        A["doygunluk"] = (hedef["doy"] / max(simdi["doy"], 1e-4) - 1) / 0.15
    if "renk" in turler:
        A["isi"] = ((hedef["kirmizi"] - hedef["mavi"]) - (simdi["kirmizi"] - simdi["mavi"])) / 0.02
    return _kisitla(A, sinir)


def _kisitla(A, sinir):
    S = {}
    for a, v in A.items():
        v = max(-sinir.get(a, 1.0), min(sinir.get(a, 1.0), v))
        if abs(v) >= 0.06:
            S[a] = round(v, 2)
    return S


def _ayni_kaynak(a, b):
    """İki kaynak kimliği ([dosya, kaynakta başlangıç karesi]) aynı klip mi: aynı dosya, başlangıç en çok 2 kare farklı."""
    try:
        return bool(a and b and a[0] == b[0] and abs(int(a[1]) - int(b[1])) <= 2)
    except (TypeError, ValueError, IndexError):
        return False


def _ozet(a, k):
    return {"anahtar": a, "ad": k.get("ad"), "neden": list((k.get("neden") or {}).get("neden") or [])[:2]}


def ders_ara(D, kamera, kimlik, simdi, uygulanan=None):
    """Bu klip için klibe özel ders: önce aynı klibin kendi düzeltmesi, yoksa aynı kameradaki benzer durumlar.
    D: dersler.json, kamera: kamera adı, kimlik: [dosya, başlangıç], simdi: panelin şimdiki sonucunun ölçüsü (OG.olc),
    uygulanan: kurulumda zaten eklenmiş kamera dersi (tekrar eklenmesin). {"A", "kaynak", "dersler", "hedef", "elle"} ya da None.
    A boş olabilir (aynı klip, sonuç zaten senin düzeltmene yakın): çağıran bunu söyler."""
    if not D or not simdi:
        return None
    L = [(a, k) for a, k in (D.get("klip") or {}).items() if isinstance(k.get("neden"), dict)]
    ayni = [(a, k) for a, k in L if _ayni_kaynak(k.get("kimlik"), kimlik) and k["neden"].get("hedef")]
    if ayni:
        a, k = max(ayni, key=lambda x: x[1].get("zaman") or "")
        nd = k["neden"]
        return {"A": hedefe_ayar(simdi, nd["hedef"], set(k.get("turler") or []), SINIR["ayni"]), "kaynak": "aynı klip", "hedef": nd["hedef"],
                "dersler": [_ozet(a, k)], "elle": nd.get("elle") or [], "mesafe": round(durum_mesafe(simdi, nd["hedef"]), 2)}
    sec = sorted(((durum_mesafe(k["neden"].get("once"), simdi), a, k) for a, k in L
                  if k.get("kamera") == (kamera or "?") and k["neden"].get("yon")), key=lambda x: x[0])
    sec = [x for x in sec if x[0] <= BENZER_ESIK][:3]
    if not sec:
        return None
    uygulanan = uygulanan or {}
    A = {}
    for ad in OG.AYAR_BIRIM:
        V = [x[2]["neden"]["yon"][ad] for x in sec if ad in x[2]["neden"]["yon"]]
        if not V or not (all(v > 0 for v in V) or all(v < 0 for v in V)):
            continue  # dersler bu ayarda ayrışıyor: dokunulmaz
        A[ad] = BENZER_GUC * sum(V) / len(sec) - uygulanan.get(ad, 0.0)
    return {"A": _kisitla(A, SINIR["benzer"]), "kaynak": "benzer klip", "hedef": None, "dersler": [dict(_ozet(a, k), mesafe=round(d, 2)) for d, a, k in sec],
            "elle": sorted({e for _, _, k in sec for e in (k["neden"].get("elle") or [])})[:4], "mesafe": round(sec[0][0], 2)}


def denetle(dk, once, sonra, hata0=(), hata1=()):
    """Uygulanan dersin sonucu görüntü ve grafikle denetlenir. once/sonra: uygulamadan önce ve sonra ölçü (OG.olc), hata0/hata1: o anki
    teknik hata kodları (GZ.hatalar). (kabul, açıklama): kabulde açıklama etkiyi, değilse nedeni söyler."""
    yeni = [h for h in hata1 if h in KRITIK_HATA and h not in hata0]
    if yeni:
        return False, "yeni teknik hata çıktı (" + ", ".join(yeni) + ")"
    t = (sonra or {}).get("ten")
    if t and not 0.25 <= t["luma"] <= 0.85:
        return False, f"yüz parlaklığı sınırı aştı ({_kod(t['luma'])})"
    f = OG.gorsel_fark(once, sonra) or {}
    olcu = {"parlak": f.get("durak"), "kontrast": f.get("kontrast_oran"), "doygunluk": f.get("doy_oran"), "isi": f.get("sicak")}
    ters = [a for a, v in dk["A"].items() if abs(v) >= 0.3 and olcu.get(a) is not None and olcu[a] * v < 0 and abs(olcu[a]) > YON_ESIK[a]]
    if ters:
        return False, "etki ters yöne çıktı (" + ", ".join(ters) + ")"
    if dk.get("kaynak") == "aynı klip" and dk.get("hedef"):
        d0, d1 = durum_mesafe(once, dk["hedef"]), durum_mesafe(sonra, dk["hedef"])
        if d1 > d0 + 0.05:
            return False, f"senin düzeltmene yaklaşmadı (fark {d0:.2f} → {d1:.2f})"
    S = OG.ders_cumleleri(None, f)
    return True, ("; ".join(x.replace("görüntüde ", "", 1) for x in S) if S else YOK)


def ders_yaz(dk, kabul, aciklama):
    """Günlük satırı: hangi ders, neden, ne yapıldı, grafik ve görüntü ne dedi."""
    kaynak = dk["kaynak"] + (f", {len(dk['dersler'])} ders" if len(dk["dersler"]) > 1 else "")
    ad = ", ".join(str(x.get("ad") or "?") for x in dk["dersler"][:3])
    neden = (dk["dersler"][0].get("neden") or [""])[0]
    elle = (" Elle eklediğin " + ", ".join(dk["elle"][:2]) + " node'unu kopyalamadım, yalnız etkisini uyguladım.") if dk.get("elle") else ""
    if not dk["A"]:
        return f"Ders var ({kaynak}: {ad}) ama bu klip senin düzeltmene zaten yakın (fark {dk.get('mesafe', 0):.2f}); ek ayar yapmadım."
    uy = OG.ayar_yaz(dk["A"]) or ", ".join(f"{a} {v:+.2f}" for a, v in dk["A"].items())
    if kabul:
        sonuc = ("Ters bir şey çıkmadı ama görüntüde ve grafikte ölçülür bir değişiklik de olmadı (11 PARLAKLIK uçları sabit tutuyor olabilir)"
                 if aciklama == YOK else f"Görüntüde ve grafikte doğrulandı: {aciklama}")
        return f"Öğrendiğimi uyguladım ({kaynak} · {ad}): {neden or 'senin düzeltmenin mantığı'} → {uy}. {sonuc}.{elle}"
    return f"Dersi uygulamadım ({kaynak} · {ad}): {aciklama}; klibi dersten önceki haliyle bıraktım (denenen: {uy}).{elle}"


def yanilgi_ozeti(D):
    """Derslerden panelin en sık yanılgıları (günlük için): ["panelin en sık yanılgısı: yüzü fazla karanlık bırakmak (4), …"] ya da []."""
    Z = {}
    for k in ((D or {}).get("klip") or {}).values():
        for e in ((k.get("neden") or {}).get("eksik") or []):
            Z[e] = Z.get(e, 0) + 1
    if not Z:
        return []
    return ["panelin en sık yanılgısı: " + ", ".join(f"{EKSIK_AD.get(e, e)} ({n})" for e, n in sorted(Z.items(), key=lambda x: -x[1])[:4])]
