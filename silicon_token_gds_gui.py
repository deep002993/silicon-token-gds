#!/usr/bin/env python3
# ----------------------------------------------------------------------------
#  Author       : Deepak
#  Designation  : Sr. VLSI Engineer
#  Organization : NIELIT CoE
# ----------------------------------------------------------------------------
"""silicon_token_gds_gui.py - easy front end for silicon_token_gds.py (Silicon No. block + tapeout files).

  python3 silicon_token_gds_gui.py [design_dir]          window (Tk): pick the design folder, check the
                                                         prefilled values, press "Run tapeout"
  python3 silicon_token_gds_gui.py --text [design_dir]   the same as questions in the terminal (no display needed)
  --no-install                                          do not install missing dependencies at start-up
Portable: unzip the folder anywhere; the first start checks the dependencies and installs what is missing
(check_deps.sh --install); the PDK is found in $PDK_ROOT or ~/pdk/*/open_pdks (see check_deps.sh).

Prefilled from the design folder (nothing has to be typed for design 56):
  Silicon No. block   OSxxxx.gds in the design root           Silicon No.  its file name / the requisition form
  requisition form    Silicon_Number_Requisition*.docx        design name  last run, Makefile DESIGN_NAME, folder name
  chip GDS            step10_gdsii/results/chip_top_with_padframe.gds
  DRC / LVS result    step11_drc/reports/drc_summary.txt, step12_lvs/reports/lvs_status.txt
  pad-frame log, SDC  step10_gdsii/logs/padframe.log, config/*.sdc (optional)
  A file that is not at its usual place is searched in the design folder; "Search" lists every match to choose from.
  date / version      today / last run (v0 first)             PDK          $PDK_ROOT or found in ~/pdk/*/open_pdks
The values of each run are saved in <design>/step14_tapeout/tapeout_settings.json and loaded next time.
The window only builds and runs the normal command line of silicon_token_gds.py (shown with "Show command").
"""
import datetime
import fnmatch
import glob
import json
import os
import re
import shlex
import shutil
import textwrap
import subprocess
import sys
import threading
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("PYTHONUTF8", "1")      # child runs: UTF-8 file I/O whatever the system locale
TOOL = os.path.join(HERE, "silicon_token_gds.py")
CHECK = os.path.join(HERE, "check_deps.sh")
PADLOG = os.path.join(HERE, "padframe_log.py")   # builds a pad-frame log from the design files


# SCL PDK folder inside open_pdks and its library GDS (C1D = SCL 1.2 um, the default; CP8D = SCL 0.8 um)
PDK_FOLDERS = {"c1d": "sclc1d", "cp8d": "scl_cp8d"}
PDK_LIBS = {"c1d": ("sclc1d/digital_c1d/gds", ("core_c1d", "io_c1d")),
            "cp8d": ("scl_cp8d/libs.ref/digital_cp8d/gds", ("std_cells_cp8d", "pads_cp8d", "CORNER"))}
PDK_LYP = {"c1d": "sclc1d/libs.tech/klayout/tech/scl_c1d.lyp", "cp8d": "scl_cp8d/libs.tech/klayout/tech/scl_cp8d.lyp"}


def find_pdk_root(kind="c1d"):
    """The SCL PDK (open_pdks folder with sclc1d/ - or scl_cp8d/ for kind 'cp8d'): $PDK_ROOT, then the usual places
    (same search as check_deps.sh)."""
    folder = PDK_FOLDERS[kind]
    env = os.environ.get("PDK_ROOT", "")
    if env and os.path.isdir(os.path.join(env, folder)):
        return os.path.abspath(env)
    home = os.path.expanduser("~")
    pats = [os.path.join(home, "pdk", "*", "open_pdks"), "/opt/pdk/*/open_pdks",
            os.path.join(HERE, "..", "pdk", "*", "open_pdks"), os.path.join(HERE, "pdk", "*", "open_pdks"),
            os.path.join(home, "*", "open_pdks"), os.path.join(home, "pdk", "open_pdks")]
    if kind == "cp8d":                     # the CP8D release unpacks open_pdks several levels deep
        pats += [os.path.join(b, *["*"] * k, "open_pdks") for b in (os.path.join(home, "pdk"), "/opt/pdk") for k in range(2, 6)]
    for pat in pats:
        for c in sorted(glob.glob(pat)):
            if os.path.isdir(os.path.join(c, folder)):
                return os.path.realpath(c)
    if kind == "cp8d":
        return ""
    return env or os.path.join(home, "pdk", "scl_c1d_17092026", "open_pdks")


def pdk_kind(root):
    return "cp8d" if root and os.path.isdir(os.path.join(root, "scl_cp8d")) and not os.path.isdir(
        os.path.join(root, "sclc1d")) else "c1d"


def gds_cell_names(path):
    """cell (structure) names of a GDS file, read without KLayout (STRNAME records)"""
    names = set()
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return names
    i, n = 0, len(data)
    while i + 4 <= n:
        ln = int.from_bytes(data[i:i + 2], "big")
        if ln < 4:
            break
        if data[i + 2] == 0x06:                       # STRNAME
            names.add(data[i + 4:i + ln].rstrip(b"\0").decode("ascii", "replace"))
        i += ln
    return names


def pdk_for_chip(chip_gds):
    """open_pdks folder of the SCL PDK the chip GDS was built with (library cell names that only one PDK has);
    DEFAULT_PDK (C1D) when only one PDK is installed or it cannot tell"""
    roots = {k: find_pdk_root(k) for k in PDK_FOLDERS}
    roots = {k: r for k, r in roots.items() if r and os.path.isdir(os.path.join(r, PDK_FOLDERS[k]))}
    if len(roots) < 2 or not chip_gds or not os.path.isfile(chip_gds):
        return DEFAULT_PDK
    libs = {k: set().union(*[gds_cell_names(os.path.join(r, PDK_LIBS[k][0], f + ".gds")) for f in PDK_LIBS[k][1]])
            for k, r in roots.items()}
    common = libs["c1d"] & libs["cp8d"]
    names = gds_cell_names(chip_gds)
    score = {k: len(names & (v - common)) for k, v in libs.items()}
    return roots["cp8d"] if score["cp8d"] > score["c1d"] else DEFAULT_PDK


DEFAULT_PDK = find_pdk_root()
SETTINGS = "tapeout_settings.json"
IS_WSL = "microsoft" in os.uname().release.lower()

# key, label, kind (dir / gds / docx / text / choice), help
FIELDS = [
    ("design_dir", "Design folder", "dir", "design root (holds step10_gdsii, the Silicon No. GDS, ...)"),
    ("token_gds", "Silicon No. GDS block", "gds", "OSxxxx.gds as received from echiphub - used unchanged"),
    ("silicon_no", "Silicon No.", "text", "OS0001 ... OS9999 = top cell name and first part of the file names"),
    ("design_name", "Design name (file names)", "text", "letters, digits, '-' (no '_', no spaces)"),
    ("version", "Version", "text", "v0 = first submission, v1, v2 ... after a revision request"),
    ("date", "Date (ddmmyyyy)", "text", "date in the file names (last package, else today)"),
    ("chip_gds", "Chip GDS (in pad frame)", "gds", "output of make padframe"),
    ("requisition", "Requisition form (.docx)", "docx", "optional: cross-check of the Silicon No."),
    ("tapeout_docx", "Tapeout form from echiphub", "docx", "later: Tapeout_Submission_OSxxxx.docx (after form section 9; gets signed)"),
    ("drc_summary", "Core DRC result", "file", "step11_drc/reports/drc_summary.txt - must say DRC: PASS"),
    ("lvs_status", "Core LVS result", "file", "step12_lvs/reports/lvs_status.txt - must say PASS"),
    ("padframe_log", "Pad-frame log", "file", "optional: step10_gdsii/logs/padframe.log - pad use (form sec. 6)"),
    ("sdc", "SDC constraints", "file", "optional: config/*.sdc - clock frequency check (form sec. 2)"),
    ("pdk_root", "PDK_ROOT (open_pdks)", "dir", "SCL C1D PDK (sclc1d/) or SCL CP8D PDK (scl_cp8d/)"),
    ("out_dir", "Output folder", "dir", "default <design>/step14_tapeout"),
    ("place", "Block position", "text", "auto, or X,Y in um (lower-left corner)"),
    ("logo_999", "Layer 999 over SCL logo", "choice", "auto = only if the frame logo has none (SCL frames have one)"),
    ("deliverable", "Deliverables (form section 7)", "deliv", "20+20 = 20 dies + 20 COB packages (usual), 40-dies, 40-packages"),
    ("signature", "Signature image", "img", "for the signed tapeout form PDF (signature.jpeg in the design or tool folder)"),
]


