# Silicon Token GDS — User Guide: Building the SCL Tapeout Package (C1D 1.2 µm and CP8D 0.8 µm)

**Course:** SCL Open PDK (1.2 µm C1D and 0.8 µm CP8D) — Chip Tapeout on echiphub

| Item | Value |
|---|---|
| Tool | silicon_token_gds (GUI + command line) |
| Version | 2.13.1 (4 December 2026) |
| Author | Deepak, Sr. VLSI Engineer, NIELIT CoE |
| Works on | Ubuntu 22.04 / 24.04, native or WSL2 on Windows |
| Needs | the SCL C1D (1.2 µm) or CP8D (0.8 µm) PDK, a finished chip in the SCL pad frame |

## 1. Title

**Silicon Token GDS — turn your finished chip into the four files that SCL asks for**

When your chip is finished (DRC clean, LVS clean, placed in the SCL pad frame), SCL gives you a small GDS
called the **Silicon No. block** (for example `OS0162.gds`). Before you can submit, this block has to be
added to your chip, the result has to be checked with the SCL DRC deck, and a few files must be named and
signed exactly as the SCL *Comprehensive Procedure Document* says.

This tool does all of that for you with one button. It does not change your design or the SCL files; it
only adds the block, checks everything and writes the submission files.

## 2. Objective

After reading this guide you will be able to:

1. Install the tool on any laptop (Debian package or zip).
2. Open the window, check the values it fills in for you, and run the tapeout.
3. Read the results and know when everything is correct (`TAPEOUT PACKAGE: PASS`).
4. Fill the echiphub tape-out form with the values the tool gives you.
5. Get the signed form and upload the four final files on echiphub.

**Scope:** any design made with the SCL C1D (1.2 µm) or CP8D (0.8 µm) PDK and the standard SCL pad frame of that
PDK — for example the designs made with the design-56 flow (`step10_gdsii/results/chip_top_with_padframe.gds`).
The tool finds out by itself which PDK a chip uses (section 5.6).

## 3. Theory (Multi-Level)

### 3.1 Beginner — What is the Silicon No. block?

Many designs from different people go onto one shared wafer (a "shuttle"). To tell the chips apart, SCL
gives every design a number such as **OS0162** and a small GDS block that writes this number in metal
(about 270 µm × 60 µm). You must put this block somewhere free on your chip, **without changing it**.
The top cell of your final GDS must then be called exactly like the number (`OS0162`).

### 3.2 Intermediate — What SCL checks in your files

| SCL rule | What it means for you | Done by the tool |
|---|---|---|
| Block "exactly as received" | No scaling, no rotation, no edits | Places it once, checks it with an XOR = 0 |
| Top cell = Silicon No. | Final top cell `OS0162` | Yes |
| GDS grid 0.005 µm | Your shapes on the grid | Checked |
| Origin (0,0) | Chip corner at 0,0 | Checked |
| Library cells not edited | SCL cells unchanged | Compared with the PDK |
| DRC clean (SCL deck) | 0 rule violations | Runs the SCL deck |
| File names | `OS0162_Name_ddmmyyyy_v0.gds` | Names every file |
| MD5 checksum | Proves the file is not damaged | Writes `_md5.txt` |

### 3.3 Advanced — Things the tool takes care of quietly

- **Layer 999.** The SCL DRC deck ignores everything under layer 999, but allows at most two such boxes.
  The block brings one and the SCL frame logo already has one, so the tool adds none (`auto`).
- **Logo DRC items.** The SCL logo in the pad frame gives some DRC items. They come from the SCL frame
  itself, so the DRC report lists them separately from your design result.
- **Protection.** Once you have downloaded the filled echiphub form for a version, the tool refuses to
  build a new GDS of that version (a new GDS has a new MD5, and the form would no longer match).
  Use version `v1` for a resubmission.

## 4. Architecture / Concept

The tool takes three inputs from your design folder and gives one output folder:

```text
 design folder                          step14_tapeout/
 ---------------------------            ------------------------------
 OS0162.gds (from echiphub)   --+       submission/   (upload these)
 Silicon_Number_Requisition   --+-->      OS0162_Name_date_v0.gds
   _OS0162.docx (optional)      |         OS0162_Name_date_v0_drc.txt
 step10_gdsii/results/        --+         OS0162_Name_date_v0_md5.txt
   chip_top_with_padframe.gds             Tapeout_Submission_..._signed.pdf
                                        reports/  (checklist, form values)
                                        logs/     (tapeout.log)
```

