# 85 Color Lab sarmalayıcı: açılışta güncellemeyi uygular (önceki açılışta indirilen + şimdi kısa bir bakışla bulunan), sonra paneli
# açar; panel açıkken saatte bir arka planda yeniden bakar. Hata olursa hata.txt'ye yazılır; güncelleme hatası paneli açmayı engellemez.
import os, sys, time, traceback
_k = os.path.expanduser("~/Library/Application Support/85 Color Lab")
_h = os.path.join(_k, "hata.txt")
open(_h, "w").write("basladi " + time.strftime("%H:%M:%S") + "\n")
if _k not in sys.path:
    sys.path.insert(0, _k)
_g, _guncelleme_notu = None, ""
try:
    import claude_renk_guncelle as _g
    _eski = _g.kit_manifest(_k)["surum"]
    _g.uygula(_k)
    _bakis = _g.hizli_kontrol(_k) if hasattr(_g, "hizli_kontrol") else "olmadi"
    if _bakis == "hazir":
        _g.uygula(_k)
    _yeni = _g.kit_manifest(_k)["surum"]
    if _yeni != _eski:  # program dosyaları değişti: bu Resolve oturumunda daha önce yüklenmiş eski modüller bırakılır
        for _m in [m for m in sys.modules if m.startswith("claude_renk_")]:
            del sys.modules[_m]
        import claude_renk_guncelle as _g
        _guncelleme_notu = f"85 Color Lab güncellendi: {_eski} → {_yeni}."
    try:
        _g.arka_kontrol(_k, _bakis == "olmadi", True)
    except TypeError:  # eski motor
        _g.arka_kontrol(_k)
except BaseException:
    open(_h, "a").write("guncelleme: " + traceback.format_exc())
try:
    _p = os.path.join(_k, "Claude_Renk_Paneli_govde.py")
    exec(compile(open(_p, encoding="utf-8").read(), _p, "exec"))
    open(_h, "a").write("bitti " + time.strftime("%H:%M:%S") + "\n")
except BaseException:
    open(_h, "a").write(traceback.format_exc())
    raise
