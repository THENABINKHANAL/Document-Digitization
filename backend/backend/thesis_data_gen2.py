#!/usr/bin/env python3
import os
import json
from datetime import datetime
from dateutil import parser as date_parser
from dotenv import load_dotenv
from mongoengine import connect
from diff_match_patch import diff_match_patch
from bson.dbref import DBRef
from mongoengine.errors import DoesNotExist
from collections import Counter

from models import SectionData

def main():
    load_dotenv()

    # ——— 0. Load thesis_data.json ———
    json_path = "thesis_data.json"
    with open(json_path, 'r', encoding='utf-8') as jf:
        thesis_meta = json.load(jf)
    last_processed = date_parser.parse(thesis_meta["last_processed_time"])
    saved_ids = {sid for entry in thesis_meta.get("saved_data", []) for sid in entry.keys()}

    print(f"→ Last processed cutoff: {last_processed!r}")
    print(f"→ Skipping these SectionData IDs: {sorted(saved_ids)}")

    # 1. Connect to MongoDB
    mongo_uri = os.getenv(
        'MONGODB_URI',
        'mongodb://localhost:51314/digital_forestry_document_digitizer'
    )
    print(f"→ Connecting to MongoDB at {mongo_uri}")
    connect(host=mongo_uri)

    # 2. Fetch only new & unsaved SectionData entries
    all_s = SectionData.objects(
        is_generated=True,
        data_type=2,
        #date_modified__gt=last_processed,
        #id__nin=list(saved_ids)
    ).order_by('section', 'date_modified')


    print(f"→ Scanning {all_s.count()} generated SectionData entries…")

    # 3. Prepare HTML
    html = [
        "<!DOCTYPE html>",
        "<html lang='en'>",
        "<head>",
        "  <meta charset='utf-8'/>",
        "  <title>Section Updates</title>",
        "  <style>",
        "    body { font-family: sans-serif; padding: 1rem; }",
        "    .singleItem { margin-bottom: 4rem; }",
        "    h2 { margin-bottom: 0.5rem; }",
        "    .row-flex { display: flex; gap: 1rem; }",
        "    .column { flex: 1; }",
        "    .sectionImage img { max-width: 100%; height: auto; }",
        "    .word-diff, .initialContent, .finalContent {",
        "      padding: 1rem; border: 1px solid #ccc; overflow-wrap: break-word; line-height: 1.4;",
        "    }",
        "    ins { background-color: #e6ffe6; }",
        "    del { background-color: #ffe6e6; }",
        "    fieldset.evaluationfieldset { margin-bottom: 1rem; }",
        "  </style>",
        "</head>",
        "<body>",
        "  <h1>Section Updates</h1>",
        ""
    ]

    dmp = diff_match_patch()

    for S in all_s:
        section_id = str(S.section.id)

        # --- find the next direct-update pair ---
        S2 = SectionData.objects(
            section=S.section,
            is_generated=False,
            data_type=2,
            date_modified__gte=S.date_modified,
            id__ne=S.id
        ).order_by('date_modified').first()

        S2_before = SectionData.objects(
            section=S.section,
            is_generated=False,
            data_type=2,
            date_modified__lt=S.date_modified,
            id__ne=S.id
        ).order_by('-date_modified').first()
        if S2 is None or S2_before is None:
            print("no s2 ==================================", S.id)
            continue

        # Attempt to resolve an indirect update source A
        A = None
        raw_ref = S._data.get('is_inDirectUpdate_SectionData')
        if raw_ref is not None and (isinstance(raw_ref, DBRef) or hasattr(raw_ref, 'id')):
            try:
                A = S.is_inDirectUpdate_SectionData
            except DoesNotExist:
                A = None

        # If A exists, render it first
        if A:
            # find A’s next update for diff
            A_s2 = SectionData.objects(
                section=A.section,
                is_generated=False,
                data_type=2,
                date_modified__gte=A.date_modified,
                id__ne=A.id
            ).order_by('date_modified').first()

            A_s2_before = SectionData.objects(
                section=A.section,
                is_generated=False,
                data_type=2,
                date_modified__lt=A.date_modified,
                id__ne=A.id
            ).order_by('-date_modified').first()

            diffs = dmp.diff_main(A.content or "", A_s2.content or "")
            dmp.diff_cleanupSemantic(diffs)
            html_diff = dmp.diff_prettyHtml(diffs)

            html += [
                '<div class="singleItem">',
                '<h2> Update below content using above example</h2>',
                f'  <h2>Section {section_id} — Indirect Update</h2>',
                f'  <fieldset data-id="{S.id}" class="evaluationfieldset">',
                f'    <legend>Evaluate Section {S.id}</legend>',
                f'    <label><input type="checkbox" name="status_{S.id}" value="1" /> Now Working</label> ',
                f'    <label><input type="checkbox" name="status_{S.id}" value="2" /> Partially Working</label> ',
                f'    <label><input type="checkbox" name="status_{S.id}" value="3" /> Worked</label>',
                f'  </fieldset>',
                f'  <div class="instructionContent"><strong>From Instruction:</strong><br>{A.section_data_instruction}</div>',
                f'  <div class="row-flex">',
                f'    <div class="column word-diff">{html_diff}</div>',
                f'    <div class="column sectionImage">',
                f'      <img src="./sections/{A.section.id}.png" alt="Section {A.section.id} image"/>',
                f'    </div>',
                f'  </div>',
                f'  <div class="row-flex" style="margin-top:1rem;">',
                f'    <div class="column initialContent"><strong>Before:</strong><br>{A_s2_before.content}</div>',
                f'    <div class="column initialContent"><strong>User edit:</strong><br>{A.content}</div>',
                f'    <div class="column finalContent"><strong>After:</strong><br>{A_s2.content}</div>',
                f'  </div>',
                ""
            ]

        # Now render the direct update for S → S2
        diffs = dmp.diff_main(S.content or "", S2.content or "")
        dmp.diff_cleanupSemantic(diffs)
        html_diff = dmp.diff_prettyHtml(diffs)

        html += [
            '<h2>Updated below using above example</h2>' if A else f'<div class="singleItem">  <h2>Section {section_id} — Direct Update</h2>  <fieldset data-id="{S.id}" class="evaluationfieldset">    <legend>Evaluate Section {S.id}</legend>    <label><input type="checkbox" name="status_{S.id}" value="1" /> Now Working</label>     <label><input type="checkbox" name="status_{S.id}" value="2" /> Partially Working</label>     <label><input type="checkbox" name="status_{S.id}" value="3" /> Worked</label>  </fieldset>  <div class="instructionContent"><strong>Instruction:</strong><br>{S.section_data_instruction}</div>',
            f'  <div class="row-flex">',
            f'    <div class="column word-diff">{html_diff}</div>',
            f'    <div class="column sectionImage">',
            f'      <img src="./sections/{section_id}.png" alt="Section {section_id} image"/>',
            f'    </div>',
            f'  </div>',
            f'  <div class="row-flex" style="margin-top:1rem;">',
            f'    <div class="column initialContent"><strong>Before:</strong><br>{S2_before.content}</div>',
            f'    <div class="column initialContent"><strong>User edit:</strong><br>{S.content}</div>',
            f'    <div class="column finalContent"><strong>After:</strong><br>{S2.content}</div>',
            f'  </div>',
            "</div>",
            ""
        ]

    # Close out the HTML
    html += ["</body>", "</html>"]

    # 4. Write to file
    output_path = "C:\\Users\\Public\\ocr\\server\\backend\\media\\output.html"
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(html))

    print(f"✓ Generated HTML at: {output_path}")

if __name__ == "__main__":
    main()
