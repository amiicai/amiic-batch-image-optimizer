#!/usr/bin/env bash
# AMIIC Batch Image Optimizer (Bash version). Needs ImageMagick (magick, or convert + identify).
# Works with Bash 3.2 or newer (Linux, macOS, WSL, Git Bash).

LC_ALL=C
export LC_ALL

EXTS="jpg jpeg png webp"
MAX_PIXELS=100000000

usage() {
  cat >&2 <<'USAGE'
Usage: batch-image-optimizer.sh -i INPUT_DIR -o OUTPUT_DIR [options]
  -i, --input DIR     folder with images (jpg, jpeg, png, webp)
  -o, --output DIR    folder for the results (must be outside the input folder)
  --max-width N       fit inside this width, never enlarge (default 1600)
  --max-height N      fit inside this height, never enlarge (default 1600)
  --quality N         1-100 for jpg and webp (default 82)
  --recursive         include sub-folders
  --overwrite         replace files that already exist in the output folder
  --dry-run           show the plan, write nothing
USAGE
  exit 2
}

if command -v magick >/dev/null 2>&1; then
  IM=(magick)
  IDENT=(magick identify)
elif command -v convert >/dev/null 2>&1 && command -v identify >/dev/null 2>&1; then
  IM=(convert)
  IDENT=(identify)
else
  echo "Error: ImageMagick is not installed (need magick, or convert and identify)." >&2
  exit 2
fi

IN="" OUT="" MW=1600 MH=1600 Q=82 REC=0 OW=0 DRY=0

is_num() { # value min max
  case "$1" in '' | *[!0-9]*) return 1 ;; esac
  [ "${#1}" -le 7 ] || return 1
  [ "$((10#$1))" -ge "$2" ] && [ "$((10#$1))" -le "$3" ]
}

while [ $# -gt 0 ]; do
  case "$1" in
    -i | --input) [ $# -ge 2 ] || usage; IN="$2"; shift 2 ;;
    -o | --output) [ $# -ge 2 ] || usage; OUT="$2"; shift 2 ;;
    --max-width) [ $# -ge 2 ] && is_num "$2" 1 100000 || usage; MW=$((10#$2)); shift 2 ;;
    --max-height) [ $# -ge 2 ] && is_num "$2" 1 100000 || usage; MH=$((10#$2)); shift 2 ;;
    --quality) [ $# -ge 2 ] && is_num "$2" 1 100 || usage; Q=$((10#$2)); shift 2 ;;
    --recursive) REC=1; shift ;;
    --overwrite) OW=1; shift ;;
    --dry-run) DRY=1; shift ;;
    *) usage ;;
  esac
done
[ -n "$IN" ] && [ -n "$OUT" ] || usage

if [ ! -d "$IN" ]; then
  echo "Error: Input folder not found: $IN" >&2
  exit 2
fi
IN="${IN%/}"
[ -n "$IN" ] || IN="/"
OUT="${OUT%/}"
real_in=$(cd "$IN" && pwd -P)
# resolve OUT even if it does not exist yet: walk up to an existing parent
probe="$OUT"
tail=""
while [ ! -d "$probe" ]; do
  tail="/$(basename "$probe")$tail"
  parent=$(dirname "$probe")
  [ "$parent" = "$probe" ] && break
  probe="$parent"
