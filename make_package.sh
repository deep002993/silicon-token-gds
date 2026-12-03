#!/usr/bin/env bash
# ----------------------------------------------------------------------------
#  Author       : Deepak
#  Designation  : Sr. VLSI Engineer
#  Organization : NIELIT CoE
# ----------------------------------------------------------------------------
# make_package.sh - build the portable zip of silicon_token_gds for another laptop.
#
#   bash make_package.sh [output folder]        default: the folder above the tool folder
#
# The zip holds the tool, GUI, dependency installer, portal helpers, DRC supplement deck and README.
# signature.jpeg in the zip is the EXAMPLE signature (example_signature.jpeg): your own signature never goes into
# the package. No caches, no outputs, no profile or password files. The staged copy is checked before zipping:
# the signature must differ from yours, and no personal e-mail address / phone number may appear in the files.
set -euo pipefail
HERE=$(dirname "$(readlink -f "$0")")
OUT=$(readlink -f "${1:-$HERE/..}")
NAME=silicon_token_gds
ZIP="$OUT/${NAME}_$(date +%d%m%Y).zip"
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT

FILES=(silicon_token_gds.py silicon_token_gds_gui.py apply_scl_frame.py padframe_log.py check_deps.sh make_package.sh make_deb.sh drc_supplement.drc
       echiphub_portal.py echiphub_chrome.sh README.md example_signature.jpeg)
mkdir -p "$STAGE/$NAME"
for f in "${FILES[@]}"; do
    [ -f "$HERE/$f" ] || { echo "ERROR: $f missing in $HERE"; exit 1; }
    cp -p "$HERE/$f" "$STAGE/$NAME/"
done
cp -p "$HERE/example_signature.jpeg" "$STAGE/$NAME/signature.jpeg"      # example, not the owner's signature
[ -d "$HERE/samples" ] && cp -rp "$HERE/samples" "$STAGE/$NAME/"      # made-up sample inputs
GUIDE="$HERE/docs/Silicon Token GDS — User Guide.pdf"
[ -f "$GUIDE" ] && cp -p "$GUIDE" "$STAGE/$NAME/"      # user guide (PDF)
QUICK="$HERE/docs/Silicon Token GDS — Quick Start.pdf"
[ -f "$QUICK" ] && cp -p "$QUICK" "$STAGE/$NAME/"      # quick start (PDF, 4 pages)

# ---- checks on the staged copy
fail=0
if [ -f "$HERE/signature.jpeg" ] && cmp -s "$HERE/signature.jpeg" "$STAGE/$NAME/signature.jpeg"; then
    echo "ERROR: staged signature.jpeg is your own signature"; fail=1
fi
# personal data: e-mail addresses of the owner's domain and 10-digit phone numbers must not be in the package
if grep -rInE '[A-Za-z0-9._-]+@nielit\.ac\.in|(^|[^0-9])[6-9][0-9]{9}([^0-9]|$)' "$STAGE/$NAME" --include='*.py' \
        --include='*.sh' --include='*.md' --include='*.drc' >/dev/null; then
    echo "ERROR: personal e-mail / phone number found in the staged files:"
    grep -rInE '[A-Za-z0-9._-]+@nielit\.ac\.in|(^|[^0-9])[6-9][0-9]{9}([^0-9]|$)' "$STAGE/$NAME" | head
    fail=1
fi
for f in "$STAGE/$NAME"/*.py; do python3 -m py_compile "$f" || fail=1; done
# Ubuntu 22.04 runs Python 3.10: the sources must parse there too (no 3.12-only syntax such as nested f-string quotes)
for f in "$STAGE/$NAME"/*.py; do
    for py in python3.10 python3.11; do
        command -v $py >/dev/null && { $py -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "$f" || { echo "$py syntax error: $f"; fail=1; }; }
    done
done
for f in "$STAGE/$NAME"/*.sh; do bash -n "$f" || fail=1; done
rm -rf "$STAGE/$NAME/__pycache__"
[ $fail = 0 ] || { echo "PACKAGE: FAIL (nothing written)"; exit 1; }

chmod +x "$STAGE/$NAME"/*.sh "$STAGE/$NAME"/*.py
rm -f "$ZIP"
(cd "$STAGE" && zip -qr "$ZIP" "$NAME")
echo "contents:"
unzip -l "$ZIP" | sed -n '4,$p' | head -20
echo "signature.jpeg in the zip = example signature (md5 $(md5sum < "$HERE/example_signature.jpeg" | cut -c1-12))"
echo "PACKAGE: OK  $ZIP"
