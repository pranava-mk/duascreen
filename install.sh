#!/usr/bin/env bash
# Install duascreen into ~/.local/share/duascreen and symlink ~/.local/bin/duascreen.
# Usage: ./install.sh [--uninstall]. No root needed; touches nothing else.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHARE="${HOME:?}/.local/share/duascreen"
BINDIR="${HOME:?}/.local/bin"
LINK="$BINDIR/duascreen"
LAUNCHER="$SHARE/bin/duascreen"

if [[ "${1:-}" == "--uninstall" ]]; then
    # Remove only what the installer created.
    if [[ -L "$LINK" && "$(readlink "$LINK")" == "$LAUNCHER" ]]; then
        rm -f "$LINK"
        echo "removed $LINK"
    elif [[ -e "$LINK" || -L "$LINK" ]]; then
        echo "left $LINK alone (not ours)"
    fi
    if [[ -d "$SHARE/duascreen" ]]; then
        rm -rf "${SHARE:?}/duascreen"
        echo "removed $SHARE/duascreen"
    fi
    if [[ -e "$LAUNCHER" ]]; then
        rm -f "$LAUNCHER"
        echo "removed $LAUNCHER"
    fi
    rmdir "$SHARE/bin" 2>/dev/null || true
    rmdir "$SHARE" 2>/dev/null || true
    echo "your layout file (~/.config/duascreen) was left in place"
    exit 0
elif [[ $# -gt 0 ]]; then
    echo "usage: $0 [--uninstall]" >&2
    exit 2
fi

command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' \
    || { echo "python 3.9 or newer is required" >&2; exit 1; }

if [[ -L "$LINK" ]]; then
    if [[ "$(readlink "$LINK")" != "$LAUNCHER" ]]; then
        echo "$LINK is a symlink to $(readlink "$LINK"), not to us; refusing to replace it" >&2
        exit 1
    fi
elif [[ -e "$LINK" ]]; then
    echo "$LINK exists and is not a symlink; refusing to replace it" >&2
    exit 1
fi

mkdir -p "$SHARE/bin" "$BINDIR"
rm -rf "${SHARE:?}/duascreen"
cp -r "$SRC/duascreen" "$SHARE/duascreen"
cp "$SRC/bin/duascreen" "$LAUNCHER"
chmod +x "$LAUNCHER"
find "$SHARE/duascreen" -name __pycache__ -type d -prune -exec rm -rf {} +

ln -sfn "$LAUNCHER" "$LINK"
echo "installed: $LINK -> $LAUNCHER"
case ":$PATH:" in
    *":$BINDIR:"*) ;;
    *) echo "note: $BINDIR is not in your PATH" ;;
esac
