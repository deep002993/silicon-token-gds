# silicon_token_gds - SCL Silicon No. block integration and tapeout files

Author: Deepak, Sr. VLSI Engineer, NIELIT CoE

`silicon_token_gds.py` takes a finished SCL C1D chip (or an SCL 0.8 um CP8D chip, see *SCL 0.8 um CP8D PDK* at the end) (the core in its standard SCL pad frame) and the
"Silicon No. GDS Block" issued on echiphub. It builds the files that the *Comprehensive Procedure Document - SCL 1.2
micron Open PDK* asks for, for any design.

![The Silicon Token GDS window: every input filled from the design folder, status lines, buttons and the log](docs/guide_build/images/gui_main.png)

**New user? Start with the 4-page Quick Start: `docs/Silicon Token GDS — Quick Start.pdf`** (the window, step by
step). All details: `docs/Silicon Token GDS — User Guide.pdf`. Both are also in the zip and in `/opt/silicon_token_gds`
after the Debian install.

## Install as a Debian package (GUI)

```bash
bash make_deb.sh                                   # builds ../silicon_token_gds_tool.deb
sudo apt update                                    # first: an old package list gives '404 Not Found'
sudo apt install ./silicon_token_gds_tool.deb      # apt downloads python3-tk, pip, curl and LaTeX (~230 MB)
silicon-token-gds-setup                            # once per user: KLayout 0.30.7 .deb + python module klayout
silicon-token-gds-gui ~/designs/<design>           # or the menu entry "Silicon Token GDS"
```
The tool is installed read-only in `/opt/silicon_token_gds`. Its `signature.jpeg` is the example signature:
choose your own in the GUI, or put `signature.jpeg` in the design folder (that folder is searched first).
`silicon-token-gds` is the command-line version.

**Update** an installed older version - no need to remove or reinstall anything. Install the new `.deb` over the
old one; apt replaces it in place ("Unpacking silicon-token-gds-tool (new) over (old)"):
```bash
wget -O silicon_token_gds_tool.deb \
    https://github.com/deep002993/silicon-token-gds/releases/latest/download/silicon_token_gds_tool.deb
sudo apt install ./silicon_token_gds_tool.deb
dpkg -l silicon-token-gds-tool                     # shows the installed version
```
- Kept: your design folders and everything in `step14_tapeout/`, the saved values of each design
  (`tapeout_settings.json`), the text size and log-bar position, and KLayout with its Python module
  (`silicon-token-gds-setup` does not have to be run again).
- Write `./` before the file name, otherwise apt looks for a package of that name on the internet.
- If apt reports "404 Not Found" for other packages, run `sudo apt update` first and install again.
- Ubuntu 22.04 users of 2.5 or 2.5.1: those versions do not start on Python 3.10 - update with the same commands.
- Zip users (no `.deb`): unzip the new zip over the old folder. Keep your own `signature.jpeg` in the design folder,
  because a `signature.jpeg` in the tool folder is replaced by the example.

**Remove** the tool (your design folders and `step14_tapeout/` are not touched):
```bash
sudo apt remove silicon-token-gds-tool
sudo apt autoremove                                # optional: also remove LaTeX etc. installed only for it
```

## Install on another laptop (portable)

The folder is self-contained and can live anywhere (Ubuntu 22.04 / 24.04, native or WSL). Nothing in it refers to
the machine it was made on.

```bash
unzip silicon_token_gds_<date>.zip -d ~/tools          # any folder
export STG=~/tools/silicon_token_gds                   # used in the examples below
python3 $STG/silicon_token_gds_gui.py <design>         # first start: checks and INSTALLS the missing
                                                       # dependencies (asks once for the sudo password)
```
- **Dependencies are downloaded automatically** at the first start (`check_deps.sh --install`): python3-pip,
  python3-tk, LaTeX (texlive), KLayout 0.30.7 (.deb for your Ubuntu release, SHA-256 checked) and the python
  module klayout 0.30.12. Skip with `--no-install`; run it yourself with `bash $STG/check_deps.sh --install`.
- **SCL PDK:** it needs your echiphub login, so it is not downloaded. Unpack it as `~/pdk/<name>/open_pdks` (found
  automatically, also `/opt/pdk/*/open_pdks` and `<tool>/../pdk/*/open_pdks`) or `export PDK_ROOT=<...>/open_pdks`.
