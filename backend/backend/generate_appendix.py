#!/usr/bin/env python3
import os
import json
from dateutil import parser as date_parser
from collections import defaultdict
from diff_match_patch import diff_match_patch
from dotenv import load_dotenv
from pymongo import MongoClient
from bson.dbref import DBRef

# Using pymongo directly to avoid lazy deref issues

def load_meta(path="thesis_data_all.json"):
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    saved_ids = []
    scores = {}
    for entry in data.get("saved_data", []):
        print(entry)
        for sid, meta in entry.items():
            saved_ids.append(sid)
            val = meta.get('value')
            if val is not None:
                scores[sid] = int(val)
    return saved_ids, scores

LABELS = {3: "Successful", 2: "Partially Successful", 1: "Unsuccessful"}

def build_section_html(sec, score_map, counter):
    sid = str(sec['_id'])
    score_val = score_map.get(sid)
    if score_val is None:
        return ''
    label = LABELS.get(score_val, 'Unknown')
    html = [f'<div class="singleItem">',
            f'  <h2>Section {sec["section"]} — {"Indirect Update" if sec.get("is_indirect") else "Direct Update"} (#{counter})</h2>',
            f'  <p><strong>Score:</strong> {score_val} ({label})</p>',
            f'  <div class="instructionContent"><strong>{"From Instruction" if sec.get("is_indirect") else "Instruction"}:</strong><br>{sec.get("instruction","")}</div>',
            '  <div class="row-flex">',
            f'    <div class="column word-diff">{sec.get("diff_html","")}</div>',
            '    <div class="column sectionImage">',
            f'      <img src="./sections/{sec["section"]}.png" alt="Section {sec["section"]} image"/>',
            '    </div>',
            '  </div>',
            '</div>']
    return '\n'.join(html)


def main():
    OUTPUT_PATH = "C:\\Users\\Public\\ocr\\server\\backend\\media\\output_appendix.html"
    load_dotenv()
    client = MongoClient(os.getenv('MONGODB_URI', 'mongodb://localhost:51314'))
    db = client.digital_forestry_document_digitizer
    coll = db.section_data

    saved_ids, scores = load_meta()
    dmp = diff_match_patch()

    # Fetch only saved entries
    items = list(coll.find({'_id': {'$in': saved_ids}, 'is_generated': True, 'data_type': 2}).sort([('section',1), ('date_modified',1)]))

    records = []
    for doc in items:
        sid = doc['_id']
        # find direct update partner
        partner = coll.find_one({'section': doc['section'], 'is_generated': False, 'data_type': 2, 'date_modified': {'$gte': doc['date_modified']}, '_id': {'$ne': sid}}, sort=[('date_modified',1)])
        if not partner: continue
        # compute diff
        diffs = dmp.diff_main(doc.get('content',''), partner.get('content',''))
        dmp.diff_cleanupSemantic(diffs)
        diff_html = dmp.diff_prettyHtml(diffs)
        # check raw DBRef
        raw = doc.get('is_inDirectUpdate_SectionData')
        parent_id = None
        is_indirect = False
        if isinstance(raw, DBRef):
            parent_id = raw.id
            is_indirect = True
        # fetch instruction field
        instr = doc.get('section_data_instruction','')
        records.append({'_id': sid, 'section': doc['section'], 'is_indirect': is_indirect,
                        'parent': parent_id, 'instruction': instr, 'diff_html': diff_html})

    # group
    groups = defaultdict(list)
    for r in records:
        key = r['parent'] or 'direct'
        groups[key].append(r)

    html = ['<!DOCTYPE html>','<html lang="en">','<head>','  <meta charset="utf-8"/>',
            '  <title>Section Updates</title>','  <style>...CSS...</style>','</head>','<body>','  <h1>Section Updates</h1>']

    count=1
    for parent, secs in groups.items():
        if parent!='direct':
            for s in secs:
                if s['_id']==parent:
                    html.append(build_section_html(s,scores,count)); count+=1
            for s in secs:
                if s['_id']!=parent:
                    html.append(build_section_html(s,scores,count)); count+=1
        else:
            for s in secs:
                html.append(build_section_html(s,scores,count)); count+=1

    html+=['</body>','</html>']
    os.makedirs(os.path.dirname(OUTPUT_PATH),exist_ok=True)
    with open(OUTPUT_PATH,'w',encoding='utf-8') as f: f.write('\n'.join(html))
    print(f"✓ Generated HTML at: {OUTPUT_PATH}")

if __name__=='__main__': main()


