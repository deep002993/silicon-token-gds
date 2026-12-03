#!/usr/bin/env bash
# ----------------------------------------------------------------------------
#  Author       : Deepak
#  Designation  : Sr. VLSI Engineer
#  Organization : NIELIT CoE
# ----------------------------------------------------------------------------
# make_deb.sh - build the Debian package silicon_token_gds_tool.deb (GUI mode) of this tool.
#
#   bash make_deb.sh [output folder]           default: the folder above the tool folder
#
# Install on any Ubuntu 22.04 / 24.04 (WSL2 too):   sudo apt update && sudo apt install ./silicon_token_gds_tool.deb
#   apt downloads python3-tk, pip, curl and LaTeX (signed form PDF) automatically.
#   Once per user:  silicon-token-gds-setup     (KLayout 0.30.7 .deb + python module klayout; not in the Ubuntu archive)
#   Start:          silicon-token-gds-gui [design folder]     or the menu entry "Silicon Token GDS"
# Layout:  /opt/silicon_token_gds/ (tool, read-only), /usr/bin/silicon-token-gds{,-gui,-setup,-frame,-padlog},
#          /usr/share/applications/silicon-token-gds.desktop, icon, /usr/share/doc/silicon-token-gds-tool/.
# signature.jpeg in the package is the EXAMPLE signature; the owner's signature never goes in. Each user picks their
# own signature in the GUI (or puts signature.jpeg in the design folder, which is searched first).
set -euo pipefail
HERE=$(dirname "$(readlink -f "$0")")
OUT=$(readlink -f "${1:-$HERE/..}"); mkdir -p "$OUT"
PKG=silicon-token-gds-tool
VER=$(sed -n 's/^TOOL_VERSION *= *"\([0-9.]*\).*/\1/p' "$HERE/silicon_token_gds.py" | head -1)
VER=${VER:-1.0}
DEB="$OUT/silicon_token_gds_tool.deb"
B=$(mktemp -d); trap 'rm -rf "$B"' EXIT
R="$B/root"; APP="$R/opt/silicon_token_gds"

FILES=(silicon_token_gds.py silicon_token_gds_gui.py apply_scl_frame.py padframe_log.py check_deps.sh drc_supplement.drc echiphub_portal.py
       echiphub_chrome.sh README.md example_signature.jpeg)
mkdir -p "$APP" "$R/usr/bin" "$R/usr/share/applications" "$R/usr/share/icons/hicolor/256x256/apps" \
         "$R/usr/share/doc/$PKG" "$R/DEBIAN"
