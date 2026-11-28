#!/usr/bin/env python3
"""Checkpointed English-to-Persian localization with Meta NLLB-200 (CPU)."""
import argparse
import gzip
import json
import re
import time
from pathlib import Path

SOURCE = Path("en.bytes")
TARGET = Path("translations/fa.json")
MODEL_ID = "facebook/nllb-200-distilled-600M"
SOURCE_LANG = "eng_Latn"
TARGET_LANG = "pes_Arab"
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
    temp.write_text(json.dumps(translations, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temp.replace(TARGET)


def load_model():
    import torch
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

    torch.set_num_threads(2)
    print(f"Loading {MODEL_ID} on CPU; the first run downloads about 2.5 GB.", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, src_lang=SOURCE_LANG)
    model = AutoModelForSeq2SeqLM.from_pretrained(MODEL_ID, low_cpu_mem_usage=True)
    model.eval()
    target_id = tokenizer.convert_tokens_to_ids(TARGET_LANG)
    if target_id == tokenizer.unk_token_id:
        raise RuntimeError(f"Target language token {TARGET_LANG} is not in tokenizer vocabulary.")
    return torch, tokenizer, model, target_id


def split_preserving_markup(value):
    parts = []
    cursor = 0
    for match in PROTECTED_RE.finditer(value):
        parts.append((value[cursor:match.start()], False))
        parts.append((match.group(0), True))
        cursor = match.end()
    parts.append((value[cursor:], False))
    return parts


def translate_batch(values, runtime, batch_size):
    torch, tokenizer, model, target_id = runtime
    layouts = []
    segments = []
    for value in values:
        if not value.strip() or value.strip() == "N/A" or SKIP_RE.fullmatch(value):
            layouts.append([("literal", value)])
            continue
        layout = []
        for segment, protected in split_preserving_markup(value):
            if protected or not segment.strip():
                layout.append(("literal", segment))
            else:
                left = segment[:len(segment) - len(segment.lstrip())]
                right = segment[len(segment.rstrip()):]
                core = segment.strip()
                slot = len(segments)
                segments.append((core, left, right))
                layout.append(("translated", slot))
        layouts.append(layout)

    translated_segments = [""] * len(segments)
    for offset in range(0, len(segments), batch_size):
        chunk = segments[offset:offset + batch_size]
        texts = [item[0] for item in chunk]
        encoded = tokenizer(texts, return_tensors="pt", padding=True, truncation=True, max_length=512)
        with torch.inference_mode():
            generated = model.generate(
                **encoded,
                forced_bos_token_id=target_id,
                max_new_tokens=128,
                num_beams=1,
                do_sample=False,
            )
        decoded = tokenizer.batch_decode(generated, skip_special_tokens=True)
        for local_index, result in enumerate(decoded):
            _, left, right = chunk[local_index]
            translated_segments[offset + local_index] = left + result.strip() + right

    output = []
    for layout in layouts:
        output.append("".join(
            item[1] if item[0] == "literal" else translated_segments[item[1]]
            for item in layout
        ))
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=50000)
    parser.add_argument("--checkpoint", type=int, default=100)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--max-seconds", type=int, default=18000)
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
    runtime = load_model()
    completed = 0
    failed = 0
    started = time.time()

    for offset in range(0, min(len(pending), args.limit), args.checkpoint):
        if time.time() - started >= args.max_seconds:
            print("TIME_BUDGET_REACHED; saving checkpoint and stopping cleanly.", flush=True)
            break
        batch = pending[offset:min(offset + args.checkpoint, args.limit)]
        values = [item[0] for item in batch]
        try:
            results = translate_batch(values, runtime, args.batch_size)
            for (_, keys), translated in zip(batch, results):
                for key in keys:
                    translations[key] = translated
                completed += 1
        except Exception as exc:
            failed += len(batch)
            print(f"BATCH_FAILED offset={offset}: {type(exc).__name__}: {exc}", flush=True)

        save_translations(translations)
        elapsed = int(time.time() - started)
        remaining = sum(1 for key in source if key not in translations)
        print(
            f"CHECKPOINT processed={min(offset + len(batch), len(pending))} "
            f"translated={completed} failed={failed} remaining_ids={remaining} "
            f"elapsed_seconds={elapsed}",
            flush=True,
        )

    remaining = sum(1 for key in source if key not in translations)
    print(f"BATCH_DONE translated={completed} failed={failed} remaining_ids={remaining} total_ids={len(source)}", flush=True)


if __name__ == "__main__":
    main()
