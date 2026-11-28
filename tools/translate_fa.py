#!/usr/bin/env python3
"""Incrementally translate Last War en.bytes strings to Persian via Google Translate's public web endpoint.

This is an unofficial endpoint, so output must be reviewed before being treated as final.
The script preserves localization IDs, placeholders, markup tags and escaped newlines.
"""
import argparse
import concurrent.futures
import gzip
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

SOURCE = Path("en.bytes")
TARGET = Path("translations/fa.json")
WORKERS = 2
LOCK = threading.Lock()
PLACEHOLDER_RE = re.compile(r"\{\d+\}|%[sdif]|\\\\n|<[^>]+>")
SKIP_RE = re.compile(r"^[\s\d\W_]+$", re.UNICODE)

def read_source():
    raw = SOURCE.read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    rows = {}
    for line in raw.decode("utf-8-sig").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            rows[key] = value
    return rows

def load_translations():
    if TARGET.exists():
        return json.loads(TARGET.read_text(encoding="utf-8"))
    return {}

def translate_one(value):
    if not value.strip() or value.strip() == "N/A" or SKIP_RE.fullmatch(value):
        return value

    protected = []
    def protect(match):
        token = "ZXQKEEP" + str(len(protected)) + "QXZ"
        protected.append((token, match.group(0)))
        return token

    prepared = PLACEHOLDER_RE.sub(protect, value)
    params = urllib.parse.urlencode({
        "client": "gtx", "sl": "en", "tl": "fa", "dt": "t", "q": prepared
    })
    url = "https://translate.googleapis.com/translate_a/single?" + params
    last_error = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (compatible; LastWarLocalization/1.0)"
            })
            with urllib.request.urlopen(req, timeout=12) as response:
                data = json.loads(response.read().decode("utf-8"))
            result = "".join(part[0] for part in data[0] if part and part[0])
            for token, original in protected:
                if token not in result:
                    raise ValueError("translation endpoint altered a protected token")
                result = result.replace(token, original)
            return result
        except Exception as exc:
            last_error = exc
            time.sleep(min(2 ** attempt, 6))
    raise RuntimeError(f"Translation failed after retries: {last_error}")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--count", action="store_true")
    args = parser.parse_args()

    source = read_source()
    translations = load_translations()
    pending_by_value = {}
    for key, value in source.items():
        if key not in translations and value not in pending_by_value:
            pending_by_value[value] = []
        if key not in translations:
            pending_by_value[value].append(key)

    pending = list(pending_by_value.items())
    if args.count:
        print(len(pending))
        return
    batch = pending[:args.limit]
    if not batch:
        print("NO_PENDING_TRANSLATIONS")
        return

    completed = {}
    errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(translate_one, value): value for value, _ in batch}
        for future in concurrent.futures.as_completed(futures):
            value = futures[future]
            try:
                completed[value] = future.result()
            except Exception as exc:
                errors.append((value, str(exc)))
            if (len(completed) + len(errors)) % 10 == 0:
                print(f"Progress: {len(completed)} translated, {len(errors)} failed, {len(batch)} total in this batch", flush=True)

    for value, keys in batch:
        if value in completed:
            for key in keys:
                translations[key] = completed[value]

    TARGET.parent.mkdir(parents=True, exist_ok=True)
    temp = TARGET.with_suffix(".json.tmp")
    temp.write_text(json.dumps(translations, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(TARGET)
    print(f"BATCH_DONE translated={len(completed)} failed={len(errors)} remaining={len(pending)-len(batch)}")
    if errors:
        for value, error in errors[:10]:
            print("FAILED:", repr(value[:100]), error)
        # Keep successful translations committed; next batch retries failed values.
        raise SystemExit(1)

if __name__ == "__main__":
    main()
