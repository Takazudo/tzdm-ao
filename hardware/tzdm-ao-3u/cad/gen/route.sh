#!/usr/bin/env bash
# Re-run the autorouter for tzdm-ao-3u and store its sessions in cad/route/.
#   bash hardware/tzdm-ao-3u/cad/gen/route.sh [passes] [seconds] [max-open]
# Routes F, In1 and B (In2 is the AGND plane, AGND only) and keeps the best pass. Uses at
# most 2 router threads. Slow (about 10 min). Whatever it leaves open must be completed in
# route.py FIXUPS (re-measured for the new session); then run build.sh.
set -euo pipefail
V=hardware/tzdm-ao-3u
R="$V/cad/route"
P1=${1:-100}; S=${2:-1500}; MAX_OPEN=${3:-3}  # open connections FIXUPS may complete
JAR=${FREEROUTING_JAR:-/opt/tools/freerouting-2.1.0.jar}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$R" "$T/drv" "$T/fr/freerouting"
javac -proc:none -cp "$JAR" -d "$T/drv" "$V/cad/gen/frdriver/Ao3uRoute.java"
# The driver exits 1 when routing throws or writes no session; pipefail stops the script there.
run() { java -Djava.io.tmpdir="$T/fr" -cp "$JAR:$T/drv" Ao3uRoute "$@" 2 | grep -E '^(pass|best|failed)'; }
/usr/bin/python3 "$V/cad/gen/gen_board.py" --out "$T/placed.kicad_pcb"
/usr/bin/python3 "$V/cad/gen/route.py" prep "$T/placed.kicad_pcb" "$T/pre.kicad_pcb" "$T/pass1.dsn"
run "$T/pass1.dsn" "$T/pass1.ses" "$P1" "$S" | tee "$T/pass1.log" | tail -1
# Accept the session only if the log is complete and KiCad agrees on what is left open.
OPEN=$(/usr/bin/python3 "$V/cad/gen/route.py" open "$T/pre.kicad_pcb" "$T/pass1.ses")
python3 -I "$V/cad/gen/route_manifest.py" verify "$T/pass1.log" "$T/pass1.ses" "$OPEN" "$MAX_OPEN"
cp "$T/pass1.ses" "$R/pass1.ses"
cp "$T/pass1.log" "$R/pass1-log.txt"  # *.log is git-ignored
python3 -I "$V/cad/gen/route_manifest.py" write "$R" "$T/pass1.dsn" "$T/pass1.log" "$OPEN"
echo "sessions stored in $R; now run build.sh"
