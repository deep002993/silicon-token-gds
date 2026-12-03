#!/usr/bin/env python3
# ----------------------------------------------------------------------------
#  Author       : Deepak
#  Designation  : Sr. VLSI Engineer
#  Organization : NIELIT CoE
# ----------------------------------------------------------------------------
"""padframe_log.py - build the pad-frame log (which signal is on which SCL pad) from the design files.

The tape-out form (section 6) lists every pad with its use. Silicon Token GDS reads that from a pad-frame log; if a
flow does not write one, this script builds it. It searches the design folder for the files it needs, shows which
are present, then builds the log step by step:

  1. FILES   chip GDS (with the pad frame), SCL frame GDS of the die size, and - if there is one - a routed DEF that
             contains the pad instances (OpenROAD / OpenLane pad placement)
  2. PADS    every pad instance of the chip; its SCL name (PAD1 ... PAD44, PVDD01/PVSS01 per side) comes from the
             frame GDS label at the same place
  3. SIGNALS which signal is on which pad:
             A) from the routed DEF: each net that joins a chip port to a pad (exact, when the DEF has the pads), or
             B) from the chip GDS: metal1 / via1 / metal2 connectivity from each core pin label to the pad it reaches
  4. WRITE   the log in the format the tool reads, then read it back with the tool's own reader as a check

Usage:
  python3 padframe_log.py --design-dir <design> [--chip-gds <gds>] [--def <def>] [--pdk-root <open_pdks>]
                          [--out <design>/step14_tapeout/padframe_generated.log] [--source auto|def|gds]
Exit code 0 = log written and read back, 1 = could not build it (see the messages), 2 = bad arguments.
"""
import argparse
import collections
import datetime
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import pya
    import silicon_token_gds as stg
except ImportError as e:
    sys.exit(f"ERROR: {e} - run check_deps.sh --install (or use the system python3: /usr/bin/python3)")

PAD_RX = re.compile(r"^(A?IPAD\w*|OPAD\w*|BPD\w*|PVDD01|PVSS01|SPAD\w*)$")
SKIP_DIRS = {"history", "obj_dir", "__pycache__", "node_modules"}
LAYERS = {"metal1": (8, 0), "via1": (9, 0), "metal2": (10, 0)}
TEXT_LAYERS = {"metal1": (8, 7), "metal2": (10, 7)}
NOT_SIGNAL = re.compile(r"^(PAD\d+(_OUT)?|VDD\d*|VSS\d*|GND|GROUND|IN\d|OUT\d|PADIN|EN|ENB|A|Y)$", re.I)


def say(s=""):
    print(s, flush=True)


def walk(design_dir, patterns, max_depth=6):
    d = os.path.abspath(design_dir)
    for root, dirs, files in os.walk(d):
        depth = root[len(d):].count(os.sep)
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith((".", "backup")) and depth < max_depth]
        for f in files:
            if any(re.fullmatch(p, f, re.I) for p in patterns):
                yield os.path.join(root, f)


def gds_info(path):
    """(die mm or None, pad instances, has SCL frame cell, top cell) of a GDS - what makes it a chip in a pad frame"""
    try:
        ly = pya.Layout()
        ly.read(path)
    except Exception:
        return None
    tops = ly.top_cells()
    if not tops:
        return None
    top = max(tops, key=lambda c: c.bbox().area())
    bb = top.dbbox()
    n = round(bb.width() / 1000)
    die = n if (bb.left == 0 and bb.bottom == 0 and bb.width() == bb.height() and n in (1, 2, 3, 4, 5)
                and abs(bb.width() - n * 1000) < 1e-6) else None
    frame = any(re.fullmatch(r"frame\dmmx\dmm", c.name) for c in ly.each_cell())
    npad = 0                                                  # placements of SCL pad cells
    for c in ly.each_cell():
        if PAD_RX.match(c.name):
            for pi in c.each_parent_inst():
                npad += pi.child_inst().size()
    return die, npad, frame, top.name