The whole tapeout, and who does each stage:

| Stage | What | Who |
|---|---|---|
| 1 | Chip finished: DRC, LVS, pad frame PASS | your design flow |
| 2 | Silicon No. issued; download `OSxxxx.gds` | you, on echiphub |
| 3 | Add block, run DRC, write MD5 | **this tool** |
| 4 | Values for the tape-out form | **this tool** (Form prefill) |
| 5 | Fill the form, download the .docx | you, on echiphub |
| 6 | Sign the downloaded form | **this tool** (Remake documents) |
| 7 | Upload the four files | you, on echiphub |

## 5. Implementation (Installation)

### 5.1 Option A — Debian package (recommended)

```bash
sudo apt update
sudo apt install ./silicon_token_gds_tool.deb
silicon-token-gds-setup
```

This command:

- `apt update` refreshes the package list (without it apt may fail with "404 Not Found").
- `apt install` installs the tool in `/opt/silicon_token_gds` and downloads what it needs
  (python3-tk, Pillow, LaTeX; about 230 MB the first time).
- `silicon-token-gds-setup` (once per user) installs KLayout 0.30.7 and its Python module, which are not
  in Ubuntu, and ends with `DEPENDENCY CHECK: PASS`.

After this you have a menu entry **Silicon Token GDS** (on Windows it appears in the Start menu) and the
commands `silicon-token-gds-gui` (window), `silicon-token-gds` (command line), `silicon-token-gds-frame`
(put a chip into the SCL frame cell, Step 3b) and `silicon-token-gds-padlog` (build the pad-frame log,
Step 3a).

### 5.2 Update or remove the Debian package

**Update to a new version.** You do not have to remove or reinstall anything: download the newest package
and install it over the old one. apt replaces the installed version in place.

```bash
U=https://github.com/deep002993/silicon-token-gds
wget -O silicon_token_gds_tool.deb \
    $U/releases/latest/download/silicon_token_gds_tool.deb
sudo apt install ./silicon_token_gds_tool.deb
dpkg -l silicon-token-gds-tool
```

This command:

- `wget` downloads the latest release (the link always points to the newest version).
- `sudo apt install ./silicon_token_gds_tool.deb` replaces the installed version with the new one.
- `dpkg -l` shows the installed version in the third column (for example `2.8.1`).

What stays as it is: your design folders and everything in `step14_tapeout/`, the saved values of each
design, your text size and log-bar position, and KLayout with its Python module, so
`silicon-token-gds-setup` does not have to be run again.

Good to know:

- Always write `./` before the file name; without it apt looks for the package on the internet.
- If apt reports "404 Not Found" for other packages, run `sudo apt update` and install again.
- With the zip version, unzip the new zip over the old folder. Keep your own `signature.jpeg` in your
  design folder, because the one in the tool folder is replaced by the example signature.

**Remove the tool.**

```bash
sudo apt remove silicon-token-gds-tool
sudo apt autoremove
```

This command:

- `apt remove` deletes the tool (`/opt/silicon_token_gds`, the commands and the menu entry). Your design
  folders and everything in `step14_tapeout/` stay untouched.
- `apt autoremove` (optional) also removes the packages that were installed only for this tool, such as
  LaTeX. apt lists them first and asks before it removes anything.

### 5.3 Option B — Zip folder (no installation)

```bash
unzip silicon_token_gds_01122026.zip -d ~/tools
python3 ~/tools/silicon_token_gds/silicon_token_gds_gui.py
```

On the first start the tool checks what is missing and installs it (it asks once for your sudo password).

### 5.4 The SCL PDK

The PDK needs your echiphub login, so the tool does not download it. Install it as usual (for example
`~/pdk/scl_c1d_17092026/open_pdks`). The tool finds it by itself in `$PDK_ROOT`, `~/pdk/*/open_pdks` or
`/opt/pdk/*/open_pdks`. If it is somewhere else:

```bash
export PDK_ROOT=/path/to/open_pdks
```

### 5.5 Your signature

