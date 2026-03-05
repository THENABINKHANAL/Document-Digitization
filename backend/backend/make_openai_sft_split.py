#!/usr/bin/env python3
"""
make_openai_sft_split.py

Takes the dataset produced by extract_llm_train_data.py (JSONL lines with):
  { "before": "...", "user_edit": "...", "after": "...", "section_id": "...", "id": "..." }

and converts to OpenAI SFT chat JSONL with the exact interaction you want:

  system
  user: (image + OCR text)   -> we use "before" as OCR text
  user: user edited text     -> "user_edit"
  assistant: final output    -> "after"

Then splits into 80% train / 20% validation.

Outputs:
  openai_train.jsonl
  openai_valid.jsonl

Usage (vision with embedded images as data URLs):
  python make_openai_sft_split.py ^
    --in_dataset dataset_llm_train/dataset.jsonl ^
    --images_dir ../media/sections ^
    --mode vision_data_url ^
    --out_train openai_train.jsonl ^
    --out_valid openai_valid.jsonl

If you don't want images:
  --mode text

If your images are hosted:
  --mode vision_public_url --image_url_template "https://host/{section_id}.png"
"""

import os
import json
import base64
import mimetypes
import argparse
import random


def file_to_data_url(path: str) -> str:
    mime, _ = mimetypes.guess_type(path)
    if mime is None:
        mime = "image/png"
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def build_messages(
    ex: dict,
    system_prompt: str,
    mode: str,
    images_dir: str,
    image_url_template: str,
):
    """
    ex fields:
      - before (OCR text)
      - user_edit (user edited text)
      - after (final corrected output)
      - section_id (for image filename)
    """
    before = ex.get("before", "") or ""
    user_edit = ex.get("user_edit", "") or ""
    after = ex.get("after", "") or ""
    section_id = str(ex.get("section_id", "") or "")

    if not before or not user_edit or not after:
        return None

    messages = [{"role": "system", "content": system_prompt}]

    # 1) User provides OCR text (+ image optionally)
    user_ocr_msg = (
        "Here is a document image (if provided) and its OCR-extracted text.\n\n"
        "OCR TEXT:\n"
        f"{before}"
    )

    if mode == "text":
        messages.append({"role": "user", "content": user_ocr_msg})
    else:
        if mode == "vision_public_url":
            if not image_url_template:
                raise ValueError("--image_url_template is required for vision_public_url")
            url = image_url_template.format(section_id=section_id)
        else:
            # vision_data_url
            img_path = os.path.join(images_dir, f"{section_id}.png")
            if not os.path.exists(img_path):
                return None
            url = file_to_data_url(img_path)

        messages.append({"role": "user", "content": user_ocr_msg})
        messages.append(
            {
                "role": "user",
                "content": [{"type": "image_url", "image_url": {"url": url}}],
            }
        )

    # 2) User provides their edited text (implicit instruction)
    messages.append(
        {
            "role": "user",
            "content": (
                "I edited/corrected part of the OCR text. Here is my edited version:\n\n"
                f"{user_edit}"
            ),
        }
    )

    # 3) Assistant returns final output text
    messages.append({"role": "assistant", "content": after})

    return {"messages": messages}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in_dataset", default="dataset_llm_train/dataset.jsonl")
    ap.add_argument("--out_train", default="openai_train.jsonl")
    ap.add_argument("--out_valid", default="openai_valid.jsonl")
    ap.add_argument("--split", type=float, default=0.8)
    ap.add_argument("--seed", type=int, default=42)

    ap.add_argument("--mode", choices=["text", "vision_data_url", "vision_public_url"], default="vision_data_url")
    ap.add_argument("--images_dir", default="", help="Folder containing <section_id>.png (required for vision_data_url)")
    ap.add_argument("--image_url_template", default="", help='e.g. "https://host/{section_id}.png"')

    ap.add_argument(
        "--system",
        default=(
            "You are a document editing assistant. "
            "Given (1) OCR text and an optional document image, and (2) a user-provided edited version, "
            "infer the user's correction pattern and produce the final updated text. "
            "Return ONLY the final text."
        ),
    )
    args = ap.parse_args()

    if args.mode == "vision_data_url" and not args.images_dir:
        raise ValueError("--images_dir is required for vision_data_url")

    converted = []
    skipped = 0

    with open(args.in_dataset, "r", encoding="utf-8") as fin:
        for line in fin:
            line = line.strip()
            if not line:
                continue
            ex = json.loads(line)

            item = build_messages(
                ex=ex,
                system_prompt=args.system,
                mode=args.mode,
                images_dir=args.images_dir,
                image_url_template=args.image_url_template,
            )
            if item is None:
                skipped += 1
                continue
            converted.append(item)

    if not converted:
        raise RuntimeError("No examples converted. Check dataset fields and image availability.")

    rng = random.Random(args.seed)
    rng.shuffle(converted)

    n_total = len(converted)
    n_train = int(n_total * args.split)
    train = converted[:n_train]
    valid = converted[n_train:]

    with open(args.out_train, "w", encoding="utf-8") as ftr:
        for item in train:
            ftr.write(json.dumps(item, ensure_ascii=False) + "\n")

    with open(args.out_valid, "w", encoding="utf-8") as fva:
        for item in valid:
            fva.write(json.dumps(item, ensure_ascii=False) + "\n")

    print(f"Total converted: {n_total}")
    print(f"Train: {len(train)} ({args.split*100:.1f}%) -> {args.out_train}")
    print(f"Valid: {len(valid)} ({(1-args.split)*100:.1f}%) -> {args.out_valid}")
    print(f"Skipped: {skipped} (missing fields or missing image in vision mode)")


if __name__ == "__main__":
    main()