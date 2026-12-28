#!/bin/bash
# 85 Color Lab kurulumu (Mac). Çift tıkla ya da Terminal'de: bash Kur.command
# Yaptıkları:
#   1) Programı "~/Library/Application Support/85 Color Lab" klasörüne kopyalar. Kişisel ayarlara ve kayıtlara dokunmaz.
#      Güncelleme adresini yazar: panel açılırken yeni sürüme bakar (kapatmak için o klasördeki guncelleme.json: "acik": false).
#      "85 Tarzı" başlangıç profilini yoksa bir kez ekler (var olanın üstüne yazmaz).
#   2) Resolve'un Scripts/Utility klasörüne yükleyiciyi koyar (menüde "85 Color Lab" görünür).
#   3) DCTL dosyalarını Resolve'un LUT klasörüne koyar (gerekirse Mac şifreni ister).
# Tekrar çalıştırmak güvenlidir.
set -u
BURASI="$(cd "$(dirname "$0")" && pwd)"
KIT="${KUR_KIT:-$HOME/Library/Application Support/85 Color Lab}"
UTIL="${KUR_UTIL:-$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility}"
LUT="${KUR_LUT:-/Library/Application Support/Blackmagic Design/DaVinci Resolve/LUT}"

SURUM="$(grep -o '"surum": *"[^"]*"' "$BURASI/panel/manifest.json" 2>/dev/null | head -1 | sed -E 's/.*: *"([^"]*)"/\1/')"
echo "85 Color Lab ${SURUM:-} kuruluyor..."
if [ "$(uname)" != "Darwin" ] && [ -z "${KUR_DENEME:-}" ]; then
  echo "Bu kurulum yalnız Mac içindir."; exit 1
fi
if [ ! -d "$BURASI/panel" ] || [ ! -d "$BURASI/resolve_scripts" ]; then
  echo "HATA: 'panel' ve 'resolve_scripts' klasörleri bu dosyanın yanında olmalı. Zip'i tamamen açtın mı?"; exit 1
fi
if [ ! -d "/Applications/DaVinci Resolve/DaVinci Resolve.app" ] && [ -z "${KUR_DENEME:-}" ]; then
  echo "UYARI: DaVinci Resolve Applications klasöründe bulunamadı. Kuruluma devam ediyorum; Resolve Studio gerekir."
fi

# 1) program
mkdir -p "$KIT" || { echo "HATA: $KIT oluşturulamadı."; exit 1; }
cp -R "$BURASI/panel/." "$KIT/" || { echo "HATA: dosyalar kopyalanamadı."; exit 1; }
# güncelleme ayarı (kişisel katman): yoksa ya da adresi boşsa (eski kapalı deneme kurulumu) resmî adres yazılır.
# Kullanıcının yazdığı başka adrese ve "acik": false seçimine dokunulmaz.
GUNCELLEME_ADRESI="https://github.com/fatihyilmazm/85-color-lab/releases/latest/download/guncelleme.json"
if [ ! -f "$KIT/guncelleme.json" ] || grep -Eq '"adres"[[:space:]]*:[[:space:]]*""' "$KIT/guncelleme.json"; then
  ACIK=true
  if [ -f "$KIT/guncelleme.json" ] && grep -Eq '"acik"[[:space:]]*:[[:space:]]*false' "$KIT/guncelleme.json"; then ACIK=false; fi
  printf '{\n "adres": "%s",\n "acik": %s\n}\n' "$GUNCELLEME_ADRESI" "$ACIK" > "$KIT/guncelleme.json"
fi
# başlangıç profilleri (kişisel katman): yalnız yoksa konur, kullanıcının düzenlediğine dokunulmaz
if [ -d "$BURASI/varsayilan/profiller" ]; then
  ( cd "$BURASI/varsayilan/profiller" && find . -type f -name '*.json' ) | while IFS= read -r p; do
    [ -e "$KIT/profiller/$p" ] || { mkdir -p "$(dirname "$KIT/profiller/$p")" && cp "$BURASI/varsayilan/profiller/$p" "$KIT/profiller/$p"; }
  done
fi
xattr -dr com.apple.quarantine "$KIT" 2>/dev/null || true
echo "  ✓ Program: $KIT"

# 2) Resolve menüsü
mkdir -p "$UTIL" || { echo "HATA: $UTIL oluşturulamadı."; exit 1; }
for f in "$BURASI/resolve_scripts/"*.py; do cp "$f" "$UTIL/"; done
xattr -dr com.apple.quarantine "$UTIL" 2>/dev/null || true
echo "  ✓ Resolve menüsü: $UTIL"

# 3) DCTL (panelin LUT/DCTL klasörü). /Library altı yazılamıyorsa bir kez Mac şifresi istenir.
CL="$LUT/Claude"
if ! mkdir -p "$CL/DCTL" 2>/dev/null || [ ! -w "$CL" ]; then
  echo "  Resolve'un LUT klasörüne yazmak için Mac şifren istenecek..."
  KULLANICI="$(id -un)"
  osascript -e "do shell script \"mkdir -p '$CL/DCTL' && chown -R '$KULLANICI' '$CL'\" with administrator privileges" >/dev/null 2>&1 \
    || echo "  UYARI: LUT klasörü hazırlanamadı. Panelde Gelişmiş › DCTL kur düğmesi sonradan denenebilir."
fi
if [ -w "$CL/DCTL" ] && cp "$BURASI/panel/DCTL/"*.dctl "$CL/DCTL/" 2>/dev/null; then
  echo "  ✓ DCTL: $CL/DCTL"
else
  echo "  UYARI: DCTL dosyaları kopyalanamadı (Parçalı ışık ve hızlı önizleme etkilenir)."
fi

# Claude Code var mı? (yalnız bilgi)
CC=""
for y in "$HOME/.local/bin/claude" /opt/homebrew/bin/claude /usr/local/bin/claude "$HOME/.claude/local/claude"; do
  [ -x "$y" ] && CC="$y" && break
done
if [ -n "$CC" ]; then
  echo "  i Claude Code bulundu. Panel varsayılan olarak Claude hesabınla konuşur: yazdığın istek ve klibin küçük karesi Claude'a gider."
  echo "    İstemezsen panelde Yorumlayan kutusunu 'Yerel yorumlayıcı' yap (hiçbir şey gönderilmez)."
else
  echo "  i Claude Code bulunamadı. Panel çevrimdışı yerel yorumlayıcıyla çalışır; istersen sonra kurarsın."
fi

echo
echo "Kurulum bitti. Resolve'u kapatıp yeniden aç."
echo "Color sayfası › Workspace › Scripts › 85 Color Lab"
if [ -t 0 ] && [ -z "${KUR_DENEME:-}" ]; then read -r -p "Kapatmak için Enter'a bas "; fi
