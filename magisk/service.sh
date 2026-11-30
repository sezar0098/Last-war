#!/system/bin/sh
MODDIR="${0%/*}"
LOCALE_DIR="/storage/emulated/0/Android/data/com.fun.lastwar.gp/files/locale"
SOURCE="$MODDIR/system/etc/lastwar/En.bytes"
BACKUP_ROOT="/data/adb/lastwar-persian-backup"
LOG="/data/adb/lastwar-persian.log"

i=0
TARGET=""
VERSION=""
while [ "$i" -lt 180 ]; do
  if [ -d "$LOCALE_DIR" ]; then
    for d in "$LOCALE_DIR"/*; do
      [ -d "$d" ] || continue
      v="${d##*/}"
      case "$v" in *[!0-9]*|"") continue ;; esac
      if [ -f "$d/En.bytes" ]; then
        if [ -z "$VERSION" ] || [ "$v" -gt "$VERSION" ]; then
          VERSION="$v"
          TARGET="$d/En.bytes"
        fi
      fi
    done
  fi
  [ -n "$TARGET" ] && break
  sleep 2
  i=$((i + 1))
done

if [ -z "$TARGET" ] || [ ! -s "$SOURCE" ]; then
  echo "ERROR: locale En.bytes or module payload missing" >> "$LOG"
  exit 0
fi

mkdir -p "$BACKUP_ROOT/$VERSION"
BACKUP="$BACKUP_ROOT/$VERSION/En.bytes.original"
if ! cmp -s "$TARGET" "$SOURCE" && [ ! -f "$BACKUP" ]; then
  cp -p "$TARGET" "$BACKUP" || exit 1
fi
cp "$SOURCE" "$TARGET.tmp" || exit 1
chmod 0644 "$TARGET.tmp"
chown media_rw:media_rw "$TARGET.tmp" 2>/dev/null || true
mv -f "$TARGET.tmp" "$TARGET" || exit 1
echo "SUCCESS: Persian En.bytes installed in locale $VERSION at $(date)" >> "$LOG"
