#!/usr/bin/env bash
# Measure what the redesign must not make worse (docs/redesign/PLAN.md §6):
# time to the first frame and resident memory once idle, for each front end.
#
#   dev/measure.sh [quick|widgets|both] [--idle N] [--gallery] [--packages]
#
# Launches the app offscreen on a COPY of your profile (like dev/quick_rig.sh:
# silent, no play reports, null keyring), waits for the boot mark that means
# the first frame is up, idles N seconds (default 8), then reads VmRSS / VmHWM
# from /proc. JT_LOOK is passed through, so `JT_LOOK=terminal dev/measure.sh`
# measures the new look. --gallery measures the kit gallery instead of the
# app. --packages lists the latest release's bundle sizes for the record.
#
# Output: one line per run, tab-separated:
#   ui  look  first_frame_ms  rss_mb  hwm_mb
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${ROOT}/.venv/bin/python"
[ -x "$PY" ] || PY=python3
WORK="${JT_MEASURE_DIR:-${XDG_RUNTIME_DIR:-/tmp}/jt-measure}"

which_ui=both idle=8 gallery=0 packages=0
while [ $# -gt 0 ]; do
    case "$1" in
        quick|widgets|both) which_ui="$1" ;;
        --idle) idle="$2"; shift ;;
        --gallery) gallery=1 ;;
        --packages) packages=1 ;;
        *) echo "unknown option $1" >&2; exit 2 ;;
    esac
    shift
done

if [ "$packages" = 1 ]; then
    tag="$(gh release view --json tagName --jq .tagName 2>/dev/null || true)"
    if [ -n "$tag" ]; then
        echo "# release $tag"
        gh release view "$tag" --json assets \
            --jq '.assets[] | select(.name | test("flatpak$|AppImage$|whl$|setup.exe$|dmg$")) | "\(.size/1048576|floor) MB\t\(.name)"'
    fi
fi

measure_one() {
    local ui="$1"
    local home="$WORK/home-$ui" log="$WORK/$ui.log" mark pid rss hwm ms
    mkdir -p "$home/.config" "$home/.cache" "$home/.local/share" "$WORK/tmp"
    if [ ! -d "$home/.config/jellytoast" ] && [ -d "$HOME/.config/jellytoast" ]; then
        cp -r "$HOME/.config/jellytoast" "$home/.config/"
    fi
    rm -f "$log"
    if [ "$ui" = quick ]; then mark="quick: first frame rendered"; else mark="event loop idle after show"; fi
    local env=(
        JT_UI="$ui" JT_BOOT_TIMING=1 JT_LOG=info JT_INSTANCE_KEY="jt-measure-$ui" JT_AUDIO_NULL=1
        JT_NO_PLAY_REPORTS=1 JT_RIG=1 TMPDIR="$WORK/tmp"
        PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring
        XDG_CONFIG_HOME="$home/.config" XDG_CACHE_HOME="$home/.cache" XDG_DATA_HOME="$home/.local/share"
        QT_QPA_PLATFORM=offscreen QSG_RHI_BACKEND=opengl QT_QUICK_BACKEND=rhi
        JT_LOOK="${JT_LOOK:-}"
    )
    [ "$gallery" = 1 ] && env+=(JT_GALLERY=1)
    cd "$ROOT"
    env "${env[@]}" "$PY" -m jellytoast >"$log" 2>&1 &
    pid=$!
    ms=""
    for _ in $(seq 1 120); do
        if line=$(grep -h "boot .*$mark" "$log" 2>/dev/null | head -1) && [ -n "$line" ]; then
            ms=$(printf '%s' "$line" | sed -E 's/.*boot +([0-9.]+) ms.*/\1/')
            break
        fi
        kill -0 "$pid" 2>/dev/null || { echo "$ui exited early — $log" >&2; return 1; }
        sleep 0.25
    done
    [ -n "$ms" ] || { echo "$ui: no '$mark' mark within 30 s — $log" >&2; kill "$pid" 2>/dev/null || true; return 1; }
    sleep "$idle"
    rss=$(awk '/^VmRSS/{printf "%.0f", $2/1024}' "/proc/$pid/status")
    hwm=$(awk '/^VmHWM/{printf "%.0f", $2/1024}' "/proc/$pid/status")
    kill "$pid" 2>/dev/null || true
    sleep 0.5
    kill -9 "$pid" 2>/dev/null || true
    printf '%s\t%s\t%s\t%s\t%s\n' "$ui" "${JT_LOOK:-classic}" "${ms%.*}" "$rss" "$hwm"
}

printf 'ui\tlook\tfirst_frame_ms\trss_mb\thwm_mb\n'
case "$which_ui" in
    quick) measure_one quick ;;
    widgets) measure_one widgets ;;
    both) measure_one quick; measure_one widgets ;;
esac
