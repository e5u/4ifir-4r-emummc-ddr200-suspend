# Technical notes — 4IFIR 4R DDR200 awake / SDR suspend patch

## 1. Target image

| Property | Value |
|---|---|
| File | 4IFIR 4R `bootloader/sys/emummc.kipm` |
| Tested original SHA-256 | `f8b32bf51271fa58263599e965ec13794f0675b4a76d2c429f818e03cde9e931` |
| Patched SHA-256 | `4c02e68b90fc494e795c364d319f335e3c9e82b45ef3c63b294e0416e305f5e1` |
| Size | `1,073,280` bytes (`0x106080`) |
| Header | `0x80`-byte KIPM capability header (not KIP1) |
| Flat ARM64 image after header | `0x106000` bytes |

Address conventions:

- **VA** = virtual address inside the flat ARM64 image = file offset − `0x80`.
- **IDA EA** = VA + `0x80` when the whole file is loaded as raw bytes from file offset 0.
- Build scripts and disassembly use VAs after the header.

The 4IFIR 4R image is not a stock KIP1 container. Running `hactool` on the raw file reports `KIP1 is corrupt` because the file starts with the KIPM capabilities header and is already a flat payload. Verify the SHA-256 against the tested base before applying.

## 2. Card and stock timing behavior

Tested card CID data:

- Manufacturer ID (MID): `0xAD` (Longsys / Lexar)
- Model: LX256
- OEM ID: LS (`0x4C53`)
- Max bus speed advertised: DDR200
- Capacity: 238800 MiB
- UHS U3 / V30 / A2, exFAT

Stock 4R full UHS init routine, VA `0x2F10` (IDA `sub_2F90`):

```text
VA 0x2F98: ldr  w1, [x19, #0x44]   ; storage->cid.manfid
VA 0x2F9C: cmp  w1, #3             ; SanDisk MID
VA 0x2FA0: b.eq 0x325C             ; special branch, SDR104 fallback path
```

When timing 15 (DDR200) is requested:

- MID `3` goes to the special branch, selecting SDR104/SDR82/SDR50/SDR25/SDR12 according to capabilities.
- MID `0xAD` does not match and continues on the normal DDR200 path.

Other relevant facts in the 4R image:

- Boot retry wrapper (VA `0x17C0`) initially selects state 5 (DDR200) and only decrements on init failure.
- Clock table at VA `0x7250`:
  - timing 11 (SDR104) -> request 200000 kHz -> actual 199680 kHz
  - timing 12 (SDR82) -> request 164000 kHz -> actual 163200 kHz
  - timing 15 (DDR200) -> request 200000 kHz -> actual 199680 kHz
  - no 212 MHz / SDR106 entry; unsupported requests fall back to 24728 kHz.
- The 4R KIPM has no upstream-style high-level suspend orchestration, so the patch hooks its existing close/open/UHS init functions.

## 3. Key functions and structure offsets

### 3.1 Global pointers / flags

| Address or offset | Meaning |
|---|---|
| `[0x33020]` | SD storage pointer |
| `[0x33098]` | SD host pointer |
| `[0x6C688]` getter | Native SD accessor getter |
| `storage+0x00` | Host pointer |
| `storage+0x44` | CID manufacturer ID |
| `storage+0x82` | Current bus speed (u16): `200`, `104`, `12`, etc. |
| `storage+0xA8` | DDR200 active bookkeeping flag |
| `host+0x14` | Host clock/tuning mode controlled by `0x54B0(host, mode)` |
| `host+0x5C` | DDR200 periodic-retune-needed flag |
| `host+0x68` | Timestamp of the last DDR200 tuning |
| `host+0x78` | Host reset/pending state flag |
| `0x452A0` | Native SD opened flag |
| `0x452A4` | Patch-private suspend/restore flag |
| `0x6C698` | Shutdown/suspend callback flag set by the 4R close path |

### 3.2 Relevant routines

| VA | Role |
|---|---|
| `0x1E80` | Transfer retry wrapper; checks periodic retune via `0x4B90` |
| `0x1C80` | Wait-until-card-ready helper |
| `0x2CB0` | CMD6 status/read path |
| `0x2D40` | Generic CMD6 helper |
| `0x2DF0` | Access-mode CMD6 helper |
| `0x2EA0` | Stock shutdown/verify DDR200 retune path |
| `0x2F10` | Full UHS init: `(storage, requested_timing, status_buffer)` |
| `0x4B70` | Clock/tap helper called in DDR200 init |
| `0x4B90` | Checks `host+0x5C != 0` and `(cntpct - host+0x68) > 999` |
| `0x4DC0` | Host clock powersave/reset helper used from clock setup and close/open paths |
| `0x50C0` | Host timing/clock setup |
| `0x54B0` | Host clock/tuning mode setter (`host+0x14 = mode`) |
| `0x58C0` | DDR200 periodic retune: saves `host+0x14`, sets `0x54B0(host,0)`, runs `0x5620(host,0x13)`, restores |
| `0x5930` | Timing tuning dispatcher |
| `0x8DA0` | Close-path helper reached from `controller_close` |
| `0x8EE0` | `controller_open`; mmc_id=1 special path, native open at `0x8F6C`, result `mov x20,x0` at `0x8F70` |
| `0x8F74` | Compare `x20` (native open result) after the open hook |
| `0x9020` | `controller_close`; mmc_id=0 special path; cache flush `0x9F40` at `0x9074`; `0x4AA0(0)` at `0x907C` |
| `0x9F40` | SD cache flush |

## 4. Patch layout

### 4.1 Hooks