- **Signature:** the package contains `signature.jpeg` = an EXAMPLE signature. Replace it with your own scan
  (`signature.jpeg/.jpg/.png` in the tool folder or the design folder, or the GUI "Signature image" field).
- Saved GUI settings (`<design>/step14_tapeout/tapeout_settings.json`) are re-based when a design folder is moved
  or copied; paths that do not exist on the new machine fall back to the prefill.
- echiphub portal automation (`echiphub_*.sh`, `echiphub_portal.py`) needs WSL + Google Chrome on Windows; it is
  optional and not needed for the tapeout files.
- `make_package.sh` builds the zip for another laptop (personal signature replaced by the example signature).

## The whole tapeout process
| # | Stage | Who / how |
|---|---|---|
| 0 | Dependencies | `bash check_deps.sh` (`--install`) |
| 1 | Design flow signed off | step11 DRC, step12 LVS, `make padframe` |
| 2 | Silicon No. issued | requisition on echiphub; `OSxxxx.gds` (+ requisition .docx) into the design folder |
| 3-5 | Final GDS with block, DRC, MD5 | **this tool** (full run) |
| 6 | Tapeout form values, sections 1-9 | **this tool** -> `reports/tapeout_form_prefill.txt` (section 2 text in `project_info.json`) |
| 7 | echiphub form | you fill sections 1-9, then download `Tapeout_Submission_<SN>.docx` into the design folder |
| 8 | Signed form | **this tool** `--form-only`: cross-checks the downloaded form against the package, then signs it |
| 9 | Final delivery | echiphub "Submit Final Design": upload the four files of `submission/` |

```bash
python3 $STG/silicon_token_gds.py --design-dir <design> --status   # where am I, what next
```
`--status` prints every stage as DONE / TODO / WARN, the form-vs-package check and the NEXT action, and writes
`reports/tapeout_status.md`.

Every full run and every `--form-only` run also writes `reports/TAPEOUT_REPORT_<SN>.pdf`, the tapeout
documentation. It contains:
- the summary and the process stages;
- the form-vs-package check;
- the block integration with layout images, and the GDS checks;
- the DRC table (design vs SCL logo);
- the upload map, every check with its evidence, and the form values.

**Protection.** When `Tapeout_Submission_<SN>.docx` exists for a version, a full run of that version is refused
(exit 3): a new GDS would have a new md5, and the filled form would no longer match. Use `--form-only` to remake
documents, `--version v1` for a resubmission (fill the echiphub form again), or `--force-rebuild` (tests only).

## echiphub portal automation (Playwright, your Chrome)
| Script | Use |
|---|---|
| `echiphub_chrome.sh` | start your Google Chrome with a private echiphub profile and a local debug port (`--status`, `--stop`) |
| `echiphub_portal.py` | drive the portal: `login`, `inventory`, `requisition`, `download`, `tapeout-form`, `final-design`, `verify` |

```bash
python3 echiphub_portal.py inventory                                  # silicon numbers, completed tape-outs, submissions
python3 echiphub_portal.py requisition --design-dir <design> --title "Design and Physical Implementation of ..."
python3 echiphub_portal.py download --sn OSxxxx --design-dir <design>  # block GDS + requisition .docx
python3 echiphub_portal.py tapeout-form --design-dir <design>          # fills all 9 tabs from step14_tapeout
python3 echiphub_portal.py final-design --design-dir <design>          # attaches the 4 files of submission/
python3 echiphub_portal.py verify --design-dir <design>                # portal 'My submitted designs' vs submission/
```
- **Nothing is submitted without both flags.** Every command fills the form, reads it back and takes screenshots
  (`step14_tapeout/portal/`), then STOPS. A submit button is pressed only with `--submit --approved-by-user`.
- **Duplicates are refused:** a design title that already has a Silicon No.; a tape-out form already completed; a final
  package already submitted (every upload makes a new revision; `--resubmit` only for an intended revision).
- **Login:** the session is kept in the Chrome profile. If it has expired, log in in the Chrome window, or give the
  password once through `ECHIPHUB_PASSWORD` (never stored).
- **Personal form data:** (no password) `~/.config/echiphub/profile.json`.
- **Location:** the portal requires it. The tool lets Chrome report your real location; it never fakes one.

