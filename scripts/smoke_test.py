"""Exercise only the bundled synthetic cases. Live mode may incur AWS charges."""

import argparse
import json
import time
from pathlib import Path

from cloud_doc.config import MIME_EXT, TERMINAL

ROOT = Path(__file__).resolve().parents[1]


def run(client, path, data, mime, output):
    started = time.monotonic()
    created = client.create(path.name, mime, data)
    client.upload(created["upload"], path.name, mime, data)
    while time.monotonic() - started < 120:
        saved = client.get(created["job_id"])
        if saved["status"] in TERMINAL | {"UPLOAD_EXPIRED"}:
            break
        time.sleep(2.5)
    else:
        saved = client.get(created["job_id"])
    saved["elapsed_seconds"] = round(time.monotonic() - started, 3)
    output.mkdir(parents=True, exist_ok=True)
    (output / (path.stem + ".json")).write_text(json.dumps(saved, indent=2), encoding="utf8")
    print(path.stem, saved["job_id"], saved["status"])
    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--case", choices=["pdf", "image", "invalid"], default="pdf")
    parser.add_argument("--count", type=int, choices=range(1, 11), default=1)
    parser.add_argument("--output", type=Path, default=ROOT / "measurements")
    args = parser.parse_args()
    paths = sorted((ROOT / "fixtures" / "invoices").glob("*"))
    paths = [p for p in paths if (p.suffix == ".pdf") == (args.case != "image")][: args.count]
    print("Live" if args.live else "Dry run", [p.name for p in paths], args.case)
    if not args.live:
        return
    from ui.client import ApiClient

    client = ApiClient()
    for path in paths:
        mime = next(k for k, v in MIME_EXT.items() if "." + v == path.suffix)
        data = path.read_bytes() if args.case != "invalid" else b"damaged synthetic PDF"
        destination = args.output if args.case != "invalid" else args.output / "invalid"
        saved = run(client, path, data, mime, destination)
        if args.case == "invalid":
            ok = saved.get("error", {}).get("code") == "INVALID_FILE"
        else:
            ok = saved["status"] == "COMPLETED"
        if not ok:
            raise SystemExit("Unexpected job outcome. Inspect the saved measurement.")


if __name__ == "__main__":
    main()
