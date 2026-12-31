#!/usr/bin/env python3
"""
brts_decompile.py — Decompile OS/8 & OS/278 Extended Commercial BASIC (.SV)
executables using the exact BRTS.PA (1984 DECmate II) instruction set, and
render VT278/DECmate II STORE/RECALL (.SI) screen images.

Usage:
    python brts_decompile.py extracted/raw/SLTMCH.SV --pcode
    python brts_decompile.py extracted/raw/ -o decompiled/
    python brts_decompile.py extracted/raw/SCREEN.SI --screen
"""

import argparse
import struct
from pathlib import Path

WORDS_PER_BLOCK = 256

# ---------- BRTS.PA Opcode Tables ----------

AMODE_OPS = {
    0: "ADD",
    1: "SUB",
    2: "MPY",
    3: "DIV",
    4: "GET",
    5: "PUT",
    6: "RSUB",  # op - FAC
    7: "RDIV",  # op / FAC
}

SMODE_OPS = {
    0: "SCON",
    1: "SCOMP",
    2: "SREAD",
    3: "SARITH",
    4: "SLOAD",
    5: "SSTORE",
}

SARITH_OPS = {0: "+", 1: "-", 2: "R-", 3: "*", 4: "/", 5: "R/"}

JMP_CONDS = {
    0: "GOSUB",
    1: "GOTO",
    2: "JGE",     # >= 0
    3: "JNE",     # <> 0
    4: "JGT",     # > 0
    5: "JLT",     # < 0
    6: "JEQ",     # = 0
    7: "JLE",     # <= 0
    8: "JFOR",    # FOR-loop step check
    9: "JFOPEN",  # IF OPEN
    10: "JFEOF",  # IF END
    11: "JXOPEN", # IF NOT OPEN (combined stmt)
    12: "JXEOF",  # IF NOT END (combined stmt)
}

COND_SYMBOL = {
    "JGE": ">=", "JNE": "<>", "JGT": ">",
    "JLT": "<",  "JEQ": "=",  "JLE": "<=",
}

FUNC3_RES = {  # 0xFx0 (JMPRES)
    0: "ABS", 1: "COMMA", 2: "CRLF", 3: "UNUSED3",
    4: "TAB", 5: "PNT", 6: "ONERR", 7: "PUINIT",
    8: "PUEXEC", 9: "CUR$", 10: "OFFERR", 11: "RESUME",
    12: "COL", 13: "RESTORE", 14: "RESUM0",
}

SPFUNC = {  # 0xFx1 (JMPSPC)
    0: "SETF", 1: "RANDOMIZE", 2: "ONPFX", 3: "SRLIST",
    4: "CSFN", 5: "RDLIST", 6: "AMODE", 7: "SSMODE", 8: "EXIT",
}

FUNC7_SR = {0: "STORE", 1: "RECALL", 2: "CALL"}  # 0xFx5 (JMPSR)

FUNC6_F1 = {  # 0xFx8 (JMPF1)
    0: "READSF", 1: "WRITSB", 2: "LOCATE", 3: "WRTEOR",
    4: "DEFSUB", 5: "DFSIZE", 6: "DEFPMT",
}

FUNC5_FILE = {  # 0xFxC (JMPFF)
    0: "CHAIN", 1: "CLOSE", 2: "OPENAF", 3: "OPENAV",
    4: "OPENNF", 5: "OPENNV", 6: "STOP", 7: "CCL",
}

FUNC4_EX = {  # 0xFxD (JMPEX)
    0: "EID$", 1: "LST$", 2: "SCD$", 3: "EIL$",
    4: "SGR$", 5: "SFM$", 6: "LCD$", 7: "LGD$",
    8: "SLEEP", 9: "SCS$", 10: "SSI$", 11: "ERR",
    12: "TRAP", 13: "ERL", 14: "KEY$",
}

FUNC1_MATH = {  # 0xFxE (JMSAF)
    0: "ATN", 1: "COS", 2: "EXP", 3: "POW",
    4: "INT", 5: "LOG", 6: "SGN", 7: "SIN",
    8: "RND", 9: "SQR", 10: "TAN",
}

FUNC2_STR = {  # 0xFxF (JMPSF)
    0: "ASC", 1: "CHR$", 2: "DAT$", 3: "LEN",
    4: "POS", 5: "SEG$", 6: "STR$", 7: "VAL",
    8: "INT$", 9: "TRC", 10: "STRNEG", 11: "CAP$",
    12: "OCT", 13: "BIN", 14: "OCS$",
}

# Functions that exit via SSMODE (setting MODESW = 1)
RETURNS_SMODE = {
    "SSMODE", "CUR$", "PUEXEC", "DEFPMT",
    "CHR$", "DAT$", "SEG$", "STR$", "INT$", "STRNEG", "CAP$", "OCS$",
    "EID$", "LST$", "SCD$", "EIL$", "SGR$", "SFM$", "LCD$", "LGD$",
    "SCS$", "SSI$", "KEY$",
}


# ---------- PDP-8 / OS/8 Helpers ----------

def bytes_to_words12(raw: bytes) -> list[int]:
    n = len(raw) // 2
    return [w & 0x0FFF for w in struct.unpack(f"<{n}H", raw[: n * 2])]


def advance(field: int, addr: int, step: int = 1) -> tuple[int, int]:
    total = field * 4096 + addr + step
    return total // 4096, total & 0x0FFF


def is_cdf(w: int) -> bool:
    return (w & 0o7707) == 0o6201


