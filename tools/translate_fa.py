#!/usr/bin/env python3
"""Offline, checkpointed English-to-Persian localization using Argos Translate."""
import argparse
import gzip
import json
import re
import sys
import time
from pathlib import Path

SOURCE = Path("en.bytes")
TARGET = Path("translations/fa.json")
MODEL_FROM = "en"
MODEL_TO = "fa"
PROTECTED_RE = re.compile(r"\{[^{}]+\}|%[sdif]|\\\\n|<[^>]+>")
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


def save_translations(translations):
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    temp = TARGET.with_suffix(".json.tmp")
    temp.write_text(
        json.dumps(translations, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    temp.replace(TARGET)


def load_argos_translation():
    import argostranslate.package
    import argostranslate.translate

    installed = argostranslate.translate.get_translation_from_codes(MODEL_FROM, MODEL_TO)
    if installed is None:
        print("Downloading the official Argos English-Persian offline package...", flush=True)
        packages = argostranslate.package.get_available_packages()
        matches = [
            package for package in packages
            if package.from_code == MODEL_FROM and package.to_code == MODEL_TO
        ]
        if not matches:
            raise RuntimeError("Argos package index has no en->fa translation model.")
        package = sorted(matches, key=lambda p: p.package_version, reverse=True)[0]
        package_path = package.download()
        argostranslate.package.install_from_path(package_path)
        installed = argostranslate.translate.get_translation_from_codes(MODEL_FROM, MODEL_TO)
    if installed is None:
        raise RuntimeError("Argos en->fa model installation failed.")
    return installed


def translate_one(translation, value):
    if not value.strip() or value.strip() == "N/A" or SKIP_RE.fullmatch(value):
        return value

    # Translate only the human-readable text between tags/placeholders.
    # This keeps game markup and formatting tokens byte-for-byte intact.
    pieces = []
    cursor = 0
    for match in PROTECTED_RE.finditer(value):
        segment = value[cursor:match.start()]
        pieces.append(translation.translate(segment) if segment.strip() else segment)
        pieces.append(match.group(0))
        cursor = match.end()
    tail = value[cursor:]
    pieces.append(translation.translate(tail) if tail.strip() else tail)
    return "".join(pieces)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=50000)
    parser.add_argument("--checkpoint", type=int, default=250)
    parser.add_argument("--max-seconds", type=int, default=18000, help="Stop cleanly before the Actions job timeout.")
    parser.add_argument("--count", action="store_true")
    args = parser.parse_args()

    source = read_source()
    translations = load_translations()
    pending_by_value = {}
    for key, value in source.items():
        if key not in translations:
            pending_by_value.setdefault(value, []).append(key)

    pending = list(pending_by_value.items())
    if args.count:
        print(len(pending))
        return
    if not pending:
        print("NO_PENDING_TRANSLATIONS")
        return

    print(f"Pending unique strings: {len(pending)}", flush=True)
    translation = load_argos_translation()
    completed = 0
    failed = 0
    started = time.time()

    for index, (value, keys) in enumerate(pending[:args.limit], 1):
        if time.time() - started >= args.max_seconds:
            print("TIME_BUDGET_REACHED; saving checkpoint and stopping cleanly.", flush=True)
            break
        try:
            translated = translate_one(translation, value)
            for key in keys:
                translations[key] = translated
            completed += 1
        except Exception as exc:
            failed += 1
            if failed <= 20:
                print(f"FAILED [{index}]: {value[:100]!r}: {exc}", flush=True)

        if index % args.checkpoint == 0:
            save_translations(translations)
            elapsed = int(time.time() - started)
            print(
                f"CHECKPOINT processed={index} translated={completed} failed={failed} "
                f"remaining={len(pending)-index} elapsed_seconds={elapsed}",
                flush=True,
            )

    save_translations(translations)
    remaining = sum(1 for key in source if key not in translations)
    print(
        f"BATCH_DONE translated={completed} failed={failed} "
        f"remaining_ids={remaining} total_ids={len(source)}",
        flush=True,
    )
    if failed:
        print("Some strings were left untranslated and can be retried in the next run.", flush=True)


if __name__ == "__main__":
    main()