# ------------------------------------------------------------------------------------------- prefill logic
def camel(folder):
    """56_matrix_vector_engine -> MatrixVectorEngine, 86_i2c_master -> I2cMaster"""
    name = re.sub(r"^\d+_", "", os.path.basename(os.path.normpath(folder)))
    return "".join(p[:1].upper() + p[1:] for p in re.split(r"[_\s-]+", name) if p)


def read_requisition(path):
    try:
        xml = zipfile.ZipFile(path).read("word/document.xml").decode("utf-8", "ignore")
    except Exception:
        return {}
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", xml))
    get = lambda rx: (re.search(rx, text).group(1).strip() if re.search(rx, text) else "")
    return dict(silicon_no=get(r"Silicon Number issued\s*:\s*(OS\s*\d{4})").replace(" ", ""),
                requisition_no=get(r"Requisition No\.\s*:\s*([A-Za-z0-9/._-]+)"),
                title=get(r"Design Name\s*:\s*(.+?)\s+\d+\.\s*Type of Design"),
                design_type=get(r"Type of Design\s*:\s*(\w+)"))


def makefile_var(design_dir, var):
    mk = os.path.join(design_dir, "Makefile")
    if os.path.isfile(mk):
        m = re.search(rf"^{var}\s*\??=\s*(\S+)", open(mk, errors="ignore").read(), re.M)
        if m:
            return m.group(1)
    return ""


def flow_status(v):
    """core DRC / LVS state from the files chosen in the window (v: field values, or a design folder)"""
    if isinstance(v, str):
        v = {"design_dir": v}
    out = []
    for what, key, rel, kind in (("core DRC (step 11)", "drc_summary", "step11_drc/reports/drc_summary.txt", "drc"),
                                 ("core LVS (step 12)", "lvs_status", "step12_lvs/reports/lvs_status.txt", "lvs")):
        p = v.get(key) or os.path.join(v["design_dir"], rel)
        if not os.path.isfile(p):
            out.append((what, "missing"))
        else:
            out.append((what, "PASS" if signoff_ok(kind, open(p, errors="ignore").read())[0] else "FAIL"))
    return out


def last_result(out_dir):
    log = os.path.join(out_dir, "logs", "tapeout.log")
    if os.path.isfile(log):
        lines = [l for l in open(log, errors="ignore") if l.startswith("TAPEOUT PACKAGE")]
        if lines:
            t = datetime.datetime.fromtimestamp(os.path.getmtime(log)).strftime("%d-%m-%Y %H:%M")
            return f"{lines[-1].strip()}  ({t})"
    return "no run yet"


def last_run_date(out_dir):
    """ddmmyyyy of the last package (keeps the file names of a package that is already in the echiphub form)"""
    try:
        base = json.load(open(os.path.join(out_dir, "reports", "integration_report.json"))).get("base", "")
        m = re.search(r"_(\d{8})_v\d+$", base)
        return m.group(1) if m else None
    except Exception:
        return None


def last_deliverable(out_dir):
    try:
        return json.load(open(os.path.join(out_dir, "reports", "integration_report.json"))).get("deliverable") or ""
    except Exception:
        return ""


# Search: file-name patterns (best first), the usual place, and what the content says
SEARCH = {
    "token_gds": (["os[0-9][0-9][0-9][0-9].gds"], None, None),
    "chip_gds": (["*_sclframe.gds", "chip_top_with_padframe.gds", "*with_padframe*.gds", "*padframe*.gds", "*pad_frame*.gds",
                  "*chip*.gds", "*top*.gds", "*.gds"],
                 "step10_gdsii/results/chip_top_with_padframe.gds", None),
    "requisition": (["silicon_number_requisition*.docx", "*requisition*.docx"], None, None),
    "tapeout_docx": (["tapeout_submission*.docx", "*tapeout*submission*.docx", "*tapeout*.docx"], None, None),
    "signature": (["signature.jpeg", "signature.jpg", "signature.png", "*signature*.jp*g", "*signature*.png",
                   "*sign*.jp*g", "*sign*.png"], None, None),
    "drc_summary": (["drc_summary*.txt", "*drc*summary*", "*drc*status*", "*drc*.txt", "*drc*.rpt"],
                    "step11_drc/reports/drc_summary.txt", "drc"),
    "lvs_status": (["lvs_status*.txt", "*lvs*status*", "*lvs*summary*", "*lvs*.txt", "*lvs*.log"],
                   "step12_lvs/reports/lvs_status.txt", "lvs"),
    "padframe_log": (["padframe.log", "*padframe*.log", "*pad_frame*.log"], "step10_gdsii/logs/padframe.log", "pads"),
    "sdc": (["*.sdc"], None, "sdc"),
}
SKIP_DIRS = {"history", "obj_dir", "__pycache__", "step14_tapeout", "node_modules"}   # plus hidden folders (.git ...)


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


def file_verdict(path, how):
    """short description of what the file says (shown next to each search result); (ok, text)"""
    if not how:
        return True, ""
    try:
        t = open(path, errors="ignore").read(400000)
    except OSError:
        return False, "unreadable"
    if how in ("drc", "lvs"):
        return signoff_ok(how, t)
    if how == "pads":
        n = len(re.findall(r"^\s+[SENW]\s+(?:PAD\d+|PV(?:DD|SS)01_[SENW])\s+\w+\s+terminal", t, re.M))
        return (n > 0), (f"pad table: {n} pads" if n else "no pad table")
    if how == "sdc":
        m = re.search(r"set\s+clk_period\s+([\d.]+)", t) or re.search(r"create_clock[^\n]*-period\s+([\d.]+)", t)
        return (bool(m), f"clock period {m.group(1)} ns" if m else "no create_clock")
    return True, ""


def find_candidates(design_dir, key, max_depth=6, max_files=60000):
    """files in the design folder that can be the input <key>, best first: [(path, ok, verdict)]"""
    pats, usual, how = SEARCH[key]
    d = os.path.abspath(design_dir or "")
    if not os.path.isdir(d):
        return []
    found, seen = [], 0
    for root_, dirs, files in os.walk(d):
        depth = root_[len(d):].count(os.sep)
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith((".", "backup")) and depth < max_depth]
        for f in files:
            seen += 1
            low = f.lower()
            rank = next((i for i, pt in enumerate(pats) if fnmatch.fnmatch(low, pt)), None)
            if rank is None or (key == "chip_gds" and re.fullmatch(r"os\d{4}\.gds", low)):
                continue
            if key in ("drc_summary", "lvs_status") and "padframe" in low:
                rank += len(pats)                   # the pad-frame DRC/LVS files are not the core result
            p = os.path.join(root_, f)
            ok, verdict = file_verdict(p, how)
            usual_hit = bool(usual) and os.path.normpath(p) == os.path.normpath(os.path.join(d, usual))
            found.append((not usual_hit, not ok, rank, -os.path.getmtime(p), p, ok, verdict))
        if seen > max_files:
            break
    found.sort()
    return [(p, ok, verdict) for *_, p, ok, verdict in found]


def best_candidate(design_dir, key):
    """auto-fill: the usual place if the file is there, else the best search result whose content looks right"""
    usual = SEARCH[key][1]
    if usual and os.path.isfile(os.path.join(design_dir, usual)):
        return os.path.join(design_dir, usual)
    c = [x for x in find_candidates(design_dir, key) if x[1]]
    return c[0][0] if c else ""


def framed_version(path):
    """<name>_sclframe.gds next to a chip GDS = the same chip put into the SCL frame (apply_scl_frame.py): use it"""
    if path and not path.endswith("_sclframe.gds"):
        f = os.path.splitext(path)[0] + "_sclframe.gds"
        if os.path.isfile(f):
            return f
    return path


def input_args(v):
    """command-line options for the design-flow input files (empty fields: the tool's default is used)"""
    out = []
    for key, opt in (("drc_summary", "--drc-summary"), ("lvs_status", "--lvs-status"),
                     ("padframe_log", "--padframe-log"), ("sdc", "--sdc"), ("tapeout_docx", "--tapeout-docx")):
        if v.get(key):
            out += [opt, v[key]]
    return out