def cdf_field(w: int) -> int:
    return (w >> 3) & 0x07


def is_bcd12(w: int) -> bool:
    return ((w >> 8) & 0xF) <= 9 and ((w >> 4) & 0xF) <= 9 and (w & 0xF) <= 9


def decode_line_number(w0: int, w1: int) -> int | None:
    if (w0 & 0xF00) != 0xC00:
        return None
    d1, d2 = (w0 >> 4) & 0xF, w0 & 0xF
    d3, d4, d5 = (w1 >> 8) & 0xF, (w1 >> 4) & 0xF, w1 & 0xF
    if max(d1, d2, d3, d4, d5) > 9:
        return None
    num = d1 * 10000 + d2 * 1000 + d3 * 100 + d4 * 10 + d5
    return num if num > 0 else None


def decode_pdp8_float(exp_w: int, hi_w: int, lo_w: int) -> float:
    if hi_w == 0 and lo_w == 0:
        return 0.0
    exp = exp_w - 4096 if exp_w >= 2048 else exp_w
    mant = (hi_w << 12) | lo_w
    if mant >= 0x800000:
        mant -= 0x1000000
    return (mant / float(1 << 23)) * (2.0 ** exp)


def fmt_float(v: float) -> str:
    if v == 0.0:
        return "0"
    if abs(v) < 1e7 and abs(v - round(v)) < 1e-6 * max(1.0, abs(v)):
        return str(int(round(v)))
    return f"{v:.7g}"


def fmt_string(raw: bytes) -> str:
    out = ['"']
    for b in raw:
        c = b & 0x7F
        if c == 0x22:
            out.append('""')
        elif 0x20 <= c <= 0x7E:
            out.append(chr(c))
        elif c == 0x1B:
            out.append("<ESC>")
        elif c == 0x07:
            out.append("<BEL>")
        elif c == 0x0D:
            out.append("<CR>")
        elif c == 0x0A:
            out.append("<LF>")
        else:
            out.append(f"\\x{c:02X}")
    out.append('"')
    return "".join(out)