| VA | Original instruction/area | New target | Encoding |
|---|---|---|---|
| `0x8B74` | `0x8960` shutdown path calls `0x2EA0` here | ENSURE `0x26680` | `c3760014` |
| `0x8E04` | calls `0x4DC0` during close/open helper path | SKIP_RESET `0x26800` | `7f760014` |
| `0x8F70` | `mov x20,x0` after native open | OPEN `0x26900` | `64760014` |
| `0x9078` | `mov w0,#0` before `0x4AA0` in close path | CLOSE `0x26600` | `62750014` |

MID compare bytes at VA `0x2F98` remain unchanged: `614640b93f0c0071e015005480087036`.

### 4.2 Code caves

| VA | Name | Size | Last address | Purpose |
|---|---|---|---|---|
| `0x26140` | CMD6 | 164 | `0x261E4` | Raw CMD6 send/status helper modeled after 4R's command path |
| `0x26240` | SET_SDR | 360 | `0x263A8` | Clear `host+0x5C`; switch to SDR104; fallback SDR12; update busspeed |
| `0x263C0` | RESTORE | 448 | `0x26580` | Helper restore routine; not called by the OPEN entry |
| `0x26600` | CLOSE | 120 | `0x26678` | Post-flush close hook: switch SDR if still DDR200, manage suspend flag, run `0x4AA0(0)` |
| `0x26680` | ENSURE | 184 | `0x26738` | Suspend-prepare hook replacing stock `0x2EA0` call site; switches SDR when at DDR200 |
| `0x26800` | SKIP_RESET | 36 | `0x26824` | Skip `0x4DC0` when busspeed != 200 |
| `0x26900` | OPEN | 148 | `0x26994` | Wake hook: restore DDR200 using original `0x2F10` |

### 4.3 Hook semantics

#### ENSURE at `0x8B74`

```text
if storage->busspeed == 200:
    host = storage->host
    0x50C0(host, 15)
    if SET_SDR(storage) succeeds:
        0x452A4 = 1
    else:
        0x50C0(host, 15)
        0x58C0(host)
        0x54B0(host, 1)
        storage+0xA8 = 1
        0x452A4 = 0
else if storage->busspeed in {104, 12}:
    0x452A4 = 1
return 1
```

Returning 1 makes the stock shutdown path treat the pre-sleep check as successful, so the original `0x2EA0` retune is skipped.

#### SET_SDR

- Clears `host+0x5C`.
- Waits for card ready, then sends CMD6 SET `0x80FFFF03` (access mode SDR104).
- If status byte is 3: sets timing 11, runs `0x5930(host,11,0x13)`, waits ready, stores busspeed `104`.
- Otherwise performs the SDR12/SDR104 fallback sequence, setting timing 8/11 and busspeed `12` or `104`.
- Does **not** call `0x54B0(host,0)` in the sleep-side path, keeping `host+0x14` in its normal mode during cache flush and wake preparation.

#### CLOSE at `0x9078`

- Runs after `0x8DA0` and `0x9F40` cache flush.
- If `storage->busspeed == 200`, calls `SET_SDR`; on success sets `0x452A4=1`.
- If busspeed is 104/12, sets `0x452A4=1`.
- Runs `0x4AA0(0)` and branches to `0x9080`.

#### OPEN at `0x8F70`

The hook replaces `mov x20,x0`; it starts with `mov w20,w0` so the native open result remains in `x20` for `0x8F74`.

```text
w20 = w0                         ; preserve native open result
if w20 != 0: skip
if flag 0x452A4 == 0: skip
storage = [0x33020]; if null skip
if storage->busspeed == 200: clear flag; skip
host = storage->host
host+0x5C = 0
0x54B0(host, 0)
result = 0x2F10(storage, 15, stack scratch)   ; original full UHS/DDR200 init
0x54B0(host, 1)                              ; always restore host clock mode
if result != 0:
    storage+0xA8 = 1
clear flag 0x452A4
jump to 0x8F74 with x20 = native open result
```

#### SKIP_RESET at `0x8E04`

```text
storage = [0x33020]
if storage is not null and storage->busspeed != 200:
    skip 0x4DC0, return to 0x8E08
else:
    call 0x4DC0, return to 0x8E08
```

## 5. Verification

Static verification:

- File size remains `1,073,280` bytes.
- KIPM capabilities header `0..0x80` is byte-identical to the original.
- Differences are confined to four hook blocks (VA `0x8B70..0x8B7F`, `0x8E00..0x8E0F`, `0x8F70..0x8F7F`, `0x9070..0x907F`) and the cave range around `0x26140..0x26994`.
- MID compare window at VA `0x2F98` is unchanged.
- Hook words: `0x8B74 c3760014`, `0x8E04 7f760014`, `0x8F70 64760014`, `0x9078 62750014`.
- Both scripts reproduce SHA-256 `4c02e68b90fc494e795c364d319f335e3c9e82b45ef3c63b294e0416e305f5e1`.

Console verification:

1. Boot with the patched KIPM and the stable 4IFIR baseline configuration.
2. Wait 30–60 seconds on the home screen.
3. Sleep for 10–20 seconds.
4. Wake the console; display and input return normally, with no fatal report or black screen.

## 6. Scope caveats

- The build script checks the input SHA-256 by default; different 4R builds must be re-analyzed.
- The patch keys only on MID `0xAD`, so it applies to all Longsys/Lexar MID `0xAD` cards, not solely LX256.
- Tested on one console, one card, and one 4IFIR 4R build; wider validation is recommended.
- The patch is intentionally minimal and does not implement upstream's full suspend/wake state machine or eye-history retention.
- 4IFIR overclock settings are independent of this SD timing patch; use the baseline configuration when reproducing sleep/wake tests.