def find_chip_gds(design_dir, report=None):
    """the chip GDS with the pad frame, whatever its name and folder: every GDS of the design folder is opened and
    the one that is a 1-5 mm square die at (0,0) with SCL pads (or the SCL frame cell) wins; a framed copy
    (*_sclframe.gds) and the newest file are preferred"""
    cands = []
    for p in walk(design_dir, [r".*\.gds"]):
        b = os.path.basename(p)
        if re.fullmatch(r"OS\d{4}(_.*)?\.gds", b, re.I) and not re.search(r"_\d{8}_v\d+", b):
            continue                                          # SCL Silicon No. block
        if "step14_tapeout" in p or os.path.getsize(p) > 500_000_000:
            continue                                          # our own tape-out outputs / huge files
        cands.append(p)
    scored = []
    for p in cands:
        info = gds_info(p)
        if info is None:
            continue
        die, npad, frame, top = info
        ok = bool(die and (npad or frame))
        scored.append(((not ok, not p.endswith("_sclframe.gds"), -npad, -os.path.getmtime(p)), p, die, npad, frame, top))
    scored.sort(key=lambda x: x[0])
    if report is not None:
        report.extend(scored)
    return scored[0][1] if scored and not scored[0][0][0] else None


def find_pad_def(design_dir):
    """routed DEF that contains pad instances (COMPONENTS with SCL pad cells), newest first"""
    out = []
    for p in walk(design_dir, [r".*\.def"]):
        try:
            if os.path.getsize(p) > 300_000_000:
                continue
            head = open(p, errors="ignore").read()             # whole file: COMPONENTS can be very long (fillers)
        except OSError:
            continue
        comp = re.search(r"^COMPONENTS\s+\d+\s*;(.*?)^END COMPONENTS", head, re.M | re.S)
        if comp and re.search(r"-\s+\S+\s+(A?IPAD\w*|OPAD\w*|PVDD01|PVSS01)\s", comp.group(1)):
            out.append(p)
    # the routed DEF is the final netlist: prefer it over floorplan / placement / cts DEFs, then the newest
    routed = lambda p: bool(re.search(r"rout|_rt[._]", os.path.basename(p) + os.path.dirname(p).split(os.sep)[-1], re.I))
    out.sort(key=lambda p: (not routed(p), -os.path.getmtime(p)))
    return out[0] if out else None


