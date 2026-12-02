#!/bin/sh
# Builds poster_v2.html from the template (inserts the case-study graph) and renders Group11_Poster_v2.pdf.
cd "$(dirname "$0")"
python3 -c "
t=open('poster_v2.template.html').read(); g=open('case_graph.svg.part').read()
open('poster_v2.html','w').write(t.replace('{{GRAPH}}',g))"
C="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
OUT=${1:-.}
F="file://$PWD/poster_v2.html"
"$C" --headless=new --disable-gpu --allow-file-access-from-files --virtual-time-budget=8000 --window-size=2304,3456 --dump-dom "$F?nat" 2>/dev/null | grep -o 'data-overflow="[^"]*"'
"$C" --headless=new --disable-gpu --allow-file-access-from-files --virtual-time-budget=8000 --window-size=2304,3456 --hide-scrollbars --screenshot="$OUT/preview_v2.png" "$F" 2>/dev/null
"$C" --headless=new --disable-gpu --allow-file-access-from-files --virtual-time-budget=8000 --no-pdf-header-footer --print-to-pdf=Group11_Poster_v2.pdf "$F" 2>/dev/null
