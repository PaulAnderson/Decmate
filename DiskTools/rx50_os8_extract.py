#!/usr/bin/env python3
"""
rx50_os8_extract.py — Parse OS/8 directory on an RX50 physical-order .img
(starting at Track 1, Sector 3), extract all files using 2:1 RX50 interleave,
detect file encodings, log results, and inspect compiled OS/8 BASIC (.SV) code.
"""

import argparse
import struct
from dataclasses import dataclass
from pathlib import Path

TRACKS = 80
SECTORS_PER_TRACK = 10
SECTOR_SIZE = 512
WORDS_PER_BLOCK = 256
RX50_INTERLEAVE = [1, 3, 5, 7, 9, 2, 4, 6, 8, 10]

MONTHS = [
    "???", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "M13", "M14", "M15",
]


@dataclass
class DirEntry:
    index: int
    name: str
    ext: str
    is_empty: bool
    start_block: int
    length_blocks: int
    date_word: int | None

    @property
    def filename(self) -> str:
        if self.is_empty:
            return "<EMPTY>"
        return f"{self.name}.{self.ext}" if self.ext else self.name

    @property
    def date_str(self) -> str:
        if self.date_word is None or self.date_word == 0:
            return "none"
        m = (self.date_word >> 8) & 0x0F
        d = (self.date_word >> 3) & 0x1F
        y = self.date_word & 0x07
        return f"{MONTHS[m]} {d:2d} (yr {y})"


# ---------- Low-level RX50 / OS/8 helpers ----------