def design_root(d):
    """A folder that only holds the unpacked design (e.g. <name>.extract/<name>/ from a zip) means that design: if d
    itself has no Silicon No. block, requisition form or step14_tapeout, and exactly one sub-folder has, use it."""
    marks = lambda p: (glob.glob(os.path.join(p, "OS[0-9][0-9][0-9][0-9].gds")) or os.path.isdir(os.path.join(p, "step14_tapeout"))
                       or glob.glob(os.path.join(p, "Silicon_Number_Requisition*.docx")))
    if not os.path.isdir(d) or marks(d):
        return d
    subs = [os.path.join(d, x) for x in sorted(os.listdir(d))
            if not x.startswith(".") and os.path.isdir(os.path.join(d, x)) and marks(os.path.join(d, x))]
    return subs[0] if len(subs) == 1 else d


def prefill(design_dir):
    d = design_root(os.path.abspath(os.path.expanduser(design_dir)))
    out_dir = os.path.join(d, "step14_tapeout")
    saved = {}
    sp = os.path.join(out_dir, SETTINGS)
    if os.path.isfile(sp):
        try:
            saved = json.load(open(sp))
        except Exception:
            saved = {}
    # settings saved on another machine or before the design folder was moved/copied: paths that were inside the
    # old design folder are moved to this one; paths that do not exist here (other laptop) fall back to the prefill
    old_d = saved.get("design_dir", "")
    if old_d and old_d != d:
        for k, val in list(saved.items()):
            if isinstance(val, str) and (val == old_d or val.startswith(old_d + os.sep)):
                saved[k] = d + val[len(old_d):]
    if saved.get("pdk_root") and not any(os.path.isdir(os.path.join(saved["pdk_root"], f)) for f in PDK_FOLDERS.values()):
        saved.pop("pdk_root")
    keep = lambda k, default: saved.get(k) if saved.get(k) and (not str(saved.get(k)).startswith("/")
                                                                  or os.path.exists(saved.get(k))) else default
    tokens = sorted(glob.glob(os.path.join(d, "OS[0-9][0-9][0-9][0-9].gds")))
    reqs = (sorted(glob.glob(os.path.join(d, "Silicon_Number_Requisition*.docx")))
            or [c[0] for c in find_candidates(d, "requisition")])
    token = keep("token_gds", tokens[0] if tokens else best_candidate(d, "token_gds"))
    sn = re.sub(r"\.gds$", "", os.path.basename(token)) if token else ""
    req = keep("requisition", next((r for r in reqs if sn and sn in r), reqs[0] if reqs else ""))
    info = read_requisition(req) if req else {}
    if not re.fullmatch(r"OS\d{4}", sn or ""):
        sn = info.get("silicon_no", "")
    chip = framed_version(keep("chip_gds", best_candidate(d, "chip_gds")
                               or os.path.join(d, "step10_gdsii", "results", "chip_top_with_padframe.gds")))
    v = dict(design_dir=d, token_gds=token, silicon_no=keep("silicon_no", sn),
             design_name=keep("design_name", makefile_var(d, "DESIGN_NAME") or camel(d)),
             version=keep("version", makefile_var(d, "TAPEOUT_VERSION") or "v0"),
             date=last_run_date(out_dir) or datetime.date.today().strftime("%d%m%Y"),
             chip_gds=chip,
             requisition=req, pdk_root=keep("pdk_root", None) or pdk_for_chip(chip), out_dir=keep("out_dir", out_dir),
             drc_summary=keep("drc_summary", best_candidate(d, "drc_summary")),
             lvs_status=keep("lvs_status", best_candidate(d, "lvs_status")),
             padframe_log=keep("padframe_log", best_candidate(d, "padframe_log")),
             sdc=keep("sdc", best_candidate(d, "sdc")),
             tapeout_docx=keep("tapeout_docx", next((p for p in [os.path.join(d, f"Tapeout_Submission_{sn}.docx")]
                                                     + [c[0] for c in find_candidates(d, "tapeout_docx")]
                                                     if sn and sn in os.path.basename(p) and os.path.isfile(p)), "")),
             place=keep("place", "auto"), logo_999=keep("logo_999", "auto"),
             deliverable=keep("deliverable", last_deliverable(out_dir)),
             signature=keep("signature", next((p for p in
                                               [os.path.join(d, "signature." + e) for e in ("jpeg", "jpg", "png")]
                                               + [c[0] for c in find_candidates(d, "signature")]
                                               + [os.path.join(HERE, "signature." + e) for e in ("jpeg", "jpg", "png")]
                                               if os.path.isfile(p)), "")),
             skip_drc=False, force=False)
    return v, info


def validate(v):
    err, warn = [], []
    for k in ("design_dir", "out_dir", "pdk_root"):
        if k != "out_dir" and not os.path.isdir(v[k]):
            err.append(f"{k}: folder not found: {v[k]}")
    for k in ("token_gds", "chip_gds"):
        if not os.path.isfile(v[k]):
            err.append(f"{k}: file not found: {v[k] or '(empty)'}")
    if v.get("signature") and not os.path.isfile(v["signature"]):
        err.append(f"signature: file not found: {v['signature']}")
    if v.get("deliverable") not in ("", None, "20+20", "40-dies", "40-packages"):
        err.append("Deliverables: 20+20, 40-dies or 40-packages")
    if not os.path.isfile(os.path.join(v["out_dir"], "project_info.json")):
        warn.append("Project information (form section 2) not written yet - press 'Project info (sec. 2)'")
    if not v.get("deliverable"):
        warn.append("Deliverables (form section 7) not chosen - the signed form will show no ticked box")
    for k, label in (("drc_summary", "Core DRC result"), ("lvs_status", "Core LVS result"),
                     ("padframe_log", "Pad-frame log"), ("sdc", "SDC constraints"),
                     ("tapeout_docx", "Tapeout form from echiphub")):
        if v.get(k) and not os.path.isfile(v[k]):
            err.append(f"{label}: file not found: {v[k]}")
    for k, label in (("drc_summary", "Core DRC result"), ("lvs_status", "Core LVS result")):
        if not v.get(k) and not v.get("force"):
            warn.append(f"{label} not chosen - the run goes on with a WARN (press Search or Browse to give it)")
    if v["requisition"] and not os.path.isfile(v["requisition"]):
        err.append(f"requisition: file not found: {v['requisition']}")
    if not re.fullmatch(r"OS\d{4}", v["silicon_no"]):
        err.append("Silicon No. must look like OS0162")
    if not re.fullmatch(r"[A-Za-z0-9-]+", v["design_name"]):
        err.append("Design name: letters, digits and '-' only (the '_' separates the parts of the file name)")
    if not re.fullmatch(r"v\d+", v["version"]):
        err.append("Version must be v0, v1, ...")
    try:
        datetime.datetime.strptime(v["date"], "%d%m%Y")
    except ValueError:
        err.append("Date must be ddmmyyyy, e.g. 21112026")
    if v["place"] != "auto" and not re.fullmatch(r"\s*-?\d+(\.\d+)?\s*,\s*-?\d+(\.\d+)?\s*", v["place"]):
        err.append("Block position: auto or X,Y (um)")
    if v["token_gds"] and v["silicon_no"] and os.path.basename(v["token_gds"]) != v["silicon_no"] + ".gds":
        warn.append(f"block file {os.path.basename(v['token_gds'])} does not match Silicon No. {v['silicon_no']}")
    return err, warn


def effective_out(v):
    """test runs (no DRC) write to <out_dir>/test_run, so the real submission/ is never emptied"""
    return os.path.join(v["out_dir"], "test_run") if v.get("skip_drc") else v["out_dir"]


def build_cmd(v):
    cmd = [sys.executable, TOOL, "--design-dir", v["design_dir"], "--token-gds", v["token_gds"],
           "--silicon-no", v["silicon_no"], "--design-name", v["design_name"], "--version", v["version"],
           "--date", v["date"], "--chip-gds", v["chip_gds"], "--pdk-root", v["pdk_root"],
           "--place", v["place"].replace(" ", ""), "--logo-999", v["logo_999"], "--out-dir", effective_out(v)]
    if v["requisition"]:
        cmd += ["--requisition", v["requisition"]]
    cmd += input_args(v)
    if v.get("deliverable"):
        cmd += ["--deliverable", v["deliverable"]]
    if v.get("signature"):
        cmd += ["--signature", v["signature"]]
    if v.get("skip_drc"):
        cmd.append("--skip-drc")
    if v.get("force"):
        cmd.append("--force")
    return cmd