The tool signs the forms with an image. The package only contains an **example signature**. Use your own:
put a scan named `signature.jpeg` (or `.jpg` / `.png`) in your design folder, or choose it in the
**Signature image** field of the window.


### 5.6 SCL 0.8 µm CP8D PDK

The same tool, window and commands also build the tape-out package of a chip made with the SCL CP8D (0.8 µm)
PDK. Set `PDK_ROOT` to the CP8D `open_pdks` folder (the one that holds `scl_cp8d/`), or choose it in the
**PDK_ROOT** field of the window:

```bash
export PDK_ROOT=<...>/open_source_scl_cp8d/open_pdks
silicon-token-gds-gui ~/designs/my_cp8d_chip
```

**Which PDK is used:** `--pdk-kind c1d` / `--pdk-kind cp8d` if you give it. Otherwise the folder in
`PDK_ROOT` decides (`sclc1d/` = C1D, `scl_cp8d/` = CP8D). When both PDKs are installed, the tool uses the one
whose library cells your chip GDS contains, so a C1D chip still runs with C1D while `PDK_ROOT` points to CP8D,
and the other way round.

| | C1D (1.2 µm) | CP8D (0.8 µm) |
|---|---|---|
| Library cells checked | `core_c1d.gds`, `io_c1d.gds` | `std_cells_cp8d.gds`, `pads_cp8d.gds`, `CORNER.gds` |
| Pad frames | `PadFrame_C1D/pad_frame_gds` | `Padframe_database/pad_frame_gds` (found above `PDK_ROOT`) |
| Logo cell of the frame | `OS_SCL_logo` | `OS_SCL_logo$1` |
| SCL DRC deck | `c1d_drc.drc` | `drc.lydrc` |
| Form texts | SCL 1.2 µm, `SCL_C1D_PDK_<date>` | SCL 0.8 µm, `SCL_CP8D_PDK_v1` |
| Via-over-poly extra check | run (internal) | not run |

Everything else is the same: Silicon No. block rules, 0.005 µm grid, 1–5 mm dies, layer 999 (at most 2),
file names, MD5 and the form sections. The CP8D frame logo gives 214 DRC items that SCL's own frame also
gives; the tool lists them apart from your design's result.

**Note:** the two helpers `silicon-token-gds-frame` (Step 3b) and **Build** / `silicon-token-gds-padlog`
(Step 3a) know the C1D frames only. For a CP8D chip, place it in the CP8D frame in your own flow and give the
pad-frame log yourself; without one, form section 6 asks you to fill in the pin details by hand.

## 6. Lab / Hands-on Section

### Step 1 — Prepare the design folder

Copy the two files from echiphub into the root of your design folder:

```text
~/designs/my_chip/OS0162.gds
~/designs/my_chip/Silicon_Number_Requisition_OS0162.docx
```

Your chip must already be in the pad frame:
`~/designs/my_chip/step10_gdsii/results/chip_top_with_padframe.gds`.

### Step 2 — Open the window

```bash
silicon-token-gds-gui ~/designs/my_chip
```

This command opens the window and fills every field from the design folder (with the zip version:
`python3 ~/tools/silicon_token_gds/silicon_token_gds_gui.py ~/designs/my_chip`).

![The Silicon Token GDS window: inputs filled from the design folder, status lines in blue, buttons and the log](images/gui_main.png)

**Text too small or too big?** Press **A+** or **A-** at the end of the row with *Test run* and *Force*
(or Ctrl + / Ctrl -; Ctrl 0 goes back to the default 11 pt). The tool remembers your size.

### Step 3 — Check the values

Read the fields from top to bottom. Usually you only check these:

| Field | What to check |
|---|---|
| Silicon No. | Same number as on echiphub (e.g. `OS0162`) |
| Design name | Letters and digits only, no `_` or spaces |
| Version | `v0` for the first submission |
| Date | Today, as `ddmmyyyy` |
| Deliverables | Usually `20+20` (20 dies + 20 packages) |
| Signature image | Your own signature, not the example |
| Tapeout form from echiphub | Empty until you download it (Step 7) |
| Core DRC / LVS result | Found by itself; must say PASS |
| Pad-frame log, SDC | Optional; found by itself |

