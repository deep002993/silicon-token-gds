#!/usr/bin/env python3
# ----------------------------------------------------------------------------
#  Author       : Deepak
#  Designation  : Sr. VLSI Engineer
#  Organization : NIELIT CoE
# ----------------------------------------------------------------------------
"""silicon_token_gds.py - integrate the SCL "Silicon No. GDS Block" into a finished SCL C1D chip GDS and build
the tapeout submission files exactly as the "Comprehensive Procedure Document - SCL 1.2 micron Open PDK" asks.

What it does (every stage logs PASS/FAIL; any FAIL -> exit code 1, nothing is reported as ready):
  1 preflight   Silicon No. block (one top cell named like the Silicon No., one layer-999 marker), requisition
                form (optional cross-check), chip GDS (origin 0,0; fixed die 1-5 mm; standard pad frame),
                sign-off status of the design flow (step11 DRC, step12 LVS, pad frame)
  2 integrate   new top cell <Silicon No.> = chip at (0,0) + the block, placed unchanged (R0, mag 1) in free
                space; the block's own cell is renamed <Silicon No.>_SN because the top cell must carry the
                Silicon No. (Procedure section 3-III) - its shapes, layers and letter cells are not touched.
                Optional: one layer-999 (ignore_drc) box over the SCL frame logo (deck allows 2 polygons)
  3 verify      block XOR against the received file = 0, top name, layer-999 count, window (0,0)/even corner,
                0.005 um grid (off-grid allowed only inside SCL-supplied cells), library cells identical to the
                PDK GDS (not edited / not renamed), no custom cell with a library name
  4 drc         SCL deck (PDK, unmodified) on the final GDS -> <base>_drc.txt (submitted report) + .lyrdb;
                supplementary via-over-poly/contact deck (PDK document rule, internal only)
  5 md5         md5sum of the final GDS -> <base>_md5.txt (md5sum format), cross-checked with hashlib
  6 reports     reports/tapeout_checklist.md (every Procedure item with evidence), tapeout_form_prefill.txt,
                integration_report.json; upload files copied to submission/

File names (Procedure 3-III): <Silicon no.>_<Design Name>_<ddmmyyyy>_<Version>.gds / ..._drc.txt; top cell = Silicon no.

Usage (from anywhere):
  python3 silicon_token_gds.py --design-dir <design> --token-gds <design>/OS0162.gds --design-name MatrixVectorEngine
      [--chip-gds <design>/step10_gdsii/results/chip_top_with_padframe.gds] [--silicon-no OS0162]
      [--version v0] [--date ddmmyyyy] [--place auto|X,Y] [--logo-999 on|off] [--requisition <docx>]
      [--pdk-root <open_pdks>] [--deck <c1d_drc.drc>] [--out-dir <design>/step14_tapeout] [--force] [--skip-drc]
  python3 silicon_token_gds.py --design-dir <design> --form-only      (only rebuild the tapeout-form values)
SCL 0.8 um CP8D PDK: the same run with PDK_ROOT (or --pdk-root) pointing to the CP8D open_pdks folder (holds
  scl_cp8d/) - detected automatically, or --pdk-kind cp8d. Libraries std_cells_cp8d/pads_cp8d/CORNER.gds, frames
  from Padframe_database/pad_frame_gds (logo cell OS_SCL_logo$1), deck scl_cp8d/.../drc/drc.lydrc.
Needs: python3 with the KLayout module (import pya) and the klayout binary (DRC deck runs in klayout -b).
"""
import argparse
import collections
import datetime
import glob
import textwrap
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zipfile

try:
    import pya
