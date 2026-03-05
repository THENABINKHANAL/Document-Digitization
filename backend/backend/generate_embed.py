#!/usr/bin/env python3
"""
generate_embed.py: Standalone script to ensure indexes and generate embeddings
for all sections, skipping those already processed.
"""
import os
from dotenv import load_dotenv
from mongoengine import connect

# Adjust import path if needed; assumes models.py is in the same directory
from models import (
    DocumentModel,
    ImageModel,
    Section,
    SectionData,
    ContextMap,
    SectionEmbedding,
    generate_embeddings,
)

def main():
    load_dotenv()

    # Connect to MongoDB (via env var or default)
    mongo_uri = os.getenv(
        'MONGODB_URI',
        'mongodb://localhost:27017/digital_forestry_document_digitizer'
    )
    print(f"Connecting to MongoDB at {mongo_uri}...")
    connect(host=mongo_uri)

    # Ensure all indexes are created
    print("Ensuring indexes for all models...")
    for model_cls in [
        DocumentModel,
        ImageModel,
        Section,
        SectionData,
        ContextMap,
        SectionEmbedding,
    ]:
        model_cls.ensure_indexes()
        print(f"  - Indexes ensured for {model_cls.__name__}")

    # Fetch all sections
    sections = Section.objects()
    total = sections.count()
    print(f"Total sections: {total}")

    processed = 0
    skipped = 0
    generated = 0

    for idx, sec in enumerate(sections, start=1):
        # Skip if any embeddings already exist for this section
        if SectionEmbedding.objects(section=sec).count() > 0:
            print(f"[{idx}/{total}] Section {sec.id}: already processed, skipping.")
            skipped += 1
            continue

        count = generate_embeddings(sec)
        if count:
            print(f"[{idx}/{total}] Section {sec.id}: generated {count} embeddings.")
            generated += count
        else:
            print(f"[{idx}/{total}] Section {sec.id}: no new data, skipped.")
            skipped += 1
        processed += 1

    # Summary
    print("\nEmbedding generation complete.")
    print(f"Total sections:         {total}")
    print(f"Sections processed:     {processed}")
    print(f"Embeddings generated:   {generated}")
    print(f"Sections skipped:       {skipped}")

if __name__ == '__main__':
    main()
