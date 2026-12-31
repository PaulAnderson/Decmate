#!/usr/bin/env python3
"""
rx50_scp2img.py — Decode a DEC RX50 SuperCard Pro (.scp) flux capture
into a flat physical-order sector image (80 tracks x 10 sectors x 512 bytes).

Layout of output .img:
    offset = (track * 10 + (sector - 1)) * 512
    Tracks 0..79, Side 0, Sectors 1..10 in physical order.
"""

import argparse
import struct
import sys
from pathlib import Path

TRACKS = 80
SECTORS_PER_TRACK = 10
SECTOR_SIZE = 512
SYNC_A1_3X = 0x448944894489  # Three MFM 0xA1 sync marks (missing clock bit)

# Precompute IBM MFM CRC-16-CCITT table (poly 0x1021, init 0xFFFF, MSB-first)
CRC16_TABLE = []
for _i in range(256):
    _c = _i << 8
    for _ in range(8):
        _c = ((_c << 1) ^ 0x1021) if (_c & 0x8000) else (_c << 1)
        _c &= 0xFFFF
    CRC16_TABLE.append(_c)


def crc16_ccitt(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc = ((crc << 8) & 0xFFFF) ^ CRC16_TABLE[((crc >> 8) ^ b) & 0xFF]
    return crc


def mfm16_to_byte(w: int) -> int:
    """Extract the 8 data bits (even positions from LSB) from a 16-bit MFM word."""
    return (
        ((w >> 7) & 0x80)
        | ((w >> 6) & 0x40)
        | ((w >> 5) & 0x20)
        | ((w >> 4) & 0x10)
        | ((w >> 3) & 0x08)
        | ((w >> 2) & 0x04)
        | ((w >> 1) & 0x02)
        | (w & 0x01)
    )


def unpack_flux(data: bytes, offset: int, count: int) -> list[int]:
    """Decode big-endian 16-bit SCP flux words (0x0000 = +65536 overflow)."""
    words = struct.unpack_from(f">{count}H", data, offset)
    out = []
    acc = 0
    for w in words:
        if w == 0:
            acc += 65536
        else:
            out.append(acc + w)
            acc = 0
    return out


def estimate_cell_period(flux: list[int], index_time: int) -> float:
    """Estimate MFM bitcell period in SCP ticks (100,000 cells/rev for RX50)."""
    if index_time > 0:
        return index_time / 100_000.0
    # Fallback: find 2T peak from flux histogram (typically ~133 or ~160 ticks)
    sample = [f for f in flux[:8000] if 60 <= f <= 260]
    if not sample:
        return 80.0
    sample.sort()
    return sample[len(sample) // 4] / 2.0


def decode_mfm_revolution(
    flux: list[int],
    cell_nom: float,
    found_sectors: dict[tuple[int, int], bytes],
    deleted_marks: set[tuple[int, int]],
) -> None:
    """Run an adaptive PLL MFM decoder over one flux stream and extract CRC-valid sectors."""
    cell = cell_nom
    cell_min = cell_nom * 0.85
    cell_max = cell_nom * 1.15

    # State machine: SCAN -> READ_MARK -> READ_IDAM / READ_DAM
    state = 0  # 0=SCAN, 1=READ_MARK, 2=READ_IDAM, 3=READ_DAM
    sr48 = 0
    bit_pos = 0
    mfm_word = 0
    mfm_bits = 0

    buf = bytearray()
    want_bytes = 0
    pending_idam = None  # (cyl, head, sec, size_code, idam_end_bitpos)

    for f in flux:
        n = int(f / cell + 0.5)
        if n < 2:
            n = 2
        elif n <= 4:
            err = f - n * cell
            cell += 0.02 * (err / n)
            if cell < cell_min:
                cell = cell_min
            elif cell > cell_max:
                cell = cell_max
        else:
            # Cap extreme unformatted gaps to avoid runaway loops
            if n > 64:
                n = 64

        # Emit (n - 1) zeros followed by one 1-bit
        for step in range(n):
            b = 1 if step == n - 1 else 0
            bit_pos += 1

            if state == 0:  # SCAN for 3x 0xA1 sync
                sr48 = ((sr48 << 1) | b) & 0xFFFFFFFFFFFF
                if sr48 == SYNC_A1_3X:
                    state = 1
                    mfm_word = 0
                    mfm_bits = 0
            else:
                mfm_word = ((mfm_word << 1) | b) & 0xFFFF
                mfm_bits += 1
                if mfm_bits < 16:
                    continue
                mfm_bits = 0
                byte_val = mfm16_to_byte(mfm_word)

                if state == 1:  # READ_MARK
                    if byte_val == 0xFE:  # IDAM
                        buf = bytearray((0xA1, 0xA1, 0xA1, 0xFE))
                        want_bytes = 6  # C, H, R, N, CRC_HI, CRC_LO
                        state = 2
                    elif byte_val in (0xFB, 0xF8) and pending_idam is not None:
                        cyl, head, sec, ncode, idam_end = pending_idam
                        # DAM normally follows IDAM within ~400..1500 MFM bitcells
                        if (bit_pos - idam_end) <= 2000:
                            buf = bytearray((0xA1, 0xA1, 0xA1, byte_val))
                            want_bytes = (128 << ncode) + 2
                            state = 3
                        else:
                            pending_idam = None
                            sr48 = mfm_word
                            state = 0
                    else:
                        sr48 = mfm_word
                        state = 0

                elif state == 2:  # READ_IDAM
                    buf.append(byte_val)
                    want_bytes -= 1
                    if want_bytes == 0:
                        crc_read = (buf[-2] << 8) | buf[-1]
                        if crc16_ccitt(buf[:-2]) == crc_read:
                            cyl, head, sec, ncode = buf[4], buf[5], buf[6], buf[7]
                            if ncode <= 3:
                                pending_idam = (cyl, head, sec, ncode, bit_pos)
                            else:
                                pending_idam = None
                        else:
                            pending_idam = None
                        sr48 = 0
                        state = 0

                elif state == 3:  # READ_DAM
                    buf.append(byte_val)
                    want_bytes -= 1
                    if want_bytes == 0:
                        crc_read = (buf[-2] << 8) | buf[-1]
                        if crc16_ccitt(buf[:-2]) == crc_read and pending_idam is not None:
                            cyl, head, sec, ncode, _ = pending_idam
                            payload = bytes(buf[4:-2])
                            if (
                                head == 0
                                and 0 <= cyl < TRACKS
                                and 1 <= sec <= SECTORS_PER_TRACK
                                and len(payload) == SECTOR_SIZE
                            ):
                                found_sectors[(cyl, sec)] = payload
                                if buf[3] == 0xF8:
                                    deleted_marks.add((cyl, sec))
                        pending_idam = None
                        sr48 = 0
                        state = 0


def convert_scp_to_img(scp_path: Path, img_path: Path, fill_byte: int = 0x00) -> None:
    raw = scp_path.read_bytes()
    if len(raw) < 0x10 or raw[:3] != b"SCP":
        raise ValueError(f"{scp_path} is not a valid SCP file")

    version, disk_type, num_revs, start_trk, end_trk, flags, cell_enc, num_heads, res = (
        struct.unpack_from("<BBBBBBBBB", raw, 3)
    )
    if cell_enc != 0:
        raise ValueError(f"Unsupported SCP bitcell encoding={cell_enc} (expected 0 / 16-bit)")

    tick_ns = (res + 1) * 25
    print(
        f"SCP Header: ver=0x{version:02X}, revs={num_revs}, tracks={start_trk}..{end_trk}, "
        f"heads={num_heads}, tick={tick_ns}ns"
    )

    # Read track offset table (up to 168 uint32 entries starting at 0x10)
    offsets = []
    for i in range(168):
        off = struct.unpack_from("<I", raw, 0x10 + i * 4)[0]
        if off != 0 and off + 4 < len(raw):
            offsets.append((i, off))

    found_sectors: dict[tuple[int, int], bytes] = {}
    deleted_marks: set[tuple[int, int]] = set()

    for tbl_idx, trk_off in offsets:
        if raw[trk_off : trk_off + 3] != b"TRK":
            continue
        trk_num = raw[trk_off + 3]

        rev_entries = []
        for r in range(num_revs):
            idx_time, trk_len, data_off = struct.unpack_from("<III", raw, trk_off + 4 + r * 12)
            if trk_len > 0:
                rev_entries.append((idx_time, trk_len, trk_off + data_off))

        if not rev_entries:
            continue

        # Decode revolutions; append a small wrap from the next rev for index-crossing sectors
        pre_count = len(found_sectors)
        target_cyl = None
        for r_idx, (idx_time, trk_len, f_off) in enumerate(rev_entries):
            flux = unpack_flux(raw, f_off, trk_len)
            if r_idx + 1 < len(rev_entries):
                _, next_len, next_off = rev_entries[r_idx + 1]
                wrap_count = min(next_len, 4500)
                flux.extend(unpack_flux(raw, next_off, wrap_count))

            cell_nom = estimate_cell_period(flux, idx_time)
            decode_mfm_revolution(flux, cell_nom, found_sectors, deleted_marks)

            # Infer cylinder decoded from this SCP track entry to allow early exit at 10/10
            if target_cyl is None and len(found_sectors) > pre_count:
                # Pick the cylinder of any newly found sector
                cand = [c for (c, _s) in found_sectors if c == trk_num or c == trk_num // 2]
                if cand:
                    target_cyl = cand[0]
            if target_cyl is not None:
                got = sum(1 for s in range(1, SECTORS_PER_TRACK + 1) if (target_cyl, s) in found_sectors)
                if got == SECTORS_PER_TRACK:
                    break

    # Assemble flat 80x10x512 image in physical order
    out = bytearray([fill_byte]) * (TRACKS * SECTORS_PER_TRACK * SECTOR_SIZE)
    missing = []
    for cyl in range(TRACKS):
        for sec in range(1, SECTORS_PER_TRACK + 1):
            payload = found_sectors.get((cyl, sec))
            if payload is not None:
                pos = (cyl * SECTORS_PER_TRACK + (sec - 1)) * SECTOR_SIZE
                out[pos : pos + SECTOR_SIZE] = payload
            else:
                missing.append((cyl, sec))

    img_path.write_bytes(out)
    total = TRACKS * SECTORS_PER_TRACK
    ok = total - len(missing)
    print(f"Wrote {img_path} ({len(out):,} bytes): {ok}/{total} sectors recovered cleanly.")
    if deleted_marks:
        print(f"Note: {len(deleted_marks)} sector(s) had Deleted DAM (0xF8): {sorted(deleted_marks)}")
    if missing:
        print(f"WARNING: {len(missing)} missing/CRC-failed sector(s): {missing[:30]}")
        if len(missing) > 30:
            print(f"  ... and {len(missing) - 30} more.")


def main() -> None:
    ap = argparse.ArgumentParser(description="Convert RX50 .scp flux file to physical-order .img")
    ap.add_argument("scp_file", type=Path, help="Input .scp file")
    ap.add_argument("img_file", type=Path, nargs="?", help="Output .img file (default: <input>.img)")
    ap.add_argument("--fill", type=lambda x: int(x, 0), default=0x00, help="Fill byte for missing sectors (default: 0x00)")
    args = ap.parse_args()

    img_path = args.img_file or args.scp_file.with_suffix(".img")
    convert_scp_to_img(args.scp_file, img_path, args.fill)


if __name__ == "__main__":
    main()