## Files
| File | Purpose |
|---|---|
| `silicon_token_gds.py` | the tool (command line); everything below runs it |
| `silicon_token_gds_gui.py` | easy front end: window with prefilled values, or `--text` questions in the terminal |
| `check_deps.sh` | checks everything the tool needs; `--install` installs what is missing |
| `drc_supplement.drc` | internal via-over-poly/contact check |
| `signature.jpeg` | the focal person's signature for the signed form (private; keep it local; the zip package carries an example signature) |
| `make_package.sh` | builds the portable zip (example signature instead of yours, no caches/outputs) |

## First time on a machine: dependencies
```bash
bash $STG/check_deps.sh              # check only; must end with DEPENDENCY CHECK: PASS
bash $STG/check_deps.sh --install    # install what is missing (asks for sudo)
PDK_ROOT=/other/open_pdks bash $STG/check_deps.sh   # another PDK location
```
Checked items:
- **Required:** python3 ≥ 3.8, the python `klayout` module (pya, 0.30.12), the KLayout binary (0.30.7, which runs the
  SCL deck), `md5sum`, the PDK files (DRC deck, core/io GDS, layer properties, pad frames) and the tool files.
- **Optional:** python3-tk and a display (for the window), and openroad/yosys (only used for the version numbers in
  the form prefill).

`--install` uses the same pinned versions as the NIELIT WSL setup: apt packages, the KLayout 0.30.7 .deb (checked with
its SHA-256), and `pip install --user klayout==0.30.12`.

## Easiest way: the window (prefilled)
```bash
python3 $STG/silicon_token_gds_gui.py \
    ~/designs/56_matrix_vector_engine
```
The window fills every field from the design folder:
- **Silicon No. block:** `OSxxxx.gds` in the design root.
- **Silicon No.:** from the block's file name, or from the requisition form.
- **Requisition form:** `Silicon_Number_Requisition*.docx`.
- **Design name:** from the last run, the Makefile `DESIGN_NAME`, or the folder name (`56_matrix_vector_engine` →
  `MatrixVectorEngine`).
- **Chip GDS:** `step10_gdsii/results/chip_top_with_padframe.gds`.
- **Core DRC / LVS result:** `step11_drc/reports/drc_summary.txt`, `step12_lvs/reports/lvs_status.txt`.
- **Pad-frame log / SDC (optional):** `step10_gdsii/logs/padframe.log`, `config/*.sdc`.

A file that is not at its usual place is searched in the design folder and filled in automatically (the match whose
content looks right: `DRC: PASS`, `PASS`, a pad table, a `create_clock`). Every file field has **Browse...**, and
the block, chip GDS, requisition, downloaded tapeout form, signature, DRC, LVS, pad-frame log and SDC fields also have **Search**: it lists every
matching file in the design folder, best first, with its date and what it says (red = content does not look
right), and you pick one.

**Sample files.** The button **Sample files** opens a window that lists every input file: what it is, where it
usually is, what the tool reads from it, and - for the core DRC result, core LVS result, pad-frame log and SDC - a
sample in exactly the format the RTL-to-GDS flow writes, for a made-up design `my_chip` (look at it, or
**Save a copy...**). The samples form a sample design folder, `samples/my_design/` (in
`/opt/silicon_token_gds/samples/` after the Debian install):
```text
samples/my_design/
├── config/chip_top.sdc                      set clk_period 50.0  (clock for form section 2)
├── step10_gdsii/logs/padframe.log           pad table + signal routes (pad use, form section 6)
├── step11_drc/reports/drc_summary.txt       ... DRC: PASS
└── step12_lvs/reports/lvs_status.txt        LVS: PASS - Netlists match
```
Your own files must come from your own DRC / LVS / pad-frame runs. The block GDS, the chip GDS and the two forms
are described only (a block belongs to one design; the forms hold personal data).

**Any folder layout works.** The folders above are only where the tool looks first. If your files are elsewhere
(e.g. `final/my_chip.gds`, `signoff/drc_result.txt`, `forms/Silicon_Number_Requisition_OS0162.docx`), they are
found by the search or picked with Browse; on the command line give them with `--chip-gds`, `--token-gds`,
`--requisition`, `--tapeout-docx`, `--signature`, `--drc-summary`, `--lvs-status`, `--padframe-log`, `--sdc`.
- **Date:** today.
- **Version:** from the last run (v0 the first time).
- **PDK:** `$PDK_ROOT`.