except ImportError:
    sys.exit("ERROR: the python module 'klayout' (pya) is missing - run:  bash "
             + os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_deps.sh") + " --install")

TOOL_DIR = os.path.dirname(os.path.abspath(__file__))
TOOL_VERSION = "2.13.1 (2026-12-04, portable, C1D 1.2 um + CP8D 0.8 um)"


# Every PDK-specific name, path and text of the tool. "c1d" (SCL 1.2 um C1D) is the original behaviour and the
# default; "cp8d" (SCL 0.8 um CP8D) is selected automatically when PDK_ROOT holds scl_cp8d/ (or with --pdk-kind cp8d).
# Paths are relative to PDK_ROOT (the open_pdks folder); frame folders are looked for next to PDK_ROOT and, for
# CP8D, in up to `search_up` parent folders (the CP8D release unpacks open_pdks several levels below Padframe_database).
PDK_KINDS = {
    "c1d": dict(
        kind="c1d", folder="sclc1d", name="SCL C1D", label="SCL C1D (1.2 um CMOS)", node="SCL 1.2 µm",
        node_tex=r"1.2\,\textmu m", short_tex=r"SCL 1.2\,\textmu m C1D",
        procedure="Comprehensive Procedure Document - SCL 1.2 micron Open PDK",
        lib_dir=("sclc1d", "digital_c1d", "gds"), core="core_c1d", io=("io_c1d",),
        deck=(("sclc1d", "libs.tech", "klayout", "tech", "drc", "c1d_drc.drc"),),
        deck_desc="SCL C1D DRC rules", deck999_ref="deck lines 93-122",
        lyp=("sclc1d", "libs.tech", "klayout", "tech", "scl_c1d.lyp"),
        frame_subs=(("PadFrame_C1D", "pad_frame_gds"),), frame_label="PadFrame_C1D/pad_frame_gds", frame_from="PadFrame_C1D",
        search_up=1, release_glob="SCL_C1D_PDK_*", release_desc="SCL 1.2 um CMOS C1D open-source PDK",
        logo="OS_SCL_logo", pad_rx=r"(A?IPAD\d+|OPAD\d+|PV(DD|SS)01|SPAD\d+)", supplement=True,
        default_root=("pdk", "scl_c1d_17092026", "open_pdks")),
    "cp8d": dict(
        kind="cp8d", folder="scl_cp8d", name="SCL CP8D", label="SCL CP8D (0.8 um CMOS)", node="SCL 0.8 µm",
        node_tex=r"0.8\,\textmu m", short_tex=r"SCL 0.8\,\textmu m CP8D",
        procedure="SCL Open PDK tapeout procedure (Comprehensive Procedure Document, applied to the SCL 0.8 um CP8D PDK)",
        lib_dir=("scl_cp8d", "libs.ref", "digital_cp8d", "gds"), core="std_cells_cp8d", io=("pads_cp8d", "CORNER"),
        deck=(("scl_cp8d", "libs.tech", "klayout", "tech", "drc", "drc.lydrc"),
              ("scl_cp8d", "libs.tech", "klayout", "tech", "drc", "cp8d_drc.drc")),
        deck_desc="SCL CP8D DRC rules", deck999_ref="deck lines 111-142",
        lyp=("scl_cp8d", "libs.tech", "klayout", "tech", "scl_cp8d.lyp"),
        frame_subs=(("Padframe_database", "pad_frame_gds"), ("PadFrame_CP8D", "pad_frame_gds"),
                    ("PadFrame_cp8d", "pad_frame_gds")),
        frame_label="Padframe_database/pad_frame_gds", frame_from="Padframe_database (CP8D)",
        search_up=5, release_glob="SCL_CP8D_PDK_*", release_desc="SCL 0.8 um CMOS CP8D open-source PDK",
        logo="OS_SCL_logo$1", pad_rx=r"(A?SPAD\d+|IP(AD|PD|PU|SH)\d+|OT(PD|TR)\d+|BPT\d+|PV(DD|SS)01|CORNER)",
        supplement=False, default_root=("pdk", "scl_cp8d", "open_pdks")),
}
PDK = dict(PDK_KINDS["c1d"])         # the active profile (set in main / form_only)


def detect_pdk_kind(pdk_root):
    """'cp8d' when the open_pdks folder holds scl_cp8d/ and no sclc1d/, else 'c1d' (the original default)"""
    if pdk_root and os.path.isdir(os.path.join(pdk_root, "scl_cp8d")) and not os.path.isdir(os.path.join(pdk_root, "sclc1d")):
        return "cp8d"
    return "c1d"


def set_pdk(kind):
    PDK.clear()
    PDK.update(PDK_KINDS.get(kind or "c1d", PDK_KINDS["c1d"]))
    return PDK


def pdk_ancestors(pdk_root, prof=None):
    """PDK_ROOT's parent folders where the pad frames / release folder may be (C1D: only the parent)"""
    prof = prof or PDK
    out, d = [], os.path.dirname(os.path.abspath(pdk_root))
    for _ in range(prof["search_up"]):
        out.append(d)
        nd = os.path.dirname(d)
        if nd == d:
            break
        d = nd
    return out


def frame_dirs(pdk_root, prof=None):
    """pad_frame_gds folders of the active PDK (C1D: <pdk>/PadFrame_C1D/..., <pdk>/../PadFrame_C1D/...)"""
    prof = prof or PDK
    return [os.path.join(d, *sub) for sub in prof["frame_subs"] for d in [pdk_root] + pdk_ancestors(pdk_root, prof)]


def default_frame_gds(pdk_root, n):
    """frame<N>mmx<N>mm.gds of the active PDK. C1D: <pdk>/../PadFrame_C1D/pad_frame_gds/... (as before);
    CP8D: the first folder of frame_dirs() that holds it."""
    f = f"frame{n}mmx{n}mm.gds"
    if PDK["kind"] == "c1d":
        return os.path.join(os.path.dirname(pdk_root), "PadFrame_C1D", "pad_frame_gds", f)
    cands = [os.path.join(d, f) for d in frame_dirs(pdk_root)]
    return next((c for c in cands if os.path.isfile(c)), cands[0])


def default_deck(pdk_root):
    """the SCL DRC deck of the active PDK (CP8D: drc.lydrc, else cp8d_drc.drc - the PDK ships both, same rules)"""
    cands = [os.path.join(pdk_root, *rel) for rel in PDK["deck"]]
    return next((c for c in cands if os.path.isfile(c)), cands[0])


def lib_gds_files(pdk_root, prof=None):
    """{library name: GDS path} of the PDK's standard-cell and I/O libraries (core first)"""
    prof = prof or PDK
    return collections.OrderedDict((k, os.path.join(pdk_root, *prof["lib_dir"], k + ".gds"))
                                   for k in (prof["core"],) + tuple(prof["io"]))


def chip_pdk_kind(chip_gds, roots):
    """'c1d' / 'cp8d' from the cell names of a chip GDS: the PDK whose library + frame cells it uses (names that both
    PDKs have, e.g. PVDD01, are not counted). None when it cannot tell."""
    try:
        ly = pya.Layout()
        ly.read(chip_gds)
        names = {c.name for c in ly.each_cell()}
    except Exception:
        return None
    libs = {}
    for k, root in roots.items():
        cells = set()
        for f in list(lib_gds_files(root, PDK_KINDS[k]).values()):
            if os.path.isfile(f):
                l2 = pya.Layout()
                l2.read(f)
                cells |= {c.name for c in l2.each_cell()}
        cells.add(PDK_KINDS[k]["logo"])
        libs[k] = cells
    if len(libs) < 2:
        return None
    common = libs["c1d"] & libs["cp8d"]
    score = {k: len(names & (v - common)) for k, v in libs.items()}
    if score["c1d"] == score["cp8d"]:
        return None
    return max(score, key=score.get)


def choose_pdk(a):
    """Sets a.pdk_root and returns the PDK kind.
    --pdk-kind c1d/cp8d: that PDK. --pdk-root given: its contents (sclc1d/ or scl_cp8d/).
    --status / --form-only: the PDK of the last full run (integration_report.json).
    Neither given: the installed PDK the chip GDS was built with (cell names), so a C1D design still finds the C1D PDK
    while $PDK_ROOT points to CP8D (and the other way round); C1D when it cannot tell (original behaviour)."""
    if a.pdk_kind != "auto":
        a.pdk_root = a.pdk_root or find_pdk_root(a.pdk_kind)
        return a.pdk_kind
    if a.pdk_root:
        return detect_pdk_kind(a.pdk_root)
    if a.status or a.form_only:
        out = os.path.abspath(a.out_dir or os.path.join(os.path.abspath(a.design_dir), "step14_tapeout"))
        try:
            d = json.load(open(os.path.join(out, "reports", "integration_report.json"), encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        kind = d.get("pdk_kind") or (detect_pdk_kind(d["pdk_root"]) if d.get("pdk_root") else None)
        if kind:
            a.pdk_root = d.get("pdk_root") if d.get("pdk_root") and detect_pdk_kind(d["pdk_root"]) == kind \
                and os.path.isdir(d["pdk_root"]) else find_pdk_root(kind)
            return kind
    roots = {k: find_pdk_root(k) for k in ("c1d", "cp8d")}
    roots = {k: r for k, r in roots.items() if os.path.isdir(os.path.join(r, PDK_KINDS[k]["folder"]))}
    kind = None
    if len(roots) == 2:
        chip = a.chip_gds or os.path.join(a.design_dir, "step10_gdsii", "results", "chip_top_with_padframe.gds")
        kind = chip_pdk_kind(chip, roots) if os.path.isfile(chip) and not (a.status or a.form_only) else None
    elif len(roots) == 1:
        kind = next(iter(roots))
    kind = kind or "c1d"
    a.pdk_root = roots.get(kind) or find_pdk_root(kind)
    return kind


def find_pdk_root(kind="auto"):
    """The SCL PDK (open_pdks folder with sclc1d/ or scl_cp8d/): $PDK_ROOT, then the usual places (same search as
    check_deps.sh). auto: C1D first (original behaviour), then CP8D."""
    folders = {"auto": ("sclc1d", "scl_cp8d"), "c1d": ("sclc1d",), "cp8d": ("scl_cp8d",)}[kind or "auto"]
    env = os.environ.get("PDK_ROOT", "")
    for fo in folders:
        if env and os.path.isdir(os.path.join(env, fo)):
            return os.path.abspath(env)
    home = os.path.expanduser("~")
    pats = [os.path.join(home, "pdk", "*", "open_pdks"), "/opt/pdk/*/open_pdks",
            os.path.join(TOOL_DIR, "..", "pdk", "*", "open_pdks"), os.path.join(TOOL_DIR, "pdk", "*", "open_pdks"),
            os.path.join(home, "*", "open_pdks"), os.path.join(home, "pdk", "open_pdks")]
    for fo in folders:
        extra = []
        if fo == "scl_cp8d":           # the CP8D release unpacks open_pdks several levels deep
            extra = [os.path.join(base, *["*"] * k, "open_pdks") for base in (os.path.join(home, "pdk"), "/opt/pdk")
                     for k in range(2, 6)]
        for pat in pats + extra:
            for c in sorted(glob.glob(pat)):
                if os.path.isdir(os.path.join(c, fo)):
                    return os.path.realpath(c)
    return env or os.path.join(home, *PDK_KINDS["cp8d" if kind == "cp8d" else "c1d"]["default_root"])
# design-flow files the tool reads; a path given on the command line (or saved by the last full run) replaces the default
INPUT_DEFAULTS = {"drc_summary": "step11_drc/reports/drc_summary.txt",
                  "lvs_status": "step12_lvs/reports/lvs_status.txt",
                  "padframe_log": "step10_gdsii/logs/padframe.log",
                  "sdc": None,                     # sdc: default = every config/*.sdc
                  "tapeout_docx": None}            # default: <design>/Tapeout_Submission_<SN>.docx
INPUTS = {}
FRAME_DIRS = []                     # PadFrame_C1D/pad_frame_gds folders (set in main from --pdk-root)


def input_file(design_dir, key):
    """path of a design-flow input file: --drc-summary / --lvs-status / --padframe-log / --sdc, else the default"""
    if INPUTS.get(key):
        return INPUTS[key]
    rel = INPUT_DEFAULTS.get(key)
    return os.path.join(design_dir or "", rel) if rel else None


def short_path(path, design_dir):
    """path relative to the design folder when it is inside it (for log lines)"""
    try:
        r = os.path.relpath(path, design_dir)
        return path if r.startswith("..") else r
    except ValueError:
        return path


def set_inputs(a):
    """INPUTS from the command line; a file not given there is taken from the last full run (integration_report.json)
    when it still exists, so --form-only and --status use the same files as the tapeout run"""
    saved = {}
    rep = os.path.join(a.out_dir, "reports", "integration_report.json")
    if os.path.isfile(rep):
        try:
            saved = json.load(open(rep, encoding="utf-8")).get("input_files") or {}
        except (OSError, ValueError):
            saved = {}
    for key in INPUT_DEFAULTS:
        given = getattr(a, key, None)
        if given:
            INPUTS[key] = os.path.abspath(os.path.expanduser(given))
        elif saved.get(key) and os.path.isfile(saved[key]):
            INPUTS[key] = saved[key]


def signoff_ok(kind, text):
    """Is a core DRC / LVS result file a PASS? Understands the formats of the 56 flow and of the SCL KLayout runsets:
    LVS  - 'LVS: PASS', or the SCL LVS deck's 'Netlists match' / 'Congratulations' (not "Netlists don't match");
    DRC  - 'DRC: PASS' / '0 rule violations', or a count summary whose only items are @GUIDELINE (advisory) rules.
    Returns (ok, note)."""
    if kind == "lvs":
        if re.search(r"Netlists\s+do\s*n.?t\s+match|\bFAIL", text, re.I):
            return False, "LVS does not match"
        if re.search(r"\bPASS\b|Netlists\s+match|Congratulations", text, re.I):
            return True, "LVS: netlists match"
        return False, "no PASS / 'Netlists match' line"
    if re.search(r"DRC:\s*FAIL", text):
        return False, "DRC: FAIL"
    if re.search(r"DRC:\s*PASS|\b0 rule violations", text):
        return True, "DRC: PASS"
    items = [(int(m.group(1)), m.group(2).strip()) for m in
             re.finditer(r"^\s*(?:[A-Z]+\s+)?(\d+)\s+(@?\S.*)$", text, re.M)]
    items = [(n, r) for n, r in items if n > 0 and not r.lower().startswith(("supp", "total"))]
    if items and all("GUIDELINE" in r.upper() for _, r in items):
        return True, f"only guideline (advisory) items: {sum(n for n, _ in items)}"
    if re.search(r"^\s*total:\s*0\s*$", text, re.M | re.I):
        return True, "total: 0"
    return False, "no 'DRC: PASS' line"


NON_DRAWN = {28, 40, 999}            # prBoundary, dummy_pad marker, ignore_drc: not physical obstacles
IGNORE_DRC = (999, 0)
DIE_SIZES_UM = (1000, 2000, 3000, 4000, 5000)
# Procedure Annexure-I: die -> (pads, CoB DIP package, die attach area, approx. package size W x L)
PACKAGES = {1: (6, "6 Pin DIP", "1.5mm x 1.5mm", "7.62mm x 7.62mm"),
            2: (16, "16 Pin DIP", "2.5mm x 2.5mm", "7.62mm x 19.25mm"),
            3: (28, "28 Pin DIP", "3.5mm x 3.5mm", "15.24mm x 37mm"),
            4: (40, "40 Pin DIP", "4.5mm x 4.5mm", "15.24mm x 54mm"),
            5: (52, "52 Pin DIP", "5.5mm x 5.5mm", "15.24mm x 68mm")}
MARGINS_UM = (50, 40, 30, 25, 20, 15, 10)
# Procedure section 8 / tapeout form section 7: the three delivery options
DELIVERABLES = {"20+20": "20 dies and 20 COB packages", "40-dies": "40 dies", "40-packages": "40 COB / packages"}


# ------------------------------------------------------------------------------------------------- logging
class Run:
    def __init__(self, log_path):
        self.log = open(log_path, "w")
        self.checks = []                  # dicts: id, ref, item, status, evidence
        self.data = collections.OrderedDict()

    def say(self, msg=""):
        print(msg, flush=True)
        self.log.write(msg + "\n")
        self.log.flush()

    def check(self, cid, ref, item, ok, evidence, status=None):
        st = status or ("PASS" if ok else "FAIL")
        self.checks.append(dict(id=cid, ref=ref, item=item, status=st, evidence=evidence))
        self.say(f"  [{st:6s}] {item}: {evidence}")
        return ok

    @property
    def failed(self):
        return [c for c in self.checks if c["status"] == "FAIL"]


def block_mm(v_um):
    """a coordinate in um as mm text for the echiphub tape-out form (it asks for mm): 64 -> '0.064', 4839 -> '4.839'"""
    return f"{round(float(v_um) / 1000.0, 6):g}"


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tool_version(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        return (out.stdout or out.stderr).strip().splitlines()[0].strip()
    except Exception:
        return "not found"


def layer_regions(cell, ly, recursive=True):
    """{(layer, datatype): Region} of a cell (flattened when recursive)."""
    out = {}
    for li in ly.layer_indexes():
        info = ly.get_info(li)
        r = pya.Region(cell.begin_shapes_rec(li)) if recursive else pya.Region(cell.shapes(li))
        if not r.is_empty():
            out[(info.layer, info.datatype)] = r
    return out


def placements(top, ly):
    """cell name -> list of DCplxTrans (top coordinates) of every placement below `top` (and top itself)."""
    place = collections.defaultdict(list)
    place[top.name].append(pya.DCplxTrans())
    it = top.begin_instances_rec()
    while not it.at_end():
        place[ly.cell(it.inst_cell().cell_index()).name].append(it.dtrans() * it.inst_dtrans())
        it.next()
    return place


def parse_requisition(path):
    """fields of the NIELIT 'Requisition for Silicon Number' .docx"""
    xml = zipfile.ZipFile(path).read("word/document.xml").decode("utf-8", "ignore")
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", xml))

    def get(rx):
        m = re.search(rx, text)
        return m.group(1).strip() if m else None
    sn = get(r"Silicon Number issued\s*:\s*(OS\s*\d{4})")
    return dict(file=os.path.abspath(path), silicon_no=sn.replace(" ", "") if sn else None,
                requisition_no=get(r"Requisition No\.\s*:\s*([A-Za-z0-9/._-]+)"),
                design_title=get(r"Design Name\s*:\s*(.+?)\s+\d+\.\s*Type of Design"),
                design_type=get(r"Type of Design\s*:\s*(\w+)"),
                focal_name=get(r"Focal Person Name\s*:\s*(.+?)\s+\d+\.\s"),
                org_type=get(r"Startup or an Individual\s*:\s*(.+?)\s+\d+\.\s"),
                designation=get(r"Designation\s*:\s*(.+?)\s+\d+\.\s"),
                email=get(r"E\s*Mail\.?\s*ID\s*:\s*(\S+@\S+)"),
                contact=get(r"Contact number\s*:\s*([+0-9 -]{6,})\s"),
                date=get(r"Date of Submission\s*:\s*([0-9./-]+)"))


# ------------------------------------------------------------------------------------------------- stage 0
def recover_block(a, run):
    """The Silicon No. block must be used exactly as SCL issued it: one top cell named <SN> (e.g. OS0310).
    Two wrong files are common, and both come from an earlier run of this tool:
      (a) a block saved out of a final GDS: top cell '<SN>_SN' (the name this tool gives the block inside the final GDS)
      (b) a whole final GDS (<SN>_<design>_<date>_<ver>.gds) given as the block: top '<SN>' holding '<SN>_SN' + the chip
    In both cases the block geometry is still SCL's (the tool never changes it, only the cell name), so the original
    block is rebuilt in a working copy: (a) top cell renamed back to <SN>, (b) the '<SN>_SN' cell tree taken out and
    named <SN>. The given file is never changed. The run continues with a WARN, and the report asks for the original
    file from echiphub to be kept with the submission. Returns the path of the block to use."""
    tok = pya.Layout()
    tok.read(a.token_gds)
    tops = tok.top_cells()
    if len(tops) != 1:
        return a.token_gds                            # preflight reports it
    top = tops[0]
    m = re.fullmatch(r"(OS\d{4})_SN", top.name)
    kind = None
    if m and (not a.silicon_no or a.silicon_no == m.group(1)):
        sn, kind = m.group(1), "renamed"
    elif re.fullmatch(r"OS\d{4}", top.name) and tok.has_cell(top.name + "_SN") and (not a.silicon_no or a.silicon_no == top.name):
        sn, kind = top.name, "final"
    if not kind:
        return a.token_gds
    out = pya.Layout()
    out.dbu = tok.dbu
    src = top if kind == "renamed" else tok.cell(tok.cell_by_name(sn + "_SN"))
    new = out.create_cell(sn)
    new.copy_tree(src)                                # only the block's own cells (letter cells); never the chip
    run.say("== 0 BLOCK FILE")
    path = os.path.join(a.out_dir, "logs", f"{sn}_block_recovered.gds")
    out.write(path)
    what = (f"top cell is '{top.name}' - the name silicon_token_gds gives the block INSIDE a final GDS, so this file "
            f"was saved out of an earlier tapeout GDS") if kind == "renamed" else \
           (f"this is a whole final tapeout GDS (top '{sn}' with the chip and the block cell '{sn}_SN'), not the block")
    run.check("tok_recovered", "Step 2", "Silicon No. block file as issued by SCL", False,
              f"{os.path.basename(a.token_gds)}: {what}. The block was rebuilt unchanged (only the cell name restored to "
              f"'{sn}', {len(list(out.each_cell()))} cells) in {path} and is used for this run; the given file is not "
              f"changed. Download the original {sn}.gds from echiphub and keep it with the submission", status="WARN")
    run.data["token_received"] = dict(file=os.path.abspath(a.token_gds), md5=md5_of(a.token_gds), top=top.name,
                                      kind=kind, recovered=path)
    return path


# ------------------------------------------------------------------------------------------------- stage 1
def preflight(a, run):
    run.say("== 1 PREFLIGHT")
    tok = pya.Layout()
    tok.read(a.token_gds)
    tops = tok.top_cells()
    run.check("tok_top", "Step 2", "Silicon No. block has one top cell", len(tops) == 1,
              f"{a.token_gds}: top cells {[c.name for c in tops]}")
    if len(tops) != 1:
        return None
    ttop = tops[0]
    sn = a.silicon_no or ttop.name
    run.data["silicon_no"] = sn
    run.check("sn_format", "Step 2 / 3-III", "Silicon No. format (OS0001-OS9999)", bool(re.fullmatch(r"OS\d{4}", sn)), sn)
    run.check("tok_name", "Step 2", "block top cell name = Silicon No. (case-sensitive)", ttop.name == sn,
              f"block top cell '{ttop.name}', Silicon No. '{sn}'" + ("" if ttop.name == sn else
              f" - use the block exactly as downloaded from echiphub ({sn}.gds, top cell '{sn}'), or check --silicon-no"))
    regs = layer_regions(ttop, tok)
    n999 = regs.get(IGNORE_DRC, pya.Region()).count()
    bb = ttop.dbbox()
    run.data["token"] = dict(file=os.path.abspath(a.token_gds), md5=md5_of(a.token_gds), top=ttop.name,
                             bbox_um=[bb.left, bb.bottom, bb.right, bb.top], dbu=tok.dbu,
                             cells=sorted(c.name for c in tok.each_cell()),
                             layers=sorted(f"{l}/{d}" for l, d in regs), layer999_polygons=n999)
    run.check("tok_999", PDK["deck999_ref"], "block carries at most one layer-999 polygon", n999 <= 1,
              f"{n999} polygon(s) on 999/0; block {bb.width():g} x {bb.height():g} um, layers {run.data['token']['layers']}")
    drawn_not_ignored = pya.Region()
    for (l, d), r in regs.items():
        if l not in NON_DRAWN:
            drawn_not_ignored += r
    if n999:
        drawn_not_ignored -= regs[IGNORE_DRC]
    run.check("tok_covered", PDK["deck999_ref"], "block geometry lies under its own layer-999 marker",
              drawn_not_ignored.is_empty(), f"{drawn_not_ignored.area() * tok.dbu ** 2:.1f} um2 outside the marker",
              status=None if drawn_not_ignored.is_empty() else "WARN")

    # requisition form (optional cross-check)
    req = a.requisition
    if not req:
        cand = sorted(f for f in os.listdir(a.design_dir) if re.match(r"Silicon_Number_Requisition.*\.docx$", f))
        req = os.path.join(a.design_dir, cand[0]) if cand else None
    if req and os.path.isfile(req):
        run.data["requisition"] = parse_requisition(req)
        req_sn = run.data["requisition"]["silicon_no"]
        run.check("req_sn", "Step 1", "requisition form Silicon No. matches", req_sn == sn,
                  f"{os.path.basename(req)}: Silicon No. {req_sn}, Requisition No. {run.data['requisition']['requisition_no']}")
    else:
        run.check("req_sn", "Step 1", "requisition form", True, "not given / not found (cross-check skipped)", status="INFO")

    # chip GDS
    chip = pya.Layout()
    chip.read(a.chip_gds)
    ctops = chip.top_cells()
    ok = run.check("chip_top", "3-III", "chip GDS has one top cell", len(ctops) == 1,
                   f"{a.chip_gds}: {[c.name for c in ctops]}")
    if not ok:
        return None
    ctop = ctops[0]
    cb = ctop.dbbox()
    run.data["chip"] = dict(file=os.path.abspath(a.chip_gds), md5=md5_of(a.chip_gds), top=ctop.name,
                            bbox_um=[cb.left, cb.bottom, cb.right, cb.top], dbu=chip.dbu, cells=chip.cells())
    run.check("dbu", "3b-I", "database unit of block and chip are equal", abs(tok.dbu - chip.dbu) < 1e-12,
              f"chip {chip.dbu} um, block {tok.dbu} um")
    run.check("chip_origin", "3b-I", "chip window starts at (0,0)", cb.left == 0 and cb.bottom == 0, f"bbox {cb}")
    size = round(cb.width())
    die_ok = cb.width() == cb.height() and size in DIE_SIZES_UM
    run.check("die_size", "section 5", "die size is one of the fixed sizes (1-5 mm square)", die_ok,
              f"{cb.width():g} x {cb.height():g} um")
    n = size // 1000 if die_ok else None
    frame_name = f"frame{n}mmx{n}mm" if n else None
    run.data["die_mm"] = n
    run.data["frame_cell"] = frame_name
    has_frame = bool(frame_name and chip.cell(frame_name))
    if has_frame:
        frame_ev = f"cell {frame_name}"
    else:
        # say what is missing and how to fix it (a pad ring rebuilt from single pad cells is not the SCL frame)
        pads = sorted({c.name for c in chip.each_cell() if re.fullmatch(PDK["pad_rx"], c.name)})
        frame_ev = (f"no cell '{frame_name}' in the chip" + (f" (pad cells placed one by one: {', '.join(pads)})" if pads else "")
                    + (f"; SCL logo cell '{PDK['logo']}' missing too" if not chip.cell(PDK["logo"]) else "")
                    + f" - place the core in the SCL frame GDS {frame_name}.gds ({PDK['frame_label']}; frame "
                    "document: pads may be replaced, step 3)"
                    + (" - pads on the frame slots: run  silicon-token-gds-frame --chip <chip.gds> --out <new.gds>  "
                       "(apply_scl_frame.py) and use the new GDS" if pads else ""))
    run.check("frame_present", "section 6", "standard pad frame cell present", has_frame, frame_ev)
    c999 = sum(pya.Region(ctop.begin_shapes_rec(li)).count() for li in chip.layer_indexes()
               if (chip.get_info(li).layer, chip.get_info(li).datatype) == IGNORE_DRC)
    run.data["chip"]["layer999_polygons"] = c999
    owners = collections.Counter()
    for li in chip.layer_indexes():
        if (chip.get_info(li).layer, chip.get_info(li).datatype) == IGNORE_DRC:
            it = ctop.begin_shapes_rec(li)
            while not it.at_end():
                owners[chip.cell(it.cell_index()).name] += 1
                it.next()
    run.check("chip_999", PDK["deck999_ref"], "layer-999 polygons: chip + block <= 2 (deck limit)",
              c999 + n999 <= 2, f"chip {c999} {dict(owners) or ''} + block {n999} = {c999 + n999}")

    # sign-off status of the design flow
    status_files = [("signoff_drc", input_file(a.design_dir, "drc_summary"), "drc", "core DRC (step 11)"),
                    ("signoff_lvs", input_file(a.design_dir, "lvs_status"), "lvs", "core LVS (step 12)")]
    # step10_gdsii/logs/padframe.status is not checked (owner, 2026-12-01): the pad frame itself is verified on the
    # chip GDS (standard frame cell present and identical to the PDK frame)
    for cid, p, kind, what in status_files:
        rel = short_path(p, a.design_dir)
        if os.path.isfile(p):
            txt = open(p, errors="ignore").read()
            ok, note = signoff_ok(kind, txt)
            run.check(cid, "flow", f"{what} passed", ok or a.force, f"{rel}: {note}",
                      status=None if ok else ("WARN" if a.force else "FAIL"))
        else:
            # designs that do not keep the 56-flow folders may not have this file: the run goes on (WARN); a file
            # that exists but does not say PASS is still a FAIL. The final GDS gets the SCL DRC deck in stage 4.
            run.check(cid, "flow", f"{what} passed", True, f"{rel} not found - confirm your {what} result yourself "
                      f"(--{'drc-summary' if cid == 'signoff_drc' else 'lvs-status'} <file> to give it)", status="WARN")
    return tok, chip


# ------------------------------------------------------------------------------------------------- stage 2
def find_place(chip, ctop, blk_bbox, logo_boxes, run, place_arg):
    """Lower-left origin (dbu) for the block: auto = largest clearance to drawn geometry, or X,Y in um."""
    dbu = chip.dbu
    u = lambda v: int(round(v / dbu))
    drawn = pya.Region()
    for li in chip.layer_indexes():
        info = chip.get_info(li)
        if info.layer in NON_DRAWN or info.datatype != 0:
            continue
        drawn += pya.Region(ctop.begin_shapes_rec(li))
    drawn.merge()
    for b in logo_boxes:
        drawn.insert(pya.Box(u(b.left), u(b.bottom), u(b.right), u(b.top)))
    die = pya.Region(ctop.bbox())
    w, h = blk_bbox.width(), blk_bbox.height()

    def clearance(box):
        """largest margin (um, from a fixed list) around `box` that is free of drawn shapes; -1 = overlap"""
        for m in sorted(set(MARGINS_UM + (5, 2, 1)), reverse=True):
            if drawn.interacting(pya.Region(box.enlarged(u(m), u(m)))).is_empty():
                return m
        return 0 if drawn.interacting(pya.Region(box)).is_empty() else -1

    if place_arg and place_arg != "auto":
        x, y = (float(v) for v in place_arg.split(","))
        org = pya.Vector(u(x) - blk_bbox.left, u(y) - blk_bbox.bottom)
        box = blk_bbox.moved(org)
        c = clearance(box)
        return org, c, "user (--place)"
    for m in MARGINS_UM:
        free = (die.sized(-u(m)) - drawn.sized(u(m)))
        centres = free.sized(-(w // 2), -(h // 2), 2)
        if centres.is_empty():
            continue
        poly = max(centres.each(), key=lambda p: p.area())
        c = poly.bbox().center()
        if not poly.inside(c):
            c = next(poly.each_point_hull())
        # snap the block's lower-left corner to a whole micron, then re-check the clearance
        llx = round((c.x - w / 2) * dbu) / dbu
        lly = round((c.y - h / 2) * dbu) / dbu
        org = pya.Vector(int(llx) - blk_bbox.left, int(lly) - blk_bbox.bottom)
        box = blk_bbox.moved(org)
        if drawn.interacting(pya.Region(box.enlarged(u(m - 1), u(m - 1)))).is_empty():
            return org, m, f"auto (largest free spot with >= {m} um clearance)"
    return None, -1, "auto: no free spot"


def integrate(a, run, tok, chip):
    run.say("== 2 INTEGRATE")
    sn = run.data["silicon_no"]
    blk_name = sn + "_SN"
    ttop = tok.top_cells()[0]
    ctop = chip.top_cells()[0]
    clash = sorted({c.name for c in tok.each_cell()} & {c.name for c in chip.each_cell()} - {ttop.name})
    clash += [n for n in (sn, blk_name) if chip.cell(n)]
    if not run.check("names", "3b-II", "no cell-name clash between block and chip", not clash, f"clashes {clash}"):
        return None
    # logo boxes (top coordinates)
    if not chip.cell(a.logo_cell) and not getattr(a, "logo_cell_given", True):
        # the frame logo cell may carry a $n suffix after a GDS merge (CP8D frames: OS_SCL_logo$1)
        alt = sorted(c.name for c in chip.each_cell() if re.fullmatch(r"OS_SCL_logo(\$\d+)?", c.name))
        if alt:
            a.logo_cell = alt[0]
    logo_boxes = []
    if chip.cell(a.logo_cell):
        place = placements(ctop, chip)
        lc = chip.cell(a.logo_cell)
        logo_boxes = [lc.dbbox().transformed(t) for t in place.get(a.logo_cell, [])]
    run.data["logo_boxes_um"] = [[b.left, b.bottom, b.right, b.top] for b in logo_boxes]

    org, clear, how = find_place(chip, ctop, ttop.bbox(), logo_boxes, run, a.place)
    if org is None:
        run.check("place", "Step 3", "free spot for the Silicon No. block", False,
                  "no free 270 x 60 um area; give --place X,Y")
        return None
    blk_box = ttop.bbox().moved(org)
    bdb = blk_box.to_dtype(chip.dbu)
    run.data["block_place"] = dict(origin_um=[org.x * chip.dbu, org.y * chip.dbu],
                                   bbox_um=[bdb.left, bdb.bottom, bdb.right, bdb.top], clearance_um=clear, how=how)
    run.check("place", "Step 3", "Silicon No. block placed in free space",
              clear >= 1 and chip.top_cells()[0].dbbox().contains(bdb.p1) and chip.top_cells()[0].dbbox().contains(bdb.p2),
              f"{how}: lower-left ({bdb.left:g}, {bdb.bottom:g}) um, box {bdb}, clearance to other shapes >= {clear} um")

    # copy the block (unchanged) under its new cell name, build the new top
    ttop.name = blk_name
    blk = chip.create_cell(blk_name)
    blk.copy_tree(ttop)
    top = chip.create_cell(sn)
    top.insert(pya.CellInstArray(ctop.cell_index(), pya.Trans()))
    top.insert(pya.CellInstArray(blk.cell_index(), pya.Trans(org)))
    # Layer 999 over the SCL frame logo. The SCL_C1D_PDK_17092026 frames already carry one 999 box inside
    # OS_SCL_logo; with the Silicon No. block that is 2 polygons = the deck limit, so a box is added only when the
    # logo has none ("auto") or when forced ("on") and the total stays <= 2.
    li = chip.find_layer(pya.LayerInfo(*IGNORE_DRC))
    chip999 = pya.Region(ctop.begin_shapes_rec(li)).count() if li is not None else 0
    tok999 = run.data["token"]["layer999_polygons"]
    logo_has = False
    if li is not None and chip.cell(a.logo_cell):
        logo_has = not pya.Region(chip.cell(a.logo_cell).begin_shapes_rec(li)).is_empty()
    add = logo_boxes and ((a.logo_999 == "auto" and not logo_has) or a.logo_999 == "on")
    if add and chip999 + tok999 + len(logo_boxes) > 2:
        run.check("logo999", PDK["deck999_ref"], f"layer-999 box over {a.logo_cell}", False,
                  f"not added: chip {chip999} + block {tok999} + {len(logo_boxes)} > 2 (deck limit)", status="WARN")
        add = False
    if add:
        li = li if li is not None else chip.insert_layer(pya.LayerInfo(*IGNORE_DRC))
        for b in logo_boxes:
            top.shapes(li).insert(pya.DBox(b.left, b.bottom, b.right, b.top))
        run.check("logo999", PDK["deck999_ref"], f"layer-999 box over the SCL frame logo ({a.logo_cell})", True,
                  f"added {len(logo_boxes)} box(es) {run.data['logo_boxes_um']}", status="INFO")
    elif logo_boxes:
        run.check("logo999", PDK["deck999_ref"], f"layer-999 over the SCL frame logo ({a.logo_cell})", True,
                  f"{'already in the SCL logo cell (frame as supplied)' if logo_has else 'not added (--logo-999 off)'}; "
                  f"layer-999 polygons: frame {chip999} + block {tok999}", status="INFO")
    base = f"{sn}_{a.design_name}_{a.date}_{a.version}"
    out = os.path.join(a.out_dir, "results", base + ".gds")
    opt = pya.SaveLayoutOptions()
    opt.format = "GDS2"
    chip.write(out, opt)
    run.data["final_gds"] = out
    run.data["base"] = base
    run.say(f"  wrote {out}")
    return out


# ------------------------------------------------------------------------------------------------- stage 3
def frame_with_replaced_pads(c, ly, rc, rly, io_names):
    """The SCL frame cell with pads replaced by other SCL I/O pads (frame document, step 3 "pad replacement"): the
    frame's own shapes are identical, every instance sits at the same place, and an instance that differs uses
    another cell of the SCL I/O library. Returns (ok, [(position, frame pad, used pad)])."""
    mine, theirs = layer_regions(c, ly, recursive=False), layer_regions(rc, rly, recursive=False)
    if set(mine) != set(theirs) or any(not (mine[k] ^ theirs[k]).is_empty() for k in mine):
        return False, []
    a = {str(i.cplx_trans): ly.cell(i.cell_index).name for i in c.each_inst()}
    b = {str(i.cplx_trans): rly.cell(i.cell_index).name for i in rc.each_inst()}
    if set(a) != set(b) or sum(1 for _ in c.each_inst()) != sum(1 for _ in rc.each_inst()):
        return False, []
    repl = [(t, b[t], a[t]) for t in sorted(a) if a[t] != b[t]]
    if any(used not in io_names or orig not in io_names for _, orig, used in repl):
        return False, []
    return True, repl


def lib_refs(a):
    refs = {}
    files = list(lib_gds_files(a.pdk_root).values())
    if a.frame_gds:
        files.append(a.frame_gds)
    for f in files:
        if not os.path.isfile(f):
            continue
        ly = pya.Layout()
        ly.read(f)
        for c in ly.each_cell():
            refs.setdefault(c.name, []).append((f, ly, c))
    return refs


def verify(a, run, tok_file):
    run.say("== 3 VERIFY FINAL GDS")
    sn = run.data["silicon_no"]
    gds = run.data["final_gds"]
    ly = pya.Layout()
    ly.read(gds)
    dbu = ly.dbu
    grid = int(round(a.grid / dbu))
    with open(gds, "rb") as f:
        head = f.read(4)
    run.check("format", "3a", "data format is GDSII", head == b"\x00\x06\x00\x02", f"header bytes {head.hex()}")
    tops = ly.top_cells()
    run.check("top_name", "3-III", "top cell name is exactly the Silicon No.", [c.name for c in tops] == [sn],
              f"top cells {[c.name for c in tops]}")
    top = ly.cell(sn)
    bb = top.dbbox()
    even = lambda v: abs(v - round(v)) < 1e-9 and int(round(v)) % 2 == 0
    run.check("window", "3b-I", "window bottom-left (0,0), top-right even whole microns",
              bb.left == 0 and bb.bottom == 0 and even(bb.right) and even(bb.top), f"bbox {bb}")
    n999 = 0
    for li in ly.layer_indexes():
        if (ly.get_info(li).layer, ly.get_info(li).datatype) == IGNORE_DRC:
            n999 = pya.Region(top.begin_shapes_rec(li)).count()
    run.data["layer999_polygons"] = n999
    run.check("n999", PDK["deck999_ref"], "layer-999 polygons in the top cell <= 2", n999 <= 2, f"{n999}")

    # block unchanged
    blk = ly.cell(sn + "_SN")
    insts = [i for i in top.each_inst() if i.cell.name == sn + "_SN"]
    ok_inst = len(insts) == 1 and not insts[0].is_regular_array()
    if ok_inst:
        t = insts[0].cplx_trans
        ok_inst = t.angle == 0 and not t.is_mirror() and abs(t.mag - 1) < 1e-12 \
            and t.disp.x % grid == 0 and t.disp.y % grid == 0
    run.check("blk_trans", "Step 3", "block placed once, R0, no mirror, mag 1, on grid", ok_inst,
              f"{len(insts)} instance(s), trans {insts[0].cplx_trans if insts else '-'}")
    orig = pya.Layout()
    orig.read(tok_file)
    otop = orig.top_cells()[0]
    ro, rp = layer_regions(otop, orig), layer_regions(blk, ly)
    diffs = {f"{l}/{d}": (ro.get((l, d), pya.Region()) ^ rp.get((l, d), pya.Region())).count()
             for (l, d) in set(ro) | set(rp)}
    bad = {k: v for k, v in diffs.items() if v}
    same_cells = sorted(c.name for c in orig.each_cell() if c.cell_index() != otop.cell_index()) == \
        sorted(ly.cell(ci).name for ci in blk.called_cells())
    texts_o = sorted(s.text.string for li in orig.layer_indexes() for s in otop.shapes(li).each() if s.is_text())
    texts_p = sorted(s.text.string for li in ly.layer_indexes() for s in blk.shapes(li).each() if s.is_text())
    run.check("blk_xor", "Step 3", "block geometry identical to the received file (XOR per layer)",
              not bad and same_cells and texts_o == texts_p,
              f"{len(diffs)} layers compared, differences {bad or 0}, letter cells same: {same_cells}")

    # grid: off-grid geometry is allowed only in SCL-supplied cells
    refs = lib_refs(a)
    tok_cells = set(run.data["token"]["cells"]) - {run.data["token"]["top"]} | {sn + "_SN"}
    off = {}
    for c in ly.each_cell():
        n = 0
        for li in ly.layer_indexes():
            r = pya.Region(c.shapes(li))
            if not r.is_empty() and not (r ^ r.snapped(grid, grid)).is_empty():
                n += sum(1 for s in c.shapes(li).each() if not s.is_text()
                         for p in (s.polygon.each_point_hull() if s.polygon else [])
                         if p.x % grid or p.y % grid)
        for i in c.each_inst():
            d = i.cplx_trans.disp
            if d.x % grid or d.y % grid:
                n += 1
        if n:
            off[c.name] = n
    scl = {k: v for k, v in off.items() if k in refs or k in tok_cells}
    own = {k: v for k, v in off.items() if k not in scl}
    run.data["offgrid"] = dict(scl_supplied=scl, design=own)
    run.check("grid", "3b-I", "0.005 um grid (geometry and placements drawn by the designer)", not own,
              f"designer cells off-grid: {own or 0}; SCL-supplied cells with off-grid points (used as supplied): "
              f"{len(scl)} {dict(list(scl.items())[:8])}")

    # library cells identical to the PDK (not edited, not renamed)
    same, diff, compared, replaced = [], [], 0, []
    io_files = {k + ".gds" for k in PDK["io"]}
    io_names = {n for n, lst in refs.items() for f, rly, rc in lst if os.path.basename(f) in io_files}
    for c in ly.each_cell():
        if c.name not in refs:
            continue
        compared += 1
        mine = layer_regions(c, ly)
        ok = False
        for f, rly, rc in refs[c.name]:
            theirs = layer_regions(rc, rly)
            if set(mine) == set(theirs) and all((mine[k] ^ theirs[k]).is_empty() for k in mine):
                ok = True
                break
        if not ok and c.name == run.data.get("frame_cell"):
            for f, rly, rc in refs[c.name]:
                ok, replaced = frame_with_replaced_pads(c, ly, rc, rly, io_names)
                if ok:
                    break
        (same if ok else diff).append(c.name)
    run.data["library_check"] = dict(identical=sorted(same), different=sorted(diff))
    run.data["frame_replaced_pads"] = [dict(position=t, frame_pad=o, used_pad=u) for t, o, u in replaced]
    run.check("lib_cells", "3b-II", "library / pad / frame cells identical to the PDK GDS (not edited)", not diff,
              f"{compared} cells compared, {len(same)} identical, different: {diff or 0}"
              + (f"; frame {run.data.get('frame_cell')}: {len(replaced)} pad(s) replaced by other SCL I/O pads "
                 f"(frame document step 3): " + ", ".join(sorted({f"{o}->{u}" for _, o, u in replaced}))
                 if replaced else ""))
    lib_upper = {n.upper() for n in refs}
    custom = [c.name for c in ly.each_cell() if c.name not in refs]
    misuse = [n for n in custom if n.upper() in lib_upper]
    run.check("lib_names", "3b-II", "no custom cell uses a library cell name", not misuse,
              f"custom cells {len(custom)}: {sorted(custom)[:12]}{' ...' if len(custom) > 12 else ''}; misuse {misuse or 0}")
    run.data["custom_cells"] = sorted(custom)
    # custom cells with their OWN device geometry (nwell..contact, layers 1-7) would be an outside library; cells with
    # only routing/vias and PDK cell instances (chip_top, hard macros of the design) are design hierarchy
    dev = []
    for n in custom:
        c = ly.cell(n)
        if any(not c.shapes(li).is_empty() for li in ly.layer_indexes()
               if 1 <= ly.get_info(li).layer <= 7 and ly.get_info(li).datatype == 0):
            dev.append(n)
    run.data["custom_device_cells"] = sorted(dev)
    run.data["pdk_root"] = a.pdk_root
    return ly


# ------------------------------------------------------------------------------------------------- stage 4
def deck_version(deck):
    head = open(deck, errors="ignore").read(4000)
    m = re.search(r"///\s*([\d.]+)\s+(\d{1,2}-\w{3}-\d{4})", head)
    if not m:                                   # CP8D deck header: '/// 1.1      16/09/2026     Created'
        m = re.search(r"///\s*([\d.]+)\s+(\d{1,2}/\d{1,2}/\d{4})", head)
    return (m.group(1), m.group(2)) if m else ("unknown", "unknown")


def fix_text(s):
    """KLayout writes the deck's UTF-8 rule names (um^2) double-encoded into the lyrdb; undo that."""
    if any(ch in s for ch in "\u00c2\u00c3"):
        try:
            return s.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return s
    return s


def parse_lyrdb(db, ly, top):
    root = ET.parse(db).getroot()
    cats = []
    for c in root.iter("category"):
        nm = c.find("name")
        if nm is not None and nm.text:
            cats.append(fix_text(nm.text.strip("' ")))
    place = placements(top, ly)
    num = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
    items = collections.defaultdict(list)
    for it in root.iter("item"):
        cat = fix_text((it.find("category").text or "").strip("' "))
        cell = it.find("cell").text or top.name
        vals = [v.text or "" for v in it.iter("value")]
        xs, ys = [], []
        for v in vals:
            ns = [float(n) for n in num.findall(v.split(":", 1)[-1])]
            xs += ns[0::2]
            ys += ns[1::2]
        box = pya.DBox(min(xs), min(ys), max(xs), max(ys)) if xs else None
        if box is not None and place.get(cell):
            box = box.transformed(place[cell][0])
        items[cat].append((cell, box))
    return cats, items


def run_drc(a, run, ly):
    run.say("== 4 DRC (SCL deck, unmodified)")
    sn, base, gds = run.data["silicon_no"], run.data["base"], run.data["final_gds"]
    res = os.path.join(a.out_dir, "results")
    db = os.path.join(res, base + "_drc.lyrdb")
    ver, vdate = deck_version(a.deck)
    kl = shutil.which("klayout")
    klv = tool_version([kl, "-v"]) if kl else "not found"
    run.data["deck"] = dict(path=a.deck, version=ver, date=vdate, md5=md5_of(a.deck), klayout=klv)
    run.check("deck", "3b-II", "SCL DRC rule file from the installed PDK", os.path.isfile(a.deck),
              f"{os.path.basename(a.deck)} version {ver} ({vdate}); latest on the echiphub portal must be checked before upload",
              status="INFO")
    if a.skip_drc:
        run.check("drc", "3-III", "DRC clean", False, "skipped (--skip-drc)", status="WARN")
        return None
    if os.path.exists(db):
        os.remove(db)
    t0 = time.time()
    with open(os.path.join(a.out_dir, "logs", "drc_scl.log"), "w") as lf:
        rc = subprocess.run([kl, "-b", "-r", a.deck, "-rd", f"input={gds}", "-rd", f"top_cell={sn}",
                             "-rd", f"report1={db}"], stdout=lf, stderr=subprocess.STDOUT).returncode
    secs = time.time() - t0
    if rc != 0 or not os.path.isfile(db):
        run.check("drc", "3-III", "DRC run", False, f"klayout rc={rc}, see logs/drc_scl.log")
        return None
    cats, items = parse_lyrdb(db, ly, ly.cell(sn))
    logo_boxes = [pya.DBox(*b).enlarged(0.01, 0.01) for b in run.data.get("logo_boxes_um", [])]
    in_logo = lambda box: box is not None and any(lb.contains(box.p1) and lb.contains(box.p2) for lb in logo_boxes)
    rules, logo, guides = collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list)
    for k, v in items.items():
        for cell, box in v:
            if k.startswith("@GUIDELINE"):
                guides[k].append((cell, box))
            elif in_logo(box):
                logo[k].append((cell, box))          # inside SCL's frame logo (SCL cell, used unmodified)
            else:
                rules[k].append((cell, box))
    nrule, nlogo, nguide = (sum(len(v) for v in x.values()) for x in (rules, logo, guides))
    run.data["drc"] = dict(lyrdb=db, rule_items=nrule, logo_items=nlogo, guideline_items=nguide, seconds=round(secs),
                           rules={k: len(v) for k, v in rules.items()}, logo={k: len(v) for k, v in logo.items()},
                           guidelines={k: len(v) for k, v in guides.items()}, categories=len(cats))
    run.check("drc", "3-III", "GDSII clean with respect to the SCL DRC rules (design)", nrule == 0,
              f"{nrule} rule violation(s) in the design, {nguide} guideline (advisory) flag(s), {len(cats)} checks, "
              f"{secs:.0f} s")
    if nlogo:
        run.check("drc_logo", "3-III", f"deck items inside the SCL frame logo ({a.logo_cell})", True,
                  f"{nlogo} item(s) in {len(logo)} rule(s), all inside {run.data.get('logo_boxes_um')} - the same items "
                  f"come from the unmodified SCL frame GDS; listed separately in the DRC report", status="WARN")

    # supplementary PDK-document rules (internal only)
    supp = os.path.join(TOOL_DIR, "drc_supplement.drc")
    if os.path.isfile(supp) and not a.skip_supplement and PDK["supplement"]:     # written for the C1D document
        sdb = os.path.join(res, base + "_drc_supplement.lyrdb")
        with open(os.path.join(a.out_dir, "logs", "drc_supplement.log"), "w") as lf:
            subprocess.run([kl, "-b", "-r", supp, "-rd", f"input={gds}", "-rd", f"top_cell={sn}",
                            "-rd", f"report1={sdb}"], stdout=lf, stderr=subprocess.STDOUT)
        sc = collections.Counter((i.find("category").text or "").strip("' ") for i in ET.parse(sdb).getroot().iter("item")) \
            if os.path.isfile(sdb) else collections.Counter()
        run.data["supplement"] = dict(sc)
        run.check("supp", "Digital doc p.32", "via over poly / over contact (PDK document rule, not in the deck)",
                  True, f"SUPP_VIA_OVER_POLY {sc.get('SUPP_VIA_OVER_POLY', 0)}, SUPP_VIA_OVER_CONTACT "
                  f"{sc.get('SUPP_VIA_OVER_CONTACT', 0)} (internal; not part of the submitted report)",
                  status="INFO" if not sum(sc.values()) else "WARN")
    return cats, rules, guides, logo


def write_drc_txt(a, run, drc, gds_md5):
    sn, base = run.data["silicon_no"], run.data["base"]
    cats, rules, guides, logo = drc
    d = run.data
    bb = d.get("final_bbox_um")
    lines = [
        f"{PDK['label']} DRC REPORT",
        "=" * 78,
        f"Silicon No.            : {sn}",
        f"Design name            : {a.design_name}",
        f"GDSII file             : {base}.gds",
        f"GDSII MD5 checksum     : {gds_md5}",
        f"Top cell               : {sn}",
        f"Die / window           : {bb[2]:g} x {bb[3]:g} um, bottom-left at (0,0)" if bb else "",
        f"DRC rule file          : {os.path.basename(a.deck)}  version {d['deck']['version']} ({d['deck']['date']}), "
        f"{PDK['name']} PDK (unmodified)",
        f"DRC tool               : {d['deck']['klayout']} (batch mode: klayout -b -r {os.path.basename(a.deck)})",
        f"Run date               : {datetime.datetime.now().strftime('%d-%m-%Y %H:%M')}",
        f"Layer 999 (ignore_drc) : {d['layer999_polygons']} polygon(s): Silicon No. block"
        + (f"; SCL pad-frame logo {a.logo_cell}" if d['layer999_polygons'] > 1 else "") + " (deck limit 2)",
        "=" * 78,
        "",
    ]
    nr, nl = sum(len(v) for v in rules.values()), sum(len(v) for v in logo.values())
    lines.append(f"RESULT: {nr} DRC rule violation(s) in the design")
    if nl:
        lb = d.get("logo_boxes_um", [])
        lines += [f"        {nl} item(s) reported inside the SCL pad-frame logo cell {a.logo_cell} at "
                  f"{', '.join('(%g,%g;%g,%g)' % tuple(b) for b in lb)} um.",
                  "        This cell is part of SCL's standard pad frame and is used unmodified; the same items are",
                  "        reported for the SCL frame GDS on its own. They are listed in a separate column below."]
    lines += ["", f"Rule checks run: {len([c for c in cats if not c.startswith('@GUIDELINE')])}",
              f"  {'design':>6s}  {'logo':>4s}  rule" if nl else f"  {'count':>6s}  rule"]
    for c in cats:
        if c.startswith("@GUIDELINE"):
            continue
        n = len(rules.get(c, []))
        lines.append(f"  {n:6d}  {len(logo.get(c, [])):4d}  {c}" if nl else f"  {n:6d}  {c}")
        for cell, box in rules.get(c, [])[:20]:
            lines.append(f"            at {box} um (cell {cell})")
    ng = sum(len(v) for v in guides.values())
    lines += ["", f"Guideline (advisory) flags reported by the deck: {ng}"]
    for c in cats:
        if c.startswith("@GUIDELINE"):
            n = len(guides.get(c, []))
            lines.append(f"  {n:6d}  {c}")
            for cell, box in guides.get(c, [])[:20]:
                lines.append(f"            at {box} um (cell {cell})")
    lines += ["", "End of report"]
    path = os.path.join(a.out_dir, "results", base + "_drc.txt")
    open(path, "w", encoding="utf-8").write("\n".join(l for l in lines if l is not None) + "\n")
    return path


# ------------------------------------------------------------------------------------------------- stage 5/6
def write_md5(a, run):
    gds = run.data["final_gds"]
    res = os.path.dirname(gds)
    out = subprocess.run(["md5sum", os.path.basename(gds)], cwd=res, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()
    h = md5_of(gds)
    path = os.path.join(res, run.data["base"] + "_md5.txt")
    open(path, "w").write(out + "\n")
    run.check("md5", "3-III", "MD5 checksum (md5sum) of the final GDSII", out.split()[0] == h if out else False,
              f"{out}  (hashlib {h})")
    return h, path


def write_reports(a, run, drc_txt, md5_path):
    d = run.data
    d["checks"] = run.checks
    sn, base = d["silicon_no"], d["base"]
    rep = os.path.join(a.out_dir, "reports")
    name_rx = r"OS\d{4}_[A-Za-z0-9-]+_\d{8}_v\d+"
    run.check("gds_name", "3-III", "GDSII name = Silicon no._Design Name_ddmmyyyy_Version.gds",
              re.fullmatch(name_rx, base) is not None, f"{base}.gds")
    if drc_txt:
        run.check("drc_name", "3-III", "DRC report name = ..._drc.txt", os.path.basename(drc_txt) == base + "_drc.txt",
                  os.path.basename(drc_txt))
    n = d.get("die_mm")
    if n in PACKAGES:
        p = PACKAGES[n]
        run.check("package", "section 7 / Annexure-I", "CoB package for the die size", True,
                  f"{n} mm die: {p[0]} pads, {p[1]} CoB, die attach {p[2]}, package ~{p[3]}", status="INFO")
    run.check("delivery", "section 8", "final deliverable option chosen on the tapeout form", True,
              f"chosen: {DELIVERABLES[a.deliverable]}" if a.deliverable else
              "choose one: 20 bare dies + 20 CoB packaged / 40 bare dies / 40 packaged devices",
              status="INFO" if a.deliverable else "ACTION")
    run.check("upload", "Step 6 / 3 note", "upload on echiphub", True,
              f"Submit Final Design: upload submission/{base}.gds, Tapeout_Submission_{sn}_signed.pdf, {base}_drc.txt and "
              f"{base}_md5.txt", status="ACTION")
    run.check("portal_deck", "3b-II", "latest DRC file on the portal", True,
              f"compare the portal DRC file with {os.path.basename(a.deck)} v{d['deck']['version']} "
              f"(md5 {d['deck']['md5']}) before upload", status="ACTION")
    run.check("revisions", "Steps 7-8", "NIELIT checks / revision loop", True,
              f"if a revision is requested, re-run with --version v{int(a.version[1:]) + 1}", status="INFO")
    d["design_name"] = a.design_name
    d["design_dir"] = a.design_dir
    if a.project_info:
        d["project_info_file"] = os.path.abspath(a.project_info)
    if a.deliverable:
        d["deliverable"] = a.deliverable
    form_pdf = None
    if drc_txt and not run.failed:
        d["signature"] = find_signature(a.signature, a.design_dir)
        form_pdf, msg = safe_doc(write_signed_form, d, a.out_dir, d["final_gds"], a.design_dir, d["signature"])
        run.check("form_pdf", "Step 6 / form section 8", "signed Design Tapeout Submission Form (PDF)", bool(form_pdf),
                  f"{os.path.basename(form_pdf) if form_pdf else '-'}: {msg}", status=None if form_pdf else "WARN")

    # checklist
    rows = ["| # | Procedure ref | Item | Status | Evidence |", "|---|---|---|---|---|"]
    for i, c in enumerate(run.checks, 1):
        ev = c["evidence"].replace("|", "/")
        rows.append(f"| {i} | {c['ref']} | {c['item']} | **{c['status']}** | {ev} |")
    nfail = len(run.failed)
    if nfail:
        verdict = f"NOT READY - {nfail} FAIL item(s)"
    elif a.skip_drc or not drc_txt:
        verdict = "NOT READY - DRC not run (test run)"
        nfail = -1                       # keep submission/ empty
    else:
        verdict = "READY FOR UPLOAD (complete the ACTION items)"
    md = [f"# Tapeout checklist - {sn} ({a.design_name})", "",
          f"Generated {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')} by silicon_token_gds.py {TOOL_VERSION} "
          f"following \"{PDK['procedure']}\".", "",
          f"**Verdict: {verdict}**", "",
          "Upload on echiphub 'Submit Final Design' (`submission/`, all four mandatory):", "",
          f"1. Completed Final GDSII File: `{base}.gds` (top cell `{sn}`)",
          f"2. Signed Design Tapeout Submission Form: `Tapeout_Submission_{sn}_signed.pdf` (download "
          f"`Tapeout_Submission_{sn}.docx` from echiphub after form section 9 into the design folder; the tool signs it)",
          f"3. DRC Report: `{base}_drc.txt`",
          f"4. GDS MD5 Checksum Report: `{base}_md5.txt`", "",
          "Supporting copies in `submission/supporting/`: tapeout form summary PDF, signed requisition form, signed form .docx.", "",
          "Silicon No. block: received cell `" + sn + "` is placed unchanged as cell `" + sn + "_SN` "
          "(only the cell name differs, because the top cell itself must be named `" + sn + "`).", "",
          *rows, ""]
    open(os.path.join(rep, "tapeout_checklist.md"), "w").write("\n".join(md))

    write_form_prefill(d, a.out_dir, d["final_gds"], a.design_dir)

    d["checks"] = run.checks
    d["tool_version"] = TOOL_VERSION
    d["input_files"] = {k: input_file(a.design_dir, k) for k in INPUT_DEFAULTS}
    json.dump(d, open(os.path.join(rep, "integration_report.json"), "w"), indent=1, default=str)

    # submission folder: exactly the upload files
    sub = os.path.join(a.out_dir, "submission")
    for f in os.listdir(sub):
        fp = os.path.join(sub, f)
        shutil.rmtree(fp) if os.path.isdir(fp) else os.remove(fp)
    if not nfail:
        for f in (d["final_gds"], drc_txt, md5_path, form_pdf):
            if f:
                shutil.copy2(f, sub)
        req = (d.get("requisition") or {}).get("file")
        if form_pdf and req and d.get("signature") and os.path.isfile(req):
            rdocx, rpdf, rmsg = safe_sign(sign_requisition, req, d["signature"], a.out_dir)
            d["signed_requisition"] = [rdocx, rpdf]
            run.say(f"  signed requisition form: {os.path.basename(rdocx or '-')}, {os.path.basename(rpdf or '-')} ({rmsg})")
        tsf = find_tapeout_docx(a.design_dir, sn, a.tapeout_docx)
        if tsf and d.get("signature") and os.path.isfile(tsf):
            bad = [i for i, ok, fv, pv in package_consistency(read_form_docx(tsf), d, d["final_gds"]) if not ok]
            if bad:
                run.check("form_match", "portal form", f"{os.path.basename(tsf)} describes this package", False,
                          f"differs in {', '.join(bad)}: fill the echiphub form again with the new values "
                          f"(reports/tapeout_form_prefill.txt), download it, then run --form-only", status="WARN")
            else:
                tdocx, tpdf, tmsg = safe_sign(sign_tapeout_submission, tsf, d["signature"], a.out_dir, d)
                run.say(f"  signed tapeout submission form: {os.path.basename(tdocx or '-')}, "
                        f"{os.path.basename(tpdf or '-')} ({tmsg})")
        else:
            run.say(f"  tapeout submission form: download Tapeout_Submission_{sn}.docx from echiphub after form "
                    f"section 9, put it in the design folder and run again with --form-only")
        up, supp = arrange_submission(a.out_dir, base)
        run.say(f"  upload files: {up}")
    return verdict


def pdk_release(pdk_root):
    """name of the SCL PDK release the open_pdks tree was installed from, e.g. SCL_C1D_PDK_17092026, SCL_CP8D_PDK_v1"""
    base = os.path.dirname(os.path.abspath(pdk_root))
    rg = PDK["release_glob"]
    found = []
    for b in pdk_ancestors(pdk_root):            # C1D: only the parent folder (as before)
        found = sorted(glob.glob(os.path.join(b, rg)) + glob.glob(os.path.join(b, "*", rg)))
        if found:
            break
    if not found:
        return os.path.basename(base), ""
    name = os.path.basename(found[-1])
    m = re.search(r"(\d{2})(\d{2})(\d{4})$", name)
    return name, (f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else "")


def library_usage(d, pdk_root):
    """which PDK libraries the final GDS uses: {core_c1d: [...], io_c1d: [...], frame: [...]} + outside cells
    (CP8D: std_cells_cp8d, pads_cp8d, CORNER)"""
    libs = {}
    for key, f in lib_gds_files(pdk_root).items():
        if os.path.isfile(f):
            ly = pya.Layout()
            ly.read(f)
            libs[key] = {c.name for c in ly.each_cell()}
    same = (d.get("library_check") or {}).get("identical", [])
    use = {k: sorted(n for n in same if n in v) for k, v in libs.items()}
    use["frame"] = sorted(n for n in same if not any(n in v for v in libs.values()))
    sn = d["silicon_no"]
    tok = set((d.get("token") or {}).get("cells", []))
    flow = lambda n: n in (sn, sn + "_SN") or n in tok or n.startswith(("VIA_", "chip_top"))
    own = [n for n in d.get("custom_cells", []) if not flow(n)]
    if "custom_device_cells" in d:               # tool >= 2.1: only cells with own device geometry are "outside"
        outside = [n for n in own if n in d["custom_device_cells"]]
        use["design_macros"] = [n for n in own if n not in d["custom_device_cells"]]
    else:
        outside = own
    return use, outside


def pad_map(design_dir):
    """Pad use from the pad-frame log of the 56-flow (step10_gdsii/logs/padframe.log, merge_and_strap_padframe.py):
    list of (position, side, pad, cell, use) counter-clockwise from the lower-left corner, as in the SCL frame drawing
    (south left->right, east bottom->top, north right->left, west top->bottom). None if the log is missing."""
    log = input_file(design_dir, "padframe_log")
    if not log or not os.path.isfile(log):
        return None
    sides = collections.OrderedDict((k, []) for k in "SENW")
    sig = {}
    for line in open(log, errors="ignore"):
        m = re.match(r"\s+([SENW])\s+(PAD\d+|PV(?:DD|SS)01_[SENW])\s+(\w+)\s+terminal", line)
        if m:
            sides[m.group(1)].append((m.group(2), m.group(3)))
            continue
        m = re.match(r"\s+(\S+)\s+(INP|OUT)\s+[SENW]\s+\(.*?\)\s+(PAD\d+)(?:_OUT)?\s+(\w+)", line)
        if m:
            sig[m.group(3)] = (m.group(1), "input" if m.group(2) == "INP" else "output")
    if not any(sides.values()):
        return pad_map_slots(log)
    order = sides["S"] + sides["E"] + sides["N"][::-1] + sides["W"][::-1]
    rows = []
    for i, (pad, cell) in enumerate(order, 1):
        if cell == "PVDD01":
            use = "VDD (5 V supply)"
        elif cell == "PVSS01":
            use = "VSS (ground)"
        elif pad in sig:
            use = f"{sig[pad][0]} ({sig[pad][1]})"
        else:
            use = "not connected"
        rows.append((i, pad.split("_")[-1] if cell.startswith("PV") else {"S": "S", "E": "E", "N": "N", "W": "W"}[
            next(k for k, v in sides.items() if (pad, cell) in v)], re.sub(r"_[SENW]$", "", pad), cell, use))
    return rows


def frame_pad_labels(n_mm):
    """{(x, y) instance origin in um: (SCL pad name, cell)} of the SCL frameNmmxNmm GDS - the pad names (PAD1 ...)
    are the frame's own text labels inside each pad; power pads are named <cell>_<side>."""
    f = next((os.path.join(d, f"frame{n_mm}mmx{n_mm}mm.gds") for d in FRAME_DIRS
              if os.path.isfile(os.path.join(d, f"frame{n_mm}mmx{n_mm}mm.gds"))), None)
    if not f:
        return {}
    ly = pya.Layout()
    ly.read(f)
    top = ly.cell(f"frame{n_mm}mmx{n_mm}mm") or ly.top_cell()
    dbu, size = ly.dbu, n_mm * 1000.0
    labels = []
    for li in ly.layer_indexes():
        it = top.begin_shapes_rec(li)
        while not it.at_end():
            if it.shape().is_text() and re.fullmatch(r"PAD\d+", it.shape().text_string):
                t = it.shape().text.transformed(it.trans())
                labels.append((it.shape().text_string, t.x * dbu, t.y * dbu))
            it.next()
    out = {}
    for i in top.each_inst():
        cell = ly.cell(i.cell_index).name
        if cell == PDK["logo"]:
            continue
        bb = i.bbox().to_dtype(dbu)
        d = i.cplx_trans.disp
        x, y = round(d.x * dbu, 2), round(d.y * dbu, 2)
        name = next((n for n, tx, ty in labels if bb.contains(pya.DPoint(tx, ty))), None)
        if name is None:                                     # power pad: cell + side
            cx, cy = bb.center().x, bb.center().y
            side = "S" if cy < size * 0.1 else "N" if cy > size * 0.9 else "W" if cx < size * 0.1 else "E"
            name = f"{cell}_{side}"
        out[(x, y)] = (name, cell)
    return out


def pad_map_slots(log):
    """Pad use from a 'slot / origin' pad-frame report (e.g. OpenROAD pad placement on the SCL frame slots):
    '  E Pad_busy_inst  OPAD04  slot 1400  origin (4695.1, 1400.95)  busy  ...'. The SCL pad name comes from the
    frame GDS (label inside the pad at the same origin). Same row format as pad_map; None if nothing matches."""
    txt = open(log, errors="ignore").read()
    m = re.search(r"frame(\d)mmx\1mm|(\d)\s*mm\s*x\s*\2\s*mm", txt)
    n_mm = int(m.group(1) or m.group(2)) if m else None
    rows_raw = []
    for mm in re.finditer(r"^\s+([SENW])\s+(\S+)\s+(\w+)\s+slot\s+\d+\s+origin\s+\(\s*([\d.]+),\s*([\d.]+)\)\s+(\S+)",
                          txt, re.M):
        rows_raw.append((mm.group(1), mm.group(3), float(mm.group(4)), float(mm.group(5)), mm.group(6)))
    if not rows_raw or not n_mm:
        return None
    names = frame_pad_labels(n_mm)
    if not names:
        return None
    sides = collections.OrderedDict((k, []) for k in "SENW")
    for side, cell, x, y, use in rows_raw:
        hit = next((v for (fx, fy), v in names.items() if abs(fx - x) < 0.02 and abs(fy - y) < 0.02), None)
        if hit is None:
            return None                                       # not on a frame pad position: do not guess
        sides[side].append((x, y, hit[0], cell, use))
    sides["S"].sort(key=lambda r: r[0])
    sides["E"].sort(key=lambda r: r[1])
    sides["N"].sort(key=lambda r: -r[0])
    sides["W"].sort(key=lambda r: -r[1])
    rows = []
    for side in "SENW":
        for x, y, name, cell, use in sides[side]:
            if cell == "PVDD01":
                u = "VDD (5 V supply)"
            elif cell == "PVSS01":
                u = "VSS (ground)"
            elif use in ("unused", "-", "NC", "nc") or use.startswith("NC"):
                u = "not connected"
            elif cell.startswith("OPAD"):
                u = f"{use} (output)"
            else:
                u = f"{use} (input)"
            rows.append((len(rows) + 1, side, re.sub(r"_[SENW]$", "", name), cell, u))
    return rows


def load_project_info(out_dir, path=None):
    """tapeout form section 2 texts (introduction, frequency, device application, workflow ...) from
    <out_dir>/project_info.json (or --project-info). Returns {} if there is none."""
    p = path or os.path.join(out_dir, "project_info.json")
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def sdc_frequency(design_dir):
    """clock frequency from the design SDC (create_clock -period, or 'set clk_period'), as text, or None"""
    files = [INPUTS["sdc"]] if INPUTS.get("sdc") else sorted(glob.glob(os.path.join(design_dir or "", "config", "*.sdc")))
    for f in files:
        if not os.path.isfile(f):
            continue
        t = open(f, errors="ignore").read()
        m = re.search(r"set\s+clk_period\s+([\d.]+)", t) or re.search(r"create_clock[^\n]*-period\s+([\d.]+)", t)
        if m and float(m.group(1)) > 0:
            per = float(m.group(1))
            return f"{per:g} ns = {1000 / per:g} MHz ({os.path.basename(f)})"
    return None


def form_checklist(d, out_dir):
    """tapeout form section 9: (question, Yes/No, evidence) from the tool's own checks"""
    st = {c["id"]: c for c in d.get("checks", [])}
    ok = lambda *ids: all(st.get(i, {}).get("status") == "PASS" for i in ids)
    ev = lambda i: st.get(i, {}).get("evidence", "not checked")
    base = d["base"]
    have = lambda f: any(os.path.isfile(os.path.join(out_dir, k, f)) for k in ("submission", "results"))
    gds_sub, drc_sub = have(base + ".gds"), have(base + "_drc.txt")
    bl = (d.get("block_place") or {}).get("bbox_um") or [0, 0]
    dr = d.get("drc") or {}
    deck = d.get("deck") or {}
    yn = lambda b: "Yes" if b else "No"
    rows = [
        ("GDSII database provided?", yn(ok("format") and gds_sub), f"{base}.gds (GDSII header {ev('format')[-8:]})"),
        ("Silicon Number Block inserted in design?", yn(ok("blk_trans", "blk_xor")),
         f"cell {d['silicon_no']}_SN, lower-left ({bl[0]:g}, {bl[1]:g}) um, R0, "
         f"mag 1; identical to the received block (XOR 0)"),
        ("Grid size 0.005 um used for layout?", yn(ok("grid")),
         "0 off-grid points in the design; off-grid points only inside SCL-supplied cells (used unchanged)"),
        ("Top Cell Name is Silicon number?", yn(ok("top_name")), f"top cell {d['silicon_no']} (case-sensitive)"),
        ("Final Chip Origin at (0, 0)?", yn(ok("window")), ev("window")),
        ("Is DRC Report clean with latest released version?", yn(ok("drc")),
         f"0 rule violations in the design with {os.path.basename(deck.get('path', os.path.join(*PDK['deck'][0])))} v{deck.get('version')} "
         f"({deck.get('date')}); " + (f"{dr.get('logo_items')} items lie inside SCL's own frame logo cell; " if dr.get("logo_items") else "")
         + "confirm on the echiphub portal that this is the latest DRC file" if ok("drc") else ev("drc")),
        ("Final DRC run reports included?", yn(drc_sub), f"{base}_drc.txt in submission/"),
    ]
    return rows


def write_form_prefill(d, out_dir, gds, design_dir=None):
    """reports/tapeout_form_prefill.txt: the values of the echiphub Design Tapeout Submission Form, in the order of its
    sections. `d` = integration data (integration_report.json), `gds` = the GDSII file that will be uploaded."""
    sn, base = d["silicon_no"], d["base"]
    design_name = d.get("design_name") or base.split("_")[1]
    req = d.get("requisition") or {}
    n = d.get("die_mm")
    os_pretty = next((l.split("=", 1)[1].strip().strip('"') for l in open("/etc/os-release", encoding="utf-8", errors="replace")
                      if l.startswith("PRETTY_NAME")), "unknown")
    os_name, _, os_ver = os_pretty.partition(" ")
    wsl = " (on WSL2, Windows)" if "microsoft" in os.uname().release.lower() else ""
    orv = tool_version(["openroad", "-version"]) if shutil.which("openroad") else "not found"
    yv = tool_version(["yosys", "-V"]) if shutil.which("yosys") else "not found"
    klv = d["deck"]["klayout"].replace("KLayout", "").strip()
    bb = d.get("final_bbox_um") or [0, 0, 0, 0]
    blk = (d.get("block_place") or {}).get("bbox_um") or [0, 0, 0, 0]
    size = os.path.getsize(gds)
    md5 = md5_of(gds)
    um = lambda v: f"{v:g}"
    mm = lambda v: block_mm(v)
    row = lambda i, item, name, ver: f"  {i:<3}{item:<18}{name:<38}{ver}"
    rw = max(11, len(PDK["core"]) + 2)              # C1D: 11 (core_c1d / io_c1d)
    lrow = lambda i, item, ref, used, out: f"  {i:<3}{item:<23}{ref:<{rw}}{used:<6}{out}"
    pdk_root = d.get("pdk_root") or os.path.abspath(os.path.join(os.path.dirname(d["deck"]["path"]), *[".."] * 5))
    rel, rdate = pdk_release(pdk_root)
    use, outside = library_usage(d, pdk_root)
    core, io = PDK["core"], PDK["io"][0]
    io_used = sorted(n for k in PDK["io"] for n in use.get(k, []))
    out_txt = ("None" + (f" (own hard macros built from {core} cells: {', '.join(use['design_macros'])})"
                         if use.get("design_macros") else "")) if not outside else "check: " + ", ".join(outside)
    proj = load_project_info(out_dir, d.get("project_info_file"))
    tech = proj.get("technology_node") or PDK["node"]
    sdcf = sdc_frequency(design_dir or d.get("design_dir"))
    dm = re.search(r"_(\d{2})(\d{2})(\d{4})_v\d+$", base)
    sub_date = f"{dm.group(1)}-{dm.group(2)}-{dm.group(3)}" if dm else datetime.date.today().strftime("%d-%m-%Y")
    req_stem = os.path.splitext(os.path.basename(req["file"]))[0] if req.get("file") else None
    # Section 6: package (Procedure Annexure-I) and pin use (pad-frame log)
    design_dir = design_dir or d.get("design_dir") or os.path.dirname(os.path.abspath(out_dir))
    pads = pad_map(design_dir)
    pk = PACKAGES.get(n)
    pkg_text = (f"{pk[1]} Chip-on-Board (CoB) package for the {n} mm x {n} mm die (Procedure Annexure-I: {pk[0]} die pads, "
                f"die attach area {pk[2]}, approx. package size {pk[3]}); bonding one-to-one as in SCL's fixed bonding "
                f"diagram; standard SCL pad frame frame{n}mmx{n}mm." if pk else "package: see Procedure Annexure-I.")
    pin_table = []
    if pads:
        cnt = collections.Counter(r[3] for r in pads)
        ins = [r for r in pads if r[4].endswith("(input)")]
        outs = [r for r in pads if r[4].endswith("(output)")]
        nc = [r for r in pads if r[4] == "not connected"]
        cells_of = lambda rs: "/".join(sorted({r[3] for r in rs})) or "-"
        pkg_text += (f" Pad use: {cnt.get('PVDD01', 0)} x VDD 5 V (PVDD01), {cnt.get('PVSS01', 0)} x VSS (PVSS01), "
                     f"{len(ins)} inputs ({cells_of(ins)}): " + ", ".join(f"{r[4].split(' ')[0]} {r[2]}" for r in ins) +
                     f"; {len(outs)} outputs ({cells_of(outs)}): " + ", ".join(f"{r[4].split(' ')[0]} {r[2]}" for r in outs) +
                     f"; {len(nc)} signal pads not connected ({', '.join(r[2] for r in nc)}).")
        pin_table = ["  Pad positions (counter-clockwise from the lower-left corner, as in the SCL frame drawing; the DIP pin",
                     "  numbers follow SCL's bonding diagram for this die size, provided on the echiphub portal):",
                     f"  {'pos':<5}{'side':<6}{'pad':<8}{'cell':<9}use"]
        pin_table += [f"  {i:<5}{sd:<6}{pad:<8}{cell:<9}{u}" for i, sd, pad, cell, u in pads]
    else:
        plog = input_file(design_dir or d.get("design_dir"), "padframe_log")
        why = (f"{plog} is missing" if not plog or not os.path.isfile(plog)
               else f"{os.path.basename(plog)}: no pad table in a known format (see Sample files)")
        pin_table = [f"  (pin use not found: {why} - fill in the pin details by hand)"]
    pf = [f"Design Tapeout Submission Form - values for {sn} (generated by silicon_token_gds.py {TOOL_VERSION} on "
          f"{datetime.datetime.now():%d-%m-%Y %H:%M}; check each value before entering it)",
          "=" * 100,
          "Section 1 of 9 - Personal (from the Silicon No. requisition form)",
          f"  Focal person name              : {req.get('focal_name') or '-'}",
          f"  Designation                    : {req.get('designation') or '-'}",
          f"  Institute/Organization/Startup : {req.get('org_type') or '-'}",
          f"  E-mail ID                      : {req.get('email') or '-'}",
          f"  Contact number                 : {req.get('contact') or '-'}",
          f"  Requisition No.                : {req.get('requisition_no') or '-'}",
          "",
          "Section 2 of 9 - Project information",
          f"  Silicon number                 : {sn} - {req.get('design_title') or design_name} - {tech.replace('SCL ', '')}",
          f"  Submission date                : {sub_date}",
          f"  Design name                    : {req.get('design_title') or design_name}",
          f"  Technology node                : {tech}",
          f"  ASIC type                      : {proj.get('asic_type') or req.get('design_type') or 'Digital'}",
          "  Introduction                   :",
          *[f"    {l}" for para in (proj.get("introduction") or "(write it in step14_tapeout/project_info.json)").split("\n")
            for l in (textwrap.wrap(para, 100) or [""])],
          f"  Frequency                      : {proj.get('frequency') or '-'}" + (f"   (design SDC: {sdcf})" if sdcf else ""),
          f"  Device application             : {proj.get('device_application') or '-'}",
          "  Workflow                       :",
          *[f"    {i}. {w}" for i, w in enumerate(proj.get("workflow") or [], 1)],
          f"  (file-name design name: {design_name})",
          "",
          "Section 3 of 9 - Physical design (layout) information",
          row("#", "Item", "Name", "Version"),
          row("1", "Operating System", f"{os_name}{wsl}", os_ver),
          row("2", "Layout Tool", "OpenROAD", orv),
          row("3", "DRC Tool", "KLayout", klv),
          row("4", "DRC Rule file", f"{os.path.basename(d['deck']['path'])} ({PDK['deck_desc']})", f"{d['deck']['version']} ({d['deck']['date']})"),
          f"  (not asked on the form: synthesis {yv})",
          "",
          "Section 4 of 9 - Die information",
          "  Die coordinates (um)",
          f"    Die width (mm)               : {um((bb[2] - bb[0]) / 1000)}",
          f"    Die height (mm)              : {um((bb[3] - bb[1]) / 1000)}",
          f"    X min                        : {um(bb[0])}",
          f"    Y min                        : {um(bb[1])}",
          f"    X max                        : {um(bb[2])}",
          f"    Y max                        : {um(bb[3])}",
          f"    Die size                     : {um((bb[2] - bb[0]) / 1000)} mm x {um((bb[3] - bb[1]) / 1000)} mm",
          "  Coordinates of silicon number block, bottom left (mm - the unit the echiphub form asks for)",
          f"    X (mm)                       : {mm(blk[0])}    ({um(blk[0])} um)",
          f"    Y (mm)                       : {mm(blk[1])}    ({um(blk[1])} um)",
          f"    (block box {mm(blk[0])},{mm(blk[1])} - {mm(blk[2])},{mm(blk[3])} mm = {um(blk[0])},{um(blk[1])} - "
          f"{um(blk[2])},{um(blk[3])} um, cell {sn}_SN, R0, mag 1)",
          "  GDSII file",
          f"    GDSII file (choose file)     : {os.path.join(out_dir, 'submission', base + '.gds')}",
          f"    GDSII file name              : {base}.gds",
          f"    GDSII file size in bytes     : {size}",
          f"    GDSII MD5 checksum value     : {md5}",
          "",
          "Section 5 of 9 - SCL PDK dataset information",
          f"  SCL PDK name with version      : {rel}" + (f" ({PDK['release_desc']}, release {rdate})" if rdate else
                                                         f" ({PDK['release_desc']})" if PDK["kind"] != "c1d" else ""),
          lrow("#", "PDK Item", "Reference", "Used", "Outside library name and origin"),
          lrow("1", "Standard cell library", core, "Yes" if use.get(core) else "No", out_txt),
          lrow("2", "IO library", io, "Yes" if io_used else "No", out_txt),
          f"  (cells used: {core} {len(use.get(core, []))} - {', '.join(use.get(core, []))}; "
          f"{'/'.join(PDK['io'])} {len(io_used)} - {', '.join(io_used)}; "
          f"pad frame {', '.join(use.get('frame', [])) or '-'} from {PDK['frame_from']}; all geometry-identical to the PDK GDS)",
          "",
          "Section 6 of 9 - COB package type and pin details",
          "  Package type and pin details (text for the form):",
          *[f"    {l}" for l in textwrap.wrap(pkg_text, 110)],
          "",
          *pin_table,
          "",
          "Section 7 of 9 - Deliverables from SCL",
          *[f"  [{'x' if d.get('deliverable') == k else ' '}] {v}" for k, v in DELIVERABLES.items()],
          ("  -> chosen: " + DELIVERABLES[d["deliverable"]]) if d.get("deliverable") else
          "  -> not chosen yet (--deliverable 20+20 | 40-dies | 40-packages). Usual choice: 20 dies and 20 COB packages "
          "(packaged chips for board tests, bare dies as reserve); 40 COB / packages if no probe station or bonder.",
          "",
          "Section 8 of 9 - Final dataset transfer to NIELIT",
          "  echiphub 'Submit Final Design' - upload these four files (all mandatory):",
          f"  1. Completed Final GDSII File            : submission/{base}.gds  ({size} bytes, md5 {md5})",
          f"  2. Signed Design Tapeout Submission Form : submission/Tapeout_Submission_{sn}_signed.pdf  (the form "
          f"generated by echiphub after section 9, signed; .docx in supporting/)",
          f"  3. DRC Report                            : submission/{base}_drc.txt",
          f"  4. GDS MD5 Checksum Report               : submission/{base}_md5.txt",
          "  Supporting copies (not uploaded), submission/supporting/:",
          f"     {base}_tapeout_form.pdf (all values of sections 1-9, signed)",
          f"     {req_stem}_signed.pdf / .docx (Silicon No. requisition form with the focal signature)" if req_stem else None,
          "",
          "Section 9 of 9 - Tape-out checklist (answers from the tool's checks)",
          *[f"  {q:<52}{a:<5}{e}" for q, a, e in form_checklist(d, out_dir)],
          ""]
    path = os.path.join(out_dir, "reports", "tapeout_form_prefill.txt")
    open(path, "w").write("\n".join(l for l in pf if l is not None) + "\n")
    return path, size, md5


def tex(v):
    """LaTeX-escape a value; long file names may break after '_'"""
    m = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_\allowbreak{}",
         "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}", "µ": r"\textmu{}"}
    return "".join(m.get(c, c) for c in str(v if v is not None else "-"))


def find_signature(a_sig, design_dir):
    if a_sig:
        return os.path.abspath(a_sig)
    for folder in (design_dir, TOOL_DIR):
        for ext in ("jpeg", "jpg", "png"):
            p = os.path.join(folder or "", "signature." + ext)
            if folder and os.path.isfile(p):
                return p
    return None


def write_signed_form(d, out_dir, gds, design_dir, signature):
    """submission/<base>_tapeout_form.pdf: the Design Tapeout Submission Form with every value of this tapeout
    and the focal person's signature (LaTeX -> PDF). Returns (pdf path or None, message)."""
    if not shutil.which("pdflatex"):
        return None, "pdflatex not found (sudo apt install texlive-latex-recommended)"
    if not signature or not os.path.isfile(signature):
        return None, "no signature image (--signature <file>, or signature.jpeg in the design or tool folder)"
    sn, base = d["silicon_no"], d["base"]
    build = os.path.join(out_dir, "reports", "form_build")
    os.makedirs(build, exist_ok=True)
    req = d.get("requisition") or {}
    logos = {}
    if req.get("file") and os.path.isfile(req["file"]):          # SCL + NIELIT logos of the requisition form
        z = zipfile.ZipFile(req["file"])
        media = sorted(n for n in z.namelist() if re.match(r"word/media/image\d+\.(png|jpe?g)$", n))
        for key, name in zip(("scl", "nielit"), media):
            ext = os.path.splitext(name)[1]
            open(os.path.join(build, key + ext), "wb").write(z.read(name))
            logos[key] = key + ext
    sig_ext = os.path.splitext(signature)[1].lower()
    shutil.copy2(signature, os.path.join(build, "signature" + sig_ext))
    n = d.get("die_mm")
    pk = PACKAGES.get(n)
    bb = d.get("final_bbox_um") or [0, 0, 0, 0]
    blk = (d.get("block_place") or {}).get("bbox_um") or [0, 0, 0, 0]
    size, md5 = os.path.getsize(gds), md5_of(gds)
    pdk_root = d.get("pdk_root") or os.path.abspath(os.path.join(os.path.dirname(d["deck"]["path"]), *[".."] * 5))
    rel, rdate = pdk_release(pdk_root)
    use, outside = library_usage(d, pdk_root)
    pads = pad_map(design_dir) or []
    os_pretty = next((l.split("=", 1)[1].strip().strip('"') for l in open("/etc/os-release", encoding="utf-8", errors="replace")
                      if l.startswith("PRETTY_NAME")), "unknown")
    os_name, _, os_ver = os_pretty.partition(" ")
    wsl = " (on WSL2, Windows)" if "microsoft" in os.uname().release.lower() else ""
    orv = tool_version(["openroad", "-version"]) if shutil.which("openroad") else "not found"
    klv = d["deck"]["klayout"].replace("KLayout", "").strip()
    g = lambda v: f"{v:g}"
    today = datetime.date.today().strftime("%d-%m-%Y")
    deliv = d.get("deliverable")
    proj = load_project_info(out_dir, d.get("project_info_file"))
    tech = proj.get("technology_node") or PDK["node"]
    dm = re.search(r"_(\d{2})(\d{2})(\d{4})_v\d+$", base)
    sub_date = f"{dm.group(1)}-{dm.group(2)}-{dm.group(3)}" if dm else today
    rows = lambda pairs: "\n".join(f"{tex(k)} & {tex(v)} \\\\ \\hline" for k, v in pairs)

    L = [r"\documentclass[10pt,a4paper]{article}",
         r"\usepackage[a4paper,left=16mm,right=16mm,top=12mm,bottom=16mm]{geometry}",
         r"\usepackage[T1]{fontenc}\usepackage{helvet}\renewcommand{\familydefault}{\sfdefault}",
         r"\usepackage{graphicx,tabularx,longtable,array,amssymb,xcolor,fancyhdr,lastpage,needspace}",
         r"\setlength{\parindent}{0pt}\renewcommand{\arraystretch}{1.25}",
         r"\newcolumntype{Y}{>{\raggedright\arraybackslash}X}",
         r"\pagestyle{fancy}\fancyhf{}\renewcommand{\headrulewidth}{0pt}",
         rf"\fancyfoot[L]{{\scriptsize Design Tapeout Submission Form -- {tex(sn)} -- {tex(base)}.gds}}",
         r"\fancyfoot[R]{\scriptsize Page \thepage\ of \pageref{LastPage}}",
         r"\newcommand{\sect}[1]{\par\needspace{8\baselineskip}\medskip{\large\bfseries #1}\par\smallskip}",
         r"\begin{document}",
         r"\begin{tabularx}{\textwidth}{@{}l>{\centering\arraybackslash}Xr@{}}",
         (rf"\includegraphics[height=15mm]{{{logos['scl']}}}" if "scl" in logos else "") + " & " +
         r"{\Large\bfseries DESIGN TAPEOUT SUBMISSION FORM}\newline (For SCL OPEN SOURCE " + PDK["node_tex"] + " Design)"
         + " & " + (rf"\includegraphics[height=15mm]{{{logos['nielit']}}}" if "nielit" in logos else "") + r" \\",
         r"\end{tabularx}",
         r"\medskip\hrule\medskip",
         rf"\textbf{{Silicon No.:}} {tex(sn)} \hfill \textbf{{Requisition No.:}} {tex(req.get('requisition_no'))}"
         rf" \hfill \textbf{{Date:}} {today}",
         r"\sect{Section 1 of 9 -- Personal}",
         r"\begin{tabularx}{\textwidth}{|>{\bfseries}p{58mm}|Y|}\hline",
         rows([("Focal person name", req.get("focal_name")), ("Designation", req.get("designation")),
               ("Institute / Organization / Startup / Individual", req.get("org_type")),
               ("E-mail ID", req.get("email")), ("Contact number", req.get("contact"))]),
         r"\end{tabularx}",
         r"\sect{Section 2 of 9 -- Project information}",
         r"\begin{tabularx}{\textwidth}{|>{\bfseries}p{58mm}|Y|}\hline",
         rows([("Silicon number", f"{sn} -- {req.get('design_title') or d.get('design_name')} -- "
                                  f"{tech.replace('SCL ', '')}"),
               ("Submission date", sub_date),
               ("Design name", req.get("design_title") or d.get("design_name")),
               ("Technology node", tech), ("ASIC type", proj.get("asic_type") or req.get("design_type") or "Digital"),
               ("Frequency", proj.get("frequency")), ("Device application", proj.get("device_application"))]),
         r"\multicolumn{2}{|p{\dimexpr\textwidth-2\tabcolsep-2\arrayrulewidth\relax}|}{\textbf{Introduction}\newline "
         + r"\newline ".join(tex(x) for x in (proj.get("introduction") or "-").split("\n")) + r"} \\ \hline",
         r"\multicolumn{2}{|p{\dimexpr\textwidth-2\tabcolsep-2\arrayrulewidth\relax}|}{\textbf{Workflow}\newline "
         + r"\newline ".join(f"{i}. {tex(w)}" for i, w in enumerate(proj.get("workflow") or ["-"], 1)) + r"} \\ \hline",
         r"\end{tabularx}",
         r"\sect{Section 3 of 9 -- Physical design (layout) information}",
         r"\begin{tabularx}{\textwidth}{|c|l|Y|l|}\hline \textbf{\#} & \textbf{Item} & \textbf{Name} & \textbf{Version} \\ \hline",
         "\n".join(f"{i} & {tex(a)} & {tex(b)} & {tex(c)} \\\\ \\hline" for i, a, b, c in (
             (1, "Operating System", os_name + wsl, os_ver), (2, "Layout Tool", "OpenROAD", orv),
             (3, "DRC Tool", "KLayout", klv),
             (4, "DRC Rule file", f"{os.path.basename(d['deck']['path'])} ({PDK['deck_desc']})", f"{d['deck']['version']} ({d['deck']['date']})"))),
         r"\end{tabularx}",
         r"\sect{Section 4 of 9 -- Die information}",
         r"\begin{tabularx}{\textwidth}{|>{\bfseries}p{58mm}|Y|}\hline",
         rows([("Die width (mm)", g((bb[2] - bb[0]) / 1000)), ("Die height (mm)", g((bb[3] - bb[1]) / 1000)),
               ("X min / Y min (µm)", f"{g(bb[0])} / {g(bb[1])}"), ("X max / Y max (µm)", f"{g(bb[2])} / {g(bb[3])}"),
               ("Die size", f"{g((bb[2] - bb[0]) / 1000)} mm × {g((bb[3] - bb[1]) / 1000)} mm"),
               ("Silicon No. block, bottom left (mm)", f"X = {block_mm(blk[0])},  Y = {block_mm(blk[1])}   "
                                                        f"(= {g(blk[0])} / {g(blk[1])} µm)"),
               ("GDSII file name", f"{base}.gds"), ("GDSII file size (bytes)", size),
               ("GDSII MD5 checksum", md5)]).replace("×", r"$\times$"),
         r"\end{tabularx}",
         r"\sect{Section 5 of 9 -- SCL PDK dataset information}",
         rf"\textbf{{SCL PDK name with version:}} {tex(rel)}" + (f" (release {rdate})" if rdate else "") + r"\par\smallskip",
         r"\begin{tabularx}{\textwidth}{|c|l|l|c|Y|}\hline \textbf{\#} & \textbf{PDK Item} & \textbf{Reference} & "
         r"\textbf{Used} & \textbf{Outside library name and origin} \\ \hline",
         f"1 & Standard cell library & {tex(PDK['core']).replace(chr(92) + 'allowbreak{}', '')} & "
         f"{'Yes' if use.get(PDK['core']) else 'No'} & "
         f"{tex('None' if not outside else ', '.join(outside))} \\\\ \\hline",
         f"2 & IO library & {tex(PDK['io'][0]).replace(chr(92) + 'allowbreak{}', '')} & "
         f"{'Yes' if any(use.get(k) for k in PDK['io']) else 'No'} & "
         f"{tex('None' if not outside else ', '.join(outside))} \\\\ \\hline",
         r"\end{tabularx}",
         r"\sect{Section 6 of 9 -- COB package type and pin details}",
         tex(f"{pk[1]} Chip-on-Board (CoB) package for the {n} mm × {n} mm die ({pk[0]} die pads, die attach area "
             f"{pk[2]}, approx. package size {pk[3]}); bonding one-to-one as in SCL's fixed bonding diagram; standard "
             f"SCL pad frame frame{n}mmx{n}mm. Supply 5 V.").replace("×", r"$\times$") if pk else "",
         r"\par\smallskip",
    ]
    if pads:
        cnt = collections.Counter(r[3] for r in pads)
        L += [tex(f"Pad use: {cnt.get('PVDD01', 0)} × VDD (PVDD01), {cnt.get('PVSS01', 0)} × VSS (PVSS01), "
                  f"{sum(1 for r in pads if r[4].endswith('(input)'))} inputs (IPAD00), "
                  f"{sum(1 for r in pads if r[4].endswith('(output)'))} outputs (AIPAD00), "
                  f"{sum(1 for r in pads if r[4] == 'not connected')} signal pads not connected. Pad positions "
                  f"counter-clockwise from the lower-left corner as in the SCL frame drawing; DIP pin numbers as in "
                  f"SCL's bonding diagram.").replace("×", r"$\times$"),
              r"\par\smallskip{\small",
              r"\begin{longtable}{|r|c|l|l|l||r|c|l|l|l|}\hline",
              r"\textbf{Pos} & \textbf{Side} & \textbf{Pad} & \textbf{Cell} & \textbf{Use} & "
              r"\textbf{Pos} & \textbf{Side} & \textbf{Pad} & \textbf{Cell} & \textbf{Use} \\ \hline \endhead"]
        half = (len(pads) + 1) // 2
        for i in range(half):
            left = pads[i]
            right = pads[i + half] if i + half < len(pads) else ("", "", "", "", "")
            L.append(" & ".join(tex(x) for x in left) + " & " + " & ".join(tex(x) for x in right) + r" \\ \hline")
        L += [r"\end{longtable}}"]
    box = lambda k: r"$\boxtimes$" if deliv == k else r"$\square$"
    L += [r"\sect{Section 7 of 9 -- Deliverables from SCL}",
          "  ".join(f"{box(k)} {tex(v)}\\quad" for k, v in DELIVERABLES.items()),
          r"\par" + ("" if deliv else r"\textcolor{red}{(not selected)}"),
          r"\sect{Section 8 of 9 -- Final dataset transfer to NIELIT}",
          r"\begin{tabularx}{\textwidth}{|>{\bfseries}p{48mm}|Y|}\hline",
          rows([("GDSII", f"{base}.gds ({size} bytes)"), ("DRC reports", f"{base}_drc.txt"),
                ("Tape-out submission form", f"{base}_tapeout_form.pdf (this form, signed)"),
                ("GDS MD5 checksum report", f"{base}_md5.txt (md5 {md5})")]
               + ([("Signed form", os.path.splitext(os.path.basename(req["file"]))[0] + "_signed.pdf "
                    "(Silicon No. requisition form with the focal signature)")] if req.get("file") else [])),
          r"\end{tabularx}",
          r"\sect{Section 9 of 9 -- Tape-out checklist}",
          r"\begin{tabularx}{\textwidth}{|>{\raggedright\arraybackslash}p{62mm}|c|Y|}\hline \textbf{Device-related information} & \textbf{Yes / No} & "
          r"\textbf{Evidence} \\ \hline",
          "\n".join(f"{tex(q).replace('0.005 um', '0.005 µm').replace('µ', chr(92) + 'textmu{}')} & \\textbf{{{a}}} & "
                     f"{{\\small {tex(e)}}} \\\\ \\hline"
                     for q, a, e in form_checklist(d, out_dir)),
          r"\end{tabularx}",
          r"\vspace{8mm}",
          r"\begin{tabularx}{\textwidth}{@{}X r@{}}",
          rf"Date: {today} & \includegraphics[height=17mm]{{signature{sig_ext}}} \\",
          rf" & \textbf{{{tex(req.get('focal_name') or '')}}} \\",
          rf" & {tex(req.get('designation') or '')} \\",
          r" & (Signature of the focal person) \\",
          r"\end{tabularx}",
          r"\end{document}"]
    texf = os.path.join(build, "tapeout_form.tex")
    open(texf, "w", encoding="utf-8").write("\n".join(l for l in L if l is not None) + "\n")
    for _ in range(2):                                   # twice: page x of y
        r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "tapeout_form.tex"],
                           cwd=build, capture_output=True, text=True, encoding="utf-8", errors="replace")
    pdf = os.path.join(build, "tapeout_form.pdf")
    if r.returncode != 0 or not os.path.isfile(pdf):
        return None, f"pdflatex failed, see {os.path.join(build, 'tapeout_form.log')}"
    out = os.path.join(out_dir, "results", base + "_tapeout_form.pdf")
    shutil.copy2(pdf, out)
    sub = os.path.join(out_dir, "submission")
    if os.path.isdir(sub) and os.path.isfile(os.path.join(sub, base + ".gds")):
        shutil.copy2(pdf, os.path.join(sub, base + "_tapeout_form.pdf"))
    return out, "ok" + ("" if deliv else " (section 7 deliverable not selected yet: --deliverable)")


def docx_to_pdf(docx, pdf):
    """DOCX -> PDF with LibreOffice, or with Microsoft Word through PowerShell under WSL. Returns pdf or None."""
    if shutil.which("soffice"):
        r = subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", os.path.dirname(pdf), docx],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        made = os.path.splitext(os.path.join(os.path.dirname(pdf), os.path.basename(docx)))[0] + ".pdf"
        if os.path.isfile(made) and made != pdf:
            shutil.move(made, pdf)
        return pdf if os.path.isfile(pdf) else None
    if "microsoft" in os.uname().release.lower() and shutil.which("powershell.exe") and shutil.which("wslpath"):
        wt = subprocess.run(["powershell.exe", "-NoProfile", "-Command", "[System.IO.Path]::GetTempPath()"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()
        tmp = os.path.join(subprocess.run(["wslpath", "-u", wt], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip(),
                           f"stg_docx_{os.getpid()}")
        os.makedirs(tmp, exist_ok=True)
        shutil.copy2(docx, os.path.join(tmp, "in.docx"))
        win = subprocess.run(["wslpath", "-w", tmp], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()
        ps = (f"$w=New-Object -ComObject Word.Application; $w.Visible=$false; "
              f"$d=$w.Documents.Open('{win}\\in.docx',$false,$true); $d.SaveAs2('{win}\\out.pdf',17); "
              f"$d.Close($false); $w.Quit()")
        subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        out = os.path.join(tmp, "out.pdf")
        ok = os.path.isfile(out)
        if ok:
            shutil.copyfile(out, pdf)
            os.chmod(pdf, 0o644)
        shutil.rmtree(tmp, ignore_errors=True)
        return pdf if ok else None
    return None


def safe_doc(fn, *args):
    """Build a PDF document (signed form, tapeout report); an error there is reported, it never stops the run."""
    try:
        return fn(*args)
    except Exception as e:                      # noqa: BLE001 - report every failure as a message
        return None, f"not made: {type(e).__name__}: {e}"


def safe_sign(fn, *args):
    """Run a form-signing function; an error there is reported, it never stops the tapeout package."""
    try:
        return fn(*args)
    except Exception as e:                      # noqa: BLE001 - report every failure as a message
        return None, None, f"not signed: {type(e).__name__}: {e}"


def sign_requisition(req, signature, out_dir, height_cm=1.4):
    """Signed copy of the Silicon No. requisition form: the signature image replaces the 'Focal Signature' picture
    placeholder (a 1x1 image in the NIELIT template), sized to height_cm and placed right after the text
    'Focal Signature:' on its line. The original .docx is not changed. Writes submission/<name>_signed.docx and .pdf.
    Returns (docx, pdf, message)."""
    from io import BytesIO
    try:
        from PIL import Image
    except ImportError:
        return None, None, "python3 module PIL missing (sudo apt install python3-pil) - not signed"
    z = zipfile.ZipFile(req)
    xml = z.read("word/document.xml").decode("utf-8")
    rels = z.read("word/_rels/document.xml.rels").decode("utf-8")
    m = None
    for dm in re.finditer(r"<w:drawing>.*?</w:drawing>", xml, re.S):
        if re.search(r'<wp:docPr[^>]*(name|descr)="[^"]*signature', dm.group(0), re.I):
            m = dm
            break
    if not m:
        return None, None, "no 'Focal Signature' picture placeholder in the requisition form"
    drw = m.group(0)
    rid = re.search(r'r:embed="([^"]+)"', drw).group(1)
    target = re.search(rf'Id="{rid}"[^>]*Target="([^"]+)"', rels) or re.search(rf'Target="([^"]+)"[^>]*Id="{rid}"', rels)
    media = "word/" + target.group(1).lstrip("/").replace("word/", "")
    with Image.open(signature) as im:
        w, h = im.size
        buf = BytesIO()
        fmt = "PNG" if media.lower().endswith(".png") else "JPEG"
        im.convert("RGBA" if fmt == "PNG" else "RGB").save(buf, fmt, quality=95)
    cy = int(height_cm * 360000)
    cx = int(cy * w / h)
    new = re.sub(r'<wp:extent cx="\d+" cy="\d+"/>', f'<wp:extent cx="{cx}" cy="{cy}"/>', drw)
    new = re.sub(r'<a:ext cx="\d+" cy="\d+"/>', f'<a:ext cx="{cx}" cy="{cy}"/>', new)
    new = re.sub(r'<wp:positionH relativeFrom="\w+"><wp:posOffset>-?\d+</wp:posOffset></wp:positionH>',
                 '<wp:positionH relativeFrom="character"><wp:posOffset>72000</wp:posOffset></wp:positionH>', new)
    new = re.sub(r'<wp:positionV relativeFrom="\w+"><wp:posOffset>-?\d+</wp:posOffset></wp:positionV>',
                 f'<wp:positionV relativeFrom="line"><wp:posOffset>{-(cy - 216000)}</wp:posOffset></wp:positionV>', new)
    xml = xml[:m.start()] + new + xml[m.end():]
    stem = os.path.splitext(os.path.basename(req))[0] + "_signed"
    sub = os.path.join(out_dir, "submission")
    os.makedirs(sub, exist_ok=True)
    docx = os.path.join(sub, stem + ".docx")
    with zipfile.ZipFile(docx, "w", zipfile.ZIP_DEFLATED) as zo:
        for it in z.infolist():
            if it.filename.endswith("/"):
                continue
            data = z.read(it.filename)
            if it.filename == "word/document.xml":
                data = xml.encode("utf-8")
            elif it.filename == media:
                data = buf.getvalue()
            zo.writestr(it, data)
    pdf = docx_to_pdf(docx, os.path.join(sub, stem + ".pdf"))
    return docx, pdf, "ok" if pdf else "docx written; no PDF converter (LibreOffice or Word under WSL) found"


def sign_tapeout_submission(src, signature, out_dir, d, height_cm=1.6):
    """Signed copy of the Tape-Out Submission Form generated by echiphub (Tapeout_Submission_<SN>.docx). The
    portal form has no signature field, so a signature block (image, name, designation, organisation, date) is
    added after the last paragraph; the 'X min:' / 'Y min:' fields that the portal leaves empty for 0 are filled
    with the die origin. The downloaded original is not changed. Writes submission/<name>_signed.docx and .pdf.
    Returns (docx, pdf, message)."""
    from io import BytesIO
    from xml.sax.saxutils import escape
    try:
        from PIL import Image
    except ImportError:
        return None, None, "python3 module PIL missing (sudo apt install python3-pil) - not signed"
    z = zipfile.ZipFile(src)
    xml = z.read("word/document.xml").decode("utf-8")
    rels = z.read("word/_rels/document.xml.rels").decode("utf-8")
    ctypes = z.read("[Content_Types].xml").decode("utf-8")
    text = lambda frag: re.sub(r"<[^>]+>", "", frag)
    notes = []
    # 1. empty X min / Y min (the portal drops the value 0)
    bb = d.get("final_bbox_um") or [0, 0]
    for key, val in (("X min:", bb[0]), ("Y min:", bb[1])):
        m = re.search(r'(<w:t(?: [^>]*)?>)(' + re.escape(key) + r')\s*(</w:t>)', xml)
        if m:
            after = text(xml[m.end():m.end() + 400])
            if not re.match(r"\s*-?\d", after):
                xml = xml[:m.start()] + m.group(1).replace("<w:t>", '<w:t xml:space="preserve">') + \
                    f"{key} {val:g}" + m.group(3) + xml[m.end():]
                notes.append(f"{key} {val:g} filled")
    # 2. signature image as a new media part
    with Image.open(signature) as im:
        w, h = im.size
        buf = BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=95)
    media = "media/focal_signature.jpeg"
    rid = "rIdFocalSig1"
    rels = rels.replace("</Relationships>", f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/'
                        f'officeDocument/2006/relationships/image" Target="{media}"/></Relationships>')
    if 'Extension="jpeg"' not in ctypes:
        ctypes = ctypes.replace("<Default ", '<Default Extension="jpeg" ContentType="image/jpeg"/><Default ', 1)
    cy = int(height_cm * 360000)
    cx = int(cy * w / h)
    did = max([int(x) for x in re.findall(r'<wp:docPr id="(\d+)"', xml)] + [100]) + 1
    font = '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/><w:sz w:val="24"/>'
    jc_right = '<w:jc w:val="right"/>'

    def para(inner, right=True, before=0):
        return (f'<w:p><w:pPr><w:spacing w:before="{before}" w:after="0"/>{jc_right if right else ""}'
                f'<w:rPr>{font}</w:rPr></w:pPr>{inner}</w:p>')
    run = lambda t, bold=False: f'<w:r><w:rPr>{font}{"<w:b/>" if bold else ""}</w:rPr><w:t xml:space="preserve">{escape(t)}</w:t></w:r>'
    pic = (f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
           f'<wp:docPr id="{did}" name="Focal Signature" descr="focal signature"/>'
           '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
           '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
           '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
           f'<pic:nvPicPr><pic:cNvPr id="{did}" name="focal_signature.jpeg"/><pic:cNvPicPr/></pic:nvPicPr>'
           f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
           f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
           '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
           '</wp:inline></w:drawing></w:r>')
    req = d.get("requisition") or {}
    form_text = text(xml)
    org = (re.search(r"NAME OF ORGANIZATION[^:]*:\s*([^\n]+?)\s*(?:DESIGNATION|$)", form_text) or [None, ""])[1]
    name = req.get("focal_name") or (re.search(r"FOCAL NAME\s*:\s*(.+?)\s{2,}", form_text) or [None, ""])[1]
    desig = req.get("designation") or ""
    today = datetime.date.today().strftime("%d-%m-%Y")
    block = (para("", before=720) + para(pic, before=240) +
             para(run(name, bold=True)) + para(run(desig + (f", {org.strip()}" if org.strip() else ""))) +
             para(run("(Signature of the Focal Person)")) + para(run(f"Date: {today}"), right=False, before=240))
    pos = xml.rfind("<w:sectPr")
    if pos < 0 or pos < xml.rfind("</w:p>"):
        pos = xml.rfind("</w:body>")
    xml = xml[:pos] + block + xml[pos:]
    if 'xmlns:wp="' not in xml[:3000] or 'xmlns:r="' not in xml[:3000]:
        return None, None, "document.xml lacks the wp/r namespaces - not signed"
    stem = os.path.splitext(os.path.basename(src))[0] + "_signed"
    sub = os.path.join(out_dir, "submission")
    os.makedirs(sub, exist_ok=True)
    docx = os.path.join(sub, stem + ".docx")
    with zipfile.ZipFile(docx, "w", zipfile.ZIP_DEFLATED) as zo:
        for it in z.infolist():
            if it.filename.endswith("/"):
                continue
            data = z.read(it.filename)
            if it.filename == "word/document.xml":
                data = xml.encode("utf-8")
            elif it.filename == "word/_rels/document.xml.rels":
                data = rels.encode("utf-8")
            elif it.filename == "[Content_Types].xml":
                data = ctypes.encode("utf-8")
            zo.writestr(it, data)
        zo.writestr("word/" + media, buf.getvalue())
    pdf = docx_to_pdf(docx, os.path.join(sub, stem + ".pdf"))
    return docx, pdf, ("ok" if pdf else "docx written; no PDF converter found") + (f"; {', '.join(notes)}" if notes else "")


def find_tapeout_docx(design_dir, sn, given=None):
    given = given or INPUTS.get("tapeout_docx")
    if given:
        return os.path.abspath(given) if os.path.isfile(given) else None
    p = os.path.join(design_dir or "", f"Tapeout_Submission_{sn}.docx")
    return p if os.path.isfile(p) else None


def arrange_submission(out_dir, base):
    """submission/ = the four portal upload files; everything else signed goes to submission/supporting/"""
    sub = os.path.join(out_dir, "submission")
    sup = os.path.join(sub, "supporting")
    if not os.path.isdir(sub):
        return [], []
    os.makedirs(sup, exist_ok=True)
    keep = {base + ".gds", base + "_drc.txt", base + "_md5.txt"}
    tsf = sorted(f for f in os.listdir(sub) if re.match(r"Tapeout_Submission_.*_signed\.pdf$", f))
    keep |= set(tsf[-1:])
    for f in os.listdir(sub):
        if os.path.isfile(os.path.join(sub, f)) and f not in keep:
            shutil.move(os.path.join(sub, f), os.path.join(sup, f))
    if not os.listdir(sup):
        os.rmdir(sup)
    return sorted(f for f in os.listdir(sub) if os.path.isfile(os.path.join(sub, f))), \
        (sorted(os.listdir(sup)) if os.path.isdir(sup) else [])


# ------------------------------------------------------------------------------------------------- process
# The tapeout process end to end (Procedure document + echiphub portal):
#   0 dependencies  1 flow signed off  2 Silicon No. issued  3 final GDS with block  4 DRC  5 MD5
#   6 form values (sections 1-9)  7 echiphub form filled + Tapeout_Submission_<SN>.docx downloaded
#   8 signed form  9 final delivery package (4 uploads)
STAGES = ["Dependencies", "Design flow signed off", "Silicon No. issued", "Final GDS with Silicon No. block",
          "DRC with the SCL deck", "MD5 checksum", "Tapeout form values (sections 1-9)",
          "echiphub tapeout form filled and downloaded", "Signed Design Tapeout Submission Form",
          "Final delivery package (Submit Final Design)"]


def read_form_docx(path):
    """values of the echiphub Tape-Out Submission Form (.docx) used for the cross-check with the package"""
    xml = zipfile.ZipFile(path).read("word/document.xml").decode("utf-8", "ignore")
    paras = [re.sub(r"<[^>]+>", "", p) for p in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S)]
    text = "\n".join(paras)

    def get(rx):
        m = re.search(rx, text, re.I)
        return m.groups() if m and len(m.groups()) > 1 else (m.group(1).strip() if m else None)
    return dict(file=os.path.abspath(path), silicon_no=get(r"SILICON NO\.\s*:\s*(OS\d{4})"),
                gds_name=get(r"GDSII File Name\s*:?\s*(\S+\.gds)"),
                gds_size=get(r"GDSII File Size in bytes\s*:?\s*(\d+)"),
                gds_md5=get(r"MD5 Checksum value\s*:?\s*([0-9a-fA-F]{32})"),
                block_xy=get(r"Silicon number \(bottom left\)[^:]*:\s*X:\s*(-?[\d.]+)\s*Y:\s*(-?[\d.]+)"))


def package_consistency(form, d, gds):
    """[(item, ok, value in the form, value of the package)] - the downloaded form must describe this package"""
    rows = []
    blk = (d.get("block_place") or {}).get("bbox_um") or [None, None]
    have = gds and os.path.isfile(gds)
    rows.append(("Silicon No.", form.get("silicon_no") == d.get("silicon_no"), form.get("silicon_no"), d.get("silicon_no")))
    rows.append(("GDSII file name", have and form.get("gds_name") == os.path.basename(gds), form.get("gds_name"),
                 os.path.basename(gds) if gds else None))
    rows.append(("GDSII file size", have and str(form.get("gds_size")) == str(os.path.getsize(gds)), form.get("gds_size"),
                 os.path.getsize(gds) if have else None))
    md5 = md5_of(gds) if have else None
    rows.append(("GDSII MD5", have and (form.get("gds_md5") or "").lower() == md5, form.get("gds_md5"), md5))
    fx = form.get("block_xy")
    okxy = bool(fx) and blk[0] is not None and abs(float(fx[0]) - blk[0]) < 0.01 and abs(float(fx[1]) - blk[1]) < 0.01
    rows.append(("Silicon No. block bottom-left", okxy, f"{fx[0]}, {fx[1]}" if fx else None,
                 f"{blk[0]:g}, {blk[1]:g}" if blk[0] is not None else None))
    return rows


def submitted_form_lock(a):
    """Refuse a full rebuild of a version whose echiphub form is already filled: a new GDS has a new md5 (the GDS
    header holds the write time), so the form would no longer describe the files. Returns a message or None."""
    sn = a.silicon_no or os.path.splitext(os.path.basename(a.token_gds or ""))[0]
    tsf = find_tapeout_docx(a.design_dir, sn, a.tapeout_docx)
    if not tsf or not os.path.isfile(tsf):
        return None
    form = read_form_docx(tsf)
    m = re.search(r"_(v\d+)\.gds$", form.get("gds_name") or "")
    if m and m.group(1).lower() == a.version.lower():
        return (f"The echiphub tapeout form {os.path.basename(tsf)} was already filled for {form.get('gds_name')} "
                f"(md5 {form.get('gds_md5')}). A full rebuild of {a.version} writes a GDS with a different md5, so the "
                f"form would no longer match. Use --form-only to remake the documents, --version "
                f"v{int(m.group(1)[1:]) + 1} for a resubmission (then fill the echiphub form again), or --force-rebuild.")
    return None


def tapeout_status(design_dir, out_dir, pdk_root=None):
    """state of every process stage: [(n, stage, state DONE/TODO/WARN, evidence, next action)]"""
    rows = []
    rep = os.path.join(out_dir, "reports", "integration_report.json")
    d = json.load(open(rep, encoding="utf-8")) if os.path.isfile(rep) else {}
    st = {c["id"]: c for c in d.get("checks", [])}
    passed = lambda *ids: bool(st) and all(st.get(i, {}).get("status") == "PASS" for i in ids)
    chk = subprocess.run(["bash", os.path.join(TOOL_DIR, "check_deps.sh")], capture_output=True, text=True, encoding="utf-8", errors="replace",
                         env=dict(os.environ, **({"PDK_ROOT": pdk_root} if pdk_root else {})))
    last = (chk.stdout.strip().splitlines() or [""])[-1] if chk.stdout else "check_deps.sh not run"
    rows.append(("DONE" if chk.returncode == 0 else "TODO", last.strip(), "bash check_deps.sh --install"))
    flow = []
    for what, key, kind in (("DRC", "drc_summary", "drc"), ("LVS", "lvs_status", "lvs")):
        p = input_file(design_dir, key)
        flow.append((what, bool(p) and os.path.isfile(p) and signoff_ok(kind, open(p, errors="ignore").read())[0]))
    rows.append(("DONE" if all(ok for _, ok in flow) else "TODO", ", ".join(f"{w} {'PASS' if ok else 'missing/FAIL'}"
                                                                           for w, ok in flow),
                 "finish the design flow (make all; make padframe)"))
    tok = sorted(glob.glob(os.path.join(design_dir, "OS[0-9][0-9][0-9][0-9].gds")))
    if not tok and os.path.isfile((d.get("token") or {}).get("file") or ""):
        tok = [d["token"]["file"]]                       # block kept outside the design root
    req = sorted(glob.glob(os.path.join(design_dir, "Silicon_Number_Requisition*.docx")))
    if not req and os.path.isfile((d.get("requisition") or {}).get("file") or ""):
        req = [d["requisition"]["file"]]                 # requisition kept outside the design root
    rows.append(("DONE" if tok else "TODO", f"block {os.path.basename(tok[0]) if tok else 'missing'}; requisition "
                                            f"{os.path.basename(req[0]) if req else 'missing (optional)'}",
                 "request the Silicon No. on echiphub; put OSxxxx.gds (and the requisition .docx) in the design folder"))
    base = d.get("base")
    res = lambda f: os.path.join(out_dir, "results", f)
    gds = os.path.join(out_dir, "submission", base + ".gds") if base else None
    gds = gds if gds and os.path.isfile(gds) else (res(base + ".gds") if base else None)
    rows.append(("DONE" if passed("top_name", "blk_xor", "blk_trans", "window", "grid", "lib_cells") else "TODO",
                 f"{base}.gds, block at {(d.get('block_place') or {}).get('bbox_um', ['?', '?'])[:2]}" if base else "not built",
                 "run silicon_token_gds.py (GUI: Run tapeout)"))
    dr = d.get("drc") or {}
    rows.append(("DONE" if passed("drc") else "TODO",
                 f"{dr.get('rule_items')} design violations, {dr.get('logo_items', 0)} items in the SCL logo, "
                 f"deck v{(d.get('deck') or {}).get('version')}" if dr else "not run", "run the tapeout without --skip-drc"))
    md5f = res(base + "_md5.txt") if base else None
    okmd5 = bool(md5f and os.path.isfile(md5f) and gds and os.path.isfile(gds)
                 and open(md5f, encoding="utf-8", errors="replace").read().split()[0] == md5_of(gds))
    rows.append(("DONE" if okmd5 else "TODO", f"{open(md5f, encoding='utf-8', errors='replace').read().strip()}" if okmd5 else "missing or not matching",
                 "run the tapeout"))
    pre = os.path.join(out_dir, "reports", "tapeout_form_prefill.txt")
    pinfo = os.path.isfile(os.path.join(out_dir, "project_info.json")) or d.get("project_info_file")
    miss = [n for n, ok in (("form values", os.path.isfile(pre)), ("project_info.json (section 2)", pinfo),
                            ("deliverable (section 7)", d.get("deliverable"))) if not ok]
    rows.append(("DONE" if not miss else "TODO", "reports/tapeout_form_prefill.txt" if not miss else "missing: " + ", ".join(miss),
                 "write section 2 (GUI 'Project info'), choose --deliverable, run --form-only"))
    tsf = find_tapeout_docx(design_dir, d.get("silicon_no") or (os.path.basename(tok[0])[:6] if tok else ""))
    cons = package_consistency(read_form_docx(tsf), d, gds) if tsf and d else []
    bad = [r[0] for r in cons if not r[1]]
    rows.append(("DONE" if tsf and not bad else ("WARN" if tsf else "TODO"),
                 (f"{os.path.basename(tsf)}; matches the package" if not bad else
                  f"{os.path.basename(tsf)} does NOT match the package: {', '.join(bad)}") if tsf else
                 "Tapeout_Submission_<SN>.docx not in the design folder",
                 "fill sections 1-9 on echiphub from the form values, download Tapeout_Submission_<SN>.docx into the "
                 "design folder" if not tsf else "fill the echiphub form again with the current values and download it"))
    sig = sorted(glob.glob(os.path.join(out_dir, "submission", "Tapeout_Submission_*_signed.pdf")))
    rows.append(("DONE" if sig and tsf and not bad else "TODO", os.path.basename(sig[-1]) if sig else "not signed",
                 "run silicon_token_gds.py --form-only (signature.jpeg in the design or tool folder)"))
    up = [os.path.join(out_dir, "submission", f) for f in
          ((base + ".gds", sig[-1] if sig else "-", base + "_drc.txt", base + "_md5.txt") if base else ())]
    up_ok = bool(up) and all(os.path.isfile(f) for f in up) and okmd5
    rows.append(("DONE" if up_ok and not bad else "TODO",
                 "4 files in submission/: GDS, signed form, DRC report, MD5 report" if up_ok else "incomplete",
                 "echiphub > Submit Final Design: upload the 4 files of submission/ (all mandatory)"))
    return [(i, STAGES[i], *r) for i, r in enumerate(rows)], cons


def print_status(design_dir, out_dir, pdk_root=None):
    rows, cons = tapeout_status(design_dir, out_dir, pdk_root)
    lines = [f"Tapeout status - {design_dir}", ""]
    for n, stage, state, ev, act in rows:
        lines.append(f"  {n}  [{state:4s}] {stage:<46} {ev}")
    if cons:
        lines += ["", "  echiphub form vs package:"]
        lines += [f"     [{'OK ' if ok else 'BAD'}] {item:<30} form: {fv}   package: {pv}" for item, ok, fv, pv in cons]
    nxt = next((r for r in rows if r[2] != "DONE"), None)
    lines += ["", f"  NEXT: {nxt[4]}" if nxt else "  ALL STAGES DONE - upload the 4 files of submission/ on echiphub "
                                                   "(Submit Final Design)"]
    txt = "\n".join(lines)
    print(txt)
    os.makedirs(os.path.join(out_dir, "reports"), exist_ok=True)
    md = ["# Tapeout status", "", f"{datetime.datetime.now():%d-%m-%Y %H:%M}", "",
          "| # | Stage | State | Evidence | Next action |", "|---|---|---|---|---|"]
    md += [f"| {n} | {s} | **{st}** | {e} | {a if st != 'DONE' else ''} |" for n, s, st, e, a in rows]
    open(os.path.join(out_dir, "reports", "tapeout_status.md"), "w").write("\n".join(md) + "\n")
    return 0 if not nxt else 1


def make_snapshots(gds, out_dir, pdk_root, block_bbox):
    """reports/images/chip_full.png and silicon_no_block.png (KLayout LayoutView, no display needed)"""
    img = os.path.join(out_dir, "reports", "images")
    os.makedirs(img, exist_ok=True)
    try:
        view = pya.LayoutView()
        view.load_layout(gds, True)
        lyp = os.path.join(pdk_root, *PDK["lyp"])
        if os.path.isfile(lyp):
            view.load_layer_props(lyp)
        view.max_hier()
        view.set_config("background-color", "#ffffff")
        view.set_config("grid-visible", "false")
        view.zoom_fit()
        view.save_image(os.path.join(img, "chip_full.png"), 1400, 1400)
        if block_bbox:
            x1, y1, x2, y2 = block_bbox
            w, h = x2 - x1, y2 - y1
            view.zoom_box(pya.DBox(x1 - 0.4 * w, y1 - 2.0 * h, x2 + 0.4 * w, y2 + 2.0 * h))
            view.save_image(os.path.join(img, "silicon_no_block.png"), 1600, 800)
        return img
    except Exception as e:                      # images are documentation only
        return None


def write_tapeout_report(d, out_dir, design_dir, pdk_root):
    """reports/TAPEOUT_REPORT_<SN>.pdf - the tapeout documentation: process stages, block integration (images),
    GDS checks, DRC, MD5, form values, signed documents and the upload map, every check with evidence."""
    if not shutil.which("pdflatex"):
        return None, "pdflatex not found"
    sn, base = d["silicon_no"], d["base"]
    build = os.path.join(out_dir, "reports", "report_build")
    os.makedirs(build, exist_ok=True)
    img = os.path.join(out_dir, "reports", "images")
    gds = os.path.join(out_dir, "submission", base + ".gds")
    gds = gds if os.path.isfile(gds) else d.get("final_gds")
    if not os.path.isfile(os.path.join(img, "chip_full.png")) and gds and os.path.isfile(gds):
        make_snapshots(gds, out_dir, pdk_root, (d.get("block_place") or {}).get("bbox_um"))
    for f in ("chip_full.png", "silicon_no_block.png"):
        if os.path.isfile(os.path.join(img, f)):
            shutil.copy2(os.path.join(img, f), os.path.join(build, f))
    req = d.get("requisition") or {}
    logos = {}
    if req.get("file") and os.path.isfile(req["file"]):
        z = zipfile.ZipFile(req["file"])
        media = sorted(n for n in z.namelist() if re.match(r"word/media/image\d+\.(png|jpe?g)$", n))
        for key, name in zip(("scl", "nielit"), media):
            ext = os.path.splitext(name)[1]
            open(os.path.join(build, key + ext), "wb").write(z.read(name))
            logos[key] = key + ext
    rows, cons = tapeout_status(design_dir, out_dir, pdk_root)
    dr, deck = d.get("drc") or {}, d.get("deck") or {}
    blk = (d.get("block_place") or {}).get("bbox_um") or [0, 0, 0, 0]
    size = os.path.getsize(gds) if gds and os.path.isfile(gds) else 0
    md5 = md5_of(gds) if size else "-"
    T = lambda v: tex(v)
    kv = lambda pairs: "\n".join(f"\\textbf{{{T(k)}}} & {T(v)} \\\\ \\hline" for k, v in pairs)
    L = [r"\documentclass[10pt,a4paper]{article}",
         r"\usepackage[a4paper,left=16mm,right=16mm,top=14mm,bottom=16mm]{geometry}",
         r"\usepackage[T1]{fontenc}\usepackage{helvet}\renewcommand{\familydefault}{\sfdefault}",
         r"\usepackage{graphicx,tabularx,longtable,array,xcolor,fancyhdr,lastpage,needspace,listings}",
         r"\setlength{\parindent}{0pt}\renewcommand{\arraystretch}{1.2}",
         r"\newcolumntype{Y}{>{\raggedright\arraybackslash}X}",
         r"\lstset{basicstyle=\ttfamily\scriptsize,breaklines=true,columns=fullflexible}",
         r"\pagestyle{fancy}\fancyhf{}\renewcommand{\headrulewidth}{0pt}",
         rf"\fancyfoot[L]{{\scriptsize Tapeout report -- {T(sn)} -- {T(base)}}}",
         r"\fancyfoot[R]{\scriptsize Page \thepage\ of \pageref{LastPage}}",
         r"\newcommand{\sect}[1]{\par\needspace{8\baselineskip}\bigskip{\large\bfseries #1}\par\smallskip}",
         r"\begin{document}",
         r"\begin{tabularx}{\textwidth}{@{}l>{\centering\arraybackslash}Xr@{}}",
         (rf"\includegraphics[height=14mm]{{{logos['scl']}}}" if "scl" in logos else "") + " & " +
         rf"{{\Large\bfseries TAPEOUT REPORT}}\newline {T(sn)} -- {T(d.get('design_name') or base)}\newline"
         rf"{{\small {PDK['short_tex']} -- {datetime.datetime.now():%d-%m-%Y %H:%M} -- silicon\_token\_gds.py "
         rf"{T(TOOL_VERSION)}}}" + " & " + (rf"\includegraphics[height=14mm]{{{logos['nielit']}}}" if "nielit" in logos else "")
         + r" \\", r"\end{tabularx}", r"\medskip\hrule",
         r"\sect{1. Summary}",
         r"\begin{tabularx}{\textwidth}{|p{52mm}|Y|}\hline",
         kv([("Silicon No. / requisition", f"{sn} / {req.get('requisition_no') or '-'}"),
             ("Design", req.get("design_title") or d.get("design_name")),
             ("Die / package", f"{d.get('die_mm')} mm x {d.get('die_mm')} mm, standard SCL frame; "
                               f"{PACKAGES.get(d.get('die_mm'), ('', '-'))[1]} CoB"),
             ("Final GDSII", f"{base}.gds, {size} bytes, md5 {md5}, top cell {sn}"),
             ("DRC (SCL deck)", f"{dr.get('rule_items')} rule violations in the design; {dr.get('logo_items', 0)} items "
                                f"inside SCL's frame logo; {dr.get('guideline_items')} guideline flags; "
                                f"{os.path.basename(deck.get('path', ''))} v{deck.get('version')} ({deck.get('date')})"),
             ("Deliverable", DELIVERABLES.get(d.get("deliverable"), "not chosen"))]),
         r"\end{tabularx}",
         r"\sect{2. Tapeout process (Procedure document and echiphub portal)}",
         r"\begin{tabularx}{\textwidth}{|c|p{52mm}|c|Y|}\hline \textbf{\#} & \textbf{Stage} & \textbf{State} & "
         r"\textbf{Evidence} \\ \hline",
         "\n".join(f"{n} & {T(s)} & \\textbf{{{T(st)}}} & {{\\small {T(e)}}} \\\\ \\hline" for n, s, st, e, _ in rows),
         r"\end{tabularx}"]
    if cons:
        L += [r"\par\smallskip\textbf{echiphub form vs package}\par\smallskip",
              r"\begin{tabularx}{\textwidth}{|p{40mm}|c|Y|Y|}\hline \textbf{Item} & \textbf{OK} & \textbf{Form} & "
              r"\textbf{Package} \\ \hline",
              "\n".join(f"{T(i)} & {'yes' if ok else 'NO'} & {{\\scriptsize {T(fv)}}} & {{\\scriptsize {T(pv)}}} \\\\ \\hline"
                        for i, ok, fv, pv in cons),
              r"\end{tabularx}"]
    L += [r"\sect{3. Silicon No. block integration}",
          T(f"The received block {sn}.gds is placed once in the new top cell {sn} at ({blk[0]:g}, {blk[1]:g}) um, "
            f"unrotated, unscaled, with at least {(d.get('block_place') or {}).get('clearance_um')} um clearance to all "
            f"other shapes. Only its cell name changed to {sn}_SN (the top cell must carry the Silicon No.); a per-layer "
            f"XOR against the received file is empty."), r"\par\smallskip"]
    if os.path.isfile(os.path.join(build, "chip_full.png")):
        L += [r"\begin{center}\includegraphics[width=0.46\textwidth]{chip_full.png}\hfill"
              + (r"\includegraphics[width=0.5\textwidth]{silicon_no_block.png}" if os.path.isfile(
                  os.path.join(build, "silicon_no_block.png")) else "") +
              r"\par{\small Final chip (left) and the Silicon No. block (right)}\end{center}"]
    gchecks = [c for c in d.get("checks", []) if c["id"] in ("format", "top_name", "window", "n999", "blk_trans",
                                                             "blk_xor", "grid", "lib_cells", "lib_names")]
    L += [r"\sect{4. Final GDSII checks}",
          r"\begin{tabularx}{\textwidth}{|p{60mm}|c|Y|}\hline \textbf{Check} & \textbf{Result} & \textbf{Evidence} \\ \hline",
          "\n".join(f"{T(c['item'])} & {T(c['status'])} & {{\\scriptsize {T(c['evidence'][:300])}}} \\\\ \\hline"
                    for c in gchecks), r"\end{tabularx}",
          r"\sect{5. DRC with the SCL deck}",
          T(f"{os.path.basename(deck.get('path', ''))} version {deck.get('version')} ({deck.get('date')}), "
            f"{deck.get('klayout')}, {dr.get('categories')} checks, {dr.get('seconds')} s: {dr.get('rule_items')} rule "
            f"violations in the design, {dr.get('guideline_items')} guideline flags. "
            + (f"{dr.get('logo_items')} items lie inside SCL's own frame logo cell (the unmodified SCL frame gives the "
               f"same items); the DRC report lists them in a separate column. " if dr.get("logo_items") else "")
            + (f"Internal supplementary check (Digital reference document rule, not in the deck): "
               f"{', '.join(f'{k} {v}' for k, v in (d.get('supplement') or {}).items())}." if d.get("supplement") else "")),
          r"\par\smallskip"]
    nz = sorted(set(dr.get("rules", {})) | set(dr.get("logo", {})) | set(dr.get("guidelines", {})))
    if nz:
        L += [r"\begin{tabularx}{\textwidth}{|Y|c|c|}\hline \textbf{Rule (items reported)} & \textbf{Design} & "
              r"\textbf{SCL logo} \\ \hline",
              "\n".join(f"{{\\small {T(k)}}} & {dr.get('rules', {}).get(k, dr.get('guidelines', {}).get(k, 0))} & "
                        f"{dr.get('logo', {}).get(k, 0)} \\\\ \\hline" for k in nz), r"\end{tabularx}"]
    up = [("1. Completed Final GDSII File", f"{base}.gds", size, md5),
          ("2. Signed Design Tapeout Submission Form", f"Tapeout_Submission_{sn}_signed.pdf", None, None),
          ("3. DRC Report", f"{base}_drc.txt", None, None), ("4. GDS MD5 Checksum Report", f"{base}_md5.txt", None, None)]
    sub = os.path.join(out_dir, "submission")
    L += [r"\sect{6. Final delivery: echiphub 'Submit Final Design' (all four mandatory)}",
          r"\begin{tabularx}{\textwidth}{|p{58mm}|Y|c|}\hline \textbf{Upload slot} & \textbf{File (submission/)} & "
          r"\textbf{Present} \\ \hline",
          "\n".join(f"{T(s)} & {T(f)}{(' (' + str(sz) + ' bytes)') if sz else ''} & "
                    f"{'yes' if os.path.isfile(os.path.join(sub, f)) else 'NO'} \\\\ \\hline" for s, f, sz, _ in up),
          r"\end{tabularx}", r"\par\smallskip",
          T("Supporting signed copies (not uploaded) in submission/supporting/: " + (", ".join(sorted(os.listdir(
              os.path.join(sub, "supporting")))) if os.path.isdir(os.path.join(sub, "supporting")) else "none")),
          r"\sect{7. Every check}",
          r"{\scriptsize\begin{longtable}{|p{7mm}|p{22mm}|p{48mm}|p{12mm}|p{80mm}|}\hline \textbf{\#} & \textbf{Ref} & "
          r"\textbf{Item} & \textbf{Status} & \textbf{Evidence} \\ \hline \endhead",
          "\n".join(f"{i} & {T(c['ref'])} & {T(c['item'])} & {T(c['status'])} & {T(c['evidence'][:400])} \\\\ \\hline"
                    for i, c in enumerate(d.get("checks", []), 1)), r"\end{longtable}}"]
    pre = os.path.join(out_dir, "reports", "tapeout_form_prefill.txt")
    if os.path.isfile(pre):
        L += [r"\sect{8. Tapeout form values (reports/tapeout\_form\_prefill.txt)}",
              r"\begin{lstlisting}", open(pre, encoding="utf-8", errors="ignore").read().replace("µ", "u").replace("×", "x"),
              r"\end{lstlisting}"]
    L += [r"\end{document}"]
    texf = os.path.join(build, "tapeout_report.tex")
    open(texf, "w", encoding="utf-8").write("\n".join(l for l in L if l is not None) + "\n")
    for _ in range(2):
        r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "tapeout_report.tex"],
                           cwd=build, capture_output=True, text=True, encoding="utf-8", errors="replace")
    pdf = os.path.join(build, "tapeout_report.pdf")
    if r.returncode != 0 or not os.path.isfile(pdf):
        return None, f"pdflatex failed, see {os.path.join(build, 'tapeout_report.log')}"
    out = os.path.join(out_dir, "reports", f"TAPEOUT_REPORT_{sn}.pdf")
    shutil.copy2(pdf, out)
    return out, "ok"


def form_only(a):
    """--form-only: rebuild reports/tapeout_form_prefill.txt from an earlier run without rebuilding the GDS."""
    rep = os.path.join(a.out_dir, "reports", "integration_report.json")
    if not os.path.isfile(rep):
        print(f"ERROR: {rep} not found - run the tapeout first")
        return 2
    d = json.load(open(rep, encoding="utf-8"))
    if a.deliverable:
        d["deliverable"] = a.deliverable
        json.dump(d, open(rep, "w"), indent=1, default=str)
    gds = os.path.join(a.out_dir, "submission", d["base"] + ".gds")
    gds = gds if os.path.isfile(gds) else d["final_gds"]
    if a.signature or a.project_info:
        if a.signature:
            d["signature"] = os.path.abspath(a.signature)
        if a.project_info:
            d["project_info_file"] = os.path.abspath(a.project_info)
        json.dump(d, open(rep, "w"), indent=1, default=str)
    if d.get("requisition", {}).get("file") and os.path.isfile(d["requisition"]["file"]):
        d["requisition"] = parse_requisition(d["requisition"]["file"])
    path, size, md5 = write_form_prefill(d, a.out_dir, gds, a.design_dir)
    sig = find_signature(d.get("signature"), a.design_dir)
    pdf, msg = safe_doc(write_signed_form, d, a.out_dir, gds, a.design_dir, sig)
    print(f"tapeout form: {pdf or '-'}  {msg}")
    req = (d.get("requisition") or {}).get("file")
    if req and sig and os.path.isfile(req):
        rdocx, rpdf, rmsg = safe_sign(sign_requisition, req, sig, a.out_dir)
        print(f"signed requisition: {rdocx or '-'}, {rpdf or '-'}  {rmsg}")
    tsf = find_tapeout_docx(a.design_dir, d["silicon_no"], a.tapeout_docx)
    if tsf and sig and os.path.isfile(tsf):
        bad = [f"{i}: form {fv} / package {pv}" for i, ok, fv, pv in package_consistency(read_form_docx(tsf), d, gds) if not ok]
        if bad:
            print(f"NOT SIGNED: {os.path.basename(tsf)} does not describe this package ({'; '.join(bad)}). Fill the "
                  f"echiphub form again with reports/tapeout_form_prefill.txt and download it again.")
        else:
            tdocx, tpdf, tmsg = safe_sign(sign_tapeout_submission, tsf, sig, a.out_dir, d)
            print(f"signed tapeout submission form: {tdocx or '-'}, {tpdf or '-'}  {tmsg}")
    else:
        print(f"tapeout submission form: Tapeout_Submission_{d['silicon_no']}.docx not in the design folder yet "
              f"(download it from echiphub after form section 9)")
    up, supp = arrange_submission(a.out_dir, d["base"])
    print(f"submission/ (upload): {up}\nsubmission/supporting/: {supp}")
    pdk_root = d.get("pdk_root") or a.pdk_root
    rpt, rmsg = safe_doc(write_tapeout_report, d, a.out_dir, a.design_dir, pdk_root)
    print(f"tapeout report: {rpt or '-'}  {rmsg}\n")
    print_status(a.design_dir, a.out_dir, pdk_root)
    md5_file = os.path.join(os.path.dirname(gds), d["base"] + "_md5.txt")
    listed = open(md5_file, encoding="utf-8", errors="replace").read().split()[0] if os.path.isfile(md5_file) else None
    print(f"wrote {path}\n  GDSII {gds}\n  size {size} bytes, md5 {md5}"
          + (f" (matches {os.path.basename(md5_file)})" if listed == md5 else
             f"  WARNING: {os.path.basename(md5_file)} says {listed}" if listed else ""))
    return 0 if listed in (None, md5) else 1


# ------------------------------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--design-dir", required=True)
    ap.add_argument("--token-gds", help="Silicon No. GDS block as received (e.g. OS0162.gds) - required")
    ap.add_argument("--design-name", help="design name for the file names (letters, digits, '-') - required")
    ap.add_argument("--chip-gds", help="finished chip in its pad frame (default step10_gdsii/results/chip_top_with_padframe.gds)")
    ap.add_argument("--silicon-no", help="default: the block's top cell name")
    ap.add_argument("--version", default="v0")
    ap.add_argument("--date", default=datetime.date.today().strftime("%d%m%Y"), help="ddmmyyyy (default today)")
    ap.add_argument("--place", default="auto", help="auto or X,Y (um) lower-left corner of the block")
    ap.add_argument("--logo-999", choices=("auto", "on", "off"), default="auto",
                    help="layer-999 box over the SCL frame logo: auto = only if the logo has none (the SCL C1D frames "
                         "already carry one), never above the deck limit of 2 polygons")
    ap.add_argument("--logo-cell", help="SCL logo cell of the pad frame (default: OS_SCL_logo for C1D, OS_SCL_logo$1 for CP8D)")
    ap.add_argument("--requisition", help="Silicon No. requisition .docx (default: Silicon_Number_Requisition*.docx in the design dir)")
    ap.add_argument("--pdk-root", help="SCL open_pdks folder (holds sclc1d/ or scl_cp8d/); default $PDK_ROOT or found "
                                       "in ~/pdk")
    ap.add_argument("--pdk-kind", choices=("auto", "c1d", "cp8d"), default="auto",
                    help="SCL PDK: auto = from --pdk-root (sclc1d/ -> C1D 1.2 um, scl_cp8d/ -> CP8D 0.8 um); without "
                         "--pdk-root the installed PDK whose library cells the chip GDS uses (C1D if it cannot tell)")
    ap.add_argument("--deck", help="default: C1D sclc1d/libs.tech/klayout/tech/drc/c1d_drc.drc, CP8D "
                                   "scl_cp8d/libs.tech/klayout/tech/drc/drc.lydrc")
    ap.add_argument("--frame-gds", help="default: <pdk>/../PadFrame_C1D/pad_frame_gds/frame<N>mmx<N>mm.gds (C1D); "
                                        "Padframe_database/pad_frame_gds/frame<N>mmx<N>mm.gds above PDK_ROOT (CP8D)")
    ap.add_argument("--grid", type=float, default=0.005)
    ap.add_argument("--out-dir")
    ap.add_argument("--force", action="store_true",
                    help="continue when a core DRC/LVS result file does not say PASS (a missing file is only a WARN)")
    ap.add_argument("--skip-drc", action="store_true")
    ap.add_argument("--skip-supplement", action="store_true")
    ap.add_argument("--signature", help="signature image for the tapeout form (default: signature.jpeg/.jpg/.png in the "
                                       "design folder or the tool folder)")
    ap.add_argument("--project-info", help="tapeout form section 2 texts (JSON: introduction, frequency, "
                                          "device_application, workflow ...); default <out-dir>/project_info.json")
    ap.add_argument("--tapeout-docx", help="Tape-Out Submission Form downloaded from echiphub after section 9 "
                                          "(default <design>/Tapeout_Submission_<SN>.docx)")
    ap.add_argument("--deliverable", choices=sorted(DELIVERABLES),
                    help="tapeout form section 7: 20+20 (20 dies + 20 COB packages), 40-dies, 40-packages")
    ap.add_argument("--drc-summary", dest="drc_summary",
                    help="core DRC result (must contain 'DRC: PASS'); default <design>/step11_drc/reports/drc_summary.txt")
    ap.add_argument("--lvs-status", dest="lvs_status",
                    help="core LVS result (must contain 'PASS'); default <design>/step12_lvs/reports/lvs_status.txt")
    ap.add_argument("--padframe-log", dest="padframe_log",
                    help="pad-frame log with the pad use (form section 6); default <design>/step10_gdsii/logs/padframe.log")
    ap.add_argument("--sdc", help="design SDC for the clock-frequency check (form section 2); default <design>/config/*.sdc")
    ap.add_argument("--status", action="store_true", help="show the state of every tapeout stage and the next action")
    ap.add_argument("--force-rebuild", action="store_true",
                    help="rebuild a version whose echiphub form is already filled (the GDS md5 will change)")
    ap.add_argument("--form-only", action="store_true",
                    help="only rebuild reports/tapeout_form_prefill.txt from the last run (GDS is not rebuilt)")
    a = ap.parse_args()
    kind = choose_pdk(a)
    set_pdk(kind)
    a.logo_cell_given = bool(a.logo_cell)
    a.logo_cell = a.logo_cell or PDK["logo"]
    FRAME_DIRS[:] = frame_dirs(a.pdk_root)

    a.design_dir = os.path.abspath(a.design_dir)
    a.out_dir = os.path.abspath(a.out_dir or os.path.join(a.design_dir, "step14_tapeout"))
    set_inputs(a)
    if a.status:
        return print_status(a.design_dir, a.out_dir, a.pdk_root)
    if a.form_only:
        return form_only(a)
    if not a.token_gds or not a.design_name:
        ap.error("--token-gds and --design-name are required (except with --form-only)")
    a.token_gds = os.path.abspath(a.token_gds)
    lock = submitted_form_lock(a)
    if lock and not a.force_rebuild:
        print("REFUSED: " + lock)
        return 3
    a.chip_gds = os.path.abspath(a.chip_gds or os.path.join(a.design_dir, "step10_gdsii", "results", "chip_top_with_padframe.gds"))
    a.deck = a.deck or default_deck(a.pdk_root)
    for sub in ("results", "reports", "logs", "submission"):
        os.makedirs(os.path.join(a.out_dir, sub), exist_ok=True)
    run = Run(os.path.join(a.out_dir, "logs", "tapeout.log"))
    run.say(f"silicon_token_gds.py {TOOL_VERSION}  {datetime.datetime.now():%Y-%m-%d %H:%M:%S}")
    run.say(f"  design {a.design_dir}\n  block  {a.token_gds}\n  chip   {a.chip_gds}\n  out    {a.out_dir}")
    if PDK["kind"] != "c1d":
        run.say(f"  pdk    {PDK['label']}: {a.pdk_root}\n  deck   {a.deck}")
    run.data["pdk_kind"] = PDK["kind"]

    bad_args = []
    if not re.fullmatch(r"[A-Za-z0-9-]+", a.design_name):
        bad_args.append("--design-name: letters, digits and '-' only (the '_' separates the name fields)")
    try:
        datetime.datetime.strptime(a.date, "%d%m%Y")
    except ValueError:
        bad_args.append("--date must be ddmmyyyy")
    if not re.fullmatch(r"v\d+", a.version):
        bad_args.append("--version must be v0, v1, ...")
    for f in (a.token_gds, a.chip_gds, a.deck):
        if not os.path.isfile(f):
            bad_args.append(f"not found: {f}")
    if bad_args:
        for b in bad_args:
            run.say("ERROR: " + b)
        return 2

    a.token_gds = recover_block(a, run)                # a block saved out of an earlier final GDS: use the original cell
    pre = preflight(a, run)
    if pre is None or run.failed:
        run.say("TAPEOUT PACKAGE: FAIL (preflight)")
        return 1
    tok, chip = pre
    n = run.data["die_mm"]
    a.frame_gds = a.frame_gds or default_frame_gds(a.pdk_root, n)
    if not integrate(a, run, tok, chip):
        run.say("TAPEOUT PACKAGE: FAIL (integration)")
        return 1
    ly = verify(a, run, a.token_gds)
    fb = ly.cell(run.data["silicon_no"]).dbbox()
    run.data["final_bbox_um"] = [fb.left, fb.bottom, fb.right, fb.top]
    if make_snapshots(run.data["final_gds"], a.out_dir, a.pdk_root, (run.data.get("block_place") or {}).get("bbox_um")):
        run.say("  images: reports/images/chip_full.png, silicon_no_block.png")
    drc = run_drc(a, run, ly)
    run.say("== 5 MD5")
    h, md5_path = write_md5(a, run)
    run.data["final_md5"] = h
    drc_txt = write_drc_txt(a, run, drc, h) if drc else None
    run.say("== 6 REPORTS")
    verdict = write_reports(a, run, drc_txt, md5_path)
    run.say(f"  checklist  {os.path.join(a.out_dir, 'reports', 'tapeout_checklist.md')}")
    run.say(f"  submission {os.path.join(a.out_dir, 'submission')}: {sorted(os.listdir(os.path.join(a.out_dir, 'submission')))}")
    if not a.skip_drc:
        rpt, rmsg = safe_doc(write_tapeout_report, run.data, a.out_dir, a.design_dir, a.pdk_root)
        run.say(f"  tapeout report: {rpt or '-'} ({rmsg})")
    state = "FAIL" if run.failed else ("INCOMPLETE" if a.skip_drc else "PASS")
    if state == "PASS":
        rows, _ = tapeout_status(a.design_dir, a.out_dir, a.pdk_root)
        nxt = next((r for r in rows if r[2] != "DONE"), None)
        verdict = "READY FOR UPLOAD (Submit Final Design: the 4 files of submission/)" if not nxt else \
            f"package built; NEXT (stage {nxt[0]}, {nxt[1]}): {nxt[4]}"
    run.say(f"TAPEOUT PACKAGE: {state} - {verdict}")
    run.say("")
    print_status(a.design_dir, a.out_dir, a.pdk_root)
    return 0 if not run.failed else 1


if __name__ == "__main__":
    sys.exit(main())