def block_to_ts(block: int) -> tuple[int, int]:
    """Map OS/8 logical block B -> physical (track, sector) on RX50."""
    track = (block // SECTORS_PER_TRACK) + 1
    sector = RX50_INTERLEAVE[block % SECTORS_PER_TRACK]
    return track, sector


def read_physical_sector(img: bytes, track: int, sector: int) -> bytes:
    off = (track * SECTORS_PER_TRACK + (sector - 1)) * SECTOR_SIZE
    return img[off : off + SECTOR_SIZE]


def read_logical_block(img: bytes, block: int) -> bytes:
    t, s = block_to_ts(block)
    return read_physical_sector(img, t, s)


def bytes_to_words12(raw: bytes) -> list[int]:
    """Unpack 16-bit LE slots into 12-bit PDP-8 words."""
    count = len(raw) // 2
    return [w & 0x0FFF for w in struct.unpack(f"<{count}H", raw[: count * 2])]


def sixbit_char(code: int) -> str:
    if code == 0:
        return ""
    if code < 0x20:
        return chr(code + 0x40)
    return chr(code)


def decode_sixbit_words(words: list[int]) -> str:
    out = []
    for w in words:
        out.append(sixbit_char((w >> 6) & 0x3F))
        out.append(sixbit_char(w & 0x3F))
    return "".join(out)


def unpack_3in2(words: list[int], strip_parity: bool = True, stop_at_eof: bool = True) -> tuple[bytes, dict]:
    """
    Unpack OS/8 3-for-2 ASCII from 12-bit words.
    Returns (decoded_bytes, stats_dict).
    """
    raw_chars = bytearray()
    high_bit_set = 0
    high_bit_clr = 0
    eof_offset = None

    n_pairs = len(words) // 2
    for i in range(n_pairs):
        w0 = words[2 * i]
        w1 = words[2 * i + 1]
        c0 = w0 & 0xFF
        c1 = w1 & 0xFF
        c2 = ((w0 >> 4) & 0xF0) | ((w1 >> 8) & 0x0F)
        for c in (c0, c1, c2):
            c7 = c & 0x7F
            if stop_at_eof and c7 == 0x1A:  # Ctrl+Z EOF
                eof_offset = len(raw_chars)
                stats = {
                    "high_bit_set": high_bit_set,
                    "high_bit_clr": high_bit_clr,
                    "eof_offset": eof_offset,
                }
                return bytes(raw_chars), stats
            if c7 != 0x00:
                if c & 0x80:
                    high_bit_set += 1
                else:
                    high_bit_clr += 1
            raw_chars.append(c7 if strip_parity else c)

    if len(words) & 1:
        c = words[-1] & 0xFF
        c7 = c & 0x7F
        if not (stop_at_eof and c7 == 0x1A):
            raw_chars.append(c7 if strip_parity else c)

    stats = {
        "high_bit_set": high_bit_set,
        "high_bit_clr": high_bit_clr,
        "eof_offset": eof_offset,
    }
    return bytes(raw_chars), stats


def unpack_3in2_counted(words: list[int], length: int) -> bytes:
    """Unpack exactly `length` characters from a counted 3-for-2 OS/8 BASIC string."""
    n_words = (2 * length + 2) // 3
    sliced = words[:n_words]
    raw, _ = unpack_3in2(sliced, strip_parity=True, stop_at_eof=False)
    return raw[:length]


# ---------- Directory Parser ----------

def parse_os8_directory(img: bytes) -> list[DirEntry]:
    """Parse OS/8 directory starting at Track 1, Sector 3 (logical block 1)."""
    entries: list[DirEntry] = []
    seg_block = 1  # Track 1, Sector 3 via RX50 2:1 interleave
    visited = set()
    idx = 0

    while seg_block != 0 and seg_block not in visited and seg_block <= 6:
        visited.add(seg_block)
        raw = read_logical_block(img, seg_block)
        w = bytes_to_words12(raw)

        num_entries = (-w[0]) & 0x0FFF
        cur_block = w[1]
        next_seg = w[2]
        extra_words = (-w[4]) & 0x0FFF

        pos = 5
        for _ in range(num_entries):
            if pos >= WORDS_PER_BLOCK:
                break
            if w[pos] == 0:
                if pos + 1 >= WORDS_PER_BLOCK:
                    break
                length = (-w[pos + 1]) & 0x0FFF
                idx += 1
                entries.append(
                    DirEntry(
                        index=idx,
                        name="",
                        ext="",
                        is_empty=True,
                        start_block=cur_block,
                        length_blocks=length,
                        date_word=None,
                    )
                )
                cur_block += length
                pos += 2
            else:
                if pos + 4 + extra_words >= WORDS_PER_BLOCK:
                    break
                name = decode_sixbit_words(w[pos : pos + 3]).strip()
                ext = decode_sixbit_words([w[pos + 3]]).strip()
                date_word = w[pos + 4] if extra_words >= 1 else None
                length = (-w[pos + 4 + extra_words]) & 0x0FFF
                idx += 1
                entries.append(
                    DirEntry(
                        index=idx,
                        name=name,
                        ext=ext,
                        is_empty=False,
                        start_block=cur_block,
                        length_blocks=length,
                        date_word=date_word,
                    )
                )
                cur_block += length
                pos += 5 + extra_words

        seg_block = next_seg

    return entries


# ---------- OS/8 Core Control Block (.SV) & Compiled BASIC Inspector ----------

def parse_ccb(words: list[int], total_blocks: int) -> dict | None:
    """Validate and parse an OS/8 Core Control Block (block 0 of a .SV file)."""
    if len(words) < WORDS_PER_BLOCK:
        return None
    num_segs = (-words[0]) & 0x0FFF
    if not (1 <= num_segs <= 62):
        return None
    start_cif = words[1]
    # Standard CIF n is octal 62n2 (0xC82 | (field << 3))
    if (start_cif & 0xFC6) != 0xC82:
        return None
    start_field = (start_cif >> 3) & 0x07
    start_addr = words[2]
    jsw = words[3]

    segments = []
    block_cursor = 1
    for k in range(num_segs):
        origin = words[4 + 2 * k]
        cw = words[5 + 2 * k]
        pages = (cw >> 6) & 0x1F
        if pages == 0:
            pages = 32
        field = (cw >> 3) & 0x07
        seg_blocks = (pages + 1) // 2
        segments.append(
            {
                "field": field,
                "origin": origin,
                "pages": pages,
                "words": pages * 128,
                "file_block": block_cursor,
                "file_blocks": seg_blocks,
                "cw": cw,
            }
        )
        block_cursor += seg_blocks

    # Sanity check: segment blocks shouldn't wildly exceed file length
    if block_cursor > total_blocks + 2:
        return None

    return {
        "num_segs": num_segs,
        "start_field": start_field,
        "start_addr": start_addr,
        "jsw": jsw,
        "segments": segments,
        "total_mapped_blocks": block_cursor,
    }


def load_sv_memory(words: list[int], ccb: dict) -> dict[int, dict[int, int]]:
    """Reconstruct PDP-8 core memory {field: {addr: word12}} from a .SV file."""
    mem: dict[int, dict[int, int]] = {}
    for seg in ccb["segments"]:
        f = seg["field"]
        mem.setdefault(f, {})
        base_word = seg["file_block"] * WORDS_PER_BLOCK
        seg_words = words[base_word : base_word + seg["words"]]
        origin = seg["origin"]
        for i, val in enumerate(seg_words):
            mem[f][(origin + i) & 0x0FFF] = val
    return mem


def is_bcd12(val: int) -> bool:
    """Return True if all 3 hex nibbles of a 12-bit word are decimal digits 0..9."""
    return (
        ((val >> 8) & 0xF) <= 9
        and ((val >> 4) & 0xF) <= 9
        and (val & 0xF) <= 9
    )


def bcd12_to_int(val: int) -> int:
    return ((val >> 8) & 0xF) * 100 + ((val >> 4) & 0xF) * 10 + (val & 0xF)


def scan_basic_string_pool(words: list[int], base_addr: int = 0) -> list[dict]:
    """
    Scan a 12-bit word stream for OS/8 BASIC counted 3-for-2 string literals:
    negative 12-bit length (-N), followed by ceil(2N/3) words of printable 3-for-2 ASCII.
    Looks for runs of >= 3 contiguous length-prefixed strings (often sorted longest-to-shortest).
    """
    best_runs: list[dict] = []
    n = len(words)
    i = 0

    def try_read_string(pos: int) -> tuple[int, str, int] | None:
        if pos >= n:
            return None
        w = words[pos]
        if w < 0xF80 or w > 0xFFD:  # lengths 3..128 chars
            return None
        length = 0x1000 - w
        wcount = (2 * length + 2) // 3
        if pos + 1 + wcount > n:
            return None
        text_bytes = unpack_3in2_counted(words[pos + 1 : pos + 1 + wcount], length)
        # Validate printability (allow ASCII 0x20..0x7E, CR, LF, BEL, ESC, TAB)
        printable = sum(1 for b in text_bytes if 0x20 <= b <= 0x7E or b in (0x07, 0x09, 0x0A, 0x0D, 0x1B))
        if printable < length:
            return None
        # Require at least one letter or digit in longer strings to avoid false positives
        if length >= 4 and not any(0x30 <= b <= 0x39 or 0x41 <= b <= 0x5A or 0x61 <= b <= 0x7A for b in text_bytes):
            return None
        return length, text_bytes.decode("ascii", errors="replace"), 1 + wcount

    while i < n - 4:
        res = try_read_string(i)
        if res is None:
            i += 1
            continue
        run = []
        cur = i
        while cur < n:
            r = try_read_string(cur)
            if r is None:
                break
            length, text, step = r
            run.append({"addr": base_addr + cur, "length": length, "text": text, "words": step})
            cur += step
        if len(run) >= 3:
            best_runs.extend(run)
            i = cur
        else:
            i += 1

    return best_runs


def scan_basic_pcode_lines(words: list[int], base_addr: int = 0) -> list[dict]:
    """
    Scan for compiled OS/8 BASIC line-number headers:
    opcode 0xC04 (6004 octal) followed by an ascending 3-digit BCD line number (001..999).
    """
    hits = []
    for i in range(len(words) - 1):
        if words[i] == 0xC04 and is_bcd12(words[i + 1]) and words[i + 1] != 0:
            hits.append((i, bcd12_to_int(words[i + 1])))

    # Keep longest strictly/monotonically ascending cluster(s)
    if len(hits) < 3:
        return []

    lines = []
    for idx, (pos, lineno) in enumerate(hits):
        # Filter isolated false hits: require neighbor within 80 words and ascending
        prev_ok = idx > 0 and (pos - hits[idx - 1][0]) < 128 and hits[idx - 1][1] < lineno
        next_ok = idx + 1 < len(hits) and (hits[idx + 1][0] - pos) < 128 and lineno < hits[idx + 1][1]
        if prev_ok or next_ok:
            end_pos = hits[idx + 1][0] if (idx + 1 < len(hits) and hits[idx + 1][0] - pos < 128) else min(len(words), pos + 32)
            lines.append(
                {
                    "addr": base_addr + pos,
                    "lineno": lineno,
                    "pcode": words[pos + 2 : end_pos],
                }
            )
    return lines


def write_basic_analysis(path: Path, filename: str, ccb: dict, mem: dict[int, dict[int, int]], raw_words: list[int]) -> None:
    """Write a readable disassembly/inspection report for a compiled OS/8 BASIC .SV file."""
    out = [f"=== OS/8 Compiled BASIC Analysis: {filename} ==="]
    out.append(
        f"CCB Entry: Field {ccb['start_field']} @ {ccb['start_addr']:04o} (oct)  "
        f"JSW={ccb['jsw']:04o}  Segments={ccb['num_segs']}"
    )
    for seg in ccb["segments"]:
        out.append(
            f"  Field {seg['field']}  Origin {seg['origin']:04o}  "
            f"Pages={seg['pages']:2d} ({seg['words']:4d}w)  FileBlock={seg['file_block']}"
        )

    # Scan each reconstructed memory field for string pools and p-code lines
    string_lookup: dict[int, str] = {}
    all_strings: list[tuple[int, dict]] = []
    all_lines: list[tuple[int, dict]] = []

    for field in sorted(mem):
        addrs = sorted(mem[field])
        if not addrs:
            continue
        lo, hi = addrs[0], addrs[-1]
        flat = [mem[field].get(a, 0) for a in range(lo, hi + 1)]

        strings = scan_basic_string_pool(flat, base_addr=lo)
        for s in strings:
            all_strings.append((field, s))
            string_lookup[s["addr"]] = s["text"]
            string_lookup[s["addr"] + 1] = s["text"]  # In case p-code points past length word

        lines = scan_basic_pcode_lines(flat, base_addr=lo)
        for ln in lines:
            all_lines.append((field, ln))

    out.append(f"\n--- Counted 3-in-2 String Literal Pool ({len(all_strings)} strings) ---")
    for field, s in all_strings:
        out.append(f"  F{field}:{s['addr']:04o} (0x{s['addr']:03X}) [len={s['length']:2d}]: {s['text']!r}")

    out.append(f"\n--- Compiled BASIC Line Headers & P-Code ({len(all_lines)} lines detected) ---")
    out.append("  (Words shown in octal; inline quotes mark matches to Field string-pool addresses)")
    for field, ln in all_lines:
        tokens = []
        for w in ln["pcode"]:
            if w in string_lookup:
                tokens.append(f"{w:04o}<{string_lookup[w][:24]!r}>")
            else:
                tokens.append(f"{w:04o}")
        out.append(f"  LINE {ln['lineno']:4d} @ F{field}:{ln['addr']:04o}: {' '.join(tokens)}")

    path.write_text("\n".join(out) + "\n", encoding="utf-8")


# ---------- Encoding Detector ----------

def printability_ratio(data: bytes) -> float:
    if not data:
        return 0.0
    good = sum(1 for b in data if 0x20 <= b <= 0x7E or b in (0x09, 0x0A, 0x0D, 0x0C))
    return good / len(data)


def detect_encoding(filename: str, ext: str, raw: bytes, words: list[int], blocks: int) -> dict:
    """
    Classify the encoding of an extracted OS/8 file:
      - OS8_SV_BASIC / OS8_SV_BINARY (valid CCB .SV)
      - 3_IN_2_ASCII_7BIT / 3_IN_2_ASCII_PARITY / 3_IN_2_ASCII_MIXED
      - ASCII_1_PER_WORD / ASCII_1_PER_WORD_MIRRORED
      - SIXBIT_6_IN_12
      - BINARY_12BIT
    """
    # 1. Check OS/8 Save Image (CCB) first
    ccb = parse_ccb(words, blocks)
    if ccb is not None and (ext == "SV" or ccb["total_mapped_blocks"] == blocks):
        mem = load_sv_memory(words, ccb)
        str_hits = scan_basic_string_pool(words)
        pcode_hits = scan_basic_pcode_lines(words)
        if len(str_hits) >= 3 or len(pcode_hits) >= 4:
            return {
                "encoding": "OS8_SV_BASIC",
                "notes": (
                    f"CCB F{ccb['start_field']}:{ccb['start_addr']:04o} ({ccb['num_segs']} segs); "
                    f"compiled OS/8 BASIC (~{len(str_hits)} pool strings, ~{len(pcode_hits)} line headers)"
                ),
                "ccb": ccb,
                "mem": mem,
            }
        return {
            "encoding": "OS8_SV_BINARY",
            "notes": f"CCB F{ccb['start_field']}:{ccb['start_addr']:04o} ({ccb['num_segs']} segs); PDP-8/HD6120 core image",
            "ccb": ccb,
            "mem": mem,
        }

    # 2. Check OS/8 3-for-2 packed ASCII
    txt_3in2, stats = unpack_3in2(words, strip_parity=True, stop_at_eof=True)
    trimmed_3in2 = txt_3in2.rstrip(b"\x00")
    ratio_3in2 = printability_ratio(trimmed_3in2)

    # 3. Check 1-char-per-word ASCII (and check for mirrored high-nibble artifact O&0xF0 == E&0x70)
    evens = raw[0::2]
    odds = raw[1::2]
    nonzero_pairs = [(e, o) for e, o in zip(evens, odds) if (e or o)]
    low_bytes = bytes(e & 0x7F for e, _ in nonzero_pairs)
    ratio_1pw = printability_ratio(low_bytes)
    high_zero_ratio = (
        sum(1 for _, o in nonzero_pairs if (o & 0x0F) == 0) / len(nonzero_pairs)
        if nonzero_pairs
        else 0.0
    )
    mirrored_ratio = (
        sum(1 for e, o in nonzero_pairs if (o & 0xF0) == (e & 0x70)) / len(nonzero_pairs)
        if nonzero_pairs
        else 0.0
    )

    # 4. Check 6-bit packed text (2 chars per 12-bit word)
    sixbit_text = decode_sixbit_words(words)
    nz_six = [ch for ch in sixbit_text if ch != ""]
    six_alnum = sum(1 for ch in nz_six if ch.isalnum() or ch in " .,-/:()'") / len(nz_six) if nz_six else 0.0

    # Decide best match
    if len(trimmed_3in2) >= 16 and ratio_3in2 >= 0.88:
        hi, lo = stats["high_bit_set"], stats["high_bit_clr"]
        if hi > 0 and lo == 0:
            enc = "3_IN_2_ASCII_PARITY"
        elif lo > 0 and hi == 0:
            enc = "3_IN_2_ASCII_7BIT"
        else:
            enc = "3_IN_2_ASCII_MIXED"
        eof_note = f"Ctrl+Z @ byte {stats['eof_offset']}" if stats["eof_offset"] is not None else "no Ctrl+Z"
        return {
            "encoding": enc,
            "notes": f"printability={ratio_3in2:.1%}, len={len(trimmed_3in2)}B, {eof_note} (hi={hi}, lo={lo})",
            "decoded_text": trimmed_3in2.decode("ascii", errors="replace"),
        }

    if len(low_bytes) >= 16 and ratio_1pw >= 0.90 and high_zero_ratio >= 0.85:
        enc = "ASCII_1_PER_WORD_MIRRORED" if (mirrored_ratio >= 0.90 and any(o & 0xF0 for _, o in nonzero_pairs)) else "ASCII_1_PER_WORD"
        return {
            "encoding": enc,
            "notes": f"printability={ratio_1pw:.1%}, high-nibble-zero={high_zero_ratio:.1%}",
            "decoded_text": bytes(e & 0x7F for e in evens).rstrip(b"\x00").decode("ascii", errors="replace"),
        }

    if len(nz_six) >= 32 and six_alnum >= 0.92 and ext not in ("OV", "SI", "SV"):
        return {
            "encoding": "SIXBIT_6_IN_12",
            "notes": f"6-bit alnum/punct={six_alnum:.1%}",
            "decoded_text": sixbit_text,
        }

    # Binary fallback — still note if embedded 3-for-2 strings exist
    emb = scan_basic_string_pool(words)
    note = f"12-bit binary/data (3in2={ratio_3in2:.0%}, 6bit={six_alnum:.0%})"
    if emb:
        note += f"; {len(emb)} embedded counted strings"
    return {"encoding": "BINARY_12BIT", "notes": note}


# ---------- Main Extraction Pipeline ----------

def extract_disk(img_path: Path, out_dir: Path) -> None:
    img = img_path.read_bytes()
    expected = TRACKS * SECTORS_PER_TRACK * SECTOR_SIZE
    if len(img) != expected:
        raise ValueError(f"Expected {expected} bytes for an RX50 image, got {len(img)}")

    raw_dir = out_dir / "raw"
    txt_dir = out_dir / "decoded"
    bas_dir = out_dir / "basic_analysis"
    raw_dir.mkdir(parents=True, exist_ok=True)
    txt_dir.mkdir(parents=True, exist_ok=True)
    bas_dir.mkdir(parents=True, exist_ok=True)

    log_lines = [
        f"RX50 OS/8 Extraction Log — {img_path.name}",
        "=" * 78,
    ]

    # Quick Track 0 metadata check
    t0s3 = read_physical_sector(img, 0, 3)
    if t0s3[1:7] == b"KBDBRD":
        log_lines.append("Track 0 Sector 3: DEC LK201 keyboard table ('KBDBRD') detected.")

    entries = parse_os8_directory(img)
    log_lines.append(f"Directory (Track 1, Sector 3+): {len(entries)} entries\n")
    header = f"{'#':>2}  {'Filename':<12} {'Blks':>4} {'Range':<9} {'Start':<7} {'End':<7} {'Date':<14} {'Encoding':<22} Notes"
    log_lines.append(header)
    log_lines.append("-" * len(header))

    for e in entries:
        st_t, st_s = block_to_ts(e.start_block)
        en_t, en_s = block_to_ts(e.start_block + max(e.length_blocks - 1, 0))
        rng = f"{e.start_block}-{e.start_block + e.length_blocks - 1}"

        if e.is_empty:
            log_lines.append(
                f"{e.index:2d}  {'<EMPTY>':<12} {e.length_blocks:4d} {rng:<9} "
                f"T{st_t:02d}S{st_s:<3d} T{en_t:02d}S{en_s:<3d} {'-':<14} {'FREE_SPACE':<22}"
            )
            continue

        # Gather all logical blocks in 2:1 interleaved order
        file_bytes = bytearray()
        for b in range(e.start_block, e.start_block + e.length_blocks):
            file_bytes.extend(read_logical_block(img, b))
        raw_bytes = bytes(file_bytes)
        words = bytes_to_words12(raw_bytes)

        # Save raw file (exact 16-bit LE sector words)
        (raw_dir / e.filename).write_bytes(raw_bytes)

        info = detect_encoding(e.filename, e.ext, raw_bytes, words, e.length_blocks)
        enc = info["encoding"]

        # Write decoded text if text-encoded
        if "decoded_text" in info:
            suffix = ".sixbit.txt" if enc == "SIXBIT_6_IN_12" else ".txt"
            (txt_dir / f"{e.filename}{suffix}").write_text(info["decoded_text"], encoding="utf-8")

        # Write BASIC analysis report for compiled OS/8 BASIC .SV files
        if enc == "OS8_SV_BASIC":
            write_basic_analysis(
                bas_dir / f"{e.name}_basic_analysis.txt",
                e.filename,
                info["ccb"],
                info["mem"],
                words,
            )

        log_lines.append(
            f"{e.index:2d}  {e.filename:<12} {e.length_blocks:4d} {rng:<9} "
            f"T{st_t:02d}S{st_s:<3d} T{en_t:02d}S{en_s:<3d} {e.date_str:<14} {enc:<22} {info['notes']}"
        )

    log_text = "\n".join(log_lines) + "\n"
    log_path = out_dir / "extraction_log.txt"
    log_path.write_text(log_text, encoding="utf-8")
    print(log_text)
    print(f"Files extracted to: {out_dir}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Extract and classify OS/8 files from a physical-order RX50 .img")
    ap.add_argument("img_file", type=Path, help="Input physical-order 409,600-byte RX50 .img")
    ap.add_argument("-o", "--out", type=Path, default=Path("extracted"), help="Output directory (default: ./extracted)")
    args = ap.parse_args()
    extract_disk(args.img_file, args.out)


if __name__ == "__main__":
    main()