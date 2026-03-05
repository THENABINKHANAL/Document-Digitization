#!/usr/bin/env python3
import os
import json
from datetime import datetime
from dateutil import parser as date_parser
from dotenv import load_dotenv
from mongoengine import connect
from bson.dbref import DBRef
from mongoengine.errors import DoesNotExist
from difflib import SequenceMatcher

from models import SectionData

def load_meta(path="thesis_data_all.json"):
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    saved_ids = {}
    for entry in data.get("saved_data", []):
        for sid, meta in entry.items():
            if 'value' in meta:
                saved_ids[sid] = meta
    return saved_ids

def getInstructionData(instruction):
    return (
        f"<div class=\"instructionContent\"><strong>User's prompt for editing: {instruction}</strong></div>"
        if instruction
        else "<div class=\"instructionContent\"><strong>No instruction was provided by the user. User only modified the generated text.</strong></div>"
    )

def html_word_diff(before_html: str, after_html: str) -> str:
    """
    Compute a simple word-level diff of two HTML strings using difflib,
    wrapping deletions in <del> and insertions in <ins>.
    """
    # Split on whitespace to preserve tags and words
    before_words = before_html.split()
    after_words = after_html.split()

    matcher = SequenceMatcher(None, before_words, after_words)
    result = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            result.extend(before_words[i1:i2])
        if tag in ('replace', 'delete'):
            for w in before_words[i1:i2]:
                result.append(f"<del>{w}</del>")
        if tag in ('replace', 'insert'):
            for w in after_words[j1:j2]:
                result.append(f"<ins>{w}</ins>")
    # Join preserving original spaces
    return ' '.join(result)

def main():
    load_dotenv()
    saved_ids_map = load_meta()
    ids_to_keep = [sid for sid, meta in saved_ids_map.items() if meta.get('value')]

    with open("thesis_data.json", 'r', encoding='utf-8') as jf:
        thesis_meta = json.load(jf)
    last_processed = date_parser.parse(thesis_meta.get("last_processed_time", ''))

    mongo_uri = os.getenv('MONGODB_URI', 'mongodb://localhost:51314/digital_forestry_document_digitizer')
    connect(host=mongo_uri)

    all_s = SectionData.objects(is_generated=True, data_type=2, id__in=ids_to_keep).order_by('?')

    html = [
        "<!DOCTYPE html>",
        "<html lang='en'>",
        "<head>",
        "  <meta charset='utf-8'/>",
        "  <title>Section Updates</title>",
        "  <style>",
        "    body { font-family: sans-serif; padding: 1rem; }",
        "    .singleItem { margin-bottom: 4rem; border-bottom: 1px solid #ccc; padding-bottom: 1rem; }",
        "    .row-flex { display: flex; gap: 1rem; flex-wrap: wrap; }",
        "    .column { flex: 1; padding: 0.5rem; border: 1px solid #ccc; }",
        "    .word-diff { white-space: pre-wrap; }",
        "    ins { background-color: #e6ffe6; text-decoration: none; }",
        "    del { background-color: #ffe6e6; text-decoration: none; }",
        "  </style>",
        "</head>",
        "<body>",
        "<h1>Appendix</h1>",
    ]

    curIndex = 1
    for S in all_s:
        # Find the matching before and after edits
        S2 = SectionData.objects(
            section=S.section, is_generated=False, data_type=2,
            date_modified__gte=S.date_modified, id__ne=S.id
        ).order_by('date_modified').first()
        S2_before = SectionData.objects(
            section=S.section, is_generated=False, data_type=2,
            date_modified__lt=S.date_modified, id__ne=S.id
        ).order_by('-date_modified').first()
        if not S2 or not S2_before or str(S.id) not in ids_to_keep:
            continue

        entry = saved_ids_map.get(str(S.id), {})
        try:
            score = int(entry.get('value'))
        except:
            score = None
        LABELS = {3: "Successful", 2: "Partially Successful", 1: "Unsuccessful"}
        label = LABELS.get(score, 'Unknown')

        before_html = S2_before.content
        edit_html = S.content
        diff_html = html_word_diff(before_html, edit_html)

        html.extend([
            f'<div class="singleItem">',
            f'  <h2>{curIndex}. Section {S.id} — Direct Update ({label})</h2>',
            f'  <div class="row-flex">',
            f'    <div class="column"><strong>Before:</strong><br>{before_html}</div>',
            f'    <div class="column word-diff"><strong>User edit:</strong><br>{diff_html}</div>',
            f'    <div class="column"><strong>After:</strong><br>{S2.content}</div>',
            f'  </div>',
            f'</div>'
        ])
        curIndex += 1

    html.extend(["</body>", "</html>"])

    output_path = "C:\\Users\\Public\\ocr\\server\\backend\\media\\output.html"
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write("\n".join(html))
    print(f"✓ Generated HTML at: {output_path}")

if __name__ == "__main__":
    main()
