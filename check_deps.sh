#!/usr/bin/env bash
# ----------------------------------------------------------------------------
#  Author       : Deepak
#  Designation  : Sr. VLSI Engineer
#  Organization : NIELIT CoE
# ----------------------------------------------------------------------------
# check_deps.sh - check (and optionally install) everything silicon_token_gds.py and its GUI need.
#
#   bash check_deps.sh                 check only (no changes)
#   bash check_deps.sh --install       download + install the missing items (apt, KLayout .deb, pip; asks for sudo)
#   bash check_deps.sh --quiet         only the final verdict line (used by the tool and the GUI at start-up)
#   PDK_ROOT=/path/open_pdks bash check_deps.sh     check another PDK location
# Exit code: 0 = all required items OK; 1 = a required program/module is missing (--install fixes it);
#            3 = only the SCL PDK was not found (download it from echiphub and set PDK_ROOT - it cannot be
#            downloaded automatically because it needs your echiphub login).
# Portable: works from any folder on any Ubuntu 22.04 / 24.04 (native or WSL) machine; nothing in this folder
# refers to the machine it was made on. The PDK is found automatically in $PDK_ROOT, ~/pdk/*/open_pdks,
# /opt/pdk/*/open_pdks, <tool folder>/../pdk/*/open_pdks or ~/*/open_pdks.
#
# Required : python3 (>= 3.8), python3 module klayout (pya), klayout binary (runs the SCL DRC deck), md5sum,
#            SCL C1D PDK files (DRC deck, core/io GDS, pad frames), the tool files in this folder
# Optional : python3-tk + a display (for silicon_token_gds_gui.py), pdflatex (signed tapeout form PDF),
#            openroad / yosys (only read for their
#            version numbers on the tapeout-form prefill)
# Versions as in the NIELIT WSL setup package (wsl_scl/versions.env): KLayout 0.30.7, python klayout 0.30.12.
set -uo pipefail

KLAYOUT_VERSION=0.30.7
# KLayout .deb per Ubuntu release (checksums verified 30 Nov 2026)
KLAYOUT_DEB_URL_24=https://www.klayout.org/downloads/Ubuntu-24/klayout_0.30.7-1_amd64.deb
KLAYOUT_DEB_SHA256_24=5d4f9dc7d8a56f074e58c4c7247979a3674e9a8a5703b1be8c26c32179c5f10e
KLAYOUT_DEB_URL_22=https://www.klayout.org/downloads/Ubuntu-22/klayout_0.30.7-1_amd64.deb
KLAYOUT_DEB_SHA256_22=98ebbf50dd9ddb7c871647bdcc2fe8da365af9a5077a207b9005b2e8ba023f25
KLAYOUT_PY_VERSION=0.30.12
LATEX_STY="tabularx.sty longtable.sty helvet.sty fancyhdr.sty lastpage.sty amssymb.sty needspace.sty"
HERE=$(dirname "$(readlink -f "$0")")
INSTALL=0; QUIET=0
for a in "$@"; do
    case "$a" in --install) INSTALL=1 ;; --quiet) QUIET=1 ;; esac
done