It also shows:
- the requisition data (Silicon No., Requisition No., design title);
- the flow status (step 11 DRC, step 12 LVS);
- the result of the last tapeout run.

To use it:
1. Check the values.
2. Press **Check dependencies** the first time on a machine.
3. Press **Run tapeout**. The log appears live in colour (PASS green, FAIL red, WARN orange, ACTION blue); the DRC
   stage takes about 4 minutes.
4. Use the buttons to read the results: **Checklist**, **Form prefill**, **DRC report**, **Open submission folder**
   (Windows Explorer under WSL) and **View in KLayout** (final GDS with the DRC markers).

Notes:
- **Show command** copies the equivalent command line.
- **Text size:** **A-** / **A+** at the end of the option row (or Ctrl + / Ctrl -; Ctrl 0 = default 11 pt) makes
  all text in the window larger or smaller. The size is remembered in `~/.config/silicon_token_gds/gui.json`.
- **Bigger log:** drag the bar under the inputs upwards to make the log larger (the input rows fold away; the
  buttons stay visible), or double-click the bar to switch between a big log and the normal view. The position is
  remembered like the text size.

![Big log: the bar under the inputs dragged up; status lines and buttons stay visible](docs/guide_build/images/gui_biglog.png)
- **Test run** skips the DRC and writes to `step14_tapeout/test_run`, so the real `submission/` folder is never touched.
- Before replacing existing upload files, the window asks first.
- The values of each run are saved in `step14_tapeout/tapeout_settings.json` and loaded next time.

Without a display (or without python3-tk), the same thing works as questions in the terminal (press Enter to keep the
prefilled value):
```bash
python3 $STG/silicon_token_gds_gui.py --text \
    ~/designs/56_matrix_vector_engine
```
For design 56 there is also `make tapeout-gui` in the design root.

## Run from the command line
Example: design 56, Silicon No. OS0162, first submission (v0) on 21 Nov 2026:
```bash
export PDK_ROOT=$HOME/pdk/scl_c1d_17092026/open_pdks
mkdir -p ~/designs/56_matrix_vector_engine/step14_tapeout
cd ~/designs/56_matrix_vector_engine/step14_tapeout
python3 $STG/silicon_token_gds.py \
    --design-dir  .. \
    --token-gds   ../OS0162.gds \
    --silicon-no  OS0162 \
    --design-name MatrixVectorEngine \
    --version     v0 \
    --date        21112026 \
    --chip-gds    ../step10_gdsii/results/chip_top_with_padframe.gds \
    --requisition ../Silicon_Number_Requisition_OS0162.docx \
    --pdk-root    $PDK_ROOT \
    --deck        $PDK_ROOT/sclc1d/libs.tech/klayout/tech/drc/c1d_drc.drc \
    --place       auto \
    --logo-999    auto \
    --out-dir     .
```
This writes `submission/OS0162_MatrixVectorEngine_21112026_v0.gds`, `..._drc.txt` and `..._md5.txt`. It must end with
`TAPEOUT PACKAGE: PASS` (last line of `logs/tapeout.log`).

