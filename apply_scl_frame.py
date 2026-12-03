#!/usr/bin/env python3
# ----------------------------------------------------------------------------
#  Author       : Deepak
#  Designation  : Sr. VLSI Engineer
#  Organization : NIELIT CoE
# ----------------------------------------------------------------------------
"""apply_scl_frame.py - put a chip whose pads were placed one by one into the SCL standard pad frame.

Some flows (OpenROAD/OpenLane pad placement) place the SCL pad cells one by one on the slots of the standard frame
instead of using the frame GDS itself. The chip then has the right pads in the right places, but not the SCL frame
cell frameNmmxNmm: the SCL logo (OS_SCL_logo, which also marks the chip orientation for bonding), the frame rings,
the boundary and the marker shapes are missing, and the tape-out check "standard pad frame cell present" fails.

This script makes the chip use the real SCL frame GDS, without changing the design:
  1. every pad of the chip must sit exactly on a pad position of the SCL frame (same place, same orientation) and
     be an unedited cell of the SCL I/O library (io_c1d.gds) - otherwise it stops and lists the problems;
  2. the hand-placed pad instances are removed from the top cell;
  3. the SCL frame cell frameNmmxNmm is added at (0,0) with its own shapes, the logo and its pads; where the chip
     uses another SCL pad on a frame position (e.g. IPAD20 or OPAD04 instead of IPAD00 - allowed by the frame
     document, step 3 "pad replacement"), that pad is put into the frame at the same place;
  4. the core, the routing and every other shape stay exactly as they were. The input GDS is not changed.
  --snap-pad-pins (optional): pin squares that a pad-placement script drew on the bond pads are often off the
     0.005 um manufacturing grid (e.g. y = 1462.324). With this option every OFF-GRID shape of the top cell that lies
     completely on the metal of an SCL pad is snapped to the grid (a move of at most 2.5 nm); it must still lie
     completely on the pad metal afterwards. Each moved shape is listed. Nothing else is changed.

Usage:
  python3 apply_scl_frame.py --chip chip.gds --out chip_sclframe.gds [--top NAME] [--pdk-root <open_pdks>]
                             [--frame frame5mmx5mm.gds] [--report report.txt]
Afterwards run the SCL DRC deck on the output and the tape-out tool with --chip-gds <output>.
Exit code 0 = frame applied, 1 = the chip cannot be put into the frame (see the messages), 2 = bad arguments.
"""
import argparse
import glob
import os
import sys

try:
    import pya
except ImportError:
    sys.exit("ERROR: the python module 'klayout' (pya) is missing - run check_deps.sh --install "
             "(or use the system python3: /usr/bin/python3)")

DIE_SIZES_MM = (1, 2, 3, 4, 5)


def find_pdk_root():
    env = os.environ.get("PDK_ROOT", "")
    if env and os.path.isdir(os.path.join(env, "sclc1d")):
        return env
    home = os.path.expanduser("~")
    for pat in (os.path.join(home, "pdk", "*", "open_pdks"), "/opt/pdk/*/open_pdks", os.path.join(home, "*", "open_pdks")):
        for c in sorted(glob.glob(pat)):
            if os.path.isdir(os.path.join(c, "sclc1d")):
                return c
    return env


def regions(cell, ly, recursive):
    out = {}
    for li in ly.layer_indexes():
        info = ly.get_info(li)
        r = pya.Region(cell.begin_shapes_rec(li)) if recursive else pya.Region(cell.shapes(li))
        if not r.is_empty():
            out[(info.layer, info.datatype)] = r
    return out


def same_geometry(c1, ly1, c2, ly2):
    a, b = regions(c1, ly1, True), regions(c2, ly2, True)
    return set(a) == set(b) and all((a[k] ^ b[k]).is_empty() for k in a)


def copy_cell(dst, src_cell, src_ly):
    """copy a leaf cell (no instances) from another layout into dst under the same name; returns the new cell"""
    c = dst.create_cell(src_cell.name)
    for li in src_ly.layer_indexes():
        info = src_ly.get_info(li)
        if not src_cell.shapes(li).is_empty():
            c.shapes(dst.layer(info)).insert(src_cell.shapes(li))
    if src_cell.child_cells():
        raise RuntimeError(f"cell {src_cell.name} has sub-cells - not supported")
    return c