def pad_instances(ly, top):
    """[(cell name, origin (x, y) in um, DBox in um) in top coordinates] of every SCL pad below top"""
    pads = []

    def rec(cell, trans):
        for inst in cell.each_inst():
            child = ly.cell(inst.cell_index)
            for k in range(inst.size()):
                t = trans * (inst.cplx_trans if inst.size() == 1 else
                             pya.ICplxTrans(inst.cplx_trans.rot, inst.cplx_trans.is_mirror(),
                                            inst.cplx_trans.disp + inst.a * (k % max(inst.na, 1)) + inst.b * (k // max(inst.na, 1))))
                if PAD_RX.match(child.name):
                    pads.append((child.name, (round(t.disp.x * ly.dbu, 3), round(t.disp.y * ly.dbu, 3)),
                                 child.bbox().transformed(t).to_dtype(ly.dbu)))
                elif child.child_cells():
                    rec(child, t)
                if not (PAD_RX.match(child.name) or child.child_cells()):
                    break                                  # leaf cell (standard cell): no pads below
    rec(top, pya.ICplxTrans())
    return pads                                           # [(cell, origin (x, y) um, bbox um)]


def side_of(box, size):
    """the die edge the pad centre is closest to (pads near a corner included)"""
    cx, cy = box.center().x, box.center().y
    return min((cy, "S"), (size - cy, "N"), (cx, "W"), (size - cx, "E"))[1]


def signals_from_def(def_file, pads, say):
    """{pad index: (signal, direction)} from the nets that join a chip port (PIN) to a pad instance"""
    txt = open(def_file, errors="ignore").read()
    unit = float(re.search(r"UNITS\s+DISTANCE\s+MICRONS\s+(\d+)", txt).group(1))
    comps = {}
    sec = re.search(r"^COMPONENTS\s+\d+\s*;(.*?)^END COMPONENTS", txt, re.M | re.S).group(1)
    for e in sec.split(";"):
        m = re.search(r"-\s+(\S+)\s+(\S+)\b.*?\+\s*(?:FIXED|PLACED|COVER)\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)", e, re.S)
        if m and PAD_RX.match(m.group(2)):
            comps[m.group(1)] = (m.group(2), int(m.group(3)) / unit, int(m.group(4)) / unit)
    say(f"   DEF: {len(comps)} pad instances in COMPONENTS")
    # DEF component -> chip pad instance: same cell, nearest lower-left corner
    comp_pad = {}
    for name, (cell, x, y) in comps.items():
        best = min(((abs(b.left - x) + abs(b.bottom - y), i) for i, (c, _, b) in enumerate(pads) if c == cell),
                   default=(None, None))
        if best[1] is not None and best[0] < 60:
            comp_pad[name] = best[1]
    say(f"   DEF pad instances matched to the chip GDS: {len(comp_pad)} of {len(comps)}")
    nets = re.search(r"^NETS\s+\d+\s*;(.*?)^END NETS", txt, re.M | re.S).group(1)
    sig = {}
    for e in re.split(r"\n\s*-\s+", nets):
        conn = e.split("+", 1)[0]
        pins = re.findall(r"\(\s*(\S+)\s+(\S+)\s*\)", conn)
        ports = [p for c, p in pins if c == "PIN"]
        pad_comps = [c for c, p in pins if c in comp_pad]
        if ports and pad_comps:
            i = comp_pad[pad_comps[0]]
            cell = pads[i][0]
            sig[i] = (ports[0], "OUT" if cell.startswith(("OPAD", "AIPAD")) else "INP")
    return sig


def signals_from_gds(ly, top, pads, say):
    """{pad index: (signal, direction)} from metal1/via1/metal2 connectivity and the core pin labels"""
    l2n = pya.LayoutToNetlist(pya.RecursiveShapeIterator(ly, top, []))
    lay = {}
    for n, (l, d) in LAYERS.items():
        li = ly.find_layer(l, d)
        if li is None:
            raise RuntimeError(f"layer {n} {l}/{d} not in the chip GDS")
        lay[n] = l2n.make_layer(li, n)
    txt = {}
    for n, (l, d) in TEXT_LAYERS.items():
        li = ly.find_layer(l, d)
        if li is not None:
            txt[n] = l2n.make_text_layer(li, n + "_text")
    for n in lay:
        l2n.connect(lay[n])
    l2n.connect(lay["metal1"], lay["via1"])
    l2n.connect(lay["via1"], lay["metal2"])
    for n in txt:
        l2n.connect(lay[n], txt[n])
    say("   extracting metal1 / via1 / metal2 connectivity of the whole chip ...")
    l2n.extract_netlist()
    # core pin labels: texts outside every pad (frame and pad labels sit inside the pads)
    dbu = ly.dbu
    labels = []
    for n, (l, d) in TEXT_LAYERS.items():
        li = ly.find_layer(l, d)
        if li is None:
            continue
        it = top.begin_shapes_rec(li)
        while not it.at_end():
            owner = ly.cell(it.cell_index())
            # only labels of the design's own cells (top and hierarchy cells); a library cell (a leaf: no sub-cells,
            # e.g. a flip-flop with its D / Q pin labels) is never a chip pin
            if it.shape().is_text() and (owner.cell_index() == top.cell_index() or owner.child_cells()):
                t = it.shape().text.transformed(it.trans())
                name = it.shape().text_string
                p = pya.DPoint(t.x * dbu, t.y * dbu)
                if not NOT_SIGNAL.match(name) and not any(b.contains(p) for _, _, b in pads):
                    labels.append((name, n, pya.Point(t.x, t.y)))
            it.next()
    say(f"   core pin labels found: {len(set(n for n, _, _ in labels))}")
    sig = {}
    seen = set()
    for name, layer, pt in labels:
        if name in seen:
            continue
        net = l2n.probe_net(lay[layer], pt)
        if net is None:
            continue
        reg = pya.Region()
        for n in lay:
            reg += l2n.shapes_of_net(net, lay[n], True)
        hits = [i for i, (c, _, b) in enumerate(pads)
                if not (reg & pya.Region(b.to_itype(dbu))).is_empty() and not c.startswith("PV")]
        if len(hits) == 1:
            i = hits[0]
            sig[i] = (name, "OUT" if pads[i][0].startswith(("OPAD", "AIPAD")) else "INP")
            seen.add(name)
    return sig


def main():
    ap = argparse.ArgumentParser(description="Build the pad-frame log of a chip from its design files")
    ap.add_argument("--design-dir", required=True)
    ap.add_argument("--chip-gds", help="chip GDS with the pad frame (default: searched in the design folder)")
    ap.add_argument("--def", dest="def_file", help="routed DEF with the pad instances (default: searched)")
    ap.add_argument("--pdk-root", default=stg.find_pdk_root())
    ap.add_argument("--out", help="output log (default <design>/step14_tapeout/padframe_generated.log)")
    ap.add_argument("--source", choices=("auto", "def", "gds"), default="auto",
                    help="where the signal-to-pad assignment comes from (auto: DEF with pads if found, else GDS)")
    a = ap.parse_args()
    d = os.path.abspath(a.design_dir)
    out = os.path.abspath(a.out or os.path.join(d, "step14_tapeout", "padframe_generated.log"))
    stg.FRAME_DIRS[:] = [os.path.join(p, "PadFrame_C1D", "pad_frame_gds")
                         for p in (a.pdk_root, os.path.dirname(os.path.abspath(a.pdk_root)))]

    say(f"padframe_log.py - build the pad-frame log  {datetime.datetime.now():%d-%m-%Y %H:%M}")
    say(f"design folder: {d}")
    say("== 1 FILES (searched in the design folder)")
    rel = lambda p: os.path.relpath(p, d) if p and p.startswith(d) else p
    looked = []
    chip = os.path.abspath(a.chip_gds) if a.chip_gds else find_chip_gds(d, looked)
    if looked:
        say(f"   GDS files checked: {len(looked)}")
        for key, p, die, npad, frame, top in looked[:8]:
            what = (f"{die} mm die, {npad} pads" + (", SCL frame cell" if frame else "")) if die else "not a 1-5 mm die at (0,0)"
            say(f"     {'->' if p == chip else '  '} {rel(p)}  (top {top}: {what})")
    deff = (os.path.abspath(a.def_file) if a.def_file else find_pad_def(d)) if a.source != "gds" else None
    say(f"   [{'found' if chip and os.path.isfile(chip) else 'MISSING'}] chip GDS with pad frame : {rel(chip) or '-'}")
    if not chip or not os.path.isfile(chip):
        say("PADFRAME LOG: FAIL - no chip GDS (give it with --chip-gds)")
        return 1
    ly = pya.Layout()
    ly.read(chip)
    top = ly.top_cells()[0] if len(ly.top_cells()) == 1 else max(ly.top_cells(), key=lambda c: c.bbox().area())
    bb = top.dbbox()
    n_mm = round(bb.width() / 1000)
    frame = next((os.path.join(x, f"frame{n_mm}mmx{n_mm}mm.gds") for x in stg.FRAME_DIRS
                  if os.path.isfile(os.path.join(x, f"frame{n_mm}mmx{n_mm}mm.gds"))), None)
    say(f"   [{'found' if frame else 'MISSING'}] SCL frame GDS ({n_mm} mm)   : {frame or '-'}")
    say(f"   [{'found' if deff else 'none '}] routed DEF with the pads : {rel(deff) or '- (signals from the chip GDS)'}")
    say(f"   chip top cell {top.name}, die {bb.width():g} x {bb.height():g} um")
    if not frame:
        say("PADFRAME LOG: FAIL - SCL frame GDS not found (give --pdk-root <.../open_pdks>)")
        return 1

    say("== 2 PADS")
    pads = pad_instances(ly, top)
    names = stg.frame_pad_labels(n_mm)
    named = []
    for cell, tr, box in pads:
        key = None
        for (fx, fy), v in names.items():
            if abs(tr[0] - fx) < 0.02 and abs(tr[1] - fy) < 0.02:
                key = v[0]
                break
        named.append(key)
    say(f"   pad instances in the chip: {len(pads)} {dict(collections.Counter(c for c, _, _ in pads))}")
    say(f"   SCL pad names from the frame labels: {sum(1 for x in named if x)} of {len(pads)}")
    if not pads or not all(named):
        say("PADFRAME LOG: FAIL - pads are not on the pad positions of the SCL frame")
        return 1

    say("== 3 SIGNALS")
    if deff:
        say(f"   source A: nets of the routed DEF ({rel(deff)})")
        sig = signals_from_def(deff, pads, say)
    else:
        say("   source B: connectivity of the chip GDS")
        sig = signals_from_gds(ly, top, pads, say)
    for i in sorted(sig, key=lambda i: int(re.sub(r'\D', '', named[i]) or 0)):
        say(f"   {sig[i][0]:16s} {sig[i][1]}  -> {named[i]:8s} ({pads[i][0]})")
    say(f"   signals on pads: {len(sig)}")
    if not sig:
        say("PADFRAME LOG: FAIL - no signal could be traced to a pad")
        return 1

    say("== 4 WRITE")
    size = bb.width()
    L = [f"Pad-frame log built by padframe_log.py (Silicon Token GDS {stg.TOOL_VERSION}) on "
         f"{datetime.datetime.now():%d-%m-%Y %H:%M}",
         "Loading layouts:", f"  Chip:  {chip}", f"  DEF:   {deff or '-'}", f"  Frame: {frame}",
         f"Frame (0,0;{size:g},{size:g}); signals from {'the routed DEF' if deff else 'the chip GDS connectivity'}", "",
         "Pad terminals on the core side:"]
    # frame order, as the tool's reader expects it: south and north by x, east and west by y (ascending)
    order = sorted(range(len(pads)), key=lambda i: ("SENW".index(side_of(pads[i][2], size)),
                                                     pads[i][2].center().x if side_of(pads[i][2], size) in "SN"
                                                     else pads[i][2].center().y))
    for i in order:
        cell, tr, box = pads[i]
        nm = named[i]
        side = side_of(box, size)
        tag = nm if not cell.startswith("PV") else f"{cell}_{side}"
        L.append(f"  {side} {tag:11s} {cell:8s} terminal")
    L += ["", "--- Signal routes (core pin -> pad terminal) ---",
          "  signal      dir    side core pin centre (um)   pad       type"]
    for i in sorted(sig, key=lambda i: int(re.sub(r'\D', '', named[i]) or 0)):
        name, dr = sig[i]
        cell, tr, box = pads[i]
        c = box.center()
        L.append(f"  {name:11s} {dr}    {side_of(box, size)}    ({c.x:8.2f}, {c.y:8.2f})   "
                 f"{named[i] + ('_OUT' if dr == 'INP' else ''):9s} {cell}")
    L.append(f"Summary: {len(sig)} signal routes")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        f.write("\n".join(L) + "\n")
    say(f"   written: {out}")
    # read back with the tool's own reader
    stg.INPUTS["padframe_log"] = out
    rows = stg.pad_map(d) or []
    nsig = sum(1 for r in rows if r[4].endswith(("(input)", "(output)")))
    ok = len(rows) == len(pads) and nsig == len(sig)
    say(f"   read back by the tape-out tool: {len(rows)} pads, {nsig} signals - {'OK' if ok else 'MISMATCH'}")
    say(f"PADFRAME LOG: {'PASS' if ok else 'FAIL'} - {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
