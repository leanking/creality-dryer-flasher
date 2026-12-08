# 90 °C mod for the newer factory firmware (sha256 `12419a71…`)

Some Space Pi X4 Lite units, including at least one US 120 V unit, ship with a **newer factory firmware build** than the `stock_factory_75c.bin` in this repo. The board and MCU are the same (`Dryer_Pro_V14`, GD32F303CBT6, J25 SWD), but about 27.5 KB of the 128 KB image differs and most of the code has moved.

**If your dump's sha256 is not `eaf47944…`, do not flash `mod90c` or `stock`.** Either one replaces your firmware with a different build.

| Build | sha256 |
|---|---|
| Original (this repo) | `eaf47944c9102b2e1ff658e3824a0d5f3b94e74d69927b4cb3a9d7d6a2aff69e` |
| Newer (this port) | `12419a71301a1e59f252a040ea9dd440584aebcc3ee143efc84ad98dcc55224e` |

## How to use it

```bash
# 1. Back up and check the hash (it must print 12419a71…)
python3 flash.py --dump my_factory_backup.bin

# 2. Build a patched copy of YOUR firmware (no Creality binaries are distributed here)
python3 tools/build_port.py my_factory_backup.bin mod90c_new.bin --linear --calibrate 2

# 3. Flash it. Do NOT add --calibrate (see "Calibration" below)
python3 flash.py --firmware mod90c_new.bin

# To undo:
python3 flash.py --firmware my_factory_backup.bin
```

`build_port.py` refuses to patch anything except the exact `12419a71…` image, and it checks every original byte before changing it.

On macOS with Python 3.15 or later, pyOCD fails with `Invalid value for hrules`. Use Python 3.13, or `--backend openocd` (`brew install open-ocd`). The OpenOCD backend also avoids the GigaDevice pack download, which kept failing in testing.

## Patch map

Every patched function is instruction-for-instruction identical to the original build apart from relocated addresses. The only other change is that the per-channel status byte moved from `cfg+0x14/0x15` to `cfg+0x0c/0x0d`. The port changes 20 bytes, the same as `mod90c` minus the unused helper at `0x6E78`.

| Original offset | New offset | Change |
|---|---|---|
| `0x00FA7` | `0x00E57` | `d0 → e0` (ch2 output fn, beq → b) |
| `0x01090 / 0x01096` | `0x00F40 / 0x00F46` | `2d→01`, `4b→5a` |
| `0x010A4 / 0x010AC` | `0x00F54 / 0x00F5C` | `2d→01`, `4b→5a` |
| `0x01460 / 0x014C8` | `0x01310 / 0x01378` | `2d→01` |
| `0x014EA` b.w 0x32e8→0x3368 | `0x0139A` b.w 0x358c→0x3618 | `02f0f7b8 → 02f03db9` |
| `0x01510` b.w 0x32e8→0x3368 | `0x013C0` b.w 0x358c→0x3618 | `02f0e4b8 → 02f02ab9` |
| `0x0531C…0x05464` (9 sites) | `+0x570` (`0x0588C…0x059D4`) | same bytes |
| C1 `0x0A94` | C1 `0x0A54` | float 50.0 → 50 − offset |
| — | `0x0A68` (with `--linear`) | float 10000.0 → 1e30 |

## Calibration

The newer build applies a nonlinear correction after the AHT20 conversion (`T0 = raw·200/2²⁰ − C1`):

```
T = T0 − (0.0008·T0⁴ − 0.06·T0² + 2·T0 − 103 + 2000) / 10000
```

It lowers the reading by about 2.7 °C at 75 and about 5.4 °C at 90. On the tested unit, the raw sensor tracked chamber air within about 2 °C, so this curve made the display increasingly wrong at high temperatures. A single offset can't be right at every temperature with the curve in place.

`--linear` sets the curve's divisor (`0x0A68`, referenced only once, at `0x08A0`) to 1e30, which makes the correction effectively 0. `--calibrate 2` then shifts C1 to 48.0.

**Measured results** (one US unit, empty, probes through the front PTFE openings, 10 min after the display reached the setpoint):

| Image | Setpoint | Zone 1 | Zone 2 |
|---|---|---|---|
| curve kept, +18 | 80 | 69–70* | 69–70* |
| curve kept, +18 | 85 | 74 | 74 |
| curve kept, +18 | 90 | 80–82 | 82 |
| **`--linear --calibrate 2`** | **90** | **88** | **90** |
| **`--linear --calibrate 2`** | **50** | **48** | **48** |

\* probes through the top-lid filament holes; all other readings were at the front openings.

There were no error codes in either zone at 90 °C. Heating from about 40 to a displayed 90 took about 14 minutes, with a slow stretch around 70–75 as the PTC heaters lose output.

`flash.py --calibrate` always writes to `0x0A94`. In this build that address is a literal-pool pointer (`0x20000090`), so **never** combine `--calibrate` with a firmware file built for this version.

## Notes

- In °F mode, the original mod's menu patches allow at most `0xb9` = 185 °F (85 °C). 90 °C would be 194 °F (`0xc2`). This port keeps the original behavior.
- These results come from a single unit. Keep a thermometer on your first runs, and stay with the dryer.
