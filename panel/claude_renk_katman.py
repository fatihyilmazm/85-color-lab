"""Paylaşılan renk katmanı: Grup tarzında klibin renk grubunun post-clip grafiği, Timeline tarzında timeline'ın kendi grafiği.

19 Aralık 2026. GERÇEK RESOLVE'DA DENENMEDİ: yalnız taklit grafikle test edildi (kaynak/testler/mock/test_katman.py).
Resolve API'sinde grup ve timeline grafiğinin yalnız şu çağrıları var: GetNumNodes, GetNodeLabel, GetLUT, SetLUT, GetToolsInNode,
SetNodeEnabled, ApplyGradeFromDRX, ResetAllGrades. SetCDL yok (yalnız klibin kendi grafiğinde, TimelineItem.SetCDL). Bu yüzden
paylaşılan katmana yalnız .drx ile yazılır; 02 DENGE, 03 ELLE ve 11 PARLAKLIK (CDL ile ayarlananlar) hep klipte kalır.

Bu modül Resolve'u içe almaz: nesneleri çağıran verir. Her işlev, doğrulanamazsa hiçbir şeyi yarım bırakmaz ve nedenini döner."""

ON_EK = "85 Look · "   # panelin renk grubu adının başı: kullanıcının kendi gruplarına dokunulmaz


def grup_adi(stil_adi):
    return (ON_EK + str(stil_adi or "look"))[:60]


def panelin_grubu(grup):
    return bool(grup) and str(grup.GetName() or "").startswith(ON_EK)


def etiketler(g, ayir=lambda a: (a, None)):
    """Grafikteki node adları (görünmez işaretsiz). ayir: claude_renk_drx.ayir."""
    return [ayir(g.GetNodeLabel(i) or "")[0] for i in range(1, int(g.GetNumNodes() or 0) + 1)]


def dolu_mu(g):
    """Grafikte renk var mı (birden çok node ya da tek node'da LUT/araç). Okunamazsa True: emin olmadan yazılmaz."""
    try:
        n = int(g.GetNumNodes() or 0)
        return n > 1 or (n == 1 and bool(g.GetLUT(1) or g.GetToolsInNode(1)))
    except Exception:
        return True


def panelin(g, adlar, ayir=lambda a: (a, None)):
    """Grafik tam olarak panelin bu katmanı mı (node adları sırayla eşleşiyor)."""
    try:
        return bool(g) and etiketler(g, ayir) == list(adlar)
    except Exception:
        return False


def hedef(proje, tl, item, yer, stil_adi, olustur=False):
    """Paylaşılan katmanın grafiği: (grafik, ad). Yazılamıyorsa (None, neden).
    yer "timeline": timeline'ın kendi grafiği. yer "post_clip": klibin panel grubu (yoksa olustur=True ile yaratılır ve klip atanır;
    klip panelin olmayan bir gruptaysa dokunulmaz). Klip başka bir stilin panel grubundaysa yeni stilin grubuna geçer."""
    if yer == "timeline":
        g = tl.GetNodeGraph() if tl else None
        return (g, "timeline") if g else (None, "timeline grafiği alınamadı")
    if yer != "post_clip":
        return None, "paylaşılan katman yok"
    if not item:
        return None, "klip yok"
    ad = grup_adi(stil_adi)
    gr = item.GetColorGroup()
    if gr and not panelin_grubu(gr):
        return None, f"klip '{gr.GetName()}' grubunda (panelin grubu değil), dokunulmadı"
    if gr and gr.GetName() == ad:
        return gr.GetPostClipNodeGraph(), ad
    if not olustur:
        return None, "klip panelin renk grubunda değil"
    gr = next((x for x in (proje.GetColorGroupsList() or []) if x.GetName() == ad), None) or proje.AddColorGroup(ad)
    if not gr:
        return None, "renk grubu oluşturulamadı"
    if not item.AssignToColorGroup(gr):
        return None, "klip renk grubuna atanamadı"
    return gr.GetPostClipNodeGraph(), ad


def kopya_uye(kaynak, hedef_item):
    """Kaynak klip panelin renk grubundaysa hedef klibi de aynı gruba koyar (CopyGrades grubu taşımaz). Tamamsa True; grup yoksa da True."""
    try:
        gr = kaynak.GetColorGroup()
        if not panelin_grubu(gr):
            return True
        mevcut = hedef_item.GetColorGroup()
        if mevcut and mevcut.GetName() == gr.GetName():
            return True
        return bool(hedef_item.AssignToColorGroup(gr))
    except Exception:
        return True  # grup bilgisi okunamıyorsa yapıştırma bu yüzden bozulmasın


def uyelikten_cik(item):
    """Klibi panelin renk grubundan çıkarır (başkasının grubuna dokunmaz). Çıkardıysa grubun adı, yoksa ""."""
    try:
        gr = item.GetColorGroup()
        if not panelin_grubu(gr):
            return ""
        ad = str(gr.GetName())
        return ad if item.RemoveFromColorGroup() else ""
    except Exception:
        return ""


def yaz(g, drx_yolu, adlar, ayir=lambda a: (a, None), lut_koy=None, lutlar=None):
    """.drx'i paylaşılan grafiğe uygular ve doğrular. Grafikte panelin olmayan renk varsa hiçbir şey yazmaz. Tamamsa (True, "").
    lutlar: {node adı: LUT yolu}: araçta karşılığı olmayan dönüşüm (MFY Special) lut_koy(grafik, sıra, yol) ile node'a konur."""
    adlar = list(adlar)
    if dolu_mu(g) and not panelin(g, adlar, ayir):
        return False, "grafikte panelin kurmadığı renk node'ları var, üstüne yazılmadı"
    if not g.ApplyGradeFromDRX(drx_yolu, 0):
        return False, "Resolve .drx'i kabul etmedi"
    if not panelin(g, adlar, ayir):
        try:
            g.ResetAllGrades()
        except Exception:
            pass
        return False, "uygulanan katmanın node'ları beklenen gibi değil, geri sıfırlandı"
    for i in range(1, len(adlar) + 1):
        g.SetNodeEnabled(i, True)
    for ad, yol in (lutlar or {}).items():
        if yol and ad in adlar and lut_koy and not lut_koy(g, adlar.index(ad) + 1, yol):
            return False, f"{ad} node'una LUT konamadı"
    return True, ""


def kapat(g):
    """Paylaşılan katmanın açık node'larını kapatır (look'suz ölçüm için); kapatılan sıraları döner. ac() geri açar."""
    kapanan = []
    for i in range(1, int(g.GetNumNodes() or 0) + 1):
        if g.SetNodeEnabled(i, False):
            kapanan.append(i)
    return kapanan


def ac(g, kapanan):
    for i in kapanan:
        g.SetNodeEnabled(i, True)