def unpack_3in2_mem(mem: dict[int, dict[int, int]], field: int, ptr: int, length: int) -> bytes:
    """Read `length` 3-for-2 packed chars starting at (field, ptr + 1), handling field wrap."""
    n_words = (2 * length + 2) // 3
    words = []
    f, a = field, ptr
    for _ in range(n_words):
        f, a = advance(f, a, 1)
        words.append(mem.get(f, {}).get(a, 0))
    out = bytearray()
    for i in range(len(words) // 2):
        w0, w1 = words[2 * i], words[2 * i + 1]
        out.append(w0 & 0xFF)
        out.append(w1 & 0xFF)
        out.append(((w0 >> 4) & 0xF0) | ((w1 >> 8) & 0x0F))
    if len(words) & 1:
        out.append(words[-1] & 0xFF)
    return bytes(out[:length])


# ---------- CCB Loader & Control Block Finder ----------

def parse_ccb(words: list[int]) -> dict | None:
    if len(words) < WORDS_PER_BLOCK:
        return None
    num_segs = (-words[0]) & 0x0FFF
    if not (1 <= num_segs <= 62):
        return None
    if (words[1] & 0xFC6) != 0xC82:
        return None    
    segments = []
    blk = 1
    for k in range(num_segs):
        origin = words[4 + 2 * k]
        cw = words[5 + 2 * k]
        pages = (cw >> 6) & 0x1F or 32
        field = (cw >> 3) & 0x07
        seg_blks = (pages + 1) // 2
        segments.append({"field": field, "origin": origin, "pages": pages, "words": pages * 128, "file_block": blk})
        blk += seg_blks
    if blk > len(words) // WORDS_PER_BLOCK + 2:
        return None
    return {
        "num_segs": num_segs,
        "start_field": (words[1] >> 3) & 0x07,
        "start_addr": words[2],
        "jsw": words[3],
        "segments": segments,
    }


def load_sv_memory(words: list[int], ccb: dict) -> dict[int, dict[int, int]]:
    mem: dict[int, dict[int, int]] = {}
    for seg in ccb["segments"]:
        f = seg["field"]
        mem.setdefault(f, {})
        base = seg["file_block"] * WORDS_PER_BLOCK
        for i in range(seg["words"]):
            if base + i < len(words):
                mem[f][(seg["origin"] + i) & 0x0FFF] = words[base + i]
    return mem


def find_brts_control_block(mem: dict[int, dict[int, int]]) -> dict | None:
    """
    Locate the 10-word BRTS Compiler-Interpreter Control Block:
      CDFIO, SCSTRT, ARSTRT, STSTRT, SASTRT, CDFPS, PSSTRT, DLSTOP, DLSTRT, PSFLAG
    Checks Field 0 @ 0020 first, then scans Field 0 (and other fields) for the
    parameter block passed by BLOAD's standalone .SV startup stub to BRTBG1.
    """
    def check(field: int, addr: int) -> dict | None:
        fmap = mem.get(field, {})
        if any(((addr + k) & 0xFFF) not in fmap for k in range(10)):
            return None
        cb = [fmap[(addr + k) & 0xFFF] for k in range(10)]
        if not (is_cdf(cb[0]) and is_cdf(cb[5])):
            return None
        f_io = cdf_field(cb[0])
        f_ps = cdf_field(cb[5])
        if f_io not in mem or f_ps not in mem:
            return None
        pf, pa = advance(f_ps, cb[6], 1)
        if pf not in mem or pa not in mem[pf]:
            return None
        # Verify valid LINEI at start of pseudo-code (or within first 6 words)
        found_line = False
        tf, ta = pf, pa
        for _ in range(6):
            w0 = mem.get(tf, {}).get(ta)
            nf, na = advance(tf, ta, 1)
            w1 = mem.get(nf, {}).get(na)
            if w0 is not None and w1 is not None and decode_line_number(w0, w1) is not None:
                found_line = True
                break
            tf, ta = nf, na
        if not found_line:
            return None
        # Verify scalar table start exists in f_io
        if cb[1] not in mem[f_io]:
            return None
        return {
            "cb_field": field,
            "cb_addr": addr,
            "f_io": f_io,
            "scstrt": cb[1],
            "arstrt": cb[2],
            "ststrt": cb[3],
            "sastrt": cb[4],
            "f_ps": f_ps,
            "psstrt": cb[6],
            "dlstop": cb[7],
            "dlstrt": cb[8],
            "psflag": cb[9],
        }

    # 1. Standard Field 0 *20
    hit = check(0, 0o20)
    if hit:
        return hit

    # 2. Scan Field 0 first (BLOAD stub parameter block), then other fields
    for f in [0] + sorted(k for k in mem if k != 0):
        for addr in sorted(mem.get(f, {})):
            hit = check(f, addr)
            if hit:
                return hit
    return None


# ---------- P-Code Disassembler & BASIC Reconstructor ----------

def decode_pcode_stream(mem: dict[int, dict[int, int]], cb: dict) -> list[dict]:
    """Walk pseudo-code from (f_ps, psstrt+1), tracking AMODE/SMODE and multi-word ops."""
    f, a = advance(cb["f_ps"], cb["psstrt"], 1)
    f_io = cb["f_io"]
    # Known data/table boundaries in f_io so we don't run into symbol tables
    table_starts = set()
    for t_addr in (cb["scstrt"], (cb["arstrt"] + 1) & 0xFFF, (cb["ststrt"] + 1) & 0xFFF,
                   (cb["sastrt"] + 1) & 0xFFF, (cb["dlstrt"] + 1) & 0xFFF):
        if t_addr != 0:
            table_starts.add((f_io, t_addr))

    def getw(fld: int, adr: int) -> int | None:
        return mem.get(fld, {}).get(adr)

    mode = 0  # 0=AMODE, 1=SMODE
    insns: list[dict] = []
    max_target = (f, a)
    seen_stop = False
    zero_run = 0

    while len(insns) < 12000:
        if (f, a) in table_starts and len(insns) > 0:
            break
        w = getw(f, a)
        if w is None:
            break

        if w == 0:
            zero_run += 1
            if zero_run >= 4 and (f, a) > max_target:
                # Trim trailing bogus 0x0000 ops
                insns = insns[: -(zero_run - 1)]
                break
        else:
            zero_run = 0

        # If we passed STOP and have no jumps beyond here and next word isn't a LINEI, check cleanly
        if seen_stop and (f, a) > max_target:
            nf, na = advance(f, a, 1)
            nw = getw(nf, na)
            if nw is None or decode_line_number(w, nw) is None:
                if w == 0:
                    break

        cur_f, cur_a = f, a
        f, a = advance(f, a, 1)
        op = (w >> 8) & 0xF
        arg = w & 0xFF

        rec = {"field": cur_f, "addr": cur_a, "raw": [w], "mode": mode}

        if op < 8:
            if mode == 0:
                rec["kind"] = "AMODE"
                rec["mnem"] = AMODE_OPS[op]
                rec["arg"] = arg
            else:
                mnem = SMODE_OPS.get(op, f"SMODE_{op}")
                rec["kind"] = "SMODE"
                rec["mnem"] = mnem
                rec["arg"] = arg
                if mnem == "SCOMP":
                    mode = 0
                elif mnem == "SARITH":
                    sub = getw(f, a)
                    if sub is not None:
                        rec["raw"].append(sub)
                        rec["subop"] = SARITH_OPS.get(sub, f"OP{sub}")
                        f, a = advance(f, a, 1)
                    mode = 1

        elif op in (8, 9):  # LS1I / LS2I
            rec["kind"] = "SUB"
            rec["mnem"] = "LS1" if op == 8 else "LS2"
            rec["arg"] = arg

        elif op == 10:  # FJOCI (2 words)
            newpc = getw(f, a)
            if newpc is None:
                break
            rec["raw"].append(newpc)
            f, a = advance(f, a, 1)
            dest_f = (w >> 5) & 7
            tf, ta = advance(dest_f, newpc, 1)
            cond = JMP_CONDS.get(w & 0xF, f"JCOND_{w & 0xF}")
            rec["kind"] = "JMP"
            rec["mnem"] = cond
            rec["target"] = (tf, ta)
            if (tf, ta) > max_target and tf in mem:
                max_target = (tf, ta)

        elif op in (11, 14):  # NOP
            rec["kind"] = "NOP"
            rec["mnem"] = "NOP"

        elif op == 12:  # LINEI (2 words)
            w1 = getw(f, a)
            if w1 is None:
                break
            lineno = decode_line_number(w, w1)
            if lineno is None and (cur_f, cur_a) > max_target:
                break
            rec["raw"].append(w1)
            f, a = advance(f, a, 1)
            rec["kind"] = "LINE"
            rec["mnem"] = "LINE"
            rec["lineno"] = lineno if lineno is not None else -1

        elif op == 13:  # ARRAYI
            sub = (w >> 5) & 7
            aidx = w & 0x1F
            rec["kind"] = "ARRAY"
            rec["arg"] = aidx
            if mode == 0:
                rec["mnem"] = "ARR_" + AMODE_OPS[sub]
            else:
                sm = SMODE_OPS.get(sub, f"S{sub}")
                rec["mnem"] = "SARR_" + sm
                if sm == "SCOMP":
                    mode = 0
                elif sm == "SARITH":
                    s2 = getw(f, a)
                    if s2 is not None:
                        rec["raw"].append(s2)
                        rec["subop"] = SARITH_OPS.get(s2, f"OP{s2}")
                        f, a = advance(f, a, 1)
                    mode = 1

        elif op == 15:  # OPERI
            cls = w & 0xF
            fn = (w >> 4) & 0xF
            rec["kind"] = "OPER"
            if cls == 0:
                mnem = FUNC3_RES.get(fn, f"RES_{fn}")
                rec["mnem"] = mnem
                if mnem == "ONERR":
                    ef = getw(f, a)
                    ec = getw(*advance(f, a, 1))
                    if ef is not None and ec is not None:
                        rec["raw"].extend([ef, ec])
                        f, a = advance(f, a, 2)
                        tf, ta = advance((ef >> 5) & 7, ec, 1)
                        rec["target"] = (tf, ta)
                        if (tf, ta) > max_target and tf in mem:
                            max_target = (tf, ta)
            elif cls == 1:
                mnem = SPFUNC.get(fn, f"SP_{fn}")
                rec["mnem"] = mnem
                if mnem == "AMODE":
                    mode = 0
                elif mnem == "SSMODE":
                    mode = 1
                elif mnem == "ONPFX":
                    targets = []
                    is_gosub = False
                    while True:
                        jw = getw(f, a)
                        if jw is None:
                            break
                        rec["raw"].append(jw)
                        f, a = advance(f, a, 1)
                        if jw == 0:
                            break
                        pcw = getw(f, a)
                        if pcw is None:
                            break
                        rec["raw"].append(pcw)
                        f, a = advance(f, a, 1)
                        if (jw & 0xF) == 0:
                            is_gosub = True
                        tf, ta = advance((jw >> 5) & 7, pcw, 1)
                        targets.append((tf, ta))
                        if (tf, ta) > max_target and tf in mem:
                            max_target = (tf, ta)
                    rec["targets"] = targets
                    rec["is_gosub"] = is_gosub
            elif cls == 2:
                rec["mnem"] = "SFN"
            elif cls == 3:
                rec["mnem"] = "NEG"
            elif cls == 4:
                rec["mnem"] = "RETURN"
            elif cls == 5:
                rec["mnem"] = FUNC7_SR.get(fn, f"SR_{fn}")
            elif cls == 6:
                rec["mnem"] = "LSUB1"
            elif cls == 7:
                rec["mnem"] = "LSUB2"
            elif cls == 8:
                rec["mnem"] = FUNC6_F1.get(fn, f"F1_{fn}")
            elif cls == 9:
                rec["mnem"] = "READ"
            elif cls == 10:
                rec["mnem"] = "WRITE"
            elif cls == 11:
                rec["mnem"] = "SWRITE"
            elif cls == 12:
                rec["mnem"] = FUNC5_FILE.get(fn, f"FILE_{fn}")
                if rec["mnem"] == "STOP":
                    seen_stop = True
            elif cls == 13:
                rec["mnem"] = FUNC4_EX.get(fn, f"EX_{fn}")
            elif cls == 14:
                rec["mnem"] = FUNC1_MATH.get(fn, f"MATH_{fn}")
            elif cls == 15:
                rec["mnem"] = FUNC2_STR.get(fn, f"STR_{fn}")

            if rec["mnem"] in RETURNS_SMODE:
                mode = 1

        insns.append(rec)

    return insns


class SymbolTable:
    """Resolves scalar constants/vars, string literals/vars, and arrays from memory."""

    def __init__(self, mem: dict[int, dict[int, int]], cb: dict, insns: list[dict]):
        self.mem = mem
        self.cb = cb
        self.f_io = cb["f_io"]
        self.written_scalars = {r["arg"] for r in insns if r.get("mnem") == "PUT"}
        self.written_strings = {r["arg"] for r in insns if r.get("mnem") in ("SSTORE", "SREAD")}
        self.scalars: dict[int, float] = {}
        self.strings: dict[int, tuple[bytes | None, int]] = {}
        self.arrays: dict[int, tuple[int, int]] = {}
        self.sarrays: dict[int, tuple[int, int]] = {}

    def get_scalar_value(self, idx: int) -> float:
        if idx not in self.scalars:
            f, a = self.f_io, (self.cb["scstrt"] + 3 * idx) & 0xFFF
            fmap = self.mem.get(f, {})
            e = fmap.get(a, 0)
            h = fmap.get((a + 1) & 0xFFF, 0)
            l = fmap.get((a + 2) & 0xFFF, 0)
            self.scalars[idx] = decode_pdp8_float(e, h, l)
        return self.scalars[idx]

    def scalar_name(self, idx: int) -> str:
        if idx == 0:
            return "T0"
        val = self.get_scalar_value(idx)
        if idx not in self.written_scalars:
            return fmt_float(val)
        return f"V{idx}"

    def get_string_info(self, idx: int) -> tuple[bytes | None, int]:
        if idx not in self.strings:
            f, a = self.f_io, (self.cb["ststrt"] + 3 * idx + 1) & 0xFFF
            fmap = self.mem.get(f, {})
            sptr = fmap.get(a, 0)
            scdf = fmap.get((a + 1) & 0xFFF, 0)
            smax = fmap.get((a + 2) & 0xFFF, 0)
            if is_cdf(scdf):
                sf = cdf_field(scdf)
                scnt = self.mem.get(sf, {}).get(sptr, 0)
                if scnt != 0:
                    length = (-scnt) & 0xFFF
                    if 1 <= length <= 255:
                        self.strings[idx] = (unpack_3in2_mem(self.mem, sf, sptr, length), smax)
                        return self.strings[idx]
            self.strings[idx] = (None, smax)
        return self.strings[idx]

    def string_name(self, idx: int) -> str:
        if idx == 0:
            return "T0$"
        lit, _ = self.get_string_info(idx)
        if lit is not None and idx not in self.written_strings:
            return fmt_string(lit)
        return f"S{idx}$"

    def array_dims(self, idx: int) -> tuple[int, int]:
        if idx not in self.arrays:
            f, a = self.f_io, (self.cb["arstrt"] + 4 * idx + 1) & 0xFFF
            fmap = self.mem.get(f, {})
            d1 = fmap.get((a + 2) & 0xFFF, 0)
            d2 = fmap.get((a + 3) & 0xFFF, 0)
            self.arrays[idx] = (d1, d2)
        return self.arrays[idx]

    def sarray_dims(self, idx: int) -> tuple[int, int]:
        if idx not in self.sarrays:
            f, a = self.f_io, (self.cb["sastrt"] + 4 * idx + 1) & 0xFFF
            fmap = self.mem.get(f, {})
            wpe = fmap.get((a + 2) & 0xFFF, 0)
            dim = fmap.get((a + 3) & 0xFFF, 0)
            self.sarrays[idx] = (dim, wpe)
        return self.sarrays[idx]


def reconstruct_basic(insns: list[dict], sym: SymbolTable, include_pcode: bool = False) -> str:
    """Reconstruct readable OS/8 Extended BASIC source from decoded p-code."""
    addr_to_line: dict[tuple[int, int], int] = {}
    for r in insns:
        if r["kind"] == "LINE":
            addr_to_line[(r["field"], r["addr"])] = r["lineno"]

    def resolve_target(tgt: tuple[int, int]) -> str:
        if tgt in addr_to_line:
            return str(addr_to_line[tgt])
        return f"F{tgt[0]}:{tgt[1]:04o}"

    # Group instructions by BASIC line
    lines: list[tuple[int | None, list[dict]]] = []
    cur_lineno = None
    cur_ops: list[dict] = []
    for r in insns:
        if r["kind"] == "LINE":
            if cur_lineno is not None or cur_ops:
                lines.append((cur_lineno, cur_ops))
            cur_lineno = r["lineno"]
            cur_ops = []
        else:
            cur_ops.append(r)
    if cur_lineno is not None or cur_ops:
        lines.append((cur_lineno, cur_ops))

    # Emit header DIMs for arrays used
    used_arrs = sorted({r["arg"] for r in insns if r["kind"] == "ARRAY" and r["mnem"].startswith("ARR_")})
    used_sarrs = sorted({r["arg"] for r in insns if r["kind"] == "ARRAY" and r["mnem"].startswith("SARR_")})

    out: list[str] = []
    if used_arrs or used_sarrs:
        dims = []
        for idx in used_arrs:
            d1, d2 = sym.array_dims(idx)
            dims.append(f"A{idx}({d1},{d2})" if d2 else f"A{idx}({d1})")
        for idx in used_sarrs:
            dim, wpe = sym.sarray_dims(idx)
            dims.append(f"SA{idx}$({dim}) [max~{(wpe - 1) * 3 // 2}ch]")
        out.append("REM === Reconstructed Array Table: DIM " + ", ".join(dims) + " ===")

    # Symbolic state across a line
    fac = "0"
    sac = '""'
    t0 = "0"
    t0s = '""'
    s1 = "0"
    s2 = "0"
    chan: str | None = None

    def array_ref(idx: int, is_str: bool) -> str:
        if is_str:
            return f"SA{idx}$({s1})"
        _, d2 = sym.array_dims(idx)
        return f"A{idx}({s1},{s2})" if d2 else f"A{idx}({s1})"

    for lineno, ops in lines:
        stmts: list[str] = []
        print_items: list[str] = []
        print_chan: str | None = None

        def flush_print(newline: bool = False) -> None:
            nonlocal print_items, print_chan
            if not print_items and not newline:
                return
            prefix = f"PRINT #{print_chan}: " if print_chan else "PRINT "
            body = "".join(print_items)
            if not newline and body and not body.endswith((";", ",")):
                body += ";"
            elif newline and body.endswith(";"):
                body = body[:-1]
            stmts.append((prefix + body).rstrip())
            print_items = []
            print_chan = None

        for r in ops:
            m = r["mnem"]
            if m == "NOP":
                continue

            # --- Arithmetic scalar/array ops ---
            if m in ("GET", "ARR_GET"):
                fac = sym.scalar_name(r["arg"]) if m == "GET" else array_ref(r["arg"], False)
            elif m in ("ADD", "ARR_ADD"):
                rhs = sym.scalar_name(r["arg"]) if m == "ADD" else array_ref(r["arg"], False)
                fac = f"({fac} + {rhs})"
            elif m in ("SUB", "ARR_SUB"):
                rhs = sym.scalar_name(r["arg"]) if m == "SUB" else array_ref(r["arg"], False)
                fac = f"({fac} - {rhs})"
            elif m in ("RSUB", "ARR_RSUB"):
                lhs = sym.scalar_name(r["arg"]) if m == "RSUB" else array_ref(r["arg"], False)
                fac = f"({lhs} - {fac})"
            elif m in ("MPY", "ARR_MPY"):
                rhs = sym.scalar_name(r["arg"]) if m == "MPY" else array_ref(r["arg"], False)
                fac = f"({fac} * {rhs})"
            elif m in ("DIV", "ARR_DIV"):
                rhs = sym.scalar_name(r["arg"]) if m == "DIV" else array_ref(r["arg"], False)
                fac = f"({fac} / {rhs})"
            elif m in ("RDIV", "ARR_RDIV"):
                lhs = sym.scalar_name(r["arg"]) if m == "RDIV" else array_ref(r["arg"], False)
                fac = f"({lhs} / {fac})"
            elif m in ("PUT", "ARR_PUT"):
                if m == "PUT" and r["arg"] == 0:
                    t0 = fac
                else:
                    flush_print()
                    dst = sym.scalar_name(r["arg"]) if m == "PUT" else array_ref(r["arg"], False)
                    stmts.append(f"{dst} = {fac}")

            # --- String scalar/array ops ---
            elif m in ("SLOAD", "SARR_SLOAD"):
                sac = sym.string_name(r["arg"]) if m == "SLOAD" else array_ref(r["arg"], True)
            elif m in ("SCON", "SARR_SCON"):
                rhs = sym.string_name(r["arg"]) if m == "SCON" else array_ref(r["arg"], True)
                sac = f"({sac} & {rhs})"
            elif m in ("SSTORE", "SARR_SSTORE"):
                if m == "SSTORE" and r["arg"] == 0:
                    t0s = sac
                else:
                    flush_print()
                    dst = sym.string_name(r["arg"]) if m == "SSTORE" else array_ref(r["arg"], True)
                    stmts.append(f"{dst} = {sac}")
            elif m in ("SCOMP", "SARR_SCOMP"):
                rhs = sym.string_name(r["arg"]) if m == "SCOMP" else array_ref(r["arg"], True)
                fac = f"CMP({sac}, {rhs})"
            elif m in ("SREAD", "SARR_SREAD"):
                flush_print()
                dst = sym.string_name(r["arg"]) if m == "SREAD" else array_ref(r["arg"], True)
                ch = f"#{chan}: " if chan else ""
                stmts.append(f"INPUT {ch}{dst}")
            elif m in ("SARITH", "SARR_SARITH"):
                rhs = sym.string_name(r["arg"]) if m == "SARITH" else array_ref(r["arg"], True)
                sop = r.get("subop", "?")
                if sop == "R-":
                    sac = f"STR_SUB({rhs}, {sac})"
                elif sop == "R/":
                    sac = f"STR_DIV({rhs}, {sac})"
                else:
                    sac = f"STR({sac} {sop} {rhs})"

            # --- Subscripts ---
            elif m == "LS1":
                s1 = sym.scalar_name(r["arg"])
            elif m == "LS2":
                s2 = sym.scalar_name(r["arg"])
            elif m == "LSUB1":
                s1 = fac
            elif m == "LSUB2":
                s2 = fac

            # --- Control flow ---
            elif r["kind"] == "JMP":
                flush_print()
                tgt = resolve_target(r["target"])
                if m == "GOTO":
                    stmts.append(f"GOTO {tgt}")
                elif m == "GOSUB":
                    stmts.append(f"GOSUB {tgt}")
                elif m in COND_SYMBOL:
                    stmts.append(f"IF {fac} {COND_SYMBOL[m]} 0 THEN {tgt}")
                elif m == "JFOR":
                    stmts.append(f"NEXT_LOOP_GOTO {tgt}  ' cond={fac}")
                elif m == "JFOPEN":
                    stmts.append(f"IF OPEN #{chan or 0} THEN {tgt}")
                elif m == "JFEOF":
                    stmts.append(f"IF END #{chan or 0} THEN {tgt}")
                elif m == "JXOPEN":
                    stmts.append(f"IF NOT OPEN #{chan or 0} THEN {tgt}")
                elif m == "JXEOF":
                    stmts.append(f"IF NOT END #{chan or 0} THEN {tgt}")
                else:
                    stmts.append(f"{m} {tgt}")

            # --- Operate / Built-ins ---
            elif m == "CSFN":
                chan = None
            elif m == "SFN":
                flush_print()
                chan = fac
            elif m == "NEG":
                fac = f"(-{fac})"
            elif m == "RETURN":
                flush_print()
                stmts.append("RETURN")
            elif m == "EXIT":
                flush_print()
                stmts.append("EXIT")
            elif m == "SETF":
                stmts.append(f"SET_FOR_SIGN({fac})")
            elif m == "RANDOMIZE":
                flush_print()
                stmts.append("RANDOMIZE")
            elif m == "RESTORE":
                flush_print()
                stmts.append(f"RESTORE #{chan}" if chan else "RESTORE")
            elif m == "RDLIST":
                fac = "READ_DATA()"
            elif m == "SRLIST":
                sac = "READ_DATA$()"
            elif m == "READ":
                fac = f"INPUT_NUM(#{chan})" if chan else "INPUT_NUM()"
            elif m == "WRITE":
                print_chan = chan
                print_items.append(f"{fac}; ")
            elif m == "SWRITE":
                print_chan = chan
                print_items.append(f"{sac}; ")
            elif m == "COMMA":
                print_chan = chan
                if print_items and print_items[-1].endswith("; "):
                    print_items[-1] = print_items[-1][:-2] + ", "
                else:
                    print_items.append(", ")
            elif m == "CRLF":
                print_chan = chan
                flush_print(newline=True)
            elif m == "TAB":
                print_chan = chan
                print_items.append(f"TAB({fac}); ")
            elif m == "PNT":
                print_chan = chan
                print_items.append(f"PNT({fac}); ")
            elif m == "PUINIT":
                flush_print()
                stmts.append(f"USING {sac}")
            elif m == "PUEXEC":
                sac = f"USING_FMT({sac})"
            elif m == "ONERR":
                flush_print()
                stmts.append(f"ON ERROR GOTO {resolve_target(r['target'])}")
            elif m == "OFFERR":
                flush_print()
                stmts.append("ON ERROR GOTO 0")
            elif m in ("RESUME", "RESUM0"):
                flush_print()
                stmts.append("RESUME")
            elif m == "ONPFX":
                flush_print()
                kw = "GOSUB" if r.get("is_gosub") else "GOTO"
                tgts = ", ".join(resolve_target(t) for t in r.get("targets", []))
                stmts.append(f"ON {fac} {kw} {tgts}")
            elif m in ("AMODE", "SSMODE"):
                pass
            elif m in ("ABS", "ATN", "COS", "EXP", "INT", "LOG", "SGN", "SIN", "SQR", "TAN", "COL", "TRC"):
                fac = f"{m}({fac})"
            elif m == "RND":
                fac = "RND(0)"
            elif m == "POW":
                fac = f"({fac} ^ {t0})"
            elif m in ("CHR$", "STR$", "OCS$", "EID$", "EIL$", "SGR$", "SFM$", "SCS$", "SSI$"):
                sac = f"{m}({fac})"
            elif m in ("DAT$", "LST$"):
                sac = m
            elif m in ("ERR", "ERL"):
                fac = m
            elif m in ("ASC", "LEN", "VAL", "OCT", "BIN"):
                fac = f"{m}({sac})"
            elif m in ("CAP$", "INT$"):
                sac = f"{m}({sac})"
            elif m == "STRNEG":
                sac = f"(-{sac})"
            elif m == "CUR$":
                sac = f"CUR$({fac}, {t0})"
            elif m == "SEG$":
                sac = f"SEG$({sac}, {fac}, {t0})"
            elif m == "POS":
                fac = f"POS({sac}, {t0s}, {fac})"
            elif m in ("SCD$", "LCD$", "LGD$"):
                sac = f"{m}({sac}, {fac}, {t0})"
            elif m == "KEY$":
                sac = f"KEY$({fac}, {t0})"
            elif m == "SLEEP":
                flush_print()
                stmts.append(f"SLEEP({fac})")
            elif m == "TRAP":
                flush_print()
                stmts.append(f"TRAP({fac})")
            elif m == "DEFPMT":
                flush_print()
                stmts.append(f"PROMPT {sac}")
            elif m in ("OPENAF", "OPENAV", "OPENNF", "OPENNV"):
                flush_print()
                kw = {"OPENAF": "FILE", "OPENAV": "FILEV", "OPENNF": "FILE#", "OPENNV": "FILEV#"}[m]
                stmts.append(f"{kw} #{chan or 0}: {sac}")
            elif m == "CLOSE":
                flush_print()
                stmts.append(f"CLOSE #{chan or 0}")
            elif m == "CHAIN":
                flush_print()
                stmts.append(f"CHAIN {sac}")
            elif m == "CCL":
                flush_print()
                stmts.append(f"CCL({sac})")
            elif m == "STOP":
                flush_print()
                stmts.append("END")
            elif m in ("STORE", "RECALL"):
                flush_print()
                stmts.append(f"{m} {sac}")
            elif m == "CALL":
                flush_print()
                stmts.append(f"CALL {sac}, {fac}")
            elif m == "LOCATE":
                flush_print()
                stmts.append(f"LOCATE #{chan or 0}, {fac}")
            elif m == "DFSIZE":
                flush_print()
                stmts.append(f"RECSIZE #{chan or 0}, {fac}")
            elif m == "DEFSUB":
                flush_print()
                stmts.append(f"DEFINE #{chan or 0}, {fac}")
            elif m == "READSF":
                sac = f"GET_FIELD$(#{chan or 0})"
            elif m == "WRITSB":
                flush_print()
                stmts.append(f"PUT_FIELD #{chan or 0}, {sac}")
            elif m == "WRTEOR":
                flush_print()
                stmts.append(f"WRITE_EOR #{chan or 0}")
            else:
                stmts.append(f"[{m}]")

        flush_print(newline=False)
        lbl = f"{lineno:<5d}" if lineno is not None else "INIT "
        out.append(f"{lbl} " + (" \\ ".join(stmts) if stmts else "REM"))

        if include_pcode:
            for r in ops:
                raw_s = " ".join(f"{x:04o}" for x in r["raw"])
                extra = ""
                if "arg" in r:
                    extra = f" arg={r['arg']}"
                if "target" in r:
                    extra += f" -> {resolve_target(r['target'])}"
                if "subop" in r:
                    extra += f" ({r['subop']})"
                out.append(f"      ; F{r['field']}:{r['addr']:04o}  {raw_s:<14} {r['mnem']}{extra}")

    return "\n".join(out) + "\n"


# ---------- VT278 / DECmate II .SI Screen Image Renderer ----------

def decode_si_screen(raw: bytes) -> str:
    """Decode a BRTS BASIC.SR STORE/RECALL (.SI) panel-memory screen dump to text."""
    words = bytes_to_words12(raw)
    grid = [[" "] * 132 for _ in range(24)]
    max_col = 79
    num_blocks = len(words) // WORDS_PER_BLOCK

    for b in range(num_blocks):
        blk = words[b * WORDS_PER_BLOCK : (b + 1) * WORDS_PER_BLOCK]
        i = 0
        while i + 2 < WORDS_PER_BLOCK:
            row = blk[i]
            if row == 0o7777:
                break
            col = blk[i + 1]
            ch_w = blk[i + 2]
            i += 3
            if 0 <= row < 24 and 0 <= col < 132:
                max_col = max(max_col, col)
                ch = ch_w & 0x7F
                is_gfx = bool(ch_w & 0x80)
                if is_gfx:
                    # Common DECmate/VT278 box/graphics codes
                    gfx_map = {
                        0o16: "+", 0o22: "-", 0o13: "+", 0o31: "|",
                        0o14: "+", 0o15: "+", 0o04: "|", 0o05: "|",
                        0o06: "-", 0o07: "-", 0o10: "+", 0o11: "+",
                        0o12: "+", 0o34: "#", 0o36: "#",
                    }
                    grid[row][col] = gfx_map.get(ch, "#")
                elif 0x20 <= ch <= 0x7E:
                    grid[row][col] = chr(ch)
                elif ch != 0:
                    grid[row][col] = "."
        # Final block ends with 7777 followed by JMP I PILOOP (not at BUFEND=254)
        if i < WORDS_PER_BLOCK - 2 and blk[i] == 0o7777 and i < 252:
            break

    width = 132 if max_col >= 80 else 80
    return "\n".join("".join(row[:width]).rstrip() for row in grid) + "\n"


# ---------- CLI ----------

def process_file(path: Path, out_dir: Path | None, include_pcode: bool, force_screen: bool) -> None:
    raw = path.read_bytes()
    if force_screen or path.suffix.upper() == ".SI":
        rendered = decode_si_screen(raw)
        if out_dir:
            (out_dir / f"{path.stem}.screen.txt").write_text(rendered, encoding="utf-8")
            print(f"[SI]   {path.name} -> {path.stem}.screen.txt")
        else:
            print(rendered)
        return

    words = bytes_to_words12(raw)
    ccb = parse_ccb(words)
    if ccb is None:
        hdr = " ".join(f"{w:04o}" for w in words[:4])
        print(f"[SKIP] {path.name}: not a valid OS/8 .SV image (hdr={hdr})")
        return
    
    mem = load_sv_memory(words, ccb)
    cb = find_brts_control_block(mem)
    if cb is None:
        print(f"[BIN]  {path.name}: PDP-8 machine-code .SV (no BRTS control block)")
        return

    insns = decode_pcode_stream(mem, cb)
    sym = SymbolTable(mem, cb, insns)
    listing = reconstruct_basic(insns, sym, include_pcode=include_pcode)

    header = (
        f"REM ============================================================\n"
        f"REM Decompiled from {path.name} (BRTS Extended BASIC)\n"
        f"REM Control Block @ F{cb['cb_field']}:{cb['cb_addr']:04o} | "
        f"Tables F{cb['f_io']} | Code F{cb['f_ps']}:{((cb['psstrt'] + 1) & 0xFFF):04o} | "
        f"{len(insns)} p-code ops\n"
        f"REM ============================================================\n"
    )
    full_text = header + listing

    if out_dir:
        out_path = out_dir / f"{path.stem}.ba"
        out_path.write_text(full_text, encoding="utf-8")
        n_lines = sum(1 for r in insns if r["kind"] == "LINE")
        print(f"[BAS]  {path.name:<12} -> {out_path.name:<12} ({n_lines} lines, {len(insns)} ops)")
    else:
        print(full_text)


def main() -> None:
    ap = argparse.ArgumentParser(description="Decompile OS/8 BRTS BASIC .SV files and .SI screen images")
    ap.add_argument("target", type=Path, help="Single .SV/.SI file or directory of extracted raw files")
    ap.add_argument("-o", "--out", type=Path, help="Output directory (prints to stdout for single file if omitted)")
    ap.add_argument("--pcode", action="store_true", help="Include annotated octal p-code beneath each BASIC line")
    ap.add_argument("--screen", action="store_true", help="Force VT278/DECmate II .SI screen decode")
    args = ap.parse_args()

    if args.target.is_dir():
        out_dir = args.out or (args.target.parent / "decompiled")
        out_dir.mkdir(parents=True, exist_ok=True)
        for p in sorted(args.target.iterdir()):
            if p.is_file() and p.suffix.upper() in (".SV", ".SI"):
                process_file(p, out_dir, args.pcode, args.screen)
    else:
        if args.out:
            args.out.mkdir(parents=True, exist_ok=True)
        process_file(args.target, args.out, args.pcode, args.screen)


if __name__ == "__main__":
    main()