for f in "${FILES[@]}"; do install -m 0644 "$HERE/$f" "$APP/$f"; done
install -m 0644 "$HERE/example_signature.jpeg" "$APP/signature.jpeg"        # example, not the owner's signature
if [ -d "$HERE/samples" ]; then cp -r "$HERE/samples" "$APP/"; find "$APP/samples" -type d -exec chmod 0755 {} +; find "$APP/samples" -type f -exec chmod 0644 {} +; fi   # sample design folder (made-up)
GUIDE="$HERE/docs/Silicon Token GDS — User Guide.pdf"
if [ -f "$GUIDE" ]; then install -m 0644 "$GUIDE" "$APP/"; install -m 0644 "$GUIDE" "$R/usr/share/doc/$PKG/"; fi
QUICK="$HERE/docs/Silicon Token GDS — Quick Start.pdf"
if [ -f "$QUICK" ]; then install -m 0644 "$QUICK" "$APP/"; install -m 0644 "$QUICK" "$R/usr/share/doc/$PKG/"; fi
chmod 0755 "$APP"/*.py "$APP"/*.sh

# ---- launchers (find /opt relative to themselves, so an unpacked tree can be tested too)
cat > "$R/usr/bin/silicon-token-gds-gui" <<'EOF'
#!/bin/sh
# Silicon Token GDS - GUI (SCL Silicon No. block integration, DRC, MD5, signed forms, tapeout package)
APP="$(dirname "$(readlink -f "$0")")/../../opt/silicon_token_gds"
export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
if [ ! -t 0 ]; then
    # started from the menu: no terminal for a sudo password -> no automatic install; the window checks dependencies
    export STG_NO_AUTO_INSTALL=1
    [ -n "${STG_GUI_AUTORUN:-}" ] || export STG_GUI_AUTORUN=deps
fi
PY=/usr/bin/python3; [ -x "$PY" ] || PY=python3      # system python (a venv would not see the klayout module)
exec "$PY" "$APP/silicon_token_gds_gui.py" "$@"
EOF
cat > "$R/usr/bin/silicon-token-gds" <<'EOF'
#!/bin/sh
# Silicon Token GDS - command line (python3 silicon_token_gds.py --help)
APP="$(dirname "$(readlink -f "$0")")/../../opt/silicon_token_gds"
export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
PY=/usr/bin/python3; [ -x "$PY" ] || PY=python3      # system python (a venv would not see the klayout module)
exec "$PY" "$APP/silicon_token_gds.py" "$@"
EOF
cat > "$R/usr/bin/silicon-token-gds-frame" <<'EOF'
#!/bin/sh
# Put a chip whose SCL pads were placed one by one into the SCL standard pad frame (frameNmmxNmm + SCL logo)
APP="$(dirname "$(readlink -f "$0")")/../../opt/silicon_token_gds"
export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
PY=/usr/bin/python3; [ -x "$PY" ] || PY=python3      # system python (a venv would not see the klayout module)
exec "$PY" "$APP/apply_scl_frame.py" "$@"
EOF
cat > "$R/usr/bin/silicon-token-gds-padlog" <<'EOF'
#!/bin/sh
# Build the pad-frame log (which signal is on which SCL pad) from the design files
APP="$(dirname "$(readlink -f "$0")")/../../opt/silicon_token_gds"
export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
PY=/usr/bin/python3; [ -x "$PY" ] || PY=python3      # system python (a venv would not see the klayout module)
exec "$PY" "$APP/padframe_log.py" "$@"
EOF
cat > "$R/usr/bin/silicon-token-gds-setup" <<'EOF'
#!/bin/sh
# One-time set-up per user: installs what apt cannot (KLayout 0.30.7 .deb, python module klayout) and checks the PDK.
APP="$(dirname "$(readlink -f "$0")")/../../opt/silicon_token_gds"
case "${1:-}" in --check) exec bash "$APP/check_deps.sh" ;; esac
bash "$APP/check_deps.sh" --install
exec bash "$APP/check_deps.sh"
EOF
chmod 0755 "$R/usr/bin/"*

# ---- menu entry + icon
cat > "$R/usr/share/applications/silicon-token-gds.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Silicon Token GDS
GenericName=SCL tapeout package builder
Comment=Integrate the SCL Silicon No. block, run DRC, MD5 and signed forms for the echiphub tapeout
Exec=silicon-token-gds-gui %f
Icon=silicon-token-gds
Terminal=false
Categories=Development;Electronics;
Keywords=SCL;tapeout;GDS;KLayout;echiphub;
EOF
python3 - "$R/usr/share/icons/hicolor/256x256/apps/silicon-token-gds.png" <<'EOF'
import sys
from PIL import Image, ImageDraw, ImageFont
im = Image.new("RGBA", (256, 256), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
for i in range(6):                                            # pins on 4 sides
    p = 52 + i * 31
    for box in ((p, 14, p + 14, 48), (p, 208, p + 14, 242), (14, p, 48, p + 14), (208, p, 242, p + 14)):
        d.rectangle(box, fill=(176, 141, 56))
d.rounded_rectangle((40, 40, 216, 216), 14, fill=(28, 53, 87))
d.rounded_rectangle((58, 58, 198, 198), 8, outline=(120, 170, 220), width=3)
d.rectangle((70, 150, 186, 184), fill=(46, 125, 50))           # the silicon-number block
try:
    f1 = ImageFont.truetype("DejaVuSans-Bold.ttf", 50); f2 = ImageFont.truetype("DejaVuSans-Bold.ttf", 22)
except OSError:
    f1 = f2 = ImageFont.load_default()
d.text((128, 104), "GDS", font=f1, fill="white", anchor="mm")
d.text((128, 167), "OSxxxx", font=f2, fill="white", anchor="mm")
im.save(sys.argv[1])
EOF

# ---- docs
cat > "$R/usr/share/doc/$PKG/copyright" <<EOF
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: silicon_token_gds
Source: NIELIT CoE VLSI lab (internal tool)

Files: *
Copyright: $(date +%Y) Deepak, Sr. VLSI Engineer, NIELIT CoE
License: proprietary
 Internal tool of NIELIT CoE for the SCL C1D (1.2 um) and CP8D (0.8 um) tapeout procedure. The SCL PDK and the SCL Silicon No. block
 are not part of this package.
EOF
printf '%s (%s) stable; urgency=low\n\n  * GUI tool for the SCL C1D / CP8D tapeout package (portable build).\n\n -- NIELIT CoE VLSI Lab <vlsi-lab@localhost>  %s\n' \
    "$PKG" "$VER" "$(date -R)" | gzip -9n > "$R/usr/share/doc/$PKG/changelog.gz"

# ---- control files
SIZE=$(du -sk "$R" --exclude=DEBIAN | cut -f1)
cat > "$R/DEBIAN/control" <<EOF
Package: $PKG
Version: $VER
Section: electronics
Priority: optional
Architecture: all
Maintainer: NIELIT CoE VLSI Lab <vlsi-lab@localhost>
Installed-Size: $SIZE
Depends: python3 (>= 3.10), python3-tk, python3-pil, python3-pip, curl, ca-certificates, coreutils
Recommends: texlive-latex-base, texlive-latex-recommended, texlive-latex-extra, texlive-fonts-recommended
Suggests: klayout (>= 0.30.7)
Description: SCL C1D/CP8D tapeout package builder (Silicon No. block, DRC, MD5, signed forms) - GUI
 Integrates the SCL "Silicon No. GDS Block" (OSxxxx.gds) unchanged into the finished chip GDS, checks
 grid, window, library cells, layer 999, die and pad frame, runs the SCL DRC deck, writes the MD5 and the
 values for the echiphub Tape-Out Submission Form, signs the downloaded forms and assembles the
 "Submit Final Design" uploads, as the SCL Comprehensive Procedure Document asks - for the SCL 1.2 um C1D
 and the SCL 0.8 um CP8D open-source PDKs (chosen from PDK_ROOT or from the chip GDS).
 .
 Install with "sudo apt update" first. After install run "silicon-token-gds-setup" once (KLayout 0.30.7 and the python module klayout), then
 "silicon-token-gds-gui [design folder]". The SCL C1D and/or CP8D PDK must be installed separately
 ($PDK_ROOT or ~/pdk/*/open_pdks).