done
real_out="$(cd "$probe" && pwd -P)$tail"
real_out="${real_out%/}"
case "$real_out/" in
  "$real_in"/*) echo "Error: The output folder must be outside the input folder." >&2; exit 2 ;;
esac

# Same integer maths as the Python version.
fit() { # w h -> sets NW NH
  local w=$1 h=$2
  if [ "$w" -le "$MW" ] && [ "$h" -le "$MH" ]; then
    NW=$w; NH=$h; return
  fi
  if [ $((w * MH)) -gt $((h * MW)) ]; then
    NW=$MW
    NH=$(((h * MW * 2 + w) / (2 * w)))
  else
    NH=$MH
    NW=$(((w * MH * 2 + h) / (2 * h)))
  fi
  [ "$NW" -ge 1 ] || NW=1
  [ "$NH" -ge 1 ] || NH=1
}

pct() { # a b -> +N% / -N% (truncated toward zero)
  local n=$((($2 - $1) * 100))
  printf '%+d%%' $((n / $1))
}

fsize() { wc -c <"$1" | tr -d ' '; }

is_apng() {
  tr '\000' '\001' <"$1" | grep -qa $'\001\001\001\010acTL'
}

n_ok=0 n_same=0 n_skip=0 n_fail=0 tin=0 tout=0

list_files() {
  if [ "$REC" -eq 1 ]; then
    (cd "$IN" && find . -type d -name '.?*' -prune -o -type f ! -name '.?*' -print0)
  else
    (cd "$IN" && find . -maxdepth 1 -type f ! -name '.?*' -print0)
  fi | LC_ALL=C sort -z
}

process() {
  local rel="$1" src dst ext dims w h frames tmp size_in size_out resized
  src="$IN/$rel"
  dst="$OUT/$rel"
  ext="${rel##*.}"
  [ "$ext" = "$rel" ] && ext=""
  ext=$(printf '%s' "$ext" | tr 'A-Z' 'a-z')
  case " $EXTS " in
    *" $ext "*) ;;
    *) printf 'SKIP  %s  (not a supported image)\n' "$rel"; n_skip=$((n_skip + 1)); return ;;
  esac
  if [ -e "$dst" ] || [ -L "$dst" ]; then
    if [ "$OW" -eq 0 ]; then
      printf 'SKIP  %s  (output exists, use --overwrite)\n' "$rel"; n_skip=$((n_skip + 1)); return
    fi
  fi
  size_in=$(fsize "$src")
  if [ "$ext" = "png" ] && is_apng "$src"; then
    printf 'SKIP  %s  (animated)\n' "$rel"; n_skip=$((n_skip + 1)); return
  fi
  if [ "$ext" = "webp" ]; then
    frames=$("${IDENT[@]}" -format '%n\n' "$src" 2>/dev/null | head -n 1)
    if [ -n "$frames" ] && [ "$frames" -gt 1 ] 2>/dev/null; then
      printf 'SKIP  %s  (animated)\n' "$rel"; n_skip=$((n_skip + 1)); return
    fi
  fi
  dims=$("${IM[@]}" "${src}[0]" -auto-orient -format '%w %h' info: 2>/dev/null)
  w="${dims% *}"; h="${dims#* }"
  case "$w$h" in '' | *[!0-9]*) printf 'FAIL  %s  (cannot read or write this image)\n' "$rel"; n_fail=$((n_fail + 1)); return ;; esac
  if [ $((w * h)) -gt "$MAX_PIXELS" ]; then
    printf 'FAIL  %s  (cannot read or write this image)\n' "$rel"; n_fail=$((n_fail + 1)); return
  fi
  fit "$w" "$h"
  resized=0
  if [ "$NW" -ne "$w" ] || [ "$NH" -ne "$h" ]; then resized=1; fi
  if [ "$DRY" -eq 1 ]; then
    printf 'PLAN  %s  %dx%d -> %dx%d  %d bytes\n' "$rel" "$w" "$h" "$NW" "$NH" "$size_in"
    n_ok=$((n_ok + 1)); tin=$((tin + size_in)); return
  fi
  mkdir -p "$(dirname "$dst")" || { printf 'FAIL  %s  (cannot read or write this image)\n' "$rel"; n_fail=$((n_fail + 1)); return; }
  tmp="$dst.tmp-amiic.$ext"
  local args=("${src}[0]" -auto-orient)
  if [ "$resized" -eq 1 ]; then args+=(-filter Lanczos -resize "${NW}x${NH}!"); fi
  args+=(+profile '!icc,*')
  case "$ext" in
    jpg | jpeg) args+=(-quality "$Q" -sampling-factor 4:2:0 -interlace Plane) ;;
    png) args+=(-define png:compression-level=9 -define png:compression-filter=5 -define png:exclude-chunk=bKGD,cHRM,EXIF,eXIf,gAMA,iTXt,oFFs,pHYs,sRGB,tEXt,tIME,zTXt) ;;
    webp) args+=(-quality "$Q" -define webp:method=6) ;;
  esac
  if ! "${IM[@]}" "${args[@]}" "$tmp" 2>/dev/null || [ ! -s "$tmp" ]; then
    rm -f "$tmp"
    printf 'FAIL  %s  (cannot read or write this image)\n' "$rel"; n_fail=$((n_fail + 1)); return
  fi
  size_out=$(fsize "$tmp")
  if [ "$resized" -eq 0 ] && [ "$size_out" -ge "$size_in" ]; then
    rm -f "$tmp"
    cp "$src" "$dst"
    printf 'SAME  %s  %dx%d  %d bytes (kept original, not smaller)\n' "$rel" "$w" "$h" "$size_in"
    n_same=$((n_same + 1)); tin=$((tin + size_in)); tout=$((tout + size_in))
  else
    mv -f "$tmp" "$dst"
    printf 'OK    %s  %dx%d -> %dx%d  %d -> %d bytes (%s)\n' "$rel" "$w" "$h" "$NW" "$NH" "$size_in" "$size_out" "$(pct "$size_in" "$size_out")"
    n_ok=$((n_ok + 1)); tin=$((tin + size_in)); tout=$((tout + size_out))
  fi
}

# Read the file list in the current shell (no subshell) so counters survive.
while IFS= read -r -d '' f; do
  process "${f#./}"
done < <(list_files)

plural() { if [ "$1" -eq 1 ]; then printf ''; else printf 's'; fi; }
if [ "$DRY" -eq 1 ]; then
  printf 'Plan: %d image%s to process, %d skipped, %d failed.\n' "$n_ok" "$(plural "$n_ok")" "$n_skip" "$n_fail"
else
  total=$((n_ok + n_same + n_fail))
  line=$(printf 'Done: %d image%s, %d optimized, %d kept as is, %d skipped, %d failed.' "$total" "$(plural "$total")" "$n_ok" "$n_same" "$n_skip" "$n_fail")
  if [ "$tin" -gt 0 ]; then
    line="$line $(printf '%d -> %d bytes (%s).' "$tin" "$tout" "$(pct "$tin" "$tout")")"
  fi
  printf '%s\n' "$line"
fi
[ "$n_fail" -eq 0 ] || exit 1
exit 0
