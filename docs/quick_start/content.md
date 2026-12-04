# Silicon Token GDS — Quick Start: Run the Tapeout in the Window

**Course:** SCL Open PDK (1.2 µm C1D or 0.8 µm CP8D) — Chip Tapeout on echiphub

| Item | Value |
|---|---|
| Tool | Silicon Token GDS 2.13.1 (window mode) |
| Time | about 15 minutes (the DRC check alone takes 2–5 minutes) |
| You get | the 4 files to upload on echiphub |

## 1. Before You Start

You need these four things:

- [ ] Your finished chip in the SCL pad frame (DRC and LVS already done).
- [ ] The Silicon No. block from echiphub, for example `OS0162.gds`, copied into your design folder.
- [ ] The SCL PDK of your chip installed on the computer: C1D (1.2 µm) or CP8D (0.8 µm).
- [ ] A scan of your signature (`signature.jpeg`) in your design folder.

Install the tool once (Ubuntu or WSL terminal):

```bash
U=https://github.com/deep002993/silicon-token-gds
wget -O silicon_token_gds_tool.deb \
    $U/releases/latest/download/silicon_token_gds_tool.deb
sudo apt update
sudo apt install ./silicon_token_gds_tool.deb
silicon-token-gds-setup
```

The last line must end with `DEPENDENCY CHECK: PASS`.

## 2. Open the Window

```bash
silicon-token-gds-gui ~/designs/my_chip
```

Use your own design folder instead of `~/designs/my_chip`. The window opens and fills in every field by
itself. Your files can be in any folder of the design; the tool finds them.

The red numbers in the picture below are the places you use in this guide.

![The window. The red numbers show the order of the steps.](images/window_numbered.png)

## 3. Check the Values

Look at these five fields. Everything else can stay as it is.

| No. | Field | What to do |
|---|---|---|
| 1 | Design folder | Your design folder |
| 2 | Silicon No. | Same number as on echiphub |
| 3 | Design name | Letters and digits only |
| 4 | Deliverables | Choose `20+20` |
| 5 | Signature image | Your own signature |

If a field is empty or wrong, press **Browse...** to pick the file, or **Search** to let the tool list
the matching files in your design folder. Press **Sample files** to see what each file should look like.

## 4. Run the Tapeout

Press **Run tapeout** (6). The log at the bottom shows each check while it runs. Wait until the last line
says:

```text
TAPEOUT PACKAGE: PASS - package built
```

![A finished run: the last line says TAPEOUT PACKAGE: PASS](images/run_finished.png)

The tool has now added the Silicon No. block, checked the chip with the SCL DRC rules and made the
files for upload.

## 5. Fill the Form on echiphub

1. Press **Project info (sec. 2)** (7). Fill in the short fields about your chip (introduction, frequency,
   use, workflow) and press **Save**.
2. Press **Form prefill** (8). It shows every value the echiphub tape-out form asks for.
3. On echiphub, fill the tape-out form (sections 1 to 9) with these values.
4. After section 9, download `Tapeout_Submission_OS0162.docx` into your design folder.

## 6. Sign the Form and Upload

1. Press **Remake documents** (9). The tool checks the downloaded form and signs it.
2. Press **Open submission folder** (10). It holds the 4 files to upload:

```text
OS0162_MyChip_01122026_v0.gds
Tapeout_Submission_OS0162_signed.pdf
OS0162_MyChip_01122026_v0_drc.txt
OS0162_MyChip_01122026_v0_md5.txt
```

3. On echiphub, open **Submit Final Design** and upload these 4 files.

That's it. Your design is submitted.

## 7. If Something Goes Wrong

| What you see | What to do |
|---|---|
| A red **FAIL** line | Read the line; it says what is wrong |
| A field is empty | Press **Search** or **Browse...** |
| Pad-frame log empty | Press **Build** on that row (C1D chips) |
| Chip made with the 0.8 µm CP8D PDK | Choose the CP8D `open_pdks` folder in **PDK_ROOT** |
| Yellow **WARN** about the block file | The tool fixed it by itself; keep the original `OSxxxx.gds` from echiphub |
| Text too small | Press **A+** |
| Log too small | Drag the bar under the inputs up |
| Still stuck | Send `step14_tapeout/logs/tapeout.log` |

*Previous:* [Silicon Token GDS — User Guide (all details)](https://github.com/deep002993/silicon-token-gds/releases/latest/download/Silicon_Token_GDS_User_Guide.pdf)
*Next:* [echiphub — Submit Final Design](https://verify.echiphub.in)