def save_settings(v):
    os.makedirs(v["out_dir"], exist_ok=True)
    keep = {k: v[k] for k in v if k not in ("skip_drc", "force", "date")}
    keep["saved"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    json.dump(keep, open(os.path.join(v["out_dir"], SETTINGS), "w"), indent=1)


def open_path(path):
    """open a folder or file with the desktop (Windows Explorer under WSL)."""
    try:
        if IS_WSL and shutil.which("explorer.exe"):
            win = subprocess.run(["wslpath", "-w", path], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()
            subprocess.Popen(["explorer.exe", win])
        elif shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", path])
        else:
            return False
        return True
    except Exception:
        return False


def result_files(out_dir):
    sub = os.path.join(out_dir, "submission")
    gds = sorted(glob.glob(os.path.join(sub, "*.gds")))
    gds = gds or sorted(glob.glob(os.path.join(out_dir, "results", "*.gds")))
    db = sorted(glob.glob(os.path.join(out_dir, "results", "*_drc.lyrdb")))
    return (gds[-1] if gds else None), (db[-1] if db else None)


# ------------------------------------------------------------------------------------------- sample files
SAMPLE_DIR = os.path.join(HERE, "samples")
# key, title, usual place, what it is and what the tool reads, sample file in samples/ (None: described only)
SAMPLES = [
    ("token_gds", "Silicon No. GDS block", "OSxxxx.gds (design folder)",
     "The small GDS block SCL issues for your design on echiphub (e.g. OS0162.gds, about 270 x 60 um). It is "
     "added to your chip unchanged; its top cell name (OS0162) becomes the Silicon No. No sample: every block is "
     "issued for one design only.", None),
    ("chip_gds", "Chip GDS (in pad frame)", "step10_gdsii/results/chip_top_with_padframe.gds",
     "Your finished chip placed in the standard SCL pad frame (frame5mmx5mm etc.), origin (0,0). The tool adds "
     "the block in a free area and checks grid, window, layer 999 and the library cells. No sample: it is your design.",
     None),
    ("requisition", "Requisition form (.docx)", "Silicon_Number_Requisition_OSxxxx.docx (design folder)",
     "The Silicon Number requisition form you get from echiphub. Optional: the tool reads the Silicon No., the "
     "requisition number and the personal details for form section 1, and makes a signed copy. No sample: it "
     "contains personal data.", None),
    ("tapeout_docx", "Tapeout form from echiphub", "Tapeout_Submission_OSxxxx.docx (design folder)",
     "Downloaded from echiphub after you complete tape-out form section 9. The tool checks that it describes this "
     "package (file name, size, MD5, die) and signs it -> Tapeout_Submission_OSxxxx_signed.pdf (upload file 2). "
     "No sample: it contains personal data.", None),
    ("drc_summary", "Core DRC result", "step11_drc/reports/drc_summary.txt",
     "Result of the DRC run on your core. The tool looks for a line 'DRC: PASS' (any other text is ignored). "
     "A file that does not say PASS stops the run (unless Force); a missing file is only a WARN.",
     "my_design/step11_drc/reports/drc_summary.txt"),
    ("lvs_status", "Core LVS result", "step12_lvs/reports/lvs_status.txt",
     "Result of the LVS run on your core. The tool looks for the word 'PASS'. A file that does not say PASS stops "
     "the run (unless Force); a missing file is only a WARN.", "my_design/step12_lvs/reports/lvs_status.txt"),
    ("padframe_log", "Pad-frame log", "step10_gdsii/logs/padframe.log",
     "Optional. Log of the pad-frame assembly. The tool reads the pad table (lines like 'S PAD2 IPAD00 terminal') "
     "and the signal routes (lines like 'clk INP S (x, y) PAD2_OUT IPAD00') to fill in which pad carries which "
     "signal (tape-out form section 6).", "my_design/step10_gdsii/logs/padframe.log"),
    ("sdc", "SDC constraints", "config/*.sdc",
     "Optional. Your timing constraints. The tool reads only the clock period ('set clk_period 50.0' or "
     "'create_clock ... -period 50') to cross-check the frequency you write in tape-out form section 2.",
     "my_design/config/chip_top.sdc"),
    ("signature", "Signature image", "signature.jpeg (design folder)",
     "Optional scan of your signature (.jpeg, .jpg or .png) for the signed forms. Use your own; the tool folder "
     "only has an example signature (shown with 'Open example image').", None),
]


# ------------------------------------------------------------------------------------------- text size
UI_SIZE_DEFAULT = 11                    # window text in pt (the system default is 10); the log uses one size less
UI_SIZE_MIN, UI_SIZE_MAX = 8, 20
UI_CONF = os.path.join(os.path.expanduser("~"), ".config", "silicon_token_gds", "gui.json")


def load_ui():
    try:
        d = json.load(open(UI_CONF, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_ui(**kw):
    """merge window settings (font_size, log_sash) into ~/.config/silicon_token_gds/gui.json"""
    d = load_ui()
    d.update(kw)
    try:
        os.makedirs(os.path.dirname(UI_CONF), exist_ok=True)
        json.dump(d, open(UI_CONF, "w", encoding="utf-8"))
    except OSError:
        pass


def load_ui_size():
    try:
        return min(UI_SIZE_MAX, max(UI_SIZE_MIN, int(load_ui().get("font_size", UI_SIZE_DEFAULT))))
    except (ValueError, TypeError):
        return UI_SIZE_DEFAULT


def save_ui_size(n):
    save_ui(font_size=n)


# ------------------------------------------------------------------------------------------- text mode
def text_mode(design_dir):
    print("SCL tapeout - Silicon No. block + submission files (press Enter to keep the value in [ ])\n")
    d = design_dir or input(f"Design folder [{os.getcwd()}]: ").strip() or os.getcwd()
    v, info = prefill(d)
    if info:
        print(f"  requisition form: Silicon No. {info.get('silicon_no')}, Requisition No. {info.get('requisition_no')}")
    for what, st in flow_status(v):
        print(f"  {what:28s} {st}")
    print(f"  last tapeout run: {last_result(v['out_dir'])}\n")
    for key, label, kind, hlp in FIELDS[1:]:
        ans = input(f"{label} [{v[key]}]: ").strip()
        if ans:
            v[key] = os.path.abspath(os.path.expanduser(ans)) if kind in ("dir", "gds", "docx", "img", "file") else ans
    v["skip_drc"] = input("Test run without DRC? [n]: ").strip().lower().startswith("y")
    err, warn = validate(v)
    for w in warn:
        print("WARNING:", w)
    if err:
        for e in err:
            print("ERROR:", e)
        return 2
    cmd = build_cmd(v)
    print("\nCommand:\n  " + " ".join(shlex.quote(c) for c in cmd) + "\n")
    if input("Run now? [Y/n]: ").strip().lower().startswith("n"):
        return 0
    save_settings(v)
    os.makedirs(effective_out(v), exist_ok=True)
    return subprocess.call(cmd, cwd=effective_out(v))


# ------------------------------------------------------------------------------------------- window
def gui(design_dir):
    import queue
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText
    import tkinter.font as tkfont

    root = tk.Tk()
    root.title("SCL Tapeout - Silicon No. block + submission files")
    # tall enough for every input row and a log of ~14 lines; never taller than the screen (minus the task bar)
    sh = root.winfo_screenheight()
    root.geometry(f"1180x{max(700, min(sh - 90, 1080))}+40+20")
    style = ttk.Style()
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    # text size: every Tk named font follows one size (A- / A+ in the option row, Ctrl +/-/0); the log and lists use
    # mono, one size smaller
    ui = {"size": load_ui_size()}
    mono = tkfont.Font(family="DejaVu Sans Mono", size=ui["size"] - 1)
    mono_bold = tkfont.Font(family="DejaVu Sans Mono", size=ui["size"] - 1, weight="bold")
    size_var = tk.StringVar()

    def apply_size(n, save=True):
        n = min(UI_SIZE_MAX, max(UI_SIZE_MIN, n))
        ui["size"] = n
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont", "TkIconFont",
                     "TkTooltipFont", "TkFixedFont"):
            try:
                tkfont.nametofont(name).configure(size=n)
            except tk.TclError:
                pass
        try:
            tkfont.nametofont("TkSmallCaptionFont").configure(size=n - 1)
        except tk.TclError:
            pass
        mono.configure(size=n - 1)
        mono_bold.configure(size=n - 1)
        size_var.set(f"{n} pt")
        if save:
            save_ui_size(n)
            root.after(50, fit_window)

    def fit_window():
        """window wide/tall enough for the inputs at this text size, never larger than the screen"""
        root.update_idletasks()
        sw, sh_ = root.winfo_screenwidth(), root.winfo_screenheight()
        w = min(sw - 60, max(1180, int(1180 * ui["size"] / 10)))      # 1180 px at the old 10 pt, grows with the text
        h = min(sh_ - 90, max(860, root.winfo_reqheight()))
        root.geometry(f"{w}x{h}")
        root.after(80, place_sash)

    apply_size(ui["size"], save=False)
    for seq, step in (("<Control-plus>", 1), ("<Control-equal>", 1), ("<Control-KP_Add>", 1),
                      ("<Control-minus>", -1), ("<Control-KP_Subtract>", -1)):
        root.bind_all(seq, lambda e, st=step: apply_size(ui["size"] + st))
    root.bind_all("<Control-0>", lambda e: apply_size(UI_SIZE_DEFAULT))
    vars_ = {k: tk.StringVar() for k, *_ in FIELDS}
    entries = {}
    skip_drc, force = tk.BooleanVar(value=False), tk.BooleanVar(value=False)
    info_var, status_var = tk.StringVar(), tk.StringVar(value="Pick the design folder.")
    state = {"proc": None, "start": None, "q": queue.Queue()}

    def values():
        v = {k: vars_[k].get().strip() for k in vars_}
        v["skip_drc"], v["force"] = skip_drc.get(), force.get()
        return v

    def load(d):
        if not d or not os.path.isdir(d):
            return
        v, info = prefill(d)
        for k in vars_:
            vars_[k].set(v[k])
        lines = []
        if info:
            lines.append(f"Requisition form: Silicon No. {info.get('silicon_no') or '?'},  Requisition No. "
                         f"{info.get('requisition_no') or '?'},  type {info.get('design_type') or '?'}")
            if info.get("title"):
                lines.append(f"Design title: {info['title']}")
        else:
            lines.append("Requisition form: not found (optional)")
        lines.append("Flow status: " + ",  ".join(f"{w} {s}" for w, s in flow_status(v)))
        pi = os.path.join(v["out_dir"], "project_info.json")
        lines.append("Last tapeout run: " + last_result(v["out_dir"]) + "     Project info (form section 2): "
                     + ("present" if os.path.isfile(pi) else "missing - press 'Project info (sec. 2)'"))
        info_var.set("\n".join(lines))
        status_var.set("Values prefilled - check them, then press Run tapeout.")
        for ms in (50, 600):
            root.after(ms, lambda: [e.xview_moveto(1.0) for e in entries.values()])

    sample_first = {}

    def build_padlog():
        """search the files a pad-frame log is built from, show them, build it (padframe_log.py) and use it"""
        v = values()
        if not os.path.isdir(v["design_dir"]):
            messagebox.showinfo("Pad-frame log", "Pick the design folder first.")
            return
        out = os.path.join(v["out_dir"], "padframe_generated.log")
        cmd = [sys.executable, PADLOG, "--design-dir", v["design_dir"], "--out", out]
        if v.get("pdk_root"):
            cmd += ["--pdk-root", v["pdk_root"]]
        if v.get("chip_gds") and os.path.isfile(v["chip_gds"]):
            cmd += ["--chip-gds", v["chip_gds"]]
        state["pf_out"] = out
        stream(cmd, HERE, "Pad-frame log")

    def sample_window():
        """what each input file is, where it usually is, what the tool reads from it, and a sample to look at or save"""
        top = tk.Toplevel(root)
        top.title("Sample files - what each input looks like")
        top.geometry("1240x660")
        left = ttk.Frame(top, padding=(10, 10, 4, 10))
        left.pack(side="left", fill="y")
        ttk.Label(left, text="Input files").pack(anchor="w")
        lst = tk.Listbox(left, width=30, exportselection=False, font=tkfont.nametofont("TkDefaultFont"))
        lst.pack(fill="y", expand=True, pady=(4, 0))
        for key, title, *_ in SAMPLES:
            lst.insert("end", "  " + title)
        right = ttk.Frame(top, padding=(4, 10, 10, 10))
        right.pack(side="left", fill="both", expand=True)
        txt = ScrolledText(right, font=mono, wrap="none")
        txt.tag_configure("h", font=mono_bold)
        txt.tag_configure("note", foreground="#1f3d7a")
        txt.pack(fill="both", expand=True)
        bb = ttk.Frame(right)
        bb.pack(fill="x", pady=(8, 0))
        cur = {"file": None}

        def show(_=None):
            i = lst.curselection()
            if not i:
                return
            key, title, usual, what, fname = SAMPLES[i[0]]
            txt.configure(state="normal")
            txt.delete("1.0", "end")
            txt.insert("end", title + "\n", "h")
            txt.insert("end", f"Usual place : {usual}\n")
            txt.insert("end", "In the window: the field '" + next(lb for k, lb, *_ in FIELDS if k == key) +
                       "' (Browse... or Search)\n\n")
            for line in textwrap.wrap(what, 100):
                txt.insert("end", line + "\n", "note")
            cur["file"] = os.path.join(SAMPLE_DIR, fname) if fname else None
            if cur["file"] and os.path.isfile(cur["file"]):
                txt.insert("end", f"\n----- sample: samples/{fname} (made-up design my_chip, in the real format) -----\n", "h")
                txt.insert("end", open(cur["file"], errors="replace").read())
            elif key == "signature":
                cur["file"] = os.path.join(HERE, "example_signature.jpeg")
                txt.insert("end", "\nExample image: example_signature.jpeg in the tool folder.\n")
            else:
                txt.insert("end", "\n(no sample file - see the text above)\n")
            txt.configure(state="disabled")
            save_btn.configure(state="normal" if cur["file"] and key != "signature" else "disabled")
            img_btn.configure(state="normal" if key == "signature" else "disabled")

        def save_copy():
            if not cur["file"]:
                return
            d = vars_["design_dir"].get() or os.path.expanduser("~")
            p = filedialog.asksaveasfilename(parent=top, initialdir=d if os.path.isdir(d) else os.path.expanduser("~"),
                                             initialfile="sample_" + os.path.basename(cur["file"]))
            if p:
                shutil.copyfile(cur["file"], p)
                status_var.set(f"Sample saved: {p}")

        save_btn = ttk.Button(bb, text="Save a copy...", command=save_copy)
        save_btn.pack(side="left")
        img_btn = ttk.Button(bb, text="Open example image", command=lambda: open_path(cur["file"]) if cur["file"] else None)
        img_btn.pack(side="left", padx=6)
        ttk.Label(bb, text="Made-up design my_chip, real file format. Your files come from your own runs.",
                  foreground="#666").pack(side="left", padx=10)
        ttk.Button(bb, text="Close", command=top.destroy).pack(side="right")
        lst.bind("<<ListboxSelect>>", show)
        start = next((n for n, (k, *_) in enumerate(SAMPLES) if k == sample_first.get("key", "lvs_status")), 0)
        lst.selection_set(start)
        lst.see(start)
        show()

    def search_dialog(key):
        d = vars_["design_dir"].get()
        if not os.path.isdir(d):
            messagebox.showinfo("Search", "Pick the design folder first.")
            return
        label = next(lb for k, lb, *_ in FIELDS if k == key)
        status_var.set(f"Searching {label} in {d} ...")
        root.update_idletasks()
        cands = find_candidates(d, key)
        status_var.set(f"{len(cands)} file(s) found for {label}.")
        if not cands:
            messagebox.showinfo("Search", f"No file for '{label}' found in\n{d}\n\nUse Browse... to pick it.")
            return
        top = tk.Toplevel(root)
        top.title(f"Search: {label}")
        top.transient(root)
        ttk.Label(top, text=f"Files that can be '{label}' (best first; the usual place is listed first). "
                            "Double-click or press Use.", padding=(10, 8)).pack(anchor="w")
        lst = tk.Listbox(top, width=120, height=min(14, max(4, len(cands))), font=mono)
        lst.pack(fill="both", expand=True, padx=10)
        for p, ok, verdict in cands:
            when = datetime.datetime.fromtimestamp(os.path.getmtime(p)).strftime("%d-%m-%Y %H:%M")
            rel = os.path.relpath(p, d)
            lst.insert("end", f"{'  ' if ok else '! '}{rel:70s} {when}  {verdict}")
            if not ok:
                lst.itemconfig("end", foreground="#c62828")
        cur = vars_[key].get()
        sel = next((i for i, (p, *_) in enumerate(cands) if os.path.normpath(p) == os.path.normpath(cur or "-")), 0)
        lst.selection_set(sel)
        lst.see(sel)

        def use(_=None):
            i = lst.curselection()
            if i:
                vars_[key].set(cands[i[0]][0])
                status_var.set(f"{label}: {os.path.relpath(cands[i[0]][0], d)}")
                if key in ("drc_summary", "lvs_status"):
                    v = values()
                    info_lines = info_var.get().splitlines()
                    info_var.set("\n".join(("Flow status: " + ",  ".join(f"{w} {s}" for w, s in flow_status(v)))
                                           if l.startswith("Flow status:") else l for l in info_lines))
                if key == "token_gds":
                    vars_["silicon_no"].set(re.sub(r"\.gds$", "", os.path.basename(cands[i[0]][0])))
            top.destroy()
        lst.bind("<Double-Button-1>", use)
        bb = ttk.Frame(top, padding=8)
        bb.pack(fill="x")
        ttk.Label(bb, text="! (red) = the content does not look right (e.g. no PASS line)", foreground="#666").pack(side="left")
        ttk.Button(bb, text="Cancel", command=top.destroy).pack(side="right")
        ttk.Button(bb, text="Use", command=use).pack(side="right", padx=6)
        top.grab_set()

    # ---- layout: the inputs (upper) and the status lines + buttons + log (lower) share the window through a divider
    # that can be dragged (double-click: big log / normal): the buttons always stay visible; position kept in gui.json
    ttk.Label(root, textvariable=status_var, relief="sunken", anchor="w", padding=(8, 3)).pack(fill="x", side="bottom")
    paned = tk.PanedWindow(root, orient="vertical", sashwidth=9, sashrelief="raised", bd=0, opaqueresize=True,
                           sashcursor="sb_v_double_arrow")
    paned.pack(fill="both", expand=True)
    upper = ttk.Frame(paned)
    lower = ttk.Frame(paned)
    paned.add(upper, stretch="never", minsize=0)
    paned.add(lower, stretch="always", minsize=70)
    sash = {"user": load_ui().get("log_sash")}      # y of the divider chosen by the user (None: fit the inputs)

    def place_sash():
        root.update_idletasks()
        full = upper.winfo_reqheight()
        # the lower part never gets smaller than status lines + buttons + 4 log lines
        paned.paneconfigure(lower, minsize=max(70, lower.winfo_reqheight() - log.winfo_reqheight() + 4 * mono.metrics("linespace")))
        y = full if sash["user"] is None else max(0, min(int(sash["user"]), full))
        try:
            paned.sash_place(0, 0, y)
        except tk.TclError:
            pass

    def sash_released(_=None):
        try:
            y = paned.sash_coord(0)[1]
        except tk.TclError:
            return
        sash["user"] = None if y >= upper.winfo_reqheight() - 4 else y
        save_ui(log_sash=sash["user"])

    def sash_toggle(_=None):
        try:
            y = paned.sash_coord(0)[1]
        except tk.TclError:
            return
        sash["user"] = None if y < upper.winfo_reqheight() // 3 else 0      # small log -> big log -> back
        save_ui(log_sash=sash["user"])
        place_sash()
    paned.bind("<ButtonRelease-1>", sash_released)
    paned.bind("<Double-Button-1>", sash_toggle)

    # ---- form
    frm = ttk.LabelFrame(upper, text=" Inputs (prefilled from the design folder) ", padding=8)
    frm.pack(fill="x", padx=10, pady=(10, 4))
    for r, (key, label, kind, hlp) in enumerate(FIELDS):
        ttk.Label(frm, text=label).grid(row=r, column=0, sticky="w", padx=(0, 8), pady=2)
        if kind in ("choice", "deliv"):
            vals = ("auto", "on", "off") if kind == "choice" else ("20+20", "40-dies", "40-packages", "")
            w = ttk.Combobox(frm, textvariable=vars_[key], values=vals, state="readonly", width=14)
            w.grid(row=r, column=1, sticky="w", pady=2)
        else:
            w = ttk.Entry(frm, textvariable=vars_[key], width=88)
            w.grid(row=r, column=1, sticky="we", pady=2)
            entries[key] = w
        if kind in ("dir", "gds", "docx", "img", "file"):
            cell = ttk.Frame(frm)
            cell.grid(row=r, column=2, padx=4, sticky="w")

            def browse(k=key, kd=kind):
                start = vars_[k].get() or vars_["design_dir"].get() or os.path.expanduser("~")
                start = start if os.path.isdir(start) else os.path.dirname(start)
                if kd == "dir":
                    p = filedialog.askdirectory(initialdir=start)
                else:
                    ft = {"gds": [("GDSII", "*.gds")], "docx": [("Word", "*.docx")],
                          "img": [("images", "*.jpeg *.jpg *.png")],
                          "file": [{"sdc": ("SDC", "*.sdc"), "padframe_log": ("logs", "*.log")}.get(k, ("text", "*.txt *.log *.rpt"))]}[kd]
                    p = filedialog.askopenfilename(initialdir=start, filetypes=ft + [("all", "*")])
                if p:
                    vars_[k].set(p)
                    if k == "design_dir":
                        load(p)
            ttk.Button(cell, text="Browse...", command=browse).pack(side="left")
            if key in SEARCH:
                ttk.Button(cell, text="Search", width=7, command=lambda k=key: search_dialog(k)).pack(side="left", padx=(4, 0))
            if key == "padframe_log":
                ttk.Button(cell, text="Build", width=6, command=lambda: build_padlog()).pack(side="left", padx=(4, 0))
        ttk.Label(frm, text=hlp, foreground="#666").grid(row=r, column=3, sticky="w")
    frm.columnconfigure(1, weight=1)
    opt = ttk.Frame(frm)
    opt.grid(row=len(FIELDS), column=0, columnspan=4, sticky="w", pady=(6, 0))
    ttk.Checkbutton(opt, text="Test run (no DRC; writes to step14_tapeout/test_run)", variable=skip_drc).pack(side="left")
    ttk.Checkbutton(opt, text="Force (go on when a DRC/LVS result does not say PASS)", variable=force).pack(side="left", padx=20)
    ttk.Button(opt, text="Reload values", command=lambda: load(vars_["design_dir"].get())).pack(side="left", padx=20)
    ttk.Label(opt, text="Text size").pack(side="left", padx=(20, 4))
    ttk.Button(opt, text="A-", width=3, command=lambda: apply_size(ui["size"] - 1)).pack(side="left")
    ttk.Label(opt, textvariable=size_var, width=6, anchor="center").pack(side="left")
    ttk.Button(opt, text="A+", width=3, command=lambda: apply_size(ui["size"] + 1)).pack(side="left")

    ttk.Label(lower, textvariable=info_var, justify="left", foreground="#1f3d7a", padding=(12, 2)).pack(fill="x")

    # ---- buttons
    bar = ttk.Frame(lower, padding=(10, 4))
    bar.pack(fill="x")

    def append(text):
        tag = ("pass" if "[PASS" in text or "[ OK ]" in text or "PACKAGE: PASS" in text or "DEPENDENCY CHECK: PASS" in text else
               "fail" if "FAIL" in text or "ERROR" in text or "Traceback" in text else
               "warn" if "[WARN" in text else "action" if "[ACTION" in text else
               "head" if text.startswith("==") else None)
        log.insert("end", text, tag)
        log.see("end")

    def stream(cmd, cwd, title):
        if state["proc"]:
            messagebox.showinfo("Busy", "A run is still going on.")
            return
        log.delete("1.0", "end")
        append(f"$ {' '.join(shlex.quote(c) for c in cmd)}\n\n")
        try:
            p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1)
        except OSError as e:
            append(f"ERROR: {e}\n")
            return
        state["proc"], state["start"], state["title"] = p, time.time(), title

        def reader():
            for line in p.stdout:
                state["q"].put(line)
            p.wait()
            state["q"].put(None)
        threading.Thread(target=reader, daemon=True).start()

    def poll():
        try:
            while True:
                line = state["q"].get_nowait()
                if line is None:
                    p = state["proc"]
                    rc = p.returncode
                    state["proc"] = None
                    txt = log.get("1.0", "end")
                    verdict = next((l.strip() for l in reversed(txt.splitlines())
                                    if l.strip().startswith(("TAPEOUT PACKAGE", "DEPENDENCY CHECK", "PADFRAME LOG", "NEXT:",
                                                             "ALL STAGES DONE"))), f"exit code {rc}")
                    if state["title"] == "Tapeout" and rc == 3:
                        verdict = "REFUSED - the echiphub form is already filled for this version (see the log)"
                    status_var.set(f"{state['title']} finished: {verdict}")
                    if state["title"] == "Pad-frame log" and rc == 0 and os.path.isfile(state.get("pf_out") or ""):
                        vars_["padframe_log"].set(state["pf_out"])
                    load(vars_["design_dir"].get()) if state["title"] in ("Tapeout", "Documents") else None
                    if not os.environ.get("STG_GUI_AUTORUN") and state["title"] != "Status":
                        (messagebox.showinfo if rc == 0 else messagebox.showwarning)(state["title"], verdict)
                    break
                append(line)
        except queue.Empty:
            pass
        if state["proc"]:
            el = int(time.time() - state["start"])
            last = log.get("end-2l", "end-1c").strip()
            hint = "  (the SCL DRC deck takes about 4 minutes)" if "== 4 DRC" in log.get("1.0", "end") and \
                "== 5 MD5" not in log.get("1.0", "end") else ""
            status_var.set(f"{state['title']} running ... {el // 60}:{el % 60:02d}{hint}")
        root.after(150, poll)

    def run_tapeout():
        v = values()
        err, warn = validate(v)
        if err:
            messagebox.showerror("Please correct", "\n".join(err))
            return
        if warn and not messagebox.askyesno("Please check", "\n".join(warn) + "\n\nContinue anyway?"):
            return
        names = f"{v['silicon_no']}_{v['design_name']}_{v['date']}_{v['version']}"
        out = effective_out(v)
        sub = os.path.join(out, "submission")
        old = sorted(os.listdir(sub)) if os.path.isdir(sub) else []
        msg = (f"TEST RUN without DRC into\n  {out}\n(the real submission/ folder is not touched)" if v["skip_drc"] else
               f"Build the tapeout files\n\n  {names}.gds\n  {names}_drc.txt\n  {names}_md5.txt\n\n"
               f"in {out}/submission ?\n(about 5 minutes with the DRC)")
        if old and not v["skip_drc"]:
            msg += ("\n\nsubmission/ already holds:\n  " + "\n  ".join(old) +
                    "\nThey will be REPLACED (new GDS = new md5; upload all 3 new files together).")
        if not messagebox.askyesno("Run tapeout", msg):
            return
        save_settings(v)
        os.makedirs(out, exist_ok=True)
        stream(build_cmd(v), out, "Tapeout")

    def check_deps():
        stream(["bash", CHECK], HERE, "Dependency check")

    def stop():
        if state["proc"] and messagebox.askyesno("Stop", "Stop the running job?"):
            state["proc"].terminate()

    def show_cmd():
        v = values()
        c = " ".join(shlex.quote(x) for x in build_cmd(v))
        root.clipboard_clear()
        root.clipboard_append(c)
        log.delete("1.0", "end")
        append("Command (copied to the clipboard):\n\n" + c.replace(" --", " \\\n    --") + "\n")

    def show_file(rel, title):
        p = os.path.join(vars_["out_dir"].get(), rel)
        if not os.path.isfile(p):
            messagebox.showinfo(title, f"{p}\ndoes not exist yet - run the tapeout first.")
            return
        top = tk.Toplevel(root)
        top.title(f"{title} - {p}")
        top.geometry("1100x700")
        t = ScrolledText(top, font=mono, wrap="none")
        t.pack(fill="both", expand=True)
        t.insert("1.0", open(p, errors="ignore").read())
        t.configure(state="disabled")

    def open_submission():
        p = os.path.join(vars_["out_dir"].get(), "submission")
        if not os.path.isdir(p) or not os.listdir(p):
            messagebox.showinfo("Submission", f"{p}\nis empty - run the tapeout (without 'Test run') first.")
            return
        if not open_path(p):
            messagebox.showinfo("Submission folder", p)

    def view_klayout():
        gds, db = result_files(vars_["out_dir"].get())
        if not gds:
            messagebox.showinfo("KLayout", "No final GDS yet - run the tapeout first.")
            return
        lyp = os.path.join(vars_["pdk_root"].get(), PDK_LYP[pdk_kind(vars_["pdk_root"].get())])
        cmd = ["klayout", gds] + (["-m", db] if db else []) + (["-l", lyp] if os.path.isfile(lyp) else [])
        subprocess.Popen(cmd)

    def open_requisition_pdf():
        out = vars_["out_dir"].get()
        found = sorted(glob.glob(os.path.join(out, "submission", "Tapeout_Submission_*_signed.pdf")))
        if not found:
            messagebox.showinfo("Signed tapeout form", "Not made yet: download Tapeout_Submission_<SN>.docx from "
                                "echiphub after form section 9 into the design folder, then run the tapeout again.")
        elif not open_path(found[-1]):
            messagebox.showinfo("Signed tapeout form", found[-1])

    def edit_project_info():
        """form section 2: introduction, frequency, device application, workflow -> <out_dir>/project_info.json"""
        out = vars_["out_dir"].get()
        if not out:
            messagebox.showinfo("Project information", "Pick the design folder first.")
            return
        path = os.path.join(out, "project_info.json")
        try:
            pi = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            pi = {"technology_node": "SCL 0.8 µm" if pdk_kind(vars_["pdk_root"].get()) == "cp8d" else "SCL 1.2 µm",
                  "asic_type": "Digital", "introduction": "", "frequency": "",
                  "device_application": "", "workflow": []}
        top = tk.Toplevel(root)
        top.title(f"Project information (tapeout form section 2) - {path}")
        top.geometry("980x640")
        ents = {}
        for r, (k, lab) in enumerate((("technology_node", "Technology node"), ("asic_type", "ASIC type"),
                                      ("frequency", "Frequency"), ("device_application", "Device application"))):
            ttk.Label(top, text=lab).grid(row=r, column=0, sticky="w", padx=8, pady=3)
            ents[k] = tk.StringVar(value=pi.get(k, ""))
            ttk.Entry(top, textvariable=ents[k], width=60).grid(row=r, column=1, sticky="w", pady=3)
        ttk.Label(top, text="Introduction").grid(row=4, column=0, sticky="nw", padx=8)
        intro = ScrolledText(top, height=9, wrap="word")
        intro.grid(row=4, column=1, sticky="nsew", pady=3, padx=(0, 8))
        intro.insert("1.0", pi.get("introduction", ""))
        ttk.Label(top, text="Workflow\n(one step per line)").grid(row=5, column=0, sticky="nw", padx=8)
        wf = ScrolledText(top, height=12, wrap="word")
        wf.grid(row=5, column=1, sticky="nsew", pady=3, padx=(0, 8))
        wf.insert("1.0", "\n".join(pi.get("workflow", [])))
        top.columnconfigure(1, weight=1)
        top.rowconfigure(4, weight=1)
        top.rowconfigure(5, weight=1)

        def save():
            pi.update({k: v.get().strip() for k, v in ents.items()})
            pi["introduction"] = intro.get("1.0", "end").strip()
            pi["workflow"] = [re.sub(r"^\s*\d+[.)]\s*", "", l).strip() for l in wf.get("1.0", "end").splitlines() if l.strip()]
            os.makedirs(out, exist_ok=True)
            json.dump(pi, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
            status_var.set(f"saved {path}")
            top.destroy()
        ttk.Button(top, text="Save", command=save).grid(row=6, column=1, sticky="e", padx=8, pady=8)

    def open_form_pdf():
        out = vars_["out_dir"].get()
        found = sorted(glob.glob(os.path.join(out, "submission", "supporting", "*_tapeout_form.pdf"))) or \
            sorted(glob.glob(os.path.join(out, "results", "*_tapeout_form.pdf")))
        if not found:
            messagebox.showinfo("Signed form", "No signed form yet - run the tapeout (with a signature image) first.")
        elif not open_path(found[-1]):
            messagebox.showinfo("Signed form", found[-1])

    def drc_report():
        out = vars_["out_dir"].get()
        found = sorted(glob.glob(os.path.join(out, "submission", "*_drc.txt"))) or \
            sorted(glob.glob(os.path.join(out, "results", "*_drc.txt")))
        show_file(os.path.relpath(found[-1], out) if found else os.path.join("results", "(no _drc.txt)"), "DRC report")

    bar2 = ttk.Frame(lower, padding=(10, 0, 10, 4))
    bar2.pack(fill="x", after=bar)
    def show_status():
        v = values()
        if not v["design_dir"]:
            messagebox.showinfo("Status", "Pick the design folder first.")
            return
        stream([sys.executable, TOOL, "--design-dir", v["design_dir"], "--out-dir", v["out_dir"],
                "--pdk-root", v["pdk_root"], "--status"] + input_args(v), HERE, "Status")

    def form_only_run():
        v = values()
        if not os.path.isfile(os.path.join(v["out_dir"], "reports", "integration_report.json")):
            messagebox.showinfo("Documents", "Run the tapeout first.")
            return
        cmd = [sys.executable, TOOL, "--design-dir", v["design_dir"], "--out-dir", v["out_dir"], "--form-only"] + input_args(v)
        if v.get("deliverable"):
            cmd += ["--deliverable", v["deliverable"]]
        if v.get("signature"):
            cmd += ["--signature", v["signature"]]
        stream(cmd, HERE, "Documents")

    def open_report():
        found = sorted(glob.glob(os.path.join(vars_["out_dir"].get(), "reports", "TAPEOUT_REPORT_*.pdf")))
        if not found:
            messagebox.showinfo("Tapeout report", "No report yet - run the tapeout first.")
        elif not open_path(found[-1]):
            messagebox.showinfo("Tapeout report", found[-1])

    for text, cmd in (("Check dependencies", check_deps), ("Status", show_status),
                      ("Project info (sec. 2)", edit_project_info),
                      ("Run tapeout", run_tapeout), ("Remake documents", form_only_run), ("Stop", stop),
                      ("Show command", show_cmd), ("Sample files", sample_window)):
        ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=3)
    ttk.Label(bar2, text="Results:").pack(side="left", padx=(3, 6))
    for text, cmd in (("Checklist", lambda: show_file(os.path.join("reports", "tapeout_checklist.md"), "Checklist")),
                      ("Form prefill", lambda: show_file(os.path.join("reports", "tapeout_form_prefill.txt"), "Form prefill")),
                      ("DRC report", drc_report),
                      ("Tapeout report", open_report),
                      ("Form summary (PDF)", lambda: open_form_pdf()),
                      ("Signed tapeout form", open_requisition_pdf),
                      ("Open submission folder", open_submission), ("View in KLayout", view_klayout)):
        ttk.Button(bar2, text=text, command=cmd).pack(side="left", padx=3)

    # ---- log
    ttk.Label(lower, text="Log  -  drag the bar under the inputs to make it larger or smaller (double-click that bar: big log / normal)",
              foreground="#666", padding=(12, 2, 0, 0)).pack(fill="x")
    log = ScrolledText(lower, font=mono, height=10, wrap="none")
    log.pack(fill="both", expand=True, padx=10, pady=(2, 4))
    for tag, col in (("pass", "#1a7f37"), ("fail", "#c62828"), ("warn", "#b26a00"), ("action", "#1f4fbf"),
                     ("head", "#000000")):
        log.tag_configure(tag, foreground=col)
    log.tag_configure("head", font=mono_bold)

    log.insert("end", "1. Design folder: Browse... (or start with:  python3 silicon_token_gds_gui.py <design folder>)\n"
                      "2. Check the prefilled values (blue text: requisition form and flow status)\n"
                      "3. Check dependencies (first time on a machine), then Run tapeout\n"
                      "4. Enter the form values (Form prefill) on echiphub; after section 9 download\n"
                      "   Tapeout_Submission_<SN>.docx into the design folder and press 'Remake documents' (signs it)\n"
                      "5. Submit Final Design: upload the 4 files in submission/\n")
    if design_dir:
        vars_["design_dir"].set(os.path.abspath(design_dir))
        load(design_dir)
    if os.environ.get("STG_GUI_AUTORUN") == "deps":       # used for testing / screenshots
        root.after(500, check_deps)
    elif os.environ.get("STG_GUI_AUTORUN") == "run":      # full tapeout run without the confirmation dialogs (testing)
        def autorun_full():
            v = values()
            err, _ = validate(v)
            if err:
                log.insert("end", "AUTORUN: " + "; ".join(err) + "\n", "fail")
                return
            save_settings(v)
            os.makedirs(effective_out(v), exist_ok=True)
            stream(build_cmd(v), effective_out(v), "Tapeout")
        root.after(800, autorun_full)
    elif os.environ.get("STG_GUI_AUTORUN", "").startswith("sash:"):     # place the divider like a drag (testing)
        root.after(900, lambda: (sash.update(user=int(os.environ["STG_GUI_AUTORUN"].split(":", 1)[1])), place_sash()))
    elif os.environ.get("STG_GUI_AUTORUN") == "padlog":                # press Build on the pad-frame log row (testing)
        root.after(900, build_padlog)
    elif os.environ.get("STG_GUI_AUTORUN", "").startswith("samples"):  # open the Sample files window (testing)
        sample_first["key"] = (os.environ["STG_GUI_AUTORUN"].split(":") + ["lvs_status"])[1]
        root.after(900, sample_window)
    elif os.environ.get("STG_GUI_AUTORUN", "").startswith("status"):   # press Status (optionally with sash:<y>) (testing)
        parts = os.environ["STG_GUI_AUTORUN"].split(":")
        if len(parts) == 2:
            root.after(900, lambda: (sash.update(user=int(parts[1])), place_sash()))
        root.after(1200, show_status)
    elif os.environ.get("STG_GUI_AUTORUN", "").startswith("drag:"):     # mouse drag of the divider (testing)
        def drag_test(to=int(os.environ["STG_GUI_AUTORUN"].split(":", 1)[1])):
            y0 = paned.sash_coord(0)[1]
            paned.event_generate("<ButtonPress-1>", x=60, y=y0 + 4)
            paned.event_generate("<B1-Motion>", x=60, y=to, state=256)
            paned.event_generate("<ButtonRelease-1>", x=60, y=to, state=256)
            root.after(300, lambda: print("DRAG", y0, "->", paned.sash_coord(0)[1], "saved", load_ui().get("log_sash"), flush=True))
        root.after(1200, drag_test)
    elif os.environ.get("STG_GUI_AUTORUN", "").startswith("size:"):     # set the text size like A-/A+ (testing)
        root.after(700, lambda: apply_size(int(os.environ["STG_GUI_AUTORUN"].split(":", 1)[1]), save=False) or root.after(300, fit_window))
    elif os.environ.get("STG_GUI_AUTORUN", "").startswith("search:"):   # open one Search dialog (testing)
        root.after(900, lambda: search_dialog(os.environ["STG_GUI_AUTORUN"].split(":", 1)[1]))
    elif os.environ.get("STG_GUI_AUTORUN") == "test":     # test run without DRC (writes only to .../test_run)
        def autotest():
            skip_drc.set(True)
            v = values()
            os.makedirs(effective_out(v), exist_ok=True)
            stream(build_cmd(v), effective_out(v), "Tapeout")
        root.after(500, autotest)
    root.after(150, poll)
    root.after(200, fit_window)
    root.mainloop()
    return 0


def ensure_dependencies():
    """First start on a machine: check_deps.sh --quiet; if a program/module is missing, run the installer (downloads
    KLayout, pip klayout, LaTeX, python3-tk; asks for the sudo password in this terminal). Skip with --no-install
    or STG_NO_AUTO_INSTALL=1. A missing PDK cannot be downloaded (echiphub login) - only reported."""
    if "--no-install" in sys.argv or os.environ.get("STG_NO_AUTO_INSTALL") == "1" or not os.path.isfile(CHECK):
        return
    env = dict(os.environ, PDK_ROOT=DEFAULT_PDK)
    r = subprocess.run(["bash", CHECK, "--quiet"], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    if r.returncode == 0:
        return
    print(r.stdout.strip())
    if r.returncode == 1:
        print("Installing the missing dependencies (one time on this machine; sudo password may be asked) ...")
        subprocess.run(["bash", CHECK, "--install"], env=env)
        r = subprocess.run(["bash", CHECK, "--quiet"], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
        print(r.stdout.strip())
    if r.returncode == 3:
        print("Set the PDK_ROOT field in the window (or export PDK_ROOT=<...>/open_pdks) before running the tapeout.")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    design = args[0] if args else ""
    ensure_dependencies()
    if "--text" in sys.argv:
        return text_mode(design)
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print("No display found - starting the terminal version (--text).")
        return text_mode(design)
    try:
        import tkinter  # noqa: F401
    except ImportError:
        print("python3-tk is missing (sudo apt install python3-tk) - starting the terminal version (--text).")
        return text_mode(design)
    return gui(design)


if __name__ == "__main__":
    sys.exit(main())