def main():
    ap = argparse.ArgumentParser(description="Put a chip with hand-placed SCL pads into the SCL standard pad frame")
    ap.add_argument("--chip", required=True, help="chip GDS (pads placed one by one on the frame slots)")
    ap.add_argument("--out", required=True, help="output GDS (the input is not changed)")
    ap.add_argument("--top", help="top cell of the chip (default: the only top cell)")
    ap.add_argument("--pdk-root", default=find_pdk_root(), help="SCL C1D open_pdks folder (holds sclc1d/, PadFrame_C1D/)")
    ap.add_argument("--frame", help="frame GDS (default: <pdk-root>/PadFrame_C1D/pad_frame_gds/frame<N>mmx<N>mm.gds)")
    ap.add_argument("--report", help="text report (default: <out>.frame_report.txt)")
    ap.add_argument("--snap-pad-pins", action="store_true",
                    help="snap off-grid top-cell shapes that lie completely on SCL pad metal to the 0.005 um grid")
    ap.add_argument("--grid", type=float, default=0.005, help="manufacturing grid in um (default 0.005)")
    a = ap.parse_args()
    if os.path.abspath(a.chip) == os.path.abspath(a.out):
        ap.error("--out must be a new file (the input chip GDS is never overwritten)")
    io_gds = os.path.join(a.pdk_root, "sclc1d", "digital_c1d", "gds", "io_c1d.gds")
    if not os.path.isfile(io_gds):
        ap.error(f"SCL I/O library not found: {io_gds} (give --pdk-root <.../open_pdks>)")

    rep = []
    say = lambda s="": (print(s), rep.append(s))
    problems = []

    ly = pya.Layout()
    ly.read(a.chip)
    tops = [c for c in ly.top_cells()]
    top = ly.cell(a.top) if a.top else (tops[0] if len(tops) == 1 else None)
    if top is None:
        ap.error(f"give --top: top cells {[c.name for c in tops]}")
    dbu = ly.dbu
    bb = top.dbbox()
    n = round(bb.width() / 1000)
    say(f"apply_scl_frame.py  chip {a.chip}  top {top.name}  bbox {bb}")
    if not (bb.left == 0 and bb.bottom == 0 and bb.width() == bb.height() and n in DIE_SIZES_MM and bb.width() == n * 1000):
        problems.append(f"chip is not an N mm square die at (0,0): {bb}")
    frame_name = f"frame{n}mmx{n}mm"
    cands = [os.path.join(d, "PadFrame_C1D", "pad_frame_gds", frame_name + ".gds")
             for d in (a.pdk_root, os.path.dirname(os.path.abspath(a.pdk_root)))]
    frame_gds = a.frame or next((c for c in cands if os.path.isfile(c)), cands[0])
    if ly.cell(frame_name):
        say(f"the chip already contains the SCL frame cell {frame_name} - nothing to do")
        return 0
    if not os.path.isfile(frame_gds):
        ap.error(f"frame GDS not found: {frame_gds}")
    fr = pya.Layout()
    fr.read(frame_gds)
    ft = fr.cell(frame_name)
    io = pya.Layout()
    io.read(io_gds)
    io_names = {c.name for c in io.each_cell()} - {"OS_SCL_logo"}
    if abs(fr.dbu - dbu) > 1e-12:
        problems.append(f"database unit differs: chip {dbu} um, frame {fr.dbu} um")

    # frame pad positions and the chip's pads
    slots = {}
    logo = None
    for i in ft.each_inst():
        name = fr.cell(i.cell_index).name
        if name == "OS_SCL_logo":
            logo = i
        else:
            slots[str(i.cplx_trans)] = (name, i.cplx_trans)
    chip_pads = []
    chip_logos = []                                         # the chip's own copy of the SCL logo: the frame brings it
    for i in top.each_inst():
        name = ly.cell(i.cell_index).name
        if name == "OS_SCL_logo":
            chip_logos.append(i)
            continue
        if name in io_names:
            if i.is_regular_array() or i.size() != 1:
                problems.append(f"pad {name} placed as an array - not supported")
            chip_pads.append((name, i))
    say(f"SCL frame {os.path.basename(frame_gds)}: {len(slots)} pad positions + logo; chip: {len(chip_pads)} pad instances")

    # every chip pad: an unedited SCL pad on a frame position
    for name in sorted({n for n, _ in chip_pads}):
        if not same_geometry(ly.cell(name), ly, io.cell(name), io):
            problems.append(f"pad cell {name} differs from the SCL I/O library (edited pad)")
    used, replaced, kept = {}, [], []
    for name, inst in chip_pads:
        key = str(inst.cplx_trans)
        if key not in slots:
            d = inst.cplx_trans.disp
            problems.append(f"pad {name} at ({d.x * dbu:.3f}, {d.y * dbu:.3f}) {inst.cplx_trans} is not on a pad "
                            f"position of {frame_name}")
            continue
        if key in used:
            problems.append(f"two pads on the same frame position {key}")
        used[key] = name
        (kept if slots[key][0] == name else replaced).append((key, slots[key][0], name))
    empty = [k for k in slots if k not in used]
    if chip_logos and not same_geometry(ly.cell("OS_SCL_logo"), ly, fr.cell("OS_SCL_logo"), fr):
        problems.append("cell OS_SCL_logo in the chip differs from the SCL logo of the frame (edited logo)")
    moved_logos = [str(i.cplx_trans) for i in chip_logos if logo is None or str(i.cplx_trans) != str(logo.cplx_trans)]
    logo_regions = []                                       # geometry of the chip's own logo copies (removed below)
    for i in chip_logos:
        for k, r in regions(ly.cell("OS_SCL_logo"), ly, True).items():
            logo_regions.append((k, r.transformed(i.cplx_trans)))
    # frame positions the chip left empty get the frame's own pad (the standard frame is used complete). The chip must
    # not have shapes there that would touch that pad (e.g. a supply strap run through the empty slot to the ring);
    # shapes identical to the frame's own shapes (its rings) are fine.
    fown = regions(ft, fr, False)
    pad_cells = {n for n, _ in chip_pads}
    for key in empty:
        fname, tr = slots[key]
        for (L_, D_), pr in regions(io.cell(fname), io, True).items():
            if L_ in (28, 40, 999) or pr.is_empty():
                continue
            li = ly.find_layer(L_, D_)
            if li is None:
                continue
            it = top.begin_shapes_rec_touching(li, pr.transformed(tr).bbox())
            it.unselect_cells([ly.cell(n).cell_index() for n in pad_cells if ly.cell(n)])
            hit = (pya.Region(it) & pr.transformed(tr)) - fown.get((L_, D_), pya.Region())
            if not hit.is_empty():
                d = tr.disp
                problems.append(f"chip shapes on {L_}/{D_} ({hit.area() * dbu * dbu:.1f} um2 at {hit.bbox().to_dtype(dbu)}) "
                                f"lie on the {fname} pad of the unused frame position ({d.x * dbu:.3f}, {d.y * dbu:.3f}); "
                                "the standard frame has a pad there - remove these shapes (e.g. a strap through the "
                                "empty slot) from the chip first")
    if problems:
        say("CANNOT APPLY THE FRAME:")
        for p in problems:
            say("  - " + p)
        write_report(a, rep)
        return 1

    # optional: snap off-grid pin shapes that lie on pad metal (top cell only)
    snapped = []
    if a.snap_pad_pins:
        g = int(round(a.grid / dbu))
        for li in ly.layer_indexes():
            info = ly.get_info(li)
            pad_metal = pya.Region()
            for name, inst in chip_pads:
                pad_metal += pya.Region(ly.cell(name).begin_shapes_rec(li)).transformed(inst.cplx_trans)
            if pad_metal.is_empty():
                continue
            for sh in list(top.shapes(li).each()):
                if sh.is_text() or sh.polygon is None:
                    continue
                poly = sh.polygon
                if all(p.x % g == 0 and p.y % g == 0 for p in poly.each_point_hull()):
                    continue
                r = pya.Region(poly)
                if not (r - pad_metal).is_empty():
                    problems.append(f"off-grid shape on {info} at {sh.dbbox()} is not completely on pad metal - "
                                    "not snapped (fix it in the layout flow)")
                    continue
                new = pya.Region(poly).snapped(g, g)
                if new.count() != 1 or not (new - pad_metal).is_empty():
                    problems.append(f"off-grid shape on {info} at {sh.dbbox()} would leave the pad metal when snapped")
                    continue
                newp = next(new.each())
                snapped.append((str(info), str(sh.dbbox()), str(newp.bbox().to_dtype(dbu))))
                sh.polygon = newp
        if problems:
            say("CANNOT APPLY THE FRAME:")
            for p in problems:
                say("  - " + p)
            write_report(a, rep)
            return 1

    # build: frame cell (own shapes + logo + pads, replaced pads at their positions), hand-placed pads removed
    fc = ly.create_cell(frame_name)
    for li in fr.layer_indexes():
        if not ft.shapes(li).is_empty():
            fc.shapes(ly.layer(fr.get_info(li))).insert(ft.shapes(li))
    lc = ly.cell("OS_SCL_logo") or copy_cell(ly, fr.cell("OS_SCL_logo"), fr)
    if logo is not None:
        fc.insert(pya.CellInstArray(lc.cell_index(), logo.cplx_trans))
    for key, (fname, tr) in slots.items():
        name = used.get(key, fname)
        c = ly.cell(name)
        if c is None:                                       # frame pad the chip does not use: from the I/O library
            c = copy_cell(ly, io.cell(name), io)
        fc.insert(pya.CellInstArray(c.cell_index(), tr))
    for name, inst in chip_pads:
        inst.delete()
    for inst in chip_logos:
        inst.delete()
    top.insert(pya.CellInstArray(fc.cell_index(), pya.Trans()))
    ly.write(a.out)

    say(f"frame applied -> {a.out}")
    say(f"  pads kept as in the SCL frame: {len(kept)}")
    say(f"  pads replaced by other SCL pads (frame document, step 3): {len(replaced)}")
    for key, was, now in sorted(replaced, key=lambda r: r[0]):
        say(f"    {was:8s} -> {now:8s} at {key}")
    say(f"  frame positions without a chip pad (frame pad kept, unused): {len(empty)}")
    if chip_logos:
        say(f"  chip's own SCL logo copies removed (the frame cell has the logo at {logo.cplx_trans if logo else '-'}): "
            f"{len(chip_logos)}" + (f"; MOVED from the SCL position, was at {', '.join(moved_logos)}" if moved_logos else ""))
    if a.snap_pad_pins:
        say(f"  off-grid pin shapes on pad metal snapped to the {a.grid} um grid: {len(snapped)}")
        for info, old, new in snapped:
            say(f"    {info}  {old}  ->  {new}")
    say(f"  added: {frame_name} (own shapes, OS_SCL_logo, {len(slots)} pads); removed from {top.name}: "
        f"{len(chip_pads)} hand-placed pad instances; core and routing unchanged")

    # self-check: the result in the frame area equals the input plus the frame's own shapes and the logo
    out = pya.Layout()
    out.read(a.out)
    ot = out.cell(top.name)
    org = pya.Layout()
    org.read(a.chip)
    ogt = org.cell(top.name)
    extra = regions(fr.cell(frame_name), fr, False)
    snap_zone = {}                                           # where snapped shapes were: allowed to differ slightly
    for info, old, new in snapped:
        L, D = (int(x) for x in info.split("/"))
        bx = pya.DBox.from_s(old).enlarged(a.grid, a.grid).to_itype(dbu) if hasattr(pya.DBox, "from_s") else None
        if bx is not None:
            snap_zone[(L, D)] = snap_zone.get((L, D), pya.Region()) + pya.Region(bx)
    for k, r in regions(fr.cell("OS_SCL_logo"), fr, True).items():
        extra[k] = extra.get(k, pya.Region()) + r.transformed(logo.cplx_trans) if logo is not None else extra.get(k)
    for k, r in logo_regions:                                # the chip's own logo copies (removed)
        extra[k] = extra.get(k, pya.Region()) + r
    for key in empty:                                        # frame pads on positions the chip left empty
        fname, tr = slots[key]
        for k, r in regions(io.cell(fname), io, True).items():
            extra[k] = extra.get(k, pya.Region()) + r.transformed(tr)
    bad = []
    for k in set(regions(ot, out, True)) | set(regions(ogt, org, True)):
        li_o, li_g = out.find_layer(*k), org.find_layer(*k)
        ro = pya.Region(ot.begin_shapes_rec(li_o)) if li_o is not None else pya.Region()
        rg = pya.Region(ogt.begin_shapes_rec(li_g)) if li_g is not None else pya.Region()
        x = (ro ^ rg) - extra.get(k, pya.Region())
        if a.snap_pad_pins and not x.is_empty():
            x = x - snap_zone.get(k, pya.Region())
        if not x.is_empty():
            bad.append(f"{k[0]}/{k[1]}: {x.area() * dbu * dbu:.1f} um2")
    if bad:
        say("SELF-CHECK: FAIL - geometry changed outside the frame's own shapes and the logo: " + ", ".join(bad))
        write_report(a, rep)
        return 1
    say("SELF-CHECK: PASS - every layer equals the input plus only the frame's own shapes, the SCL logo and the frame pads on unused positions")
    say("NEXT: run the SCL DRC deck on the output, then the tape-out tool with --chip-gds " + a.out)
    write_report(a, rep)
    return 0


def write_report(a, rep):
    p = a.report or (os.path.splitext(a.out)[0] + ".frame_report.txt")
    with open(p, "w") as f:
        f.write("\n".join(rep) + "\n")
    print(f"report: {p}")


if __name__ == "__main__":
    sys.exit(main())
