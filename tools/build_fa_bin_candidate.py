#!/usr/bin/env python3
"""Build a conservative experimental En.bin with only verified string replacements."""
from pathlib import Path
import gzip, json, re, hashlib, collections

def read_bytes_table(path):
    raw = gzip.decompress(Path(path).read_bytes())
    rows = {}
    for line_no, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        if not line or "=" not in line:
            continue
        key, value = line.split("=", 1)
        rows[key] = value
    return rows

def parse_tokens(raw):
    if len(raw) < 4:
        raise ValueError("Binary payload is shorter than its 4-byte header")
    header = raw[:4]
    pos = 4
    tokens = []
    while pos < len(raw):
        n = raw[pos]
        pos += 1
        if pos + n > len(raw):
            raise ValueError(f"Truncated token at offset {pos-1}: length={n}")
        tokens.append(raw[pos:pos+n])
        pos += n
    if pos != len(raw):
        raise ValueError("Parser did not consume the full payload")
    return header, tokens

def serialize(header, tokens):
    out = bytearray(header)
    for token in tokens:
        if len(token) > 255:
            raise ValueError(f"Token exceeds one-byte length: {len(token)}")
        out.append(len(token))
        out.extend(token)
    return bytes(out)

def placeholders(s):
    return sorted(re.findall(r"\{\d+\}|%[sdif]|\\n|\n", s))

def main():
    source = read_bytes_table("en.bytes")
    translations = json.loads(Path("translations/fa.json").read_text(encoding="utf-8"))
    packed = gzip.decompress(Path("en.bin").read_bytes())
    header, tokens = parse_tokens(packed)
    if len(tokens) != 80614:
        raise ValueError(f"Unexpected token count: {len(tokens)}")
    updated = list(tokens)
    counts = collections.Counter()
    changed = []
    for i in range(0, len(tokens)-1, 2):
        key_bytes, value_bytes = tokens[i], tokens[i+1]
        if not key_bytes.isdigit():
            counts["not_numeric_key_slot"] += 1
            continue
        key = key_bytes.decode("ascii")
        if key not in source or key not in translations:
            counts["missing_source_or_translation"] += 1
            continue
        try:
            original = value_bytes.decode("utf-8")
        except UnicodeDecodeError:
            counts["invalid_utf8_original"] += 1
            continue
        if original != source[key]:
            counts["source_value_not_exact_match"] += 1
            continue
        translated = str(translations[key])
        encoded = translated.encode("utf-8")
        if len(encoded) > 255:
            counts["translation_over_255_bytes"] += 1
            continue
        if "\x00" in translated:
            counts["nul_character"] += 1
            continue
        if placeholders(original) != placeholders(translated):
            counts["placeholder_mismatch"] += 1
            continue
        if encoded == value_bytes:
            counts["already_same_text"] += 1
            continue
        updated[i+1] = encoded
        changed.append(key)
        counts["replaced"] += 1

    candidate_raw = serialize(header, updated)
    candidate_gzip = gzip.compress(candidate_raw, mtime=0)
    Path("En.bin.candidate").write_bytes(candidate_gzip)

    # Round-trip and preservation checks.
    check_raw = gzip.decompress(Path("En.bin.candidate").read_bytes())
    check_header, check_tokens = parse_tokens(check_raw)
    if check_header != header or len(check_tokens) != len(tokens):
        raise ValueError("Round-trip structure check failed")
    changed_slots = [i for i,(a,b) in enumerate(zip(tokens, check_tokens)) if a != b]
    expected_slots = [i+1 for i in range(0, len(tokens)-1, 2) if tokens[i].isdigit() and tokens[i+1] != check_tokens[i+1]]
    if changed_slots != expected_slots:
        raise ValueError("Unexpected token slots changed")
    if any(i % 2 == 0 for i in changed_slots):
        raise ValueError("A key token was modified")

    report = [
        "Conservative En.bin candidate report",
        f"original_sha256={hashlib.sha256(Path('en.bin').read_bytes()).hexdigest()}",
        f"candidate_sha256={hashlib.sha256(candidate_gzip).hexdigest()}",
        f"original_compressed_bytes={Path('en.bin').stat().st_size}",
        f"candidate_compressed_bytes={len(candidate_gzip)}",
        f"header_hex={header.hex()}",
        f"token_count={len(tokens)}",
        f"changed_value_tokens={len(changed_slots)}",
        f"changed_key_tokens=0",
        f"all_other_tokens_preserved={len(changed_slots) == counts['replaced']}",
        f"sample_changed_ids={changed[:30]}",
    ]
    report.extend(f"{k}={v}" for k,v in sorted(counts.items()))
    Path("candidate-report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))

if __name__ == "__main__":
    main()
