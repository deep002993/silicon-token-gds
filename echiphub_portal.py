#!/usr/bin/env python3
# ----------------------------------------------------------------------------
#  Author       : Deepak
#  Designation  : Sr. VLSI Engineer
#  Organization : NIELIT CoE
# ----------------------------------------------------------------------------
"""echiphub_portal.py - drive the echiphub portal (https://verify.echiphub.in) in YOUR Google Chrome.

The browser is your installed Chrome with its own echiphub profile (echiphub_chrome.sh); this script attaches over CDP
(http://127.0.0.1:9222), so the login is reused and you can watch every step in the Chrome window. The same Chrome is
used by a Playwright MCP server, if you use one.

  python3 echiphub_portal.py login                      log in once if needed (ECHIPHUB_USER / ECHIPHUB_PASSWORD from the
                                                        environment, or a password prompt); the session is kept
  python3 echiphub_portal.py inventory                  my silicon numbers + my submitted designs (duplicate guard)
  python3 echiphub_portal.py requisition --design-dir D --title "Design and Physical Implementation of ..."
                                                        fill the Silicon No. requisition form, read it back, screenshot
  python3 echiphub_portal.py download --sn OS0xxx --design-dir D   save the Silicon No. GDS block + requisition .docx
  python3 echiphub_portal.py tapeout-form --design-dir D          fill all 9 sections from step14_tapeout, upload the GDS
  python3 echiphub_portal.py final-design --design-dir D          select the design, attach the 4 files of submission/
  python3 echiphub_portal.py verify --design-dir D                portal 'My submitted designs' vs submission/

SAFETY: nothing is submitted unless BOTH --submit and --approved-by-user are given (use them only after the owner has
explicitly approved that very submission). Before any submit the portal inventory is read and a duplicate (same design
title, same tape-out, same final package) is refused. Screenshots and a JSON record of every action go to
<design>/step14_tapeout/portal/ (or ./echiphub_portal_out/). The password is never written anywhere.
"""
import argparse
import datetime
import getpass
import json
import os
import re
import subprocess
import sys

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
PORTAL = os.environ.get("ECHIPHUB_URL", "https://verify.echiphub.in").rstrip("/")
CDP = os.environ.get("ECHIPHUB_CDP", "http://127.0.0.1:9222")
PROFILE = os.path.expanduser(os.environ.get("ECHIPHUB_PROFILE", "~/.config/echiphub/profile.json"))
MIME = {".gds": "application/octet-stream", ".pdf": "application/pdf", ".txt": "text/plain",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def stamp():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


class Portal:
    def __init__(self, out_dir):
        self.out = out_dir
        os.makedirs(out_dir, exist_ok=True)
        self.log = []

    def __enter__(self):
        r = subprocess.run(["bash", os.path.join(HERE, "echiphub_chrome.sh")], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            sys.exit("ERROR: " + (r.stdout + r.stderr).strip())
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.connect_over_cdp(CDP)
        self.ctx = self.browser.contexts[0]
        self.ctx.grant_permissions(["geolocation"], origin=PORTAL)   # the portal needs the (real) browser location
        self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        self.page.bring_to_front()
        return self

    def __exit__(self, *exc):
        json.dump(self.log, open(os.path.join(self.out, f"portal_log_{stamp()}.json"), "w"), indent=1)
        self.pw.stop()                       # detaches; Chrome and the login stay

    def note(self, what, **kw):
        kw.update(time=datetime.datetime.now().isoformat(timespec="seconds"), action=what, url=self.page.url)
        self.log.append(kw)
        print(f"  {what}: " + ", ".join(f"{k}={v}" for k, v in kw.items() if k not in ("time", "action", "url")))

    def shot(self, name):
        p = os.path.join(self.out, f"{stamp()}_{name}.png")
        self.page.screenshot(path=p, full_page=True)
        return p

    def location_ok(self):
        btn = self.page.get_by_role("button", name="Share current location")
        if btn.count() and btn.first.is_visible():
            btn.first.click()
            self.page.wait_for_timeout(4000)

    def goto(self, path):
        self.page.goto(PORTAL + path, wait_until="domcontentloaded")
        self.page.wait_for_timeout(2500)
        if "sso.echiphub.in" in self.page.url:
            self.login()
            self.page.goto(PORTAL + path, wait_until="domcontentloaded")
            self.page.wait_for_timeout(2500)
        self.location_ok()

    def login(self):
        pg = self.page
        if "sso.echiphub.in" not in pg.url:
            pg.goto(PORTAL + "/", wait_until="domcontentloaded")
            pg.wait_for_timeout(2500)
        if "sso.echiphub.in" not in pg.url:
            self.note("login", state="session reused")
            return
        prof = load_profile()
        user = os.environ.get("ECHIPHUB_USER") or prof.get("email")
        pw = os.environ.get("ECHIPHUB_PASSWORD")
        if not pw:
            if not sys.stdin.isatty():
                sys.exit("ERROR: not logged in - log in once in the echiphub Chrome window, or set ECHIPHUB_PASSWORD")
            pw = getpass.getpass(f"echiphub password for {user}: ")
        for _ in range(3):
            if "sso.echiphub.in" not in pg.url:
                break
            if pg.locator("#username").count() and pg.locator("#username").is_visible():
                pg.fill("#username", user)
            if pg.locator("#password").count() and pg.locator("#password").is_visible():
                pg.fill("#password", pw)
            if pg.locator("#rememberMe").count() and not pg.locator("#rememberMe").is_checked():
                pg.check("#rememberMe")
            pg.click("#kc-login")
            pg.wait_for_timeout(3000)
        if "sso.echiphub.in" in pg.url:
            sys.exit("ERROR: login failed (check the Chrome window)")
        self.location_ok()
        self.note("login", state="logged in")


def load_profile():
    try:
        return json.load(open(PROFILE))
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------------------------------------ portal reading
def read_inventory(p):
    """{'silicon_numbers': [...], 'submitted': [...], 'final_design_options': [...]} from the portal pages"""
    inv = {}
    p.goto("/silicon?view=assignments")
    cards = p.page.evaluate(r"""() => {
        const out = [];
        for (const el of document.querySelectorAll('*')) {
            if (el.children.length === 0 && /^OS\d{4}$/.test((el.innerText||'').trim())) {
                let card = el; for (let i = 0; i < 6 && card.parentElement; i++) { card = card.parentElement;
                    if (card.querySelectorAll('a').length >= 2) break; }
                out.push({sn: el.innerText.trim(), text: card.innerText.replace(/\s+/g,' ').trim().slice(0, 400),
                          links: Array.from(card.querySelectorAll('a')).map(a => ({text: a.innerText.trim(), href: a.href}))});
            }
        }
        return out; }""")
    seen, sns = set(), []
    for c in cards:
        if c["sn"] in seen:
            continue
        seen.add(c["sn"])
        m = re.search(re.escape(c["sn"]) + r"\s+(.*?)\s+(Digital|Analog|Other|Mixed[^·]*)\s*·\s*([\d.]+\s*µm)\s*·\s*(\S+)", c["text"])
        sns.append(dict(sn=c["sn"], title=m.group(1) if m else None, type=m.group(2) if m else None,
                        node=m.group(3) if m else None, requisition_no=m.group(4) if m else None, links=c["links"]))
    inv["silicon_numbers"] = sns
    p.goto("/final-design")
    inv["final_design_options"] = p.page.evaluate("""() => { const s = document.querySelector('select');
        return s ? Array.from(s.options).map(o => o.text.trim()).filter(t => /^OS\\d{4}/.test(t)) : []; }""")
    txt = p.page.locator("body").inner_text()
    sub = txt.split("My submitted designs", 1)[1] if "My submitted designs" in txt else ""
    subs = []
    for m in re.finditer(r"(OS\d{4})\s+—\s+(.+?)\n(.+?·\s*Revision\s*(\d+)\s*·\s*Submitted\s*([\d-]+))\n(\w+)\n"
                         r"Completed Final GDSII File\n(\S+)\nSigned Design Tapeout Submission Form\n(\S+)\n"
                         r"DRC Report\n(\S+)\nGDS MD5 Checksum Report\n(\S+)", sub):
        subs.append(dict(sn=m.group(1), title=m.group(2).strip(), revision=int(m.group(4)), date=m.group(5),
                         status=m.group(6), gds=m.group(7), form=m.group(8), drc=m.group(9), md5=m.group(10)))
    inv["submitted"] = subs
    return inv


def cmd_inventory(p, a):
    inv = read_inventory(p)
    json.dump(inv, open(os.path.join(p.out, "inventory.json"), "w"), indent=1, ensure_ascii=False)
    print("My silicon numbers:")
    for s in inv["silicon_numbers"]:
        print(f"  {s['sn']}  {s['type']} {s['node']}  {s['requisition_no']}  {s['title']}")
    print("Tape-out form completed (selectable for final design):", inv["final_design_options"] or "none")
    print("My submitted designs:")
    for s in inv["submitted"]:
        print(f"  {s['sn']} revision {s['revision']} {s['status']} {s['date']}: {s['gds']}, {s['form']}, {s['drc']}, {s['md5']}")
    p.note("inventory", silicon_numbers=len(inv["silicon_numbers"]), submitted=len(inv["submitted"]))
    return inv


# ------------------------------------------------------------------------------------------------ form helpers
def fill_field(page, name, value):
    """fill one form control by its name; returns the value read back"""
    loc = page.locator(f'[name="{name}"]')
    if not loc.count():
        return None
    el = loc.first
    tag = el.evaluate("e => e.tagName")
    typ = (el.get_attribute("type") or "").lower()
    if typ == "radio":
        page.locator(f'[name="{name}"][value="{value}"]').check()
        return page.locator(f'[name="{name}"]:checked').get_attribute("value")
    if tag == "SELECT":
        opts = el.evaluate("e => Array.from(e.options).map(o => [o.value, o.text.trim()])")
        pick = next((v for v, t in opts if t == value or v == value), None) or \
            next((v for v, t in opts if str(value).lower() in t.lower()), None)
        if pick is None:
            raise ValueError(f"{name}: no option like {value!r} in {[t for _, t in opts]}")
        el.select_option(pick)
        return el.evaluate("e => e.options[e.selectedIndex].text.trim()")
    if el.evaluate("e => e.readOnly || e.disabled"):
        return el.input_value()                  # computed by the page (e.g. GDS name/size from the uploaded file)
    el.fill(str(value))
    return el.input_value()


def upload(page, selector, path):
    """attach a local (WSL) file to a file input of the Windows Chrome: sent as content, not as a path"""
    data = open(path, "rb").read()
    page.locator(selector).set_input_files(files=[{"name": os.path.basename(path),
                                                   "mimeType": MIME.get(os.path.splitext(path)[1], "application/octet-stream"),
                                                   "buffer": data}])
    return os.path.basename(path), len(data)


def approved(a, what):
    if a.submit and a.approved_by_user:
        return True
    if a.submit:
        print(f"NOT SUBMITTED: {what} needs --approved-by-user as well (only after the owner approved it)")
    else:
        print(f"STOPPED before {what}: review the Chrome window / screenshots; submit only with --submit --approved-by-user")
    return False


# ------------------------------------------------------------------------------------------------ requisition
def cmd_requisition(p, a):
    prof = load_profile()
    title = a.title.strip()
    inv = read_inventory(p)
    dup = [s for s in inv["silicon_numbers"] if (s["title"] or "").strip().lower() == title.lower()]
    p.goto("/silicon")
    values = {"focal_person_name": prof.get("focal_name"), "applicant_type": prof.get("applicant_type"),
              "designation": prof.get("designation"), "focal_person_email": prof.get("email"),
              "contact_number": prof.get("contact_number"), "design_name": title,
              "design_type": a.design_type, "technology_node": "0.8" if a.node == "0.8" else "1.2"}
    back = {}
    for k, v in values.items():
        if v:
            back[k] = fill_field(p.page, k, v)
    shot = p.shot("requisition_filled")
    p.note("requisition filled", **{k: v for k, v in back.items()}, screenshot=shot)
    bad = [k for k, v in values.items() if v and k != "technology_node" and str(back.get(k)).strip() != str(v).strip()]
    if bad:
        print("WARNING: read-back differs for", bad)
    if dup:
        print(f"DUPLICATE: {dup[0]['sn']} already has this design title - no new requisition will be submitted")
        return 1
    if not approved(a, "'Submit and issue number'"):
        return 0
    p.page.get_by_role("button", name="Submit and issue number").click()
    p.page.wait_for_timeout(6000)
    p.shot("requisition_submitted")
    inv2 = read_inventory(p)
    new = [s for s in inv2["silicon_numbers"] if (s["title"] or "").strip().lower() == title.lower()]
    p.note("requisition submitted", silicon_no=new[0]["sn"] if new else "not found yet")
    if new and a.design_dir and not a.no_download:
        download_assets(p, new[0], a.design_dir)
    return 0


def download_assets(p, s, design_dir):
    """Silicon No. GDS block and requisition Word form into the design folder (never overwrites)"""
    for link in s["links"]:
        kind = "gds" if "gds" in link["text"].lower() else ("docx" if "word" in link["text"].lower() else None)
        if not kind:
            continue
        r = p.ctx.request.get(link["href"])
        if not r.ok:
            print(f"  download {link['text']}: HTTP {r.status}")
            continue
        cd = r.headers.get("content-disposition", "")
        m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)', cd)
        name = m.group(1) if m else (f"{s['sn']}.gds" if kind == "gds" else f"Silicon_Number_Requisition_{s['sn']}.docx")
        dst = os.path.join(design_dir, os.path.basename(name))
        if os.path.exists(dst):
            print(f"  {dst} exists - kept")
            continue
        open(dst, "wb").write(r.body())
        p.note("downloaded", file=dst, bytes=os.path.getsize(dst))


def fetch_tapeout_docx(p, sn, design_dir):
    """save Tapeout_Submission_<SN>.docx (generated by echiphub after the tape-out form) into the design folder"""
    dst = os.path.join(design_dir, f"Tapeout_Submission_{sn}.docx")
    if os.path.exists(dst):
        print(f"  {dst} exists - kept")
        return dst
    pages = [None, "/tapeout", "/silicon?view=assignments", "/final-design"]
    for path in pages:
        if path:
            p.goto(path)
        links = p.page.evaluate("""() => Array.from(document.querySelectorAll('a[href]')).map(a => ({t: a.innerText.trim(),
                                    h: a.href}))""")
        for l in links:
            if not re.search(r"(?i)tape.?out|docx|word|download", l["t"] + " " + l["h"]) or "logout" in l["h"]:
                continue
            if re.search(r"(?i)reference-documents|cloudfront|\.mp4|faq|helpdesk", l["h"]):
                continue
            r = p.ctx.request.get(l["h"])
            if not r.ok:
                continue
            cd = r.headers.get("content-disposition", "")
            name = (re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)', cd) or [None, ""])[1]
            if re.match(rf"Tapeout_Submission_{sn}\.docx$", os.path.basename(name), re.I) or \
                    (sn in l["h"] and "tapeout" in l["h"].lower() and r.body()[:2] == b"PK"):
                open(dst, "wb").write(r.body())
                p.note("downloaded tape-out form", file=dst, bytes=os.path.getsize(dst), link=l["t"][:40])
                return dst
    print(f"  Tapeout_Submission_{sn}.docx: no download link found yet")
    return None


def cmd_download_form(p, a):
    return 0 if fetch_tapeout_docx(p, a.sn, a.design_dir) else 1


def cmd_download(p, a):
    inv = read_inventory(p)
    s = next((x for x in inv["silicon_numbers"] if x["sn"] == a.sn), None)
    if not s:
        sys.exit(f"ERROR: {a.sn} is not among your silicon numbers")
    download_assets(p, s, a.design_dir)
    return 0


# ------------------------------------------------------------------------------------------------ tape-out form
def tapeout_values(design_dir, out_dir):
    """portal field -> value, from silicon_token_gds outputs (integration_report.json, project_info.json, ...)"""
    sys.path.insert(0, HERE)
    import silicon_token_gds as stg
    d = json.load(open(os.path.join(out_dir, "reports", "integration_report.json")))
    prof = load_profile()
    req = d.get("requisition") or {}
    proj = stg.load_project_info(out_dir, d.get("project_info_file"))
    base, sn = d["base"], d["silicon_no"]
    gds = os.path.join(out_dir, "submission", base + ".gds")
    rel, _ = stg.pdk_release(d.get("pdk_root") or stg.find_pdk_root())
    os_pretty = next((l.split("=", 1)[1].strip().strip('"') for l in open("/etc/os-release") if l.startswith("PRETTY_NAME")), "")
    os_name, _, os_ver = os_pretty.partition(" ")
    wsl = " (on WSL2, Windows)" if "microsoft" in os.uname().release.lower() else ""
    orv = stg.tool_version(["openroad", "-version"])
    pkgtxt = open(os.path.join(out_dir, "reports", "tapeout_form_prefill.txt"), encoding="utf-8").read()
    m = re.search(r"Package type and pin details \(text for the form\):\n(.*?)\n\n", pkgtxt, re.S)
    cob = re.sub(r"\s*\n\s*", " ", m.group(1)).strip() if m else ""
    blk = (d.get("block_place") or {}).get("bbox_um") or [0, 0]
    n = d.get("die_mm")
    deliv = {"20+20": "1", "40-dies": "2", "40-packages": "3"}.get(d.get("deliverable"))
    chk = {q: ans for q, ans, _ in stg.form_checklist(d, out_dir)}
    yn = lambda key: next((v for q, v in chk.items() if key in q), "Yes")
    vals = {
        "focal_name": prof.get("focal_name") or req.get("focal_name"),
        "applicant_category": prof.get("applicant_category"), "organization_name": prof.get("organization_name"),
        "designation": prof.get("designation") or req.get("designation"), "contact_email": prof.get("email"),
        "contact_number": prof.get("contact_number") or req.get("contact"),
        "silicon_request_id": sn, "design_name": req.get("design_title") or proj.get("design_title"),
        "technology_node": proj.get("technology_node", "SCL 1.2 µm"), "asic_type": proj.get("asic_type", "Digital"),
        "circuit_introduction": proj.get("introduction"), "frequency": proj.get("frequency"),
        "device_application": proj.get("device_application"),
        "design_workflow": "\n".join(f"{i}. {w}" for i, w in enumerate(proj.get("workflow") or [], 1)),
        "operating_system_name": os_name + wsl, "operating_system_version": os_ver,
        "layout_tool_name": "OpenROAD", "layout_tool_version": orv, "drc_tool_name": "KLayout",
        "drc_tool_version": d["deck"]["klayout"].replace("KLayout", "").strip(),
        "drc_rule_filename": "c1d_drc.drc (SCL C1D DRC rules)",
        "drc_rule_version": f"{d['deck']['version']} ({d['deck']['date']})",
        "die_width_mm": f"{n} mm", "die_height_mm": f"{n} mm",
        "silicon_block_x": stg.block_mm(blk[0]), "silicon_block_y": stg.block_mm(blk[1]),   # the form asks for mm
        "gds_filename": base + ".gds", "gds_size_bytes": str(os.path.getsize(gds)), "gds_md5": stg.md5_of(gds),
        "pdk_name_version": rel, "standard_cell_used": "Yes", "standard_cell_external_library": "None",
        "io_library_used": "Yes", "io_external_library": "None", "cob_package_details": cob,
        "deliverable_option": deliv,
        "checklist_gds_provided": yn("GDSII database"), "checklist_silicon_block": yn("Silicon Number Block"),
        "checklist_grid_size": yn("Grid size"), "checklist_top_cell": yn("Top Cell"), "checklist_origin": yn("Origin"),
        "checklist_drc_clean": yn("DRC Report clean"), "checklist_drc_reports": yn("Final DRC run"),
    }
    return {k: v for k, v in vals.items() if v}, gds, d


def cmd_tapeout_form(p, a):
    out_dir = os.path.join(a.design_dir, "step14_tapeout")
    vals, gds, d = tapeout_values(a.design_dir, out_dir)
    sn = d["silicon_no"]
    inv = read_inventory(p)
    if not any(s["sn"] == sn for s in inv["silicon_numbers"]):
        sys.exit(f"ERROR: {sn} is not one of your silicon numbers on the portal")
    already = any(o.startswith(sn) for o in inv["final_design_options"])
    p.goto("/tapeout")
    page = p.page
    done, back = set(), {}
    tabs = page.locator("button").filter(has_text=re.compile(r"^\s*0[1-9]\s"))
    nsec = tabs.count() or 9
    for i in range(nsec):
        for k, v in vals.items():
            if k in done:
                continue
            loc = page.locator(f'[name="{k}"]')
            if loc.count() and (loc.first.is_visible() or loc.first.get_attribute("type") == "radio"
                                and page.locator(f'[name="{k}"][value="{v}"]').is_visible()):
                try:
                    back[k] = fill_field(page, k, v)
                    done.add(k)
                except Exception as e:
                    back[k] = f"ERROR {e}"
        # the GDS file input is hidden behind a styled button: attach it when its tab (die information) is shown
        if page.locator("#tapeout-gds-file").count() and page.locator('[name="gds_md5"]').is_visible() \
                and "gds_file" not in done:
            back["gds_file"] = "%s (%d bytes)" % upload(page, "#tapeout-gds-file", gds)
            done.add("gds_file")
            try:
                page.wait_for_function("() => (document.querySelector('[name=gds_filename]')||{}).value", timeout=60000)
            except Exception:
                pass
            for k in ("gds_filename", "gds_size_bytes", "gds_md5"):        # page computes name/size; md5 is typed
                back[k] = fill_field(page, k, vals[k])
                done.add(k)
        p.shot(f"tapeout_section_{i + 1:02d}")
        if i == nsec - 1:
            break
        nxt = page.locator("#tapeout-next")                                 # 'Continue' (validates this section)
        if nxt.count() and nxt.is_visible() and nxt.is_enabled():
            nxt.click()
        elif tabs.count() > i + 1:
            tabs.nth(i + 1).click()
        page.wait_for_timeout(800)
        errs = [t.strip() for t in page.locator(".error, .invalid-feedback, [role=alert], .text-red-600").all_inner_texts()
                if t.strip()]
        if errs:
            p.note("validation", section=i + 1, messages=errs[:5])
    # final read-back of every field (hidden tabs included)
    final = page.evaluate("""(names) => Object.fromEntries(names.map(n => {
        const els = document.querySelectorAll('[name="' + n + '"]'); if (!els.length) return [n, null];
        const e = els[0];
        if (e.type === 'radio') { const c = document.querySelector('[name="' + n + '"]:checked'); return [n, c ? c.value : null]; }
        if (e.tagName === 'SELECT') return [n, e.options[e.selectedIndex] ? e.options[e.selectedIndex].text.trim() : null];
        return [n, e.value]; }))""", list(vals))
    back.update({f"final:{k}": v for k, v in final.items()})
    missing = [k for k in vals if k not in done]
    def same(k):
        g, w = str(final.get(k) or "").strip(), str(vals[k]).strip()
        return g == w or (k in ("silicon_request_id", "technology_node", "asic_type", "die_width_mm", "die_height_mm",
                                "applicant_category") and w.lower() in g.lower())
    diff = [k for k in vals if not same(k)]
    p.note("tape-out form filled", filled=len(done), missing=missing, readback_differs=diff)
    json.dump({"values": vals, "read_back": back}, open(os.path.join(p.out, f"tapeout_form_{sn}.json"), "w"),
              indent=1, ensure_ascii=False)
    if already and not a.resubmit:
        print(f"DUPLICATE: the tape-out form of {sn} is already completed on the portal - not submitted "
              f"(use --resubmit only for an intended new revision)")
        return 1
    if not approved(a, "'Submit tape-out'"):
        return 0
    page.locator("#tapeout-submit").click()
    page.wait_for_timeout(8000)
    links = page.evaluate("() => Array.from(document.querySelectorAll('a[href]')).map(a => a.innerText.trim() + ' -> ' + a.href)")
    p.note("tape-out submitted", screenshot=p.shot("tapeout_submitted"), links=[l for l in links if "logout" not in l][:20])
    fetch_tapeout_docx(p, sn, a.design_dir)
    return 0


# ------------------------------------------------------------------------------------------------ final design
def cmd_final_design(p, a):
    out_dir = os.path.join(a.design_dir, "step14_tapeout")
    d = json.load(open(os.path.join(out_dir, "reports", "integration_report.json")))
    sn, base = d["silicon_no"], d["base"]
    sub = os.path.join(out_dir, "submission")
    files = [os.path.join(sub, base + ".gds"), os.path.join(sub, f"Tapeout_Submission_{sn}_signed.pdf"),
             os.path.join(sub, base + "_drc.txt"), os.path.join(sub, base + "_md5.txt")]
    miss = [f for f in files if not os.path.isfile(f)]
    if miss:
        sys.exit(f"ERROR: missing upload files {miss} (run silicon_token_gds.py; --status shows the next step)")
    inv = read_inventory(p)
    dup = [s for s in inv["submitted"] if s["sn"] == sn and s["gds"] == os.path.basename(files[0])]
    if not any(o.startswith(sn) for o in inv["final_design_options"]):
        sys.exit(f"ERROR: {sn} is not selectable yet - its tape-out form is not completed on the portal")
    p.goto("/final-design")
    page = p.page
    sel = page.locator("select").first
    opt = next(o for o in inv["final_design_options"] if o.startswith(sn))
    sel.select_option(label=opt)
    inputs = page.locator('input[type="file"]')
    got = []
    for i, f in enumerate(files):
        got.append(upload(page, f'input[type="file"] >> nth={i}', f))
    page.wait_for_timeout(1500)
    shown = page.evaluate("""() => Array.from(document.querySelectorAll('input[type=file]')).map(e =>
        e.files && e.files[0] ? e.files[0].name + ' ' + e.files[0].size : '')""")
    p.note("final design filled", design=opt[:40], files=[f"{n} ({b} B)" for n, b in got], browser_sees=shown,
           screenshot=p.shot("final_design_filled"))
    if dup:
        print(f"DUPLICATE: {sn} revision {dup[0]['revision']} with {dup[0]['gds']} is already submitted - not submitted "
              f"again (a new upload would create another revision; use --resubmit only for an intended revision)")
        if not a.resubmit:
            return 1
    if not approved(a, "'Submit all four files'"):
        return 0
    page.get_by_role("button", name="Submit all four files").click()
    page.wait_for_timeout(8000)
    p.note("final design submitted", screenshot=p.shot("final_design_submitted"))
    return cmd_verify(p, a)


def cmd_verify(p, a):
    out_dir = os.path.join(a.design_dir, "step14_tapeout")
    d = json.load(open(os.path.join(out_dir, "reports", "integration_report.json")))
    sn, base = d["silicon_no"], d["base"]
    inv = read_inventory(p)
    want = {"gds": base + ".gds", "form": f"Tapeout_Submission_{sn}_signed.pdf", "drc": base + "_drc.txt",
            "md5": base + "_md5.txt"}
    subs = [s for s in inv["submitted"] if s["sn"] == sn]
    if not subs:
        print(f"{sn}: no final design submitted yet")
        return 1
    last = max(subs, key=lambda s: s["revision"])
    rows = [(k, want[k], last[k], want[k] == last[k]) for k in want]
    print(f"{sn}: revision {last['revision']} {last['status']} {last['date']} ({len(subs)} revision(s) on the portal)")
    for k, w, g, ok in rows:
        print(f"  [{'OK ' if ok else 'BAD'}] {k:5s} local {w}   portal {g}")
    res = dict(sn=sn, revision=last["revision"], status=last["status"], date=last["date"], revisions=len(subs),
               match=all(r[3] for r in rows), files=rows)
    json.dump(res, open(os.path.join(out_dir, "reports", "portal_verification.json"), "w"), indent=1)
    p.note("verify", **{k: v for k, v in res.items() if k != "files"})
    return 0 if res["match"] else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("login", "inventory", "requisition", "download", "download-form", "tapeout-form",
                                        "final-design", "verify"))
    ap.add_argument("--design-dir")
    ap.add_argument("--title", help="design title for the requisition (form 'Design name')")
    ap.add_argument("--design-type", default="Digital")
    ap.add_argument("--node", default="1.2", choices=("1.2", "0.8"))
    ap.add_argument("--sn")
    ap.add_argument("--submit", action="store_true", help="press the portal's submit button (needs --approved-by-user)")
    ap.add_argument("--approved-by-user", action="store_true", help="the owner explicitly approved this submission")
    ap.add_argument("--resubmit", action="store_true", help="allow an intended new revision of an existing submission")
    ap.add_argument("--no-download", action="store_true", help="requisition: do not download the block/.docx afterwards")
    a = ap.parse_args()
    if a.design_dir:
        a.design_dir = os.path.abspath(a.design_dir)
    out = os.path.join(a.design_dir, "step14_tapeout", "portal") if a.design_dir else os.path.abspath("echiphub_portal_out")
    with Portal(out) as p:
        p.login()
        return {"login": lambda p, a: 0, "inventory": lambda p, a: (cmd_inventory(p, a), 0)[1],
                "requisition": cmd_requisition, "download": cmd_download, "download-form": cmd_download_form,
                "tapeout-form": cmd_tapeout_form,
                "final-design": cmd_final_design, "verify": cmd_verify}[a.command](p, a)


if __name__ == "__main__":
    sys.exit(main())
