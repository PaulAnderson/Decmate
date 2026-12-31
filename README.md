# Decmate
Tools and information for the old Decmate computers (1980s vintage)
By Paul Anderson December 2026

## About the disk tools
All are experimental. Use at your own risk. I am uploading them to this repostory as I work on them and use them to examine some old floppy disks for curiousity.

### rx50_scp2img
Converts a raw flux image in .scp format to a 400KB image by decoding the MFM and finding rx50 sectors.
I used GreazeWeazle to read a couple of my old Decmate 2 disks without decoding them. SCP was the output format.
If you already have a 400k disk image you can skip this step.

Tested on: A disk in my collection labelled "DECMate II Games" and read in using GreaseWeazle and a Teac FD-55GFR drive in December 2026

This seems to work well.

### rx50_os8_extract
Extracts the files from the rx50 disk image, assuming it is in OS8 format (directory on track 1 sector 3)

Tested on:
* The converted DECMate II Games disk
* "Intro to Comms" disk 0 downloaded from  https://archive.org/details/decmate-ii-intro-to-comm
* "System Test Diskette" from https://archive.org/details/decmate-ii-system-test-diskette

It seems to work but I have no way of verifying the contents of the extracted files apart from seeing plausible human-readable text in each file.

### brts_decompile
Take an extracted file, and decompile/detokenise the basic into text based on token definitions in brts.pa
This is very experimental.I dont know if it is the right approach.
brts is the assembly version of the compiled brts.sv which is included on the decmate 2 games disk.

Tested on:
* The converted DECMate II Games disk

This seems to work, it creates BASIC program listings which look reasonable, but the program listings have not been tested

