#!/usr/bin/env python3
"""Port the creality-dryer-flasher 90 C mod to the newer Space Pi X4 Lite firmware
(factory sha256 12419a71...224e, board Dryer_Pro_V14).

Usage:
    python3 build_port.py my_factory_backup.bin out.bin --linear --calibrate 2   (recommended)
    python3 build_port.py my_factory_backup.bin out.bin [--calibrate X]

Applies the same 18 functional patches as the author's mod_90c.bin, relocated to
this build. Refuses to run unless the input is exactly the expected factory image,
and checks every original byte before changing it.

Flash the result with:  flash.py --firmware out.bin   (do NOT add --calibrate:
flash.py writes the calibration to the old build's address, 0x0A94, which in this
build is a literal-pool pointer.)

Tested on one US 120 V unit (Dryer_Pro_V14, triac date code 2547), probes in the
front PTFE openings:
    --linear --calibrate 2 : setpoint 90 -> 88 / 90 C (zone 1 / 2), setpoint 50 -> 48 / 48 C
    --calibrate 18 (curve kept): setpoint 90 -> ~80-82 C
"""
import argparse, hashlib, struct, sys

EXPECTED_SHA = "12419a71301a1e59f252a040ea9dd440584aebcc3ee143efc84ad98dcc55224e"
BASE = 0x08000000


def bw(src, dst):
    """Encode Thumb-2 B.W (T4) at file offset src jumping to file offset dst."""
    off = dst - (src + 4)
    assert -(1 << 24) <= off < (1 << 24) and off % 2 == 0
    s = (off >> 24) & 1
    i1 = (off >> 23) & 1
    i2 = (off >> 22) & 1
    imm10 = (off >> 12) & 0x3FF
    imm11 = (off >> 1) & 0x7FF
    j1 = (~(i1 ^ s)) & 1
    j2 = (~(i2 ^ s)) & 1
    hw1 = 0xF000 | (s << 10) | imm10
    hw2 = 0x9000 | (j1 << 13) | (j2 << 11) | imm11
    return struct.pack("<HH", hw1, hw2)


# (offset, expected original bytes, new bytes, author's stock offset, note)
PATCHES = [
    (0x00E57, "d0", "e0", 0x00FA7, "ch2 output fn: beq -> b (author: removes 80.0 C clamp)"),
    (0x00F40, "2d", "01", 0x01090, "min setpoint zone 1: 45 -> 1"),
    (0x00F46, "4b", "5a", 0x01096, "max setpoint zone 1: 75 -> 90"),
    (0x00F54, "2d", "01", 0x010A4, "min setpoint zone 2: 45 -> 1"),
    (0x00F5C, "4b", "5a", 0x010AC, "max setpoint zone 2: 75 -> 90"),
    (0x01310, "2d", "01", 0x01460, "setpoint lower bound: 45 -> 1"),
    (0x01378, "2d", "01", 0x014C8, "setpoint handler cmp #45 -> #1"),
    (0x0588C, "4b", "5a", 0x0531C, "menu upper bound C: 75 -> 90"),
    (0x0588E, "a7", "b9", 0x0531E, "menu upper bound F: 167 -> 185 (as in author's mod)"),
    (0x058A2, "a7", "b9", 0x05332, "menu upper bound F: 167 -> 185"),
    (0x058DA, "2d", "01", 0x0536A, "menu lower bound: 45 -> 1"),
    (0x0592C, "a7", "b9", 0x053BC, "menu upper bound F: 167 -> 185"),
    (0x05960, "4b", "5a", 0x053F0, "menu upper bound C: 75 -> 90"),
    (0x05972, "4b", "5a", 0x05402, "menu upper bound C: 75 -> 90"),
    (0x059C0, "2d", "01", 0x05450, "menu lower bound: 45 -> 1"),
    (0x059D4, "2d", "01", 0x05464, "menu lower bound: 45 -> 1"),
    # under-heat watchdog redirect: b.w ch2_check(0x358c) -> b.w ch2_clear(0x3618)
    (0x0139A, bw(0x139A, 0x358C).hex(), bw(0x139A, 0x3618).hex(), 0x014EA, "ch2 under-heat E4 path 1 -> normal path"),
    (0x013C0, bw(0x13C0, 0x358C).hex(), bw(0x13C0, 0x3618).hex(), 0x01510, "ch2 under-heat E4 path 2 -> normal path"),
]
C1_OFFSET = 0x00A54  # float 50.0 (author's 0x0A94); new build adds a polynomial correction after it
# The new build subtracts (0.0008*T^4 - 0.06*T^2 + 2*T - 103 + 2000) / 10000 from T.
# E (the divisor, float 10000.0) is referenced only once, at 0x8a0. Setting it to 1e30
# makes the correction ~0, so the display follows the raw AHT20 reading linearly.
CURVE_E_OFFSET = 0x00A68


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inp")
    ap.add_argument("out")
    ap.add_argument("--calibrate", type=float, default=0.0,
                    help="offset in C added to raw temperature (default 0 = factory)")
    ap.add_argument("--linear", action="store_true",
                    help="disable Creality's nonlinear correction curve (display = raw + offset)")
    a = ap.parse_args()

    d = bytearray(open(a.inp, "rb").read())
    sha = hashlib.sha256(d).hexdigest()
    if sha != EXPECTED_SHA:
        sys.exit(f"Input sha256 {sha} is not the expected factory image {EXPECTED_SHA}. Aborting.")
    if not -30 <= a.calibrate <= 30:
        sys.exit("--calibrate must be within +/-30")

    for off, old, new, src, note in PATCHES:
        old_b, new_b = bytes.fromhex(old), bytes.fromhex(new)
        if bytes(d[off:off + len(old_b)]) != old_b:
            sys.exit(f"Unexpected bytes at {off:#07x}: {d[off:off+len(old_b)].hex()} != {old}")
        d[off:off + len(new_b)] = new_b

    if struct.unpack("<f", d[C1_OFFSET:C1_OFFSET + 4])[0] != 50.0:
        sys.exit("Calibration constant not found where expected. Aborting.")
    d[C1_OFFSET:C1_OFFSET + 4] = struct.pack("<f", 50.0 - a.calibrate)

    if a.linear:
        if struct.unpack("<f", d[CURVE_E_OFFSET:CURVE_E_OFFSET + 4])[0] != 10000.0:
            sys.exit("Correction-curve divisor not found where expected. Aborting.")
        d[CURVE_E_OFFSET:CURVE_E_OFFSET + 4] = struct.pack("<f", 1e30)

    open(a.out, "wb").write(d)
    print(f"Wrote {a.out}  ({len(PATCHES)} patches, calibration {a.calibrate:+.1f} C"
          f"{', correction curve disabled' if a.linear else ''})")
    print("sha256", hashlib.sha256(d).hexdigest())


if __name__ == "__main__":
    main()
