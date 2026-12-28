"""Panelin kendi scope'ları: karenin pikselinden Parade, Waveform ve Vectorscope çizer (Resolve'a dokunmaz, saf Python).
Amaç: yapay zekâ gözüne "grafik" sayı çifti değil görüntü olarak gitsin (kullanıcı, 19 Aralık: "grafik esas, görüntü aldatabilir").
Kare: (genişlik, yükseklik, 8 bit RGB). Çizim Resolve'un scope'uyla aynı hesaptır (Rec.709 luma, Cb/Cr), yalnız 8 bit çözünürlükte."""
import math

YUKSEK = 192
PARADE_KOLON = 96      # parade'in her kanalı için sütun sayısı
DALGA = 192
VEKTOR = 192
BOSLUK = 6
TEN_ACI = 123.0        # claude_renk_goz.TEN_ACI ile aynı ölçüm: atan2(Cr, Cb)


def _renk(v, kanal):
    if kanal == 0:
        return (v, v // 4, v // 4)
    if kanal == 1:
        return (v // 4, v, v // 4)
    if kanal == 2:
        return (v // 4, v // 4, v)
    return (v, v, v)


def _boya(tuval, W, x, y, c):
    k = 3 * (y * W + x)
    tuval[k], tuval[k + 1], tuval[k + 2] = c


def _yogunluk(sayac, tepe):
    ref = max(3.0, 0.30 * tepe)
    return min(255, int(255 * math.sqrt(min(1.0, sayac / ref))))


def ciz(kare, ornek=120000):
    """(genişlik, yükseklik, RGB bayt): solda RGB Parade, ortada Waveform (parlaklık), sağda Vectorscope (ten çizgisi 123°).
    Parade ve Waveform'un üst ve alt kenarı 1023 ve 0 kodudur (sarı çizgi); aralarda 256, 512, 768."""
    w, h, raw = kare[:3]
    adim = max(1, int(math.sqrt(w * h / ornek)))
    H = YUKSEK
    par = [[0] * (PARADE_KOLON * H) for _ in range(3)]
    dal = [0] * (DALGA * H)
    vek = [0] * (VEKTOR * H)
    yar = VEKTOR / 2.0
    k_v = (yar - 6) / 127.5 * 1.5      # Cb/Cr ±127 → yarıçapın 1,5 katı (düşük doygunlukta okunur)
    for y in range(0, h, adim):
        taban = 3 * w * y
        for x in range(0, w, adim):
            k = taban + 3 * x
            r, g, b = raw[k], raw[k + 1], raw[k + 2]
            px = x * PARADE_KOLON // w
            par[0][(H - 1 - r * (H - 1) // 255) * PARADE_KOLON + px] += 1
            par[1][(H - 1 - g * (H - 1) // 255) * PARADE_KOLON + px] += 1
            par[2][(H - 1 - b * (H - 1) // 255) * PARADE_KOLON + px] += 1
            ly = 0.2126 * r + 0.7152 * g + 0.0722 * b
            dal[(H - 1 - int(ly * (H - 1) / 255)) * DALGA + x * DALGA // w] += 1
            vx = int(yar + (b - ly) / 1.8556 * k_v)
            vy = int(yar - (r - ly) / 1.5748 * k_v)
            if 0 <= vx < VEKTOR and 0 <= vy < H:
                vek[vy * VEKTOR + vx] += 1
    W = 3 * PARADE_KOLON + BOSLUK + DALGA + BOSLUK + VEKTOR
    tuval = bytearray(bytes((16, 16, 16)) * (W * H))
    # parade
    for c in range(3):
        tepe = max(par[c]) or 1
        for yy in range(H):
            sat = yy * PARADE_KOLON
            for xx in range(PARADE_KOLON):
                n = par[c][sat + xx]
                if n:
                    _boya(tuval, W, c * PARADE_KOLON + xx, yy, _renk(_yogunluk(n, tepe), c))
    # waveform
    x0 = 3 * PARADE_KOLON + BOSLUK
    tepe = max(dal) or 1
    for yy in range(H):
        for xx in range(DALGA):
            n = dal[yy * DALGA + xx]
            if n:
                _boya(tuval, W, x0 + xx, yy, _renk(_yogunluk(n, tepe), 3))
    # kılavuz çizgileri: 256/512/768 soluk, 0 ve 1023 sarı
    for bol in (0.25, 0.5, 0.75):
        yy = int((H - 1) * bol)
        for xx in list(range(0, 3 * PARADE_KOLON)) + list(range(x0, x0 + DALGA)):
            if tuval[3 * (yy * W + xx)] == 16:
                _boya(tuval, W, xx, yy, (60, 60, 60))
    for yy in (0, H - 1):
        for xx in list(range(0, 3 * PARADE_KOLON)) + list(range(x0, x0 + DALGA)):
            _boya(tuval, W, xx, yy, (255, 210, 0))
    # vectorscope
    x1 = x0 + DALGA + BOSLUK
    tepe = max(vek) or 1
    for yy in range(H):
        for xx in range(VEKTOR):
            n = vek[yy * VEKTOR + xx]
            if n:
                _boya(tuval, W, x1 + xx, yy, _renk(_yogunluk(n, tepe), 3))
    for a in range(0, 360, 3):  # dış halka
        _boya(tuval, W, x1 + int(yar + (yar - 3) * math.cos(math.radians(a))), min(H - 1, max(0, int(yar - (yar - 3) * math.sin(math.radians(a))))), (80, 80, 80))
    for t in range(0, int(yar - 3)):  # ten çizgisi
        _boya(tuval, W, x1 + int(yar + t * math.cos(math.radians(TEN_ACI))), min(H - 1, max(0, int(yar - t * math.sin(math.radians(TEN_ACI))))), (255, 150, 60))
    return W, H, bytes(tuval)


def alta_ekle(ust, alt):
    """İki görüntüyü alt alta yapıştırır (genişlikler farklıysa dar olan koyu zeminle doldurulur)."""
    (w1, h1, r1), (w2, h2, r2) = ust[:3], alt[:3]
    W = max(w1, w2)
    dolgu = lambda w_: bytes((16, 16, 16)) * (W - w_)
    s1 = [r1[3 * w1 * y:3 * w1 * (y + 1)] + dolgu(w1) for y in range(h1)]
    s2 = [r2[3 * w2 * y:3 * w2 * (y + 1)] + dolgu(w2) for y in range(h2)]
    return W, h1 + h2, b"".join(s1 + s2)


def yan_yana(a, b):
    (w1, h1, r1), (w2, h2, r2) = a[:3], b[:3]
    H = max(h1, h2)
    bos = lambda w_, y_: bytes((16, 16, 16)) * w_ if y_ >= 0 else b""
    satirlar = []
    for y in range(H):
        s1 = r1[3 * w1 * y:3 * w1 * (y + 1)] if y < h1 else bytes((16, 16, 16)) * w1
        s2 = r2[3 * w2 * y:3 * w2 * (y + 1)] if y < h2 else bytes((16, 16, 16)) * w2
        satirlar.append(s1 + s2)
    return w1 + w2, H, b"".join(satirlar)