# the SCL C1D PDK (open_pdks folder holding sclc1d/): $PDK_ROOT first, then the usual places
find_pdk() {
    local c
    if [ -n "${PDK_ROOT:-}" ] && [ -d "$PDK_ROOT/sclc1d" ]; then echo "$PDK_ROOT"; return; fi
    # SCL 0.8 um CP8D PDK (open_pdks holding scl_cp8d/) given in PDK_ROOT
    if [ -n "${PDK_ROOT:-}" ] && [ -d "$PDK_ROOT/scl_cp8d" ]; then echo "$PDK_ROOT"; return; fi
    for c in "$HOME"/pdk/*/open_pdks /opt/pdk/*/open_pdks "$HERE"/../pdk/*/open_pdks "$HERE"/pdk/*/open_pdks \
             "$HOME"/*/open_pdks "$HOME"/pdk/open_pdks; do
        [ -d "$c/sclc1d" ] && { readlink -f "$c"; return; }
    done
    echo "${PDK_ROOT:-$HOME/pdk/scl_c1d_17092026/open_pdks}"
}
PDK_ROOT=$(find_pdk)

nfail=0; nwarn=0; npdk=0
ok()   { [ $QUIET = 1 ] || printf '  [ OK ] %-34s %s\n' "$1" "$2"; }
bad()  { [ $QUIET = 1 ] || printf '  [FAIL] %-34s %s\n' "$1" "$2"; nfail=$((nfail+1)); }
badpdk() { [ $QUIET = 1 ] || printf '  [FAIL] %-34s %s\n' "$1" "$2"; npdk=$((npdk+1)); }
warn() { [ $QUIET = 1 ] || printf '  [WARN] %-34s %s\n' "$1" "$2"; nwarn=$((nwarn+1)); }

install_items() {
    echo "== installing missing items (sudo is needed for apt)"
    local apt_pkgs=()
    command -v python3 >/dev/null || apt_pkgs+=(python3)
    python3 -m pip --version >/dev/null 2>&1 || apt_pkgs+=(python3-pip)
    python3 -c 'import tkinter' 2>/dev/null || apt_pkgs+=(python3-tk)
    python3 -c 'import PIL' 2>/dev/null || apt_pkgs+=(python3-pil)
    if ! command -v pdflatex >/dev/null || [ "$(kpsewhich $LATEX_STY 2>/dev/null | wc -l)" -ne 7 ]; then
        apt_pkgs+=(texlive-latex-base texlive-latex-recommended texlive-latex-extra texlive-fonts-recommended)
    fi
    command -v curl >/dev/null || apt_pkgs+=(curl)
    command -v md5sum >/dev/null || apt_pkgs+=(coreutils)
    command -v wget >/dev/null || apt_pkgs+=(wget)
    if [ ${#apt_pkgs[@]} -gt 0 ]; then
        sudo apt-get update && sudo apt-get install -y "${apt_pkgs[@]}" || { echo "apt install failed"; return 1; }
    fi
    if [ "$(dpkg-query -W -f='${Version}' klayout 2>/dev/null)" != "${KLAYOUT_VERSION}-1" ] && \
       ! klayout -v 2>/dev/null | grep -q "KLayout ${KLAYOUT_VERSION}"; then
        local rel url sha deb=/tmp/klayout_${KLAYOUT_VERSION}.deb
        rel=$(. /etc/os-release 2>/dev/null; echo "${VERSION_ID%%.*}")
        case "$rel" in
            24) url=$KLAYOUT_DEB_URL_24; sha=$KLAYOUT_DEB_SHA256_24 ;;
            22) url=$KLAYOUT_DEB_URL_22; sha=$KLAYOUT_DEB_SHA256_22 ;;
            *)  echo "Ubuntu $rel: no KLayout ${KLAYOUT_VERSION} .deb known - install it from https://www.klayout.org/build.html"
                return 1 ;;
        esac
        echo "downloading KLayout ${KLAYOUT_VERSION} for Ubuntu $rel ..."
        wget -q -O "$deb" "$url" || curl -sSL -o "$deb" "$url" || { echo "download of KLayout failed: $url"; return 1; }
        echo "$sha  $deb" | sha256sum -c - || { echo "KLayout .deb checksum mismatch"; return 1; }
        sudo apt-get install -y "$deb" && sudo apt-mark hold klayout
        rm -f "$deb"
    fi
    if [ "$(python3 -c 'import klayout; print(klayout.__version__)' 2>/dev/null)" != "$KLAYOUT_PY_VERSION" ]; then
        python3 -m pip install --user --break-system-packages "klayout==$KLAYOUT_PY_VERSION" ||
            python3 -m pip install --user "klayout==$KLAYOUT_PY_VERSION"
    fi
    echo "== installation done, checking again"
    echo
}

[ $INSTALL = 1 ] && install_items

say() { [ $QUIET = 1 ] || echo "$@"; }
say "silicon_token_gds dependency check   ($(date '+%F %T'))"
say "  tool folder : $HERE"
say "  PDK_ROOT    : $PDK_ROOT"
say
say "== required"
# python3
if command -v python3 >/dev/null; then
    pv=$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])')
    if python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)'; then ok "python3" "$pv ($(command -v python3))"
    else bad "python3" "$pv - version 3.8 or newer needed"; fi
else
    bad "python3" "not found (sudo apt install python3)"
fi
# Pillow (signature image in the signed requisition / tapeout forms)
if pv=$(python3 -c 'import PIL; print(PIL.__version__)' 2>/dev/null); then ok "python3 module PIL (signatures)" "$pv"
else bad "python3 module PIL (signatures)" "missing (sudo apt install python3-pil)"; fi
# KLayout python module
kpy=$(python3 -c 'import pya, klayout; print(klayout.__version__)' 2>/dev/null)
if [ -n "$kpy" ]; then
    [ "$kpy" = "$KLAYOUT_PY_VERSION" ] && ok "python3 module klayout (pya)" "$kpy" \
        || warn "python3 module klayout (pya)" "$kpy (tested with $KLAYOUT_PY_VERSION)"
else
    bad "python3 module klayout (pya)" "missing (pip install --user klayout==$KLAYOUT_PY_VERSION)"
fi
# KLayout binary
if command -v klayout >/dev/null; then
    kv=$(klayout -v 2>/dev/null | head -1)
    [[ "$kv" == "KLayout ${KLAYOUT_VERSION}"* ]] && ok "klayout binary (DRC deck)" "$kv" \
        || warn "klayout binary (DRC deck)" "$kv (SCL validated KLayout ${KLAYOUT_VERSION})"
else
    bad "klayout binary (DRC deck)" "missing (KLayout ${KLAYOUT_VERSION} .deb from klayout.org)"
fi
command -v md5sum >/dev/null && ok "md5sum" "$(command -v md5sum)" || bad "md5sum" "missing (coreutils)"
# tool files
for f in silicon_token_gds.py drc_supplement.drc; do
    [ -f "$HERE/$f" ] && ok "tool file $f" "present" || bad "tool file $f" "missing in $HERE"
done
python3 -c "import ast,sys; ast.parse(open('$HERE/silicon_token_gds.py').read())" 2>/dev/null \
    && ok "silicon_token_gds.py syntax" "OK" || bad "silicon_token_gds.py syntax" "does not parse"
# PDK files
declare -A PDKF=(
    ["SCL DRC deck"]="$PDK_ROOT/sclc1d/libs.tech/klayout/tech/drc/c1d_drc.drc"
    ["core cell GDS"]="$PDK_ROOT/sclc1d/digital_c1d/gds/core_c1d.gds"
    ["I/O pad GDS"]="$PDK_ROOT/sclc1d/digital_c1d/gds/io_c1d.gds"
    ["layer properties (viewer)"]="$PDK_ROOT/sclc1d/libs.tech/klayout/tech/scl_c1d.lyp"
)
FR=$(dirname "$PDK_ROOT")/PadFrame_C1D/pad_frame_gds
if [ ! -d "$PDK_ROOT/sclc1d" ] && [ -d "$PDK_ROOT/scl_cp8d" ]; then      # SCL 0.8 um CP8D
    PDKF=(
        ["SCL DRC deck"]="$PDK_ROOT/scl_cp8d/libs.tech/klayout/tech/drc/drc.lydrc"
        ["core cell GDS"]="$PDK_ROOT/scl_cp8d/libs.ref/digital_cp8d/gds/std_cells_cp8d.gds"
        ["I/O pad GDS"]="$PDK_ROOT/scl_cp8d/libs.ref/digital_cp8d/gds/pads_cp8d.gds"
        ["layer properties (viewer)"]="$PDK_ROOT/scl_cp8d/libs.tech/klayout/tech/scl_cp8d.lyp"
    )
    d=$(dirname "$PDK_ROOT"); FR=$d/Padframe_database/pad_frame_gds
    for _ in 1 2 3 4 5; do       # Padframe_database lies a few folders above open_pdks
        [ -d "$d/Padframe_database/pad_frame_gds" ] && { FR=$d/Padframe_database/pad_frame_gds; break; }
        d=$(dirname "$d")
    done
fi
for k in "SCL DRC deck" "core cell GDS" "I/O pad GDS" "layer properties (viewer)"; do
    f=${PDKF[$k]}
    if [ -f "$f" ]; then
        extra=""
        [ "$k" = "SCL DRC deck" ] && extra=" (version $(grep -oE '///\s*[0-9.]+\s+[0-9]{1,2}(-[A-Za-z]{3}-|/[0-9]{1,2}/)[0-9]{4}' "$f" | head -1 | sed 's#^/*##' | tr -s ' ' ' '))"
        ok "$k" "$(basename "$f")$extra"
    else
        badpdk "$k" "missing: $f (SCL PDK not found - set PDK_ROOT)"
    fi
done
n=$(ls "$FR"/frame*mmx*mm.gds 2>/dev/null | wc -l)
[ "$n" -gt 0 ] && ok "SCL pad frames" "$n frame GDS in $FR" || badpdk "SCL pad frames" "none in $FR"

say
say "== optional"
if python3 -c 'import tkinter' 2>/dev/null; then ok "python3-tk (GUI)" "Tk $(python3 -c 'import tkinter; print(tkinter.TkVersion)')"
else warn "python3-tk (GUI)" "missing (sudo apt install python3-tk); the GUI has a --text mode"; fi
if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then ok "display (GUI)" "DISPLAY=${DISPLAY:-} WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-}"
else warn "display (GUI)" "no DISPLAY - use: python3 silicon_token_gds_gui.py --text"; fi
if command -v pdflatex >/dev/null && kpsewhich tabularx.sty longtable.sty helvet.sty fancyhdr.sty lastpage.sty amssymb.sty needspace.sty >/dev/null 2>&1 \
   && [ "$(kpsewhich tabularx.sty longtable.sty helvet.sty fancyhdr.sty lastpage.sty amssymb.sty needspace.sty | wc -l)" -eq 7 ]; then
    ok "pdflatex (signed form PDF)" "$(pdflatex --version | head -1 | cut -c1-60)"
else
    warn "pdflatex (signed form PDF)" "pdflatex or LaTeX packages missing (sudo apt install texlive-latex-recommended texlive-latex-extra)"
fi
for t in openroad yosys; do
    command -v $t >/dev/null && ok "$t (form prefill only)" "$($t $( [ $t = openroad ] && echo -version || echo -V ) 2>/dev/null | head -1)" \
        || warn "$t (form prefill only)" "not found - the form prefill shows 'not found'"
done
python3 -c 'import playwright' 2>/dev/null && ok "python playwright (portal)" "$(python3 -c 'from importlib.metadata import version; print(version("playwright"))')" \
    || warn "python playwright (portal)" "missing (python3 -m pip install --user --break-system-packages playwright)"
[ -x "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe" ] && ok "Google Chrome (portal)" "Windows Chrome found" \
    || warn "Google Chrome (portal)" "not found - install Chrome or set ECHIPHUB_CHROME"
[ -x "/mnt/c/Program Files/nodejs/node.exe" ] && ok "Windows Node (Playwright MCP)" "$("/mnt/c/Program Files/nodejs/node.exe" --version 2>/dev/null | tr -d '\r')" \
    || warn "Windows Node (Playwright MCP)" "not found - needed only for the echiphub-playwright MCP server"
grep -qi microsoft /proc/version 2>/dev/null && ok "platform" "WSL ($(uname -r))" || ok "platform" "$(uname -sr)"

say
if [ $nfail -eq 0 ] && [ $npdk -eq 0 ]; then
    echo "DEPENDENCY CHECK: PASS ($nwarn warning(s); PDK_ROOT=$PDK_ROOT)"
    exit 0
fi
if [ $nfail -eq 0 ]; then
    echo "DEPENDENCY CHECK: FAIL - SCL PDK not found (PDK_ROOT=$PDK_ROOT). Download the SCL 1.2 um PDK from echiphub,"
    echo "  unpack it (e.g. ~/pdk/scl_c1d_<date>/open_pdks) or set PDK_ROOT=<.../open_pdks>."
    exit 3
fi
echo "DEPENDENCY CHECK: FAIL ($nfail program/module item(s) missing, $npdk PDK item(s), $nwarn warning(s))"
[ $INSTALL = 0 ] && echo "  run:  bash $HERE/check_deps.sh --install"
exit 1
