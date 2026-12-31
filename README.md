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

It mostly doesnt work yet. Nearly all files fail to parse.

## Using the tools
From a command line, run each tool in turn:

python rx50_scp2img.py disk.scp disk.img
python rx50_os8_extract.py disk.img -o extracted
python brts_decompile.py extracted/raw -o extracted/decompiled

There is also pipeline.ps1 which takes an .scp file name and runs all 3 steps.