The same command with only the required options (everything else as above by default; the date is today's date):
```bash
cd ~/designs/56_matrix_vector_engine/step14_tapeout
python3 $STG/silicon_token_gds.py --design-dir .. --token-gds ../OS0162.gds \
    --design-name MatrixVectorEngine
```

Other cases:
```bash
# resubmission after a NIELIT revision request
python3 $STG/silicon_token_gds.py --design-dir .. --token-gds ../OS0162.gds \
    --design-name MatrixVectorEngine --version v1

# put the block at a fixed place (lower-left corner in um) instead of the automatic spot
python3 $STG/silicon_token_gds.py --design-dir .. --token-gds ../OS0162.gds \
    --design-name MatrixVectorEngine --place 4048,383

# quick test of another design without writing into it, and without the 4-minute DRC
python3 $STG/silicon_token_gds.py \
    --design-dir ~/designs/86_i2c_master \
    --token-gds  ~/designs/56_matrix_vector_engine/OS0162.gds \
    --design-name I2cMaster --out-dir /tmp/tapeout_test_86 --skip-drc

# design 56 through its Makefile (from the design root; step 14 is not part of make all)
make tapeout
make tapeout TAPEOUT_VERSION=v1
```
### Signed forms
**Signed Design Tapeout Submission Form (upload slot 2).** After you complete form section 9, echiphub offers
`Tapeout_Submission_<SN>.docx` for download. Put it in the design folder (or pass `--tapeout-docx`) and run the tool
again; `--form-only` is enough, and the GDS and its md5 stay the same. The tool then writes
`submission/Tapeout_Submission_<SN>_signed.pdf` (and the `.docx` in `supporting/`):
- **Signature block:** the portal form has no signature field, so a block (signature, name, designation,
  organisation, date) is added after its last paragraph.
- **Die origin:** "X min:" / "Y min:", which the portal leaves empty for 0, are filled with the die origin.
- **Original:** the downloaded file is not changed.

**Signed requisition form (the form that goes with the four files).** The tool makes
`submission/Silicon_Number_Requisition_OSxxxx_signed.docx` and `.pdf`. It is a copy of the requisition .docx with the
signature image placed at the "Focal Signature:" placeholder of the NIELIT template; the original .docx is not
changed. The PDF is made by LibreOffice, or by Microsoft Word through PowerShell under WSL.

**Tapeout form summary.**
The tool writes `submission/<base>_tapeout_form.pdf`, a 2-page A4 form. It contains:
- the SCL and NIELIT logos, taken from the requisition form;
- Section 9, the tape-out checklist, with Yes/No and evidence for each item (GDSII, block inserted, 0.005 µm grid,
  top cell, origin, DRC clean with the deck version, DRC report included);
- Section 1 (personal details from the requisition) and Section 2 (project information from `project_info.json`, with
  the frequency cross-checked against the design SDC);
- Sections 3-8 with every value of the run (tools, die and block coordinates, GDS size and MD5, PDK release and
  libraries, package and the use of all 52 pads, deliverable option, the four transfer items);
- the date and the signature image.

Inputs:
- **Signature:** `--signature <file>`, by default `signature.jpeg/.jpg/.png` in the design folder or in this tool folder.
- **Section 7 box:** `--deliverable 20+20 | 40-dies | 40-packages`.
- **PDF build:** needs `pdflatex`, which `check_deps.sh` checks.

Rebuild only the tapeout-form values and the signed form from the last run (no new GDS, so the md5 stays the same):
```bash
python3 $STG/silicon_token_gds.py \
    --design-dir ~/designs/56_matrix_vector_engine \
    --form-only --deliverable 20+20 [--signature $STG/signature.jpeg]
```

Run `python3 $STG/silicon_token_gds.py -h` for the full option list.
Defaults:
- **Chip GDS:** `<design>/step10_gdsii/results/chip_top_with_padframe.gds` (`--chip-gds`).
- **Output:** `<design>/step14_tapeout` (`--out-dir`).
- **Date:** today.
- **Block placement:** automatic, at the free spot with the largest clearance (`--place X,Y` to fix it).
- **Requisition form:** `Silicon_Number_Requisition*.docx` in the design folder (`--requisition`).
- **Core DRC result:** `<design>/step11_drc/reports/drc_summary.txt`, must contain `DRC: PASS` (`--drc-summary`).
- **Core LVS result:** `<design>/step12_lvs/reports/lvs_status.txt`, must contain `PASS` (`--lvs-status`).
- **Pad-frame log:** `<design>/step10_gdsii/logs/padframe.log`, pad use for form section 6 (`--padframe-log`).
- **SDC:** every `<design>/config/*.sdc`, clock frequency check for form section 2 (`--sdc`).

The files used by a full run are saved in `reports/integration_report.json`, so `--form-only` and `--status` use
the same files without giving the options again.

Needs python3 with the KLayout module (`import pya`) and the `klayout` binary (the SCL deck runs in `klayout -b`).
Exit code 0 means every check passed; 1 means a FAIL (see `logs/tapeout.log`); 2 means bad arguments.

## Output (`<design>/step14_tapeout/`)
| Path | Content |
|---|---|
| `submission/` | exactly the four files of echiphub "Submit Final Design":<br>1. `<SN>_<Design>_<ddmmyyyy>_<ver>.gds`<br>2. `Tapeout_Submission_<SN>_signed.pdf` (the echiphub form, signed)<br>3. `..._drc.txt`<br>4. `..._md5.txt`<br>Copied only on PASS. |
| `submission/supporting/` | signed copies that are not uploaded: `..._tapeout_form.pdf` (summary of all form values), `Silicon_Number_Requisition_<SN>_signed.pdf/.docx`, `Tapeout_Submission_<SN>_signed.docx` |
| `project_info.json` | your text for form section 2 (introduction, frequency, device application, workflow); written with the GUI button "Project info (sec. 2)" or by hand |
| `results/` | the same files plus `..._drc.lyrdb` (SCL deck markers) and `..._drc_supplement.lyrdb` |
| `reports/tapeout_checklist.md` | every Procedure item with PASS / FAIL / WARN / INFO / ACTION and evidence |
| `reports/tapeout_form_prefill.txt` | values for the echiphub Design Tapeout Submission Form, in form order: general, Section 3 (OS, layout tool, DRC tool, DRC rule file + versions), Section 4 (die width/height, X/Y min/max, die size, Silicon No. block bottom-left X/Y in mm - the unit the echiphub form asks for, with the um values in brackets, GDSII file name, size in bytes, MD5), Section 5 (PDK release name, core_c1d / io_c1d used, outside libraries), Section 6 (CoB package from Annexure-I + use of all pads from step10_gdsii/logs/padframe.log), Section 7 (deliverable option, `--deliverable`), Section 8 (the transfer items), Section 9 (the tape-out checklist: Yes/No for each item, answered from the tool's own checks, with evidence) |
| `reports/form_build/` | LaTeX source of the signed form (logos from the requisition .docx, the signature image) |
| `reports/integration_report.json` | everything measured (placement, layer 999, grid, library check, DRC counts, md5) |
| `logs/` | `tapeout.log`, `drc_scl.log`, `drc_supplement.log` |

## What is checked (Procedure document → tool)
| Procedure | Check |
|---|---|
| Step 1 / 2 | requisition form Silicon No. = block top cell = `--silicon-no`; format OS0001-OS9999 |
| Step 3 "exactly as received, no modification or scaling" | block placed once, R0, mag 1, on grid; per-layer XOR against the received file = 0; same letter cells. Only the block's own cell name changes to `<SN>_SN`, because the top cell itself must be named `<SN>` |
| 3a data format | GDSII header |
| 3b-I grid 0.005 µm | designer geometry and placements on grid; off-grid points inside SCL-supplied cells (library, pads, frame, block letters) are listed, not changed |
| 3b-I window | bottom-left (0,0), top-right a whole even number |
| 3b-II library | every library/pad/frame cell is geometry-identical to the PDK GDS; no custom cell uses a library name; deck version printed (check the portal for a newer one) |
| 3-III DRC clean | SCL deck `c1d_drc.drc`, unmodified, on the final GDS, top cell `<SN>`; `<base>_drc.txt` |
| 3-III naming | `Silicon no._Design Name_ddmmyyyy_Version.gds`, `..._drc.txt`, top cell = Silicon No. (case-sensitive) |
| 3-III MD5 | `md5sum` output in `<base>_md5.txt`, cross-checked |
| deck lines 93-122 | layer-999 (ignore_drc) polygons ≤ 2 |
| 5 / 6 | die 1-5 mm square, standard frame cell `frame<N>mmx<N>mm` present and identical to the PDK frame |
| 7 / 8 | CoB package from Annexure-I; delivery option is an ACTION item |
| flow | core DRC result (`--drc-summary`: `DRC: PASS`, `0 rule violations`, or only `@GUIDELINE` items) and core LVS result (`--lvs-status`: `LVS: PASS` or the SCL LVS deck's `Netlists match`) PASS - a missing file is only a WARN (designs that do not keep the 56-flow folders still run), a file that does not say PASS is a FAIL unless `--force`; `step10_gdsii/logs/padframe.status` is not checked - the pad frame is verified on the chip GDS itself |

## Build the pad-frame log (pad use for tape-out form section 6)

If your flow writes no pad-frame log (or one the tool cannot read), press **Build** next to the **Pad-frame log**
field, or run `silicon-token-gds-padlog --design-dir <design>` (`python3 $STG/padframe_log.py ...`). It searches the
design folder, shows which files it found, and builds the log step by step in the log window:
1. **Files:** the chip GDS with the pad frame, the SCL frame GDS of the die size, and - if present - a routed DEF
   that contains the pad instances.
2. **Pads:** every pad of the chip, named PAD1 ... PAD44 / PVDD01 / PVSS01 from the frame GDS labels.
3. **Signals:** from the routed DEF nets (chip port -> pad), or, without such a DEF, from the metal1 / via1 / metal2
   connectivity of the chip GDS (core pin label -> pad it reaches; labels inside library cells are ignored).
4. **Write:** `<design>/step14_tapeout/padframe_generated.log`, read back with the tool's own reader
   (`PADFRAME LOG: PASS`), and put into the Pad-frame log field.

## Chip with pads placed one by one (OpenROAD / OpenLane pad placement)

Some flows place the SCL pad cells one by one on the slots of the standard frame instead of using the frame GDS.
The pads are right, but the chip has no SCL frame cell `frameNmmxNmm`: the SCL logo `OS_SCL_logo` (the chip
orientation mark for bonding), the frame rings, boundary and markers are missing, and the check "standard pad frame
cell present" fails. `apply_scl_frame.py` (Debian package: `silicon-token-gds-frame`) fixes this without changing
the design:

```bash
silicon-token-gds-frame --chip chip.gds --out chip_sclframe.gds --snap-pad-pins
#  or: python3 $STG/apply_scl_frame.py --chip chip.gds --out chip_sclframe.gds --snap-pad-pins
```
- Every pad must sit exactly on a pad position of the SCL frame and be an unedited SCL I/O pad; otherwise it stops.
- The hand-placed pad instances are replaced by the SCL frame cell (own shapes, logo, pads). Pads that the design
  replaced by other SCL pads (e.g. IPAD20 inputs, OPAD04 outputs - frame document, step 3) are put into the frame
  at the same place. The tape-out tool accepts such a frame and lists the replaced pads.
- `--snap-pad-pins`: pin squares drawn on the bond pads by the pad-placement script are often off the 0.005 um grid;
  they are snapped (at most 2.5 nm, they must stay on the pad metal) and listed.
- Frame positions the chip leaves empty get the frame's own pad (the standard frame is used complete; the pads stay
  unconnected - add them to the LVS netlist). If chip shapes lie where such a pad goes (e.g. a supply strap run
  through the empty slot to the ring) the script stops and names them; remove them from the chip first.
- A copy of `OS_SCL_logo` in the chip's top cell is removed (the frame brings the logo); a logo moved away from the
  SCL position is reported.
- A self-check compares every layer with the input: only the frame's own shapes, the logo and the frame pads on
  unused positions may be new.
  The input GDS is never changed. Then run the SCL DRC deck (and LVS) on the output and use it as Chip GDS.

## Silicon No. block file with the wrong top cell (`OSxxxx_SN`)

SCL's block `OSxxxx.gds` has one top cell named exactly the Silicon No. (`OS0310`). Inside the final GDS this tool
renames the block cell to `OS0310_SN` (the top cell of the final GDS must be `OS0310`). If a block is saved out of an
earlier final GDS (KLayout "save cell as", or copied from another `step14_tapeout`), or a whole final GDS is chosen as
the block, the file is no longer the block as issued.

Since 2.12 the tool recovers it by itself (stage 0 BLOCK FILE): it takes the block cell out, restores the name
`OS0310` in a working copy `step14_tapeout/logs/OS0310_block_recovered.gds` (geometry not touched; the final check
"block geometry identical to the received file" still compares it layer by layer), continues with a WARN and leaves
your file unchanged. Please still download the original `OS0310.gds` from echiphub and keep it with the submission.
Check a block before use:

```bash
/usr/bin/python3 -c "import pya; L=pya.Layout(); L.read('OS0310.gds'); print([c.name for c in L.top_cells()])"   # ['OS0310']
```

## Layer 999 and the SCL logo
The SCL_C1D_PDK_17092026 frames already carry one layer-999 box inside `OS_SCL_logo`. The Silicon No. block brings a
second one, which is the deck limit of 2. The tool therefore adds no 999 shape by default (`--logo-999 auto`). The deck
still reports items inside the logo area: they come from the unmodified SCL frame, and the bare frame GDS gives the same
items. `_drc.txt` lists them in their own column, apart from the design result.

## Supplementary check (internal)
`drc_supplement.drc` (via over poly / over contact, a mandatory rule of the Digital reference document that the SCL deck
does not check) is run and reported in the checklist only. It is never part of the submitted DRC report.

## SCL 0.8 um CP8D PDK
The same tool also handles chips built with the SCL CP8D (0.8 um CMOS) open-source PDK. Nothing changes for C1D:
without options it still finds and uses the C1D PDK for a C1D chip.

```bash
# PDK_ROOT = the CP8D open_pdks folder (it holds scl_cp8d/)
export PDK_ROOT=<...>/Open_Source_SCL_0.8micron_PDK_digital/open_source_scl_cp8d/open_pdks
python3 silicon_token_gds.py --design-dir <design> --chip-gds <chip_in_cp8d_frame.gds> \
    --token-gds <design>/OSxxxx.gds --design-name MyDesign --out-dir <design>/step14_tapeout
#   optional: --pdk-root <cp8d open_pdks>  --pdk-kind cp8d
```

Which PDK is used: `--pdk-kind c1d|cp8d` if given; else the contents of `--pdk-root` (`sclc1d/` = C1D,
`scl_cp8d/` = CP8D); else, when both PDKs are installed, the one whose library cells the chip GDS uses (so a C1D design
still runs with C1D while `$PDK_ROOT` points to CP8D, and the other way round). `--status` / `--form-only` use the PDK of
the last full run. The GUI fills the PDK_ROOT field the same way.

What differs for CP8D:

| | C1D (1.2 um) | CP8D (0.8 um) |
|---|---|---|
| library GDS (compared cell by cell) | `sclc1d/digital_c1d/gds/core_c1d.gds`, `io_c1d.gds` | `scl_cp8d/libs.ref/digital_cp8d/gds/std_cells_cp8d.gds`, `pads_cp8d.gds`, `CORNER.gds` |
| pad frames | `<pdk>/../PadFrame_C1D/pad_frame_gds/frame<N>mmx<N>mm.gds` | `Padframe_database/pad_frame_gds/frame<N>mmx<N>mm.gds`, searched up to 5 folders above PDK_ROOT (or `--frame-gds`) |
| frame logo cell (layer-999 box inside) | `OS_SCL_logo` | `OS_SCL_logo$1` |
| SCL DRC deck | `.../drc/c1d_drc.drc` | `scl_cp8d/libs.tech/klayout/tech/drc/drc.lydrc` (`cp8d_drc.drc` in the same folder has the same rules); run as `klayout -b -r drc.lydrc -rd input=... -rd top_cell=... -rd report1=...`, its report is KLayout XML (lyrdb) |
| release name on the form | `SCL_C1D_PDK_<date>` | `SCL_CP8D_PDK_v1` (searched above PDK_ROOT) |
| texts | "SCL C1D (1.2 um CMOS)", technology node "SCL 1.2 µm" | "SCL CP8D (0.8 um CMOS)", "SCL 0.8 µm" |
| supplementary via-over-poly deck | run (internal) | not run (written for the C1D reference document) |

Helpers: `apply_scl_frame.py` (`silicon-token-gds-frame`) and `padframe_log.py` (`silicon-token-gds-padlog`, the
**Build** button) know the C1D frames and pads only; for a CP8D chip put it in the CP8D frame in your flow and give the
pad-frame log yourself (without one, form section 6 gives the package text and asks you to fill in the pin details
by hand).

Unchanged: the Silicon No. block rules (one top cell = Silicon No., one 999/0 box, placed unchanged as `<SN>_SN`), the
0.005 um grid, dbu 0.001 um, 1-5 mm dies, the 999 limit of 2 polygons (CP8D deck lines 111-142), file names, MD5 and the
form sections. Pads of the frame (SPAD00, ASPAD00, PVDD01, PVSS01) may be replaced by other `pads_cp8d` pads (e.g. OTPD02);
the frame check accepts that. As with C1D, the CP8D deck reports items inside the frame logo `OS_SCL_logo$1` (the bare
`frame5mmx5mm.gds` gives the same 214 items + 2 guideline flags); they are listed in their own column.