Your files can be in any folder of your design: the usual places (`step10_gdsii`, `step11_drc` ...) are only
where the tool looks first. If a file is somewhere else, the tool searches the design folder and fills in
the best match. If the core DRC or LVS result is missing, the run still goes on and shows a WARN. Press **Search** next to a field to see every
matching file with its date and what it says (red means the content does not look right, for example no
PASS line), then pick one and press **Use**. **Browse...** lets you pick any file yourself.

![The Search list for the core DRC result: the best match first, red lines do not say PASS](images/gui_search.png)

**Not sure what a file should look like?** Press **Sample files**. The window lists every input with what it
is, where it usually is and what the tool reads from it. For the DRC result, the LVS result, the pad-frame log
and the SDC it shows a sample in exactly the format the flow writes, for a made-up design *my_chip*, so you can
make your own files look the same and put them in the same place. **Save a copy...** saves a sample. The
samples are also in the tool folder as a sample design folder:

```text
samples/my_design/
  config/chip_top.sdc                    clock period
  step10_gdsii/logs/padframe.log         pad table + routes
  step11_drc/reports/drc_summary.txt     ... DRC: PASS
  step12_lvs/reports/lvs_status.txt      LVS: PASS
```

Your own files must come from your own DRC, LVS and pad-frame runs.

![Sample files: the pad-frame log of the made-up design my_chip, in the real format](images/gui_samples.png)

The blue lines under the fields show what the tool found: the requisition data and the flow status
(core DRC and LVS must both say PASS).

### Step 3a — If the pad-frame log is missing: press Build

The pad-frame log tells the tool which signal is on which pad (tape-out form section 6). If your flow wrote
none, or one the tool cannot read, press **Build** next to the **Pad-frame log** field (terminal:
`silicon-token-gds-padlog --design-dir .`). The tool searches your design folder for the chip GDS and, if
there is one, a routed DEF with the pads. It shows which files it found, then builds the log step by step in the
log window: files, pads, signals, write. At the end it says `PADFRAME LOG: PASS` and puts
`step14_tapeout/padframe_generated.log` into the field. It works with any folder layout; without a DEF it follows
the metal of the chip GDS from each core pin label to its pad.

![Build on the Pad-frame log row: the log is built from the chip GDS and filled in (PADFRAME LOG: PASS)](images/gui_padlog.png)

### Step 3b — If the chip has no SCL frame cell: silicon-token-gds-frame

Some flows place the SCL pads one by one on the frame positions instead of using the SCL frame GDS. The
pads are right, but the SCL frame cell (with the SCL logo, rings and markers) is missing, and the check
"standard pad frame cell present" fails. Put the chip into the SCL frame cell without changing the design:

```bash
silicon-token-gds-frame --chip chip.gds --out chip_sclframe.gds \
    --snap-pad-pins
```

Every pad must sit exactly on an SCL pad position; pads replaced by other SCL pads (frame document, step 3)
are kept and listed. `--snap-pad-pins` moves pin squares that are off the 0.005 µm grid onto it (at most
2.5 nm). Run the SCL DRC (and LVS) on `chip_sclframe.gds` and choose it as **Chip GDS**; a file named
`*_sclframe.gds` next to your chip is picked by the window by itself.

### Step 4 — Check dependencies (first time only)

Press **Check dependencies**. The log must end with:

```text
DEPENDENCY CHECK: PASS
```

### Step 5 — Run the tapeout

Press **Run tapeout**. The log shows every check live: PASS in green, FAIL in red, WARN in orange,
ACTION in blue. The DRC stage takes 2–5 minutes. The run is finished when the last line says:

```text
TAPEOUT PACKAGE: PASS - package built
```

**Want to see more of the log?** Drag the bar between the inputs and the blue status lines upwards: the
log gets bigger and the buttons stay visible. Double-click the bar to switch between a big log and the
normal view.

![Big log: the bar dragged up - the inputs fold away, the buttons and the log stay](images/gui_biglog.png)

**Tip:** tick **Test run** first if you only want to try it: it skips the DRC and writes to a separate
`test_run` folder, so the real submission files are never touched.

### Step 6 — Look at the results

Use the result buttons:

| Button | Opens |
|---|---|
| Checklist | Every procedure item with PASS / FAIL and evidence |
| Form prefill | All values for the echiphub tape-out form |
| DRC report | The `_drc.txt` file that you will upload |
| Tapeout report | A PDF that documents the whole tapeout |
| Open submission folder | The folder with the upload files |
| View in KLayout | The final GDS with the block |

