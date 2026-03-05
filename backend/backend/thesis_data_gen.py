#!/usr/bin/env python3
import os
from dotenv import load_dotenv
from mongoengine import connect, Q
from datetime import datetime

# Adjust import path if models.py is elsewhere
from models import SectionData

def main():
    load_dotenv()

    # 1. Connect to MongoDB
    mongo_uri = os.getenv(
        'MONGODB_URI',
        'mongodb://localhost:27017/digital_forestry_document_digitizer'
    )
    print(f"→ Connecting to MongoDB at {mongo_uri}")
    connect(host=mongo_uri)

    # 2. Fetch all SectionData S with is_generated=True, data_type=2
    all_s = SectionData.objects(
        is_generated=True,
        data_type=2
    ).order_by('section', 'date_modified')

    pairs = []
    print(f"→ Scanning {all_s.count()} generated SectionData entries…")
    for S in all_s:
        # 3. For each S, find the next S' in the same section
        S2 = SectionData.objects(
            section=S.section,
            is_generated=True,
            data_type=2,
            date_modified__gt=S.date_modified
        ).order_by('date_modified').first()

        print(S2)

        if not S2:
            # no later update for this S
            continue

        pairs.append((str(S.section.id), S, S2))

    print(f"→ Found {len(pairs)} (initial → updated) pairs across all sections.")

    # 4. Build HTML
    html = [
        "<!DOCTYPE html>",
        "<html lang='en'>",
        "<head>",
        "  <meta charset='utf-8'/>",
        "  <title>Section Updates</title>",
        "  <style>",
        "    .sectionImage { max-width: 100%; height: auto; display: block; margin-bottom: 1rem; }",
        "    .initialContent, .finalContent {",
        "      margin-bottom: 2rem;",
        "      padding: 1rem;",
        "      border: 1px solid #ccc;",
        "      max-width: 800px;",
        "      overflow-wrap: break-word;",
        "    }",
        "  </style>",
        "</head>",
        "<body>",
        "  <h1>Section Initial vs. Updated Text</h1>",
        "",
    ]

    for section_id, S, S2 in pairs:
        html += [
            f'  <div class="singleItem">',
            f'  <input class="selector" type="checkbox" id="{section_id}"/>',
            f"""<fieldset data-id="{section_id}" class="evaluationfieldset">
            <legend>Select a number:</legend>

            <label>
            <input type="radio" name="number" value="1" />
            Now Working
            </label>

            <label>
            <input type="radio" name="number" value="2" />
            Partially Working
            </label>

            <label>
            <input type="radio" name="number" value="3" />
            Worked
            </label>
                </fieldset>"""
            f'  <img src="./sections/{section_id}.png" style="max-width:600px; max-height: 600px" class="sectionImage" />',
            f'  <div class="initialContent">',
            f'    <strong>Initial Text:</strong><br/>',
            f'    {S.content}',
            f'  </div>',
            f'  <div class="instructionContent">',
            f'    <strong>Instruction:</strong><br/>',
            f'    {S.section_data_instruction}',
            f'  </div>',
            f'  <div class="finalContent">',
            f'    <strong>Updated Text:</strong><br/>',
            f'    {S2.content}',
            f'  </div>',
            f'  </div>',
            ""
        ]

    html += [
        "</body>",
        "</html>"
    ]

    # 5. Write to file
    output_path = "C:\\Users\\Public\\ocr\\server\\backend\\media\\output.html"
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(html))

    print(f"✓ Generated HTML at: {output_path}")

if __name__ == "__main__":
    main()