#### Example output:
```
PS C:\git\Decmate\DiskTools> python  rx50_os8_extract.py disk.img -o gamesdisk
RX50 OS/8 Extraction Log — disk.img
==============================================================================
Track 0 Sector 3: DEC LK201 keyboard table ('KBDBRD') detected.
Directory (Track 1, Sector 3+): 30 entries

 #  Filename     Blks Range     Start   End     Date           Encoding               Notes
-------------------------------------------------------------------------------------------
 1  ABSLDR.SV       6 56-61     T06S4   T07S3   Jan 23 (yr 6)  OS8_SV_BINARY          CCB F1:2000 (1 segs); PDP-8/HD6120 core image
 2  CCL.SV         29 62-90     T07S5   T10S1   Jan 23 (yr 6)  OS8_SV_BINARY          CCB F1:2001 (4 segs); PDP-8/HD6120 core image
 3  DIRECT.SV       7 91-97     T10S3   T10S6   Jan 23 (yr 6)  OS8_SV_BINARY          CCB F1:4600 (1 segs); PDP-8/HD6120 core image
 4  FOTP.SV         8 98-105    T10S8   T11S2   Jan 23 (yr 6)  OS8_SV_BINARY          CCB F1:4600 (1 segs); PDP-8/HD6120 core image
 5  PIP.SV         14 106-119   T11S4   T12S10  Jan 23 (yr 6)  OS8_SV_BINARY          CCB F1:3000 (2 segs); PDP-8/HD6120 core image
 6  SETUP.SV        2 120-121   T13S1   T13S3   Jan 23 (yr 6)  OS8_SV_BINARY          CCB F0:0200 (1 segs); PDP-8/HD6120 core image
 7  BATCH.SV       10 122-131   T13S5   T14S3   Jan 23 (yr 6)  OS8_SV_BINARY          CCB F0:0200 (2 segs); PDP-8/HD6120 core image
 8  MENU.SV         3 132-134   T14S5   T14S9   Jan 23 (yr 6)  OS8_SV_BINARY          CCB F0:0200 (1 segs); PDP-8/HD6120 core image
 9  BASIC.OV       19 135-153   T14S2   T16S7   Oct  4 (yr 4)  OS8_SV_BINARY          CCB F0:7605 (3 segs); PDP-8/HD6120 core image
10  DEFUSE.SV      12 154-165   T16S9   T17S2   Dec  5 (yr 3)  OS8_SV_BASIC           CCB F0:7000 (2 segs); compiled OS/8 BASIC (~51 pool strings, ~0 line headers)
11  BRTS.SV        25 166-190   T17S4   T20S1   Oct  4 (yr 4)  OS8_SV_BINARY          CCB F0:7605 (2 segs); PDP-8/HD6120 core image
12  WDSRCH.SV      58 191-248   T20S3   T25S8   Dec 14 (yr 4)  OS8_SV_BASIC           CCB F0:7000 (5 segs); compiled OS/8 BASIC (~87 pool strings, ~0 line headers)
13  WORDS.DA       25 249-273   T25S10  T28S7   Dec 14 (yr 4)  3_IN_2_ASCII_PARITY    printability=100.0%, len=9518B, Ctrl+Z @ byte 9518 (hi=9518, lo=0)
14  SOBER.SV       13 274-286   T28S9   T29S4   Dec 14 (yr 4)  OS8_SV_BASIC           CCB F0:7000 (2 segs); compiled OS/8 BASIC (~40 pool strings, ~0 line headers)
15  RACE4.SV       23 287-309   T29S6   T31S10  Dec 14 (yr 4)  OS8_SV_BASIC           CCB F0:7000 (3 segs); compiled OS/8 BASIC (~63 pool strings, ~5 line headers)
16  GMU.SV         15 310-324   T32S1   T33S9   Jul 21 (yr 7)  OS8_SV_BASIC           CCB F0:7000 (2 segs); compiled OS/8 BASIC (~48 pool strings, ~0 line headers)
17  HANGMN.SV      80 325-404   T33S2   T41S9   Dec 14 (yr 4)  OS8_SV_BASIC           CCB F0:7000 (6 segs); compiled OS/8 BASIC (~96 pool strings, ~0 line headers)
18  BLACK3.SV      26 405-430   T41S2   T44S1   Dec 25 (yr 4)  OS8_SV_BASIC           CCB F0:7000 (3 segs); compiled OS/8 BASIC (~83 pool strings, ~0 line headers)
19  SPACE1.SV      80 431-510   T44S3   T52S1   Dec 18 (yr 4)  OS8_SV_BASIC           CCB F0:7000 (6 segs); compiled OS/8 BASIC (~112 pool strings, ~109 line headers)
20  HMRAB2.SV      19 511-529   T52S3   T53S10  Dec 14 (yr 4)  OS8_SV_BASIC           CCB F0:7000 (2 segs); compiled OS/8 BASIC (~71 pool strings, ~0 line headers)
21  CANAM4.SV      29 530-558   T54S1   T56S8   Jul 19 (yr 7)  OS8_SV_BASIC           CCB F0:7000 (3 segs); compiled OS/8 BASIC (~89 pool strings, ~21 line headers)
22  TEXT2.TX       22 559-580   T56S10  T59S1   Oct 18 (yr 4)  3_IN_2_ASCII_MIXED     printability=100.0%, len=8282B, Ctrl+Z @ byte 8282 (hi=8200, lo=82)
23  SLTMCH.SV      21 581-601   T59S3   T61S3   Dec  5 (yr 3)  OS8_SV_BASIC           CCB F0:7000 (3 segs); compiled OS/8 BASIC (~61 pool strings, ~0 line headers)
24  OTHEL3.SV      19 602-620   T61S5   T63S1   Dec  5 (yr 3)  OS8_SV_BASIC           CCB F0:7000 (2 segs); compiled OS/8 BASIC (~60 pool strings, ~17 line headers)
25  BAKUP.BI        1 621-621   T63S3   T63S3   Jul 21 (yr 7)  3_IN_2_ASCII_7BIT      printability=100.0%, len=257B, Ctrl+Z @ byte 257 (hi=0, lo=257)
26  XXX.SV          9 622-630   T63S5   T64S1   Jul 22 (yr 7)  OS8_SV_BASIC           CCB F0:7000 (2 segs); compiled OS/8 BASIC (~21 pool strings, ~0 line headers)
27  BOX.SV          7 631-637   T64S3   T64S6   Aug 27 (yr 7)  OS8_SV_BASIC           CCB F0:7000 (2 segs); compiled OS/8 BASIC (~3 pool strings, ~0 line headers)
28  SCREEN.SI      20 638-657   T64S8   T66S6   Jul 19 (yr 7)  BINARY_12BIT           12-bit binary/data (3in2=4%, 6bit=92%)
29  PUZZLE.DA      14 658-671   T66S8   T68S3   Jul 19 (yr 7)  3_IN_2_ASCII_7BIT      printability=100.0%, len=5236B, Ctrl+Z @ byte 5236 (hi=0, lo=5236)
30  <EMPTY>        95 672-766   T68S5   T77S4   -              FREE_SPACE

Files extracted to: gamesdisk
```