![The Silicon No. block OS0162 placed in a free area between the core and the pads](images/silicon_no_block_crop.png){width=70%}

### Step 7 — Fill the echiphub tape-out form

1. Press **Project info (sec. 2)** and write the short project description (introduction, frequency,
   application). The tool saves it in `step14_tapeout/project_info.json`.
2. Press **Form prefill**. Copy each value into the matching field of the echiphub form (sections 1–9).
   The Silicon No. block coordinates (section 4) are given in **mm**, the unit the form asks for, with
   the µm values in brackets.
3. When you finish section 9, echiphub offers `Tapeout_Submission_OS0162.docx`. Download it into your
   design folder.

### Step 8 — Sign the form

Press **Remake documents**. The tool first checks that the downloaded form describes exactly this package
(file name, size, MD5, die size). If it matches, it adds your signature and writes
`submission/Tapeout_Submission_OS0162_signed.pdf`. The GDS and its MD5 do not change.

### Step 9 — Upload on echiphub

In **Submit Final Design**, upload the four files from `step14_tapeout/submission/`:

```text
OS0162_MyChip_01122026_v0.gds
Tapeout_Submission_OS0162_signed.pdf
OS0162_MyChip_01122026_v0_drc.txt
OS0162_MyChip_01122026_v0_md5.txt
```

### Step 10 — Where am I? (any time)

```bash
silicon-token-gds --design-dir ~/designs/my_chip --status
```

This command prints every stage as DONE / TODO / WARN and the NEXT thing to do. The **Status** button in
the window shows the same.

### Without a window (terminal only)

```bash
silicon-token-gds-gui --text ~/designs/my_chip
```

The same values are asked one by one in the terminal; press Enter to keep the value shown.

## 7. Waveform / Verification Insight

There are no waveforms here; the "result" is the log and the files. A good run looks like this:

```text
[PASS  ] top cell name is exactly the Silicon No.
[PASS  ] block geometry identical to the received file
         (XOR per layer): differences 0
[PASS  ] GDSII clean with respect to the SCL DRC rules:
         0 rule violation(s) in the design
[PASS  ] MD5 checksum (md5sum) of the final GDSII
TAPEOUT PACKAGE: PASS - package built
```

What the other words in the log mean:

| Word | Meaning | Do you need to act? |
|---|---|---|
| PASS | Check is correct | No |
| INFO | Information only | No |
| WARN | Known, accepted item (e.g. SCL logo DRC items) | Read it |
| ACTION | Something only you can do (e.g. upload) | Yes |
| FAIL | Must be fixed; no upload files are written | Yes |

You can check the MD5 yourself at any time:

```bash
cd ~/designs/my_chip/step14_tapeout/submission
md5sum -c *_md5.txt
```

The answer must be `... .gds: OK`.

![The final chip: core, SCL pad frame and the Silicon No. block (top)](images/chip_full.png){width=70%}

## 8. Common Issues & Debug Tips

| Issue | Likely Cause | Fix |
|---|---|---|
| apt: "404 Not Found" | Old package list | `sudo apt update`, then install again |
| `DEPENDENCY CHECK: FAIL` | KLayout or module missing | `silicon-token-gds-setup` |
| "PDK not found" | PDK in another folder | `export PDK_ROOT=<...>/open_pdks` |
| "core DRC/LVS not PASS" | Flow not finished | Finish step 11/12 and `make padframe` |
| Silicon No. mismatch | Wrong block or form | Use the files of your number |
| C1D chip checked with CP8D (or the reverse) | Wrong PDK picked | Set `PDK_ROOT`, or `--pdk-kind c1d` / `cp8d` (section 5.6) |
| WARN "Silicon No. block file as issued by SCL" | Block saved out of an earlier final GDS (top cell `OSxxxx_SN`), or a final GDS chosen as the block | The tool rebuilds the original block by itself (geometry unchanged) and goes on; download the original `OSxxxx.gds` from echiphub and keep it |
| "standard pad frame cell present: FAIL" | Pads placed one by one, no SCL frame cell | `silicon-token-gds-frame` (Step 3b) |
| Pad-frame log missing or unreadable | Flow wrote no log | **Build** (Step 3a) |
| "klayout (pya) missing" only in one terminal | A Python virtual environment is active | Use `silicon-token-gds-gui` or `/usr/bin/python3` |
| Forms signed "Example" | Example signature used | Choose your own signature image |
| "full run refused (exit 3)" | Form already downloaded | **Remake documents**, or version `v1` |
| No window opens | No display / no Tk | Use `--text` mode |
| Text too small or too big | Screen size | **A+** / **A-** (Ctrl + / Ctrl -) |