EOF
cat > "$R/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
    command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
    command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -f /usr/share/icons/hicolor || true
    echo "Silicon Token GDS installed. Once per user run:  silicon-token-gds-setup"
    echo "Then start:  silicon-token-gds-gui <design folder>   (or the menu entry 'Silicon Token GDS')"
    echo "Update later: download the new silicon_token_gds_tool.deb, then  sudo apt install ./silicon_token_gds_tool.deb"
    echo "Remove:       sudo apt remove silicon-token-gds-tool   (your design folders are not touched)"
fi
exit 0
EOF
cat > "$R/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
exit 0
EOF
chmod 0755 "$R/DEBIAN/postinst" "$R/DEBIAN/postrm"

# ---- checks
fail=0
if [ -f "$HERE/signature.jpeg" ] && cmp -s "$HERE/signature.jpeg" "$APP/signature.jpeg"; then
    echo "ERROR: packaged signature.jpeg is the owner's signature"; fail=1; fi
if grep -rIlE '[A-Za-z0-9._-]+@(nielit\.ac\.in|gmail\.com)|(^|[^0-9])[6-9][0-9]{9}([^0-9]|$)' "$R" >/dev/null; then
    echo "ERROR: personal e-mail / phone number in the package:"; grep -rInE '@(nielit\.ac\.in|gmail\.com)' "$R" | head; fail=1; fi
for f in "$APP"/*.py; do python3 -m py_compile "$f" || fail=1; done
# Ubuntu 22.04 runs Python 3.10: the sources must parse there too (no 3.12-only syntax such as nested f-string quotes)
for f in "$APP"/*.py; do
    for py in python3.10 python3.11; do
        command -v $py >/dev/null && { $py -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "$f" || { echo "$py syntax error: $f"; fail=1; }; }
    done
done
find "$APP" -name __pycache__ -prune -exec rm -rf {} +
for f in "$APP"/*.sh "$R"/usr/bin/* "$R"/DEBIAN/post*; do sh -n "$f" 2>/dev/null || bash -n "$f" || fail=1; done
command -v desktop-file-validate >/dev/null && { desktop-file-validate "$R/usr/share/applications/silicon-token-gds.desktop" || fail=1; }
[ $fail = 0 ] || { echo "DEB: FAIL (nothing written)"; exit 1; }

find "$R" -type d -exec chmod 0755 {} +
dpkg-deb --root-owner-group -Zxz --build "$R" "$DEB" >/dev/null
dpkg-deb -I "$DEB" | sed -n '/Package:/,/Description:/p'
echo "files: $(dpkg-deb -c "$DEB" | grep -vc '/$')   size: $(du -h "$DEB" | cut -f1)"
echo "DEB: OK  $DEB"
echo "install:  sudo apt update && sudo apt install $DEB   then once:  silicon-token-gds-setup"
