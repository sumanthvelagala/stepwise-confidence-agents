#!/bin/sh
# Builds poster_v3.html from the template (inserts the case-study graph) and renders Group11_Poster_v3.pdf.
cd "$(dirname "$0")"
python3 build_v3_parts.py >/dev/null
python3 -c "
t=open('poster_v3.template.html').read(); g=open('step_graph.svg.part').read(); h=open('harness.svg.part').read()
open('poster_v3.html','w').write(t.replace('{{GRAPH}}',g).replace('{{HARNESS}}',h))"
C="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
OUT=${1:-.}
F="file://$PWD/poster_v3.html"
"$C" --headless=new --disable-gpu --allow-file-access-from-files --virtual-time-budget=8000 --window-size=2304,3456 --dump-dom "$F?nat" 2>/dev/null | grep -o 'data-overflow="[^"]*"'
"$C" --headless=new --disable-gpu --allow-file-access-from-files --virtual-time-budget=8000 --window-size=2304,3456 --hide-scrollbars --screenshot="$OUT/preview_v3.png" "$F" 2>/dev/null
"$C" --headless=new --disable-gpu --allow-file-access-from-files --virtual-time-budget=8000 --no-pdf-header-footer --print-to-pdf=Group11_Poster_v3.pdf "$F" 2>/dev/null
