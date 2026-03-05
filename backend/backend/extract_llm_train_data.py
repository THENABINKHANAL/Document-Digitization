#!/usr/bin/env python3
"""
extract_llm_train_data.py

Extract ONLY the triples you care about, for ONLY successful items, and ONLY when:
    S2_before.content != S.content

Triple definition (direct update):
    before     = S2_before.content     (is_generated=False, latest < S.date_modified)
    user_edit  = S.content             (is_generated=True)
    after      = S2.content            (is_generated=False, earliest >= S.date_modified)

Output:
    dataset_llm_train/dataset.jsonl   (one JSON object per line)

Each JSON object includes:
    {
      "id": <generated S id>,
      "section_id": <section id>,
      "before": "...",
      "user_edit": "...",
      "after": "..."
    }

Usage:
  python extract_llm_train_data.py --meta thesis_data_all.json --out_dir dataset_llm_train

Notes:
- Uses mongoengine (same as your code).
- Robust to ObjectId serialization (stored as strings).
"""

import os
import json
import argparse
from dotenv import load_dotenv
from mongoengine import connect
from dateutil import parser as date_parser  # not required, but kept if you need later
from models import SectionData


def load_successful_ids(meta_path: str) -> set:
    """
    meta file shape:
      { "saved_data": [ { "<id>": { "value": 3, ... } }, ... ] }
    Returns set of ids (strings) where value == 3.
    """
    with open(meta_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    successful = set()
    for entry in data.get("saved_data", []):
        for sid, meta in entry.items():
            try:
                if int(meta.get("value", 0)) == 3:
                    successful.add(str(sid))
            except Exception:
                pass
    return successful


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta", required=True, help="thesis_data_all.json containing scores (value==3 is successful)")
    ap.add_argument("--out_dir", default="dataset_llm_train", help="Output folder")
    ap.add_argument("--out_file", default="dataset.jsonl", help="Output filename inside out_dir")
    ap.add_argument(
        "--mongo_uri",
        default=None,
        help="Mongo URI (overrides env MONGODB_URI). Example: mongodb://localhost:51314/digital_forestry_document_digitizer",
    )
    ap.add_argument("--data_type", type=int, default=2)
    args = ap.parse_args()

    load_dotenv()
    mongo_uri = args.mongo_uri or os.getenv(
        "MONGODB_URI",
        "mongodb://localhost:27017/digital_forestry_document_digitizer",
    )

    print(f"→ Connecting to MongoDB at {mongo_uri}")
    connect(host=mongo_uri)

    successful_ids = load_successful_ids(args.meta)
    print(f"→ Loaded {len(successful_ids)} successful ids from {args.meta}")

    # Generated entries (S)
    all_s = SectionData.objects(
        is_generated=True,
        data_type=args.data_type,
    ).order_by("section", "date_modified")

    print(f"→ Scanning {all_s.count()} generated SectionData entries…")

    os.makedirs(args.out_dir, exist_ok=True)
    out_path = os.path.join(args.out_dir, args.out_file)

    scanned = 0
    kept = 0
    skipped_not_success = 0
    skipped_missing_pair = 0
    skipped_no_change = 0

    with open(out_path, "w", encoding="utf-8") as fout:
        for S in all_s:
            scanned += 1
            S_id = str(S.id)

            # only successful
            if S_id not in successful_ids:
                skipped_not_success += 1
                continue

            # Find after (S2) and before (S2_before)
            S2 = SectionData.objects(
                section=S.section,
                is_generated=False,
                data_type=args.data_type,
                date_modified__gte=S.date_modified,
                id__ne=S.id,
            ).order_by("date_modified").first()

            S2_before = SectionData.objects(
                section=S.section,
                is_generated=False,
                data_type=args.data_type,
                date_modified__lt=S.date_modified,
                id__ne=S.id,
            ).order_by("-date_modified").first()

            if S2 is None or S2_before is None:
                skipped_missing_pair += 1
                continue

            before = (S2_before.content or "")
            user_edit = (S.content or "")
            after = (S2.content or "")

            # only keep if S2_before.content != S.content (as requested)
            if before == user_edit:
                skipped_no_change += 1
                continue

            record = {
                "id": S_id,
                "section_id": str(S.section.id),
                "before": before,
                "user_edit": user_edit,
                "after": after,
            }

            fout.write(json.dumps(record, ensure_ascii=False) + "\n")
            kept += 1

    print("✓ Done")
    print(f"  Output: {out_path}")
    print(f"  scanned: {scanned}")
    print(f"  kept: {kept}")
    print(f"  skipped_not_success: {skipped_not_success}")
    print(f"  skipped_missing_pair: {skipped_missing_pair}")
    print(f"  skipped_no_change(before==user_edit): {skipped_no_change}")


if __name__ == "__main__":
    main()