#!/bin/bash
# 85 Color Lab kaldırma (Mac). Çift tıkla ya da Terminal'de: bash Kaldir.command
set -u
KIT="${KUR_KIT:-$HOME/Library/Application Support/85 Color Lab}"
UTIL="${KUR_UTIL:-$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility}"
LUT="${KUR_LUT:-/Library/Application Support/Blackmagic Design/DaVinci Resolve/LUT}"
echo "85 Color Lab kaldırılıyor..."
rm -f "$UTIL/85 Color Lab.py" "$UTIL/85 Color Lab Durdur.py"
echo "  ✓ Resolve menüsünden çıkarıldı"
for f in Claude_01_Kamera_CST Claude_02_Denge Claude_04_Film_DRT Claude_Hizli Claude_Parcali Claude_Stil; do
  rm -f "$LUT/Claude/DCTL/$f.dctl" 2>/dev/null
done
echo "  ✓ DCTL dosyaları kaldırıldı"
CEVAP="${KALDIR_AYARLARI_SIL:-}"
if [ -z "$CEVAP" ] && [ -t 0 ]; then
  read -r -p "Ayarların, stillerin ve kayıtların da silinsin mi? (e/H): " CEVAP
fi
case "$CEVAP" in
  e|E|evet)
    case "$KIT" in
      */"85 Color Lab") rm -rf "$KIT"; echo "  ✓ $KIT silindi";;
      *) echo "  Güvenlik: klasör adı beklenen gibi değil, silinmedi: $KIT";;
    esac
    case "$LUT/Claude" in
      */LUT/Claude) rm -rf "$LUT/Claude" 2>/dev/null && echo "  ✓ LUT/Claude silindi" || echo "  LUT/Claude silinemedi (izin gerekebilir).";;
    esac;;
  *)
    # Program dosyalarını kaldır, kişisel veriyi bırak: yalnız manifest'te listeli dosyalar silinir
    if [ -f "$KIT/manifest.json" ]; then
      while IFS= read -r yol; do
        case "$yol" in *..*|/*) continue;; esac
        rm -f "$KIT/$yol"
      done < <(grep -E '^ *"[^"]+": "[0-9a-f]{64}",?$' "$KIT/manifest.json" | sed -E 's/^ *"([^"]+)".*/\1/')
      rm -f "$KIT/manifest.json"
    fi
    echo "  Ayarların ve kayıtların duruyor: $KIT";;
esac
echo "Bitti."
if [ -t 0 ] && [ -z "${KUR_DENEME:-}" ]; then read -r -p "Kapatmak için Enter'a bas "; fi
