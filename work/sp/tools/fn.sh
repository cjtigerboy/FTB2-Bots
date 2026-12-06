#!/bin/sh
# Print one decompiled function: fn.sh 088fb4a8
d="$(dirname "$0")/../decomp"
a=$(echo "$1" | tr 'A-F' 'a-f')
awk -v a="$a" '$1=="//@@"{p=(("x" $2)==("x" a))} p' "$d/$(echo $a | cut -c1-4).c"