#### Example output:
```
PS C:\git\Decmate\DiskTools> python brts_decompile.py gamesdisk\raw -o .\gamesdisk\basic_analysis\
[BIN]  ABSLDR.SV: PDP-8 machine-code .SV (no BRTS control block)
[BAS]  BATCH.SV     -> BATCH.ba     (1 lines, 4 ops)
[BAS]  BLACK3.SV    -> BLACK3.ba    (317 lines, 2319 ops)
[BAS]  BOX.SV       -> BOX.ba       (12 lines, 264 ops)
[BIN]  BRTS.SV: PDP-8 machine-code .SV (no BRTS control block)
[BAS]  CANAM4.SV    -> CANAM4.ba    (298 lines, 2648 ops)
[BIN]  CCL.SV: PDP-8 machine-code .SV (no BRTS control block)
[BAS]  DEFUSE.SV    -> DEFUSE.ba    (48 lines, 593 ops)
[BIN]  DIRECT.SV: PDP-8 machine-code .SV (no BRTS control block)
[BIN]  FOTP.SV: PDP-8 machine-code .SV (no BRTS control block)
[BAS]  GMU.SV       -> GMU.ba       (8 lines, 345 ops)
[BAS]  HANGMN.SV    -> HANGMN.ba    (215 lines, 2229 ops)
[BAS]  HMRAB2.SV    -> HMRAB2.ba    (175 lines, 1305 ops)
[BIN]  MENU.SV: PDP-8 machine-code .SV (no BRTS control block)
[BAS]  OTHEL3.SV    -> OTHEL3.ba    (120 lines, 1304 ops)
[BIN]  PIP.SV: PDP-8 machine-code .SV (no BRTS control block)
[BAS]  RACE4.SV     -> RACE4.ba     (191 lines, 2039 ops)
[SI]   SCREEN.SI -> SCREEN.screen.txt
[BIN]  SETUP.SV: PDP-8 machine-code .SV (no BRTS control block)
[BAS]  SLTMCH.SV    -> SLTMCH.ba    (108 lines, 1743 ops)
[BAS]  SOBER.SV     -> SOBER.ba     (87 lines, 789 ops)
[BAS]  SPACE1.SV    -> SPACE1.ba    (731 lines, 8467 ops)
[BAS]  WDSRCH.SV    -> WDSRCH.ba    (376 lines, 4392 ops)
[BAS]  XXX.SV       -> XXX.ba       (3 lines, 97 ops)
```


## Using the tools
From a command line, run each tool in turn:

python rx50_scp2img.py disk.scp disk.img
python rx50_os8_extract.py disk.img -o extracted
python brts_decompile.py extracted/raw -o extracted/decompiled

There is also pipeline.ps1 which takes an .scp file name and runs all 3 steps.
