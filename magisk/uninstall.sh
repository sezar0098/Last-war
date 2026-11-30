#!/system/bin/sh
LOCALE_DIR="/storage/emulated/0/Android/data/com.fun.lastwar.gp/files/locale"
BACKUP_ROOT="/data/adb/lastwar-persian-backup"
for BACKUP in "$BACKUP_ROOT"/*/En.bytes.original; do
  [ -f "$BACKUP" ] || continue
  VERSION="$(basename "$(dirname "$BACKUP")")"
  TARGET="$LOCALE_DIR/$VERSION/En.bytes"
  [ -d "$(dirname "$TARGET")" ] && cp -p "$BACKUP" "$TARGET"
done
