Sample design folder for Silicon Token GDS: samples/my_design/
Made-up example files of a design called my_chip (not a real design), written exactly in the format the
RTL-to-GDS flow writes them. Use them to see what your own files must look like and where they usually are;
your own files must come from your own DRC / LVS / pad-frame runs.

my_design/
├── config/chip_top.sdc                         clock period: "set clk_period 50.0" / "create_clock ... -period"
├── step10_gdsii/logs/padframe.log              pad table + signal routes -> pad use (tape-out form section 6)
├── step11_drc/reports/drc_summary.txt          must contain the line "DRC: PASS"
└── step12_lvs/reports/lvs_status.txt           must contain "PASS"

The other inputs are not included: OSxxxx.gds (issued by SCL for one design), the chip GDS
step10_gdsii/results/chip_top_with_padframe.gds (your design), Silicon_Number_Requisition_OSxxxx.docx and
Tapeout_Submission_OSxxxx.docx (personal data). The example signature is example_signature.jpeg in the tool folder.
In the window: button "Sample files".
