#!/usr/bin/env python3
"""Apply the reviewed byte ranges to an original 4IFIR 4R emummc.kipm.

The full firmware is intentionally not redistributed. Supply the matching
original emummc.kipm (SHA-256 shown in patches/v8_patch.json).
"""
import argparse, hashlib, json
from pathlib import Path

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--manifest", default=str(Path(__file__).resolve().parent.parent / "patches" / "patch.json"))
    args = ap.parse_args()
    m = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    data = bytearray(Path(args.input).read_bytes())
    actual = hashlib.sha256(data).hexdigest()
    if actual != m["base_sha256"]:
        raise SystemExit(f"base SHA-256 mismatch: {actual} != {m['base_sha256']}")
    for r in m["ranges"]:
        start = int(r["file_offset_start"], 16)
        end = int(r["file_offset_end_exclusive"], 16)
        old = bytes.fromhex(r["original_hex"])
        if data[start:end] != old:
            raise SystemExit(f"byte mismatch at file offset {start:#x}")
        data[start:end] = bytes.fromhex(r["patched_hex"])
    out_hash = hashlib.sha256(data).hexdigest()
    if out_hash != m["result_sha256"]:
        raise SystemExit(f"result SHA-256 mismatch: {out_hash} != {m['result_sha256']}")
    Path(args.output).write_bytes(data)
    print(f"wrote {args.output} ({len(data)} bytes), sha256={out_hash}")

if __name__ == "__main__":
    main()
