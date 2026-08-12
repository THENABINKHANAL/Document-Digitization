#!/usr/bin/env python3
"""
generate_image_embed.py: Standalone script to generate DINOv2 image embeddings
for section crops and save them to MongoDB.

Examples:
  python backend/backend/generate_image_embed.py
  python backend/backend/generate_image_embed.py --force
  python backend/backend/generate_image_embed.py --document-id <document_id>
  python backend/backend/generate_image_embed.py --section-id <section_id>
"""
import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

try:
    from .models import (
        DocumentModel,
        ImageModel,
        Section,
        SectionData,
        ContextMap,
        SectionEmbedding,
        SectionImageEmbedding,
    )
    from .generate_embed import (
        ensure_embedding_indexes,
        generate_and_store_section_image_embedding,
    )
except ImportError:
    from models import (
        DocumentModel,
        ImageModel,
        Section,
        SectionData,
        ContextMap,
        SectionEmbedding,
        SectionImageEmbedding,
    )
    from generate_embed import (
        ensure_embedding_indexes,
        generate_and_store_section_image_embedding,
    )


def parse_args():
    parser = argparse.ArgumentParser(
        description="Generate DINOv2 image embeddings for saved section crops."
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Delete and regenerate existing image embeddings for matched sections.",
    )
    parser.add_argument(
        "--document-id",
        help="Only process sections belonging to this document id.",
    )
    parser.add_argument(
        "--section-id",
        help="Only process a single section id.",
    )
    return parser.parse_args()


def setup_django():
    repo_root = Path(__file__).resolve().parents[1]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")

    import django

    django.setup()


def get_sections_to_process(args):
    if args.section_id:
        return Section.objects(id=args.section_id)

    if args.document_id:
        images = ImageModel.objects(document=args.document_id).distinct("id")
        return Section.objects(image__in=images)

    return Section.objects()


def main():
    args = parse_args()
    load_dotenv()
    setup_django()
    print("Using Django-configured MongoDB connection.")

    print("Ensuring indexes for embedding models...")
    ensure_embedding_indexes()
    for model_cls in [
        DocumentModel,
        ImageModel,
        Section,
        SectionData,
        ContextMap,
        SectionEmbedding,
        SectionImageEmbedding,
    ]:
        print(f"  - Indexes ensured for {model_cls.__name__}")

    sections = list(get_sections_to_process(args))
    total = len(sections)
    print(f"Total sections selected: {total}")

    processed = 0
    skipped = 0
    generated = 0
    failed = 0

    for idx, sec in enumerate(sections, start=1):
        if not args.force and SectionImageEmbedding.objects(section=sec).count() > 0:
            print(f"[{idx}/{total}] Section {sec.id}: image embedding already exists, skipping.")
            skipped += 1
            continue

        try:
            count = generate_and_store_section_image_embedding(
                sec,
                delete_previous=args.force,
            )
            if count:
                print(f"[{idx}/{total}] Section {sec.id}: generated {count} image embedding(s).")
                generated += count
            else:
                print(f"[{idx}/{total}] Section {sec.id}: no image embedding generated.")
                skipped += 1
        except Exception as exc:
            print(f"[{idx}/{total}] Section {sec.id}: failed - {repr(exc)}")
            failed += 1
        processed += 1

    print("\nImage embedding generation complete.")
    print(f"Total sections selected:  {total}")
    print(f"Sections processed:       {processed}")
    print(f"Image embeddings saved:   {generated}")
    print(f"Sections skipped:         {skipped}")
    print(f"Sections failed:          {failed}")


if __name__ == "__main__":
    main()
