#!/usr/bin/env python3
"""Build a Persian fallback localization from the game's en.bytes gzip file.

Untranslated entries intentionally fall back to English. Preserve all IDs,
format placeholders and markup in translated values.
"""
import argparse, gzip, json, re
from pathlib import Path

def read_source(path):
    raw = Path(path).read_bytes()
    try:
        raw = gzip.decompress(raw)
    except OSError:
        pass
    rows = {}
    for line_no, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        if not line:
            continue
        if "=" not in line:
            raise ValueError(f"Malformed line {line_no}: missing '='")
        key, value = line.split("=", 1)
        if key in rows:
            raise ValueError(f"Duplicate key: {key}")
        rows[key] = value
    return rows

def main():
    p = argparse.ArgumentParser()
    p.add_argument("source")
    p.add_argument("translations")
    p.add_argument("output")
    a = p.parse_args()
    source = read_source(a.source)
    translations = json.loads(Path(a.translations).read_text(encoding="utf-8"))
    unknown = sorted(set(translations) - set(source))
    if unknown:
        raise SystemExit("Unknown IDs: " + ", ".join(unknown[:20]))
    token_re = re.compile(r"\{\d+\}|%[sdif]|\\\\n")
    lines = []
    for key, english in source.items():
        value = translations.get(key, english)
        if sorted(token_re.findall(value)) != sorted(token_re.findall(english)):
            raise SystemExit(f"Placeholder mismatch for ID {key}")
        lines.append(f"{key}={value}")
    payload = ("\ufeff" + "\n".join(lines) + "\n").encode("utf-8")
    Path(a.output).write_bytes(gzip.compress(payload, mtime=0))
    print(f"Built {a.output}: {len(source)} entries; {len(translations)} translated; {len(source)-len(translations)} English fallbacks")

if __name__ == "__main__":
    main()