Before you upload, tick every line:

- [ ] Last log line: `TAPEOUT PACKAGE: PASS`
- [ ] DRC report says `0 DRC rule violation(s) in the design`
- [ ] `md5sum -c` says OK
- [ ] The signed form shows **your** signature
- [ ] The four files in `submission/` have today's date and the right version
- [ ] The DRC deck on echiphub is not newer than the one in the report

## 9. Summary

| Module | Component | Status |
|---|---|---|
| Install | Debian package or zip | One command |
| Inputs | Block GDS, requisition, chip GDS | Found automatically |
| Integration | Block added unchanged, top cell renamed | Checked (XOR = 0) |
| Sign-off | SCL DRC deck, grid, origin, library cells | Checked |
| Files | GDS, DRC report, MD5, signed form | Named as SCL asks |
| Upload | Four files in `submission/` | Done by you on echiphub |

In short: put `OSxxxx.gds` in your design folder, open the window, press **Run tapeout**, wait for
`TAPEOUT PACKAGE: PASS`, fill the echiphub form with **Form prefill**, sign it with
**Remake documents**, and upload the four files.

## 10. References & Appendices

### 10.1 References

- SCL — *Comprehensive Procedure Document — SCL 1.2 micron Open PDK* (steps 1–8).
- SCL DRC deck: C1D `c1d_drc.drc`, CP8D `drc.lydrc` (version shown in your DRC report).
- `/opt/silicon_token_gds/README.md` (or `README.md` in the zip) — full technical description.

### 10.2 Command-line version

The window only builds this command for you (button **Show command**). The shortest form:

```bash
cd ~/designs/my_chip
silicon-token-gds --design-dir . --token-gds OS0162.gds \
    --design-name MyChip
```

Useful options:

| Option | Use |
|---|---|
| `--version v1` | Resubmission after a revision request |
| `--date ddmmyyyy` | Another date in the file names |
| `--place X,Y` | Fixed block position in µm (default `auto`) |
| `--skip-drc` | Quick test without the DRC (not for upload) |
| `--out-dir <folder>` | Write somewhere else |
| `--form-only` | Only remake forms and signatures |
| `--deliverable 20+20` | Section 7 option of the form |
| `--signature <file>` | Your signature image |
| `--drc-summary <file>` | Core DRC result (default: step 11) |
| `--lvs-status <file>` | Core LVS result (default: step 12) |
| `--padframe-log <file>` | Pad-frame log (form section 6) |
| `--sdc <file>` | SDC for the clock frequency |
| `--status` | Show the stage list and the next step |
| `--silicon-no OSxxxx` | Silicon No. (default: the block's top cell) |
| `--pdk-kind cp8d` | Use the SCL 0.8 µm CP8D PDK (default: automatic) |

Two more commands come with the package:

```bash
silicon-token-gds-padlog --design-dir .          # build the pad-frame log
silicon-token-gds-frame --chip chip.gds \
    --out chip_sclframe.gds --snap-pad-pins      # chip into the SCL frame
```

Exit code 0 means every check passed, 1 means a FAIL (see `logs/tapeout.log`), 2 means a wrong option.

### 10.3 Output folder `step14_tapeout/`

| Path | Content |
|---|---|
| `submission/` | The four upload files (only written on PASS) |
| `submission/supporting/` | Signed copies that are not uploaded |
| `reports/` | Checklist, form values, tapeout report PDF |
| `results/` | Same files + DRC marker databases |
| `logs/` | `tapeout.log`, DRC logs |
| `tapeout_settings.json` | The values of your last run |

*Previous:* [Silicon Token GDS — technical README](README.md)
*Next:* [echiphub portal — Submit Final Design](https://verify.echiphub.in)
