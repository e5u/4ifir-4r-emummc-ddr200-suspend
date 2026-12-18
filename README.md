# 4IFIR 4R emummc.kipm — DDR200 awake / SDR sleep-wake patch

[中文详细说明](README.zh-CN.md) | [Technical notes](docs/TECHNICAL.md)

Patch and reverse-engineering notes for the **4IFIR 4R** `bootloader/sys/emummc.kipm` on Nintendo Switch OLED.

Tested card: **Lexar Play 256 GB** (Longsys / Lexar, Maker ID `0xAD`, model LX256).

## Result

The stock 4IFIR 4R KIPM keeps this card on DDR200. DDR200 works while the console is awake, but sleep/wake fails with the stock timing setup.

This patch keeps the card on **DDR200 while awake**, switches it to **SDR104 (with SDR12 fallback) before suspend**, and restores **DDR200 after wake** by reusing the original full `0x2F10` UHS initialization routine.

Status: **boot, sleep, and wake verified on the test console**.

## Important details

- The 4R `emummc.kipm` is **not a KIP1 file**. It is a `0x80`-byte KIPM capability header followed by a flat ARM64 image of `0x106000` bytes; total file size is `1,073,280` bytes.
- Image VA = file offset − `0x80`.
- IDA loaded as raw binary at file offset 0 uses EA = VA + `0x80`.
- The patch is written against this exact 4IFIR 4R build:
  - Original `emummc.kipm`: `f8b32bf51271fa58263599e965ec13794f0675b4a76d2c429f818e03cde9e931`
  - Patched `emummc.kipm`: `4c02e68b90fc494e795c364d319f335e3c9e82b45ef3c63b294e0416e305f5e1`
- The patch matches **all Longsys/Lexar cards with MID `0xAD`**, not only the Lexar Play 256.
- SanDisk MID `3` keeps the original 4R behavior (SDR104 instead of forced DDR200).
- The full 4IFIR firmware is **not included** in this repository. Only scripts, the byte-range patch manifest, and documentation are published.

## What the patch changes

1. **Suspend prepare** (`0x8B74`): bypass the stock DDR200 shutdown retune call (`0x2EA0`); when currently at DDR200, switch the card toward SDR104 and mark that the suspend transition happened.
2. **SDR switch** (`0x26240`): clear the stale DDR200 periodic-retune flag `host+0x5C`, switch to SDR104, fall back to SDR12 if needed, and update `storage+0x82` bus speed.
3. **Close hook** (`0x9078`): after the cache flush in the close path, switch to SDR if the card is still at DDR200; then run the original close sequence.
4. **Open hook** (`0x8F70`): after native SD open succeeds, clear `host+0x5C`, set host mode with `0x54B0(host, 0)`, call the original full UHS init `0x2F10(storage, 15, scratch)` for DDR200, restore `0x54B0(host, 1)`, and set `storage+0xA8 = 1` on success.
5. **Skip reset while not at DDR200** (`0x8E04`): skip the `0x4DC0` host reset when bus speed is not 200 MHz, preserving it during DDR200 operation.

See [docs/TECHNICAL.md](docs/TECHNICAL.md) for the address map, function behavior, and exact patch layout.

## Repository layout

- `scripts/build_patch.py` — assembles the patch onto a supplied original 4R KIPM and prints disassembly.
- `scripts/apply_patch.py` — applies the reviewed byte-range patch using `patches/patch.json` and verifies SHA-256.
- `patches/patch.json` — exact original/patched byte ranges and hashes.
- `docs/TECHNICAL.md` — reverse-engineering notes and patch details.
- `README.zh-CN.md` — full Chinese explanation.

## Build from an original 4IFIR 4R KIPM

```bash
pip install -r requirements.txt
python scripts/build_patch.py /path/to/original/emummc.kipm emummc_ddr200.kipm
# or apply the precomputed byte ranges:
python scripts/apply_patch.py /path/to/original/emummc.kipm emummc_ddr200.kipm
```

Expected output SHA-256:

```text
4c02e68b90fc494e795c364d319f335e3c9e82b45ef3c63b294e0416e305f5e1
```

The build script checks the base SHA-256 by default and refuses an unexpected 4R build; `--allow-different-base` is available only for experiments.

## Install and rollback

1. Back up the original SD card file `/bootloader/sys/emummc.kipm`.
2. Copy the rebuilt file to `/bootloader/sys/emummc.kipm`.
3. Keep the original file or a known-good rollback KIPM available.

If the console does not boot or sleep/wake behaves badly, restore the original or known-good KIPM from a PC.

## Recommended test conditions

The KIPM patch was validated with the stable 4IFIR baseline configuration:

- `charging_current=1500`
- `governor_experimental=0`
- `watchdog=0`
- `emc_solver=0`
- per-title `handheld_cpu` / `handheld_mem` / `handheld_lcd` / `docked_mem` / `docked_lcd` lines removed

Wait 30–60 seconds on the home screen before sleeping when testing, so unrelated early-boot overclock initialization does not interfere.

## Credits and context

This work was informed by the approach in [dominatorul/emummc-overclocking](https://github.com/dominatorul/emummc-overclocking): keep DDR200 during normal use and switch to a safer SDR timing around suspend, restoring DDR200 after wake. The 4IFIR 4R KIPM is a customized build and is not byte-compatible with upstream releases, so this repository patches the 4R image directly and reuses its own 4R routines.

No warranty is provided. Use at your own risk and keep backups.
