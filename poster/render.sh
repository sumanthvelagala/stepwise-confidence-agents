#!/bin/sh
# Renders poster.html to Group11_Poster.pdf (24x36 in) and a preview PNG.
cd "$(dirname "$0")"
C="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
OUT=${1:-.}
"$C" --headless=new --disable-gpu --allow-file-access-from-files --virtual-time-budget=3000 --window-size=2304,3456 --dump-dom "file://$PWD/poster.html" 2>/dev/null | grep -o 'data-overflow="[^"]*"'
"$C" --headless=new --disable-gpu --allow-file-access-from-files --window-size=2304,3456 --hide-scrollbars --screenshot="$OUT/preview.png" "file://$PWD/poster.html" 2>/dev/null
"$C" --headless=new --disable-gpu --allow-file-access-from-files --no-pdf-header-footer --print-to-pdf=Group11_Poster.pdf "file://$PWD/poster.html" 2>/dev/null
