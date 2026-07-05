from .models import ImageModel, Section, SectionData, DocumentModel
from PIL import Image
import datetime
from django.conf import settings
from openai import OpenAI   
import os
from dotenv import load_dotenv
import base64
import io
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
import bs4
from .connectedComp import getSparseCells
from .table_bbox_completer import TableBBoxCompleter
import subprocess
import numpy as np
from PIL import Image, ImageFilter
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from .generate_embed import generate_and_store_section_embedding
load_dotenv()
client = OpenAI()

def encode_image(pil_image):
    """
    Encode a PIL image to a base64 string.
    """
    buffered = io.BytesIO()
    pil_image.save(buffered, format="PNG")
    return base64.b64encode(buffered.getvalue()).decode('utf-8')

def normalize_tables_in_html(html_str):
    """
    Normalize HTML tables so that each row has the same number of columns (cells),
    accounting for rowspan and colspan attributes. Rows with fewer columns are
    padded with empty <td> elements.
    
    Args:
        html_str (str): The HTML content as a string.
    
    Returns:
        str: The modified HTML content with normalized tables.
    """
    soup = bs4.BeautifulSoup(html_str, 'html.parser')
    
    for table in soup.find_all('table'):
        # First pass: determine max columns for this table
        max_cols = 0
        span_map = []  # tracks remaining rowspan counts for each column index
        
        rows = table.find_all('tr')
        
        # Compute max columns
        for row in rows:
            col = 0
            # Ensure span_map is used fresh for this simulation row
            # (for first pass we're computing overall widths)
            # Already using span_map carried from previous row
            for cell in row.find_all(['td', 'th']):
                # Skip columns taken by rowspans from previous rows
                while col < len(span_map) and span_map[col] > 0:
                    col += 1

                # Get colspan and rowspan
                try:
                    colspan = int(cell.get('colspan', 1))
                except ValueError:
                    colspan = 1
                try:
                    rowspan = int(cell.get('rowspan', 1))
                except ValueError:
                    rowspan = 1

                # Ensure span_map is large enough
                while len(span_map) < col + colspan:
                    span_map.append(0)

                # Mark rowspan for future rows
                if rowspan > 1:
                    for i in range(col, col + colspan):
                        span_map[i] = rowspan - 1

                # Move column pointer by colspan
                col += colspan

            # After placing all cells, update max columns
            max_cols = max(max_cols, len(span_map))
            
            # Decrement rowspan counters for next iteration
            for i in range(len(span_map)):
                if span_map[i] > 0:
                    span_map[i] -= 1
        
        # Second pass: pad rows
        span_map2 = []
        for row in rows:
            col = 0
            # Track how many effective columns this row has (including placeholders)
            # Use a fresh map for this row simulation, but carry rowspans
            # from previous rows in this second pass
            # Use span_map2 to track rowspans in padding logic
            for cell in row.find_all(['td', 'th']):
                while col < len(span_map2) and span_map2[col] > 0:
                    col += 1

                try:
                    colspan = int(cell.get('colspan', 1))
                except ValueError:
                    colspan = 1
                try:
                    rowspan = int(cell.get('rowspan', 1))
                except ValueError:
                    rowspan = 1

                while len(span_map2) < col + colspan:
                    span_map2.append(0)

                if rowspan > 1:
                    for i in range(col, col + colspan):
                        span_map2[i] = rowspan - 1

                col += colspan

            # After placing cells, update span_map2 rowspans for next row
            for i in range(len(span_map2)):
                if span_map2[i] > 0:
                    span_map2[i] -= 1

            # Count this row's current width including spans from previous rows
            current_width = len(span_map2)

            # Pad row if needed
            missing = max_cols - current_width
            for _ in range(missing):
                new_td = soup.new_tag('td')
                row.append(new_td)

        # Clear span_map2 for next table
        span_map2.clear()

    return str(soup)

def generate_markdown(pil_image):

    base64_image = encode_image(pil_image)
    messages = [
        {
        "role": "user",
        "content": [
            {
            "type": "text",
            "text":  "Output the text in the provided image in a markdown(.md) format. Donot output anything else. Donot output anything if there is no text in the image."
            },
            {
            "type": "image_url",
            "image_url": {
                        "url": f"data:image/png;base64,{base64_image}"
            },
            },
        ],
        },
        ]
    
    response = client.chat.completions.create(
        model="gpt-5.4-mini",
        messages=messages
    )

    return (response.choices[0].message.content).replace("```markdown","").replace("```","")


def generate_html(markdownText, pil_image=None):
    if markdownText is not None:
        messages = [
            {
            "role": "user",
            "content": [
                {
                "type": "text",
                "text":  "Convert the provided markdown(md) format text to html. Suppose the html and body tags are already defined and donot generate them. Donot output anything other than html. \n\nMarkdown text: "+markdownText
                },
            ],
            },
            ]
        response = client.chat.completions.create(
                model="gpt-5.4-mini",
                messages=messages
            )
    else:
        base64_image = encode_image(pil_image)

        messages = [
            {
            "role": "user",
            "content": [
                {
                "type": "text",
                "text":  """You are an expert OCR and document-structure extraction system.

Your task is to read the provided document image and transcribe its contents into clean, structured HTML.

Requirements:

Extract all visible textual/table content from the image as accurately as possible.
Preserve the reading order.
Preserve document structure when possible, including:
headings
paragraphs
lists
tables
labels and values
sections
footnotes
Output only valid HTML.
Preserve line breaks only when they are structurally meaningful. Do not insert unnecessary <br> tags.
Use semantic HTML whenever possible:

<h1>–<h6> for headings <p> for paragraphs <ul> / <ol> / <li> for lists <table>, <tr>, <th>, <td> for tables <section> for major sections <div> for grouped layout blocks when needed <label> / <span> for form-like fields If the document contains tabular data, reconstruct it as an HTML table as faithfully as possible. Preserve important typographic meaning where clear: bold → <strong> italic → <em> superscript → <sup> subscript → <sub> Output format:
Return a complete HTML fragment beginning directly with the first relevant element.
Do not wrap the result in <html>, <head>, or <body> unless explicitly needed.
Output only the extracted HTML.
Donot output anything else. Donot output anything if there is no text in the image.
Now extract the document image into HTML.
"""
                },
                {
                "type": "image_url",
                "image_url": {
                            "url": f"data:image/png;base64,{base64_image}"
                },
                },
                ],
            },
            ]
        response = client.chat.completions.create(
            model="gpt-5.4-mini",
            messages=messages
        )
    

    html_output = (response.choices[0].message.content).replace("```html","").replace("```","")
    return normalize_tables_in_html(html_output)


def check_for_image(pil_image):
    base64_image = encode_image(pil_image)
    messages = [
        {
        "role": "user",
        "content": [
            {
            "type": "text",
            "text":  "Does this image contains a map or a figure in it or just text.? If it contains only text, it can be any type of text, handwritten/printed or any other text, output 'text' otherwise output 'figure'. Donot output anything other than 'text' or 'figure'"
            },
            {
            "type": "image_url",
            "image_url": {
                        "url": f"data:image/png;base64,{base64_image}"
            },
            },
        ],
        },
        ]
    response = client.chat.completions.create(
            model="gpt-5.4-nano",
            messages=messages
        )

    return "text" not in response.choices[0].message.content.lower()

def check_dense_document(pil_image, dense_section_type):
    base64_image = encode_image(pil_image)
    messages = [
        {
        "role": "user",
        "content": [
            {
            "type": "text",
            "text":  "Is the document a "+dense_section_type+"? It will be written in text in the provided image. Answer yes or no"
            },
            {
            "type": "image_url",
            "image_url": {
                        "url": f"data:image/png;base64,{base64_image}"
            },
            },
        ],
        },
        ]
    response = client.chat.completions.create(
            model="gpt-5.4-mini",
            messages=messages
        )

    return "yes" in response.choices[0].message.content.lower()

def dense_documnet_md_to_html(markdown):
    messages = [
        {
        "role": "user",
        "content": [
            {
            "type": "text",
            "text":  "Convert this markdown to html. Do not output the head or html or body tags, output tags like p, table, etc directly. Just output the markdown converted to html. Donot output anything else.\n\n Markdown:"+markdown
            },
        ],
        },
        ]
    response = client.chat.completions.create(
            model="gpt-5.4-mini",
            messages=messages
        )

    return (response.choices[0].message.content).replace("```markdown","").replace("```","")

def crop_with_bbox(img: Image.Image, bbox, mode="xyxy", normalized=False):
    """
    Crop img according to bbox.

    Args:
        img: PIL Image.
        bbox: tuple of 4 numbers.
          - If mode=="xyxy": (left, top, right, bottom).
          - If mode=="xywh": (left, top, width, height).
        mode: "xyxy" or "xywh".
        normalized: if True, bbox values are in [0,1] relative to img size.
    Returns:
        Cropped PIL Image.
    """
    w, h = img.size

    # Extract raw values
    a, b, c, d = bbox

    # If normalized, convert to absolute pixels
    if normalized:
        a = a * w
        b = b * h
        c = c * w
        d = d * h

    # If xywh, convert to xyxy
    if mode == "xywh":
        left = a
        top = b
        right = a + c
        bottom = b + d
    elif mode == "xyxy":
        left, top, right, bottom = a, b, c, d
    else:
        raise ValueError(f"Unsupported mode: {mode!r}")

    # Optionally clamp to image bounds
    left = max(0, min(left, w))
    top = max(0, min(top, h))
    right = max(0, min(right, w))
    bottom = max(0, min(bottom, h))

    # Ensure valid box: right>left and bottom>top
    if right <= left or bottom <= top:
        raise ValueError(f"Invalid bbox after adjustment: {(left, top, right, bottom)}")

    return img.crop((left, top, right, bottom))
    
def get_sparse_crop_markdown(cropped_image):

    
    base64_image_one_shot = encode_image(Image.open("./one_shot_silvical.png"))
    base64_image = encode_image(cropped_image)
    messages = [
        {
        "role": "user",
        "content": [
            {
            "type": "text",
            "text":  "Extract the text to a markdown format. respect the position of the letters or characters while generating the markdown, have good spacing between characters or text if needed. make it look same as the image. make sure you draw all the lines you see using ┃ or ─. Output only the extracted markdown, nothing else. If there is no text in the image, dont output anything"
            },
            {
            "type": "image_url",
            "image_url": {
                        "url": f"data:image/png;base64,{base64_image_one_shot}"
            },
            },
        ],
        },
         {
        "role": "assistant",
        "content": [
            {
            "type": "text",
            "text":  """ G     ┃  L
 .5    ┃ 0.8
──────16─────
G 144  ┃  130
4.1    13"""
            },
        ],
        },
        {
        "role": "user",
        "content": [
            {
            "type": "text",
            "text":  "Extract the text to a markdown format. respect the position of the letters or characters while generating the markdown, have good spacing between characters or text if needed. make it look same as the image. make sure you draw all the lines you see using ┃ or ─. Output only the extracted markdown, nothing else. If there is no text in the image, dont output anything"
            },
            {
            "type": "image_url",
            "image_url": {
                        "url": f"data:image/png;base64,{base64_image}"
            },
            },
        ],
        },
        ]
    
    response = client.chat.completions.create(
        model="gpt-5.4-mini",
        messages=messages
    )

    return (response.choices[0].message.content).replace("```markdown","").replace("```","")

def make_ccomp_path(img_path: str) -> str:
    p = Path(img_path)
    # p.stem is the filename *without* its suffix
    return str(p.with_name(p.stem + ".txt"))



def read_bboxes_by_row(txt_path):
    """
    Reads a TXT of x1 y1 x2 y2 lines, with blank lines between rows,
    and returns a list of arrays—one array per “row block.”

    So if your file is:
        # row 0
        x1 y1 x2 y2
        x1 y1 x2 y2

        # row 1
        x1 y1 x2 y2

    You get:
        [
          array([[x1,y1,x2,y2],
                 [x1,y1,x2,y2]], dtype=float32),
          array([[x1,y1,x2,y2]],             dtype=float32)
        ]
    """
    rows = []
    current = []
    with open(txt_path, 'r') as f:
        for lineno, line in enumerate(f, 1):
            s = line.strip()

            if not s:
                # end of a block
                if current:
                    rows.append(np.array(current, dtype=np.float32))
                    current = []
            else:
                parts = s.split()
                if len(parts) != 4:
                    raise ValueError(f"Line {lineno}: expected 4 values, got {len(parts)}")
                current.append([float(x) for x in parts])
        # tail
        if current:
            rows.append(np.array(current, dtype=np.float32))

    return np.array(rows)

def enhance_image(img, bbox=None, mode="xyxy", normalized=False, scale_factor=2):
    """
    Optionally crop, then upscale and sharpen the image.

    Args:
        img: PIL Image.
        bbox: tuple of 4 numbers (if cropping is desired).
        mode: "xyxy" or "xywh" (for cropping).
        normalized: if True, bbox coords are relative [0,1].
        scale_factor: integer or float factor to upscale.
    Returns:
        Enhanced PIL Image.
    """
    # Crop if bbox provided
    if bbox is not None:
        w, h = img.size
        a, b, c, d = bbox
        if normalized:
            a *= w; b *= h; c *= w; d *= h
        if mode == "xywh":
            left, top, right, bottom = a, b, a + c, b + d
        else:  # "xyxy"
            left, top, right, bottom = a, b, c, d
        left = max(0, min(left, w)); top = max(0, min(top, h))
        right = max(0, min(right, w)); bottom = max(0, min(bottom, h))
        if right <= left or bottom <= top:
            raise ValueError(f"Invalid bbox: {(left, top, right, bottom)}")
        img = img.crop((left, top, right, bottom))

    # Upscale
    new_size = (int(img.width * scale_factor), int(img.height * scale_factor))
    img = img.resize(new_size, resample=Image.LANCZOS)

    # Sharpen/unsharp mask
    # You can adjust radius, percent, threshold as needed
    #img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=150, threshold=3))

    return img

def process_dense_document(img_path, dense_section_type):

    result = subprocess.run(
    ["C:\\Users\\Public\\ocr\\server\\backend\\backend\\build\\Release\\run_ccomp.exe", img_path],
        check=True,              # raise if returncode != 0
    )

    ccomp_path = make_ccomp_path(img_path)
    bboxes = read_bboxes_by_row(ccomp_path)

    all_boxes = np.vstack(bboxes.tolist())

    # 2) split out the columns
    x1s, y1s, x2s, y2s = all_boxes.T

    min_y = y1s.min()   # the smallest top‐y
    max_y = y2s.max()  # the largest bottom‐y

    pil_image = Image.open(img_path)

    width, height = pil_image.size

    markdown = ""
    html = ""

    if min_y!=0:
        top_h = int(np.floor(min_y))
        top_section = pil_image.crop((0, 0, width, top_h))

        markdown+= generate_markdown(top_section)
        html+= generate_html(markdownText=None, pil_image=top_section)
    
    markdown += "\n|"
    html += "<table>"

    for item in range(len(bboxes[0])-1):
        markdown += " |"
    markdown += "-"
    for item in range(len(bboxes[0])-1):
        markdown += "--"
    for row in bboxes:
        html += "<tr>"
        for item in row:
            markdown += "| "

            html += "<td>"

            pil_image_cropped = enhance_image(pil_image, bbox=item, mode="xyxy", normalized=False, scale_factor=2)
            curMarkdown = get_sparse_crop_markdown(pil_image_cropped).replace('\n', '<br/>')
            markdown += (" "+curMarkdown+" ")
            html += curMarkdown

            html += "</td>"

        html += "</tr>"

    html += "</table>"

    
    if int(np.floor(max_y))!=0:
        bottom_h = int(np.floor(max_y))
        bottom_section = pil_image.crop((0, bottom_h, width, height))

        markdown+= generate_markdown(bottom_section)
        html+= generate_html(markdownText=None, pil_image=bottom_section)

    
    return html, markdown
    
    
    
def write_combined_html_output(section_results, output_html_path, document_title):
    section_results = sorted(
        section_results,
        key=lambda item: (item["page_number"], item["section_number"])
    )

    html_parts = [
        "<!DOCTYPE html>",
        "<html lang=\"en\">",
        "<head>",
        "  <meta charset=\"utf-8\" />",
        f"  <title>{document_title}</title>",
        "  <style>",
        "    body { font-family: Arial, sans-serif; margin: 24px; }",
        "    .page { margin-bottom: 48px; }",
        "    .page-header { margin-bottom: 16px; color: #555; font-size: 14px; }",
        "    td, th { border: 1px solid black; }",
        "  </style>",
        "</head>",
        "<body>",
    ]

    current_page = None
    for section in section_results:
        if section["page_number"] != current_page:
            if current_page is not None:
                html_parts.append("</div>")
            current_page = section["page_number"]
            html_parts.append(f'<div class="page" data-page-number="{current_page}">')
            html_parts.append(f'  <div class="page-header">Page {current_page}</div>')

        html_parts.append(section["html"] or "")

    if current_page is not None:
        html_parts.append("</div>")

    html_parts.extend(["</body>", "</html>"])

    with open(output_html_path, "w", encoding="utf-8") as output_file:
        output_file.write("\n".join(html_parts))


def process_section_data(document_id=None, processing_context=None):
    processing_context = processing_context or {}
    export_html_path = processing_context.get("export_html_path")
    export_only = processing_context.get("export_only", False)

    if export_html_path and export_only:
        sections_to_process = processing_context.get("sections_to_process", [])
    else:
        images_qs = ImageModel.objects(document=document_id)

        # Collect all sections first so we can schedule them on the pool
        sections_to_process = []
        for img_obj in images_qs:
            sections_to_process.extend(Section.objects(image=img_obj.id))

    export_results = []

    def _process_one_section(section_obj):
        try:
            if export_html_path and export_only:
                section_image_path = section_obj["section_path"]
                section_type = section_obj["type"]
            else:
                section_image_path = os.path.join(settings.MEDIA_ROOT, 'sections', f"{section_obj.id}.png")
                section_type = section_obj.type

            generated_markdown = generate_markdown(Image.open(section_image_path))

            denseDataType = ""
            if "SILVICAL MAP SHEET" in generated_markdown.upper():
                if check_dense_document(Image.open(section_image_path), "SILVICAL MAP SHEET"):
                    denseDataType = "SILVICAL MAP SHEET"

            if denseDataType != "":
                generated_html, generated_markdown = process_dense_document(section_image_path, "SILVICAL MAP SHEET")
            else:
                if section_type == 3 or section_type == 4:
                    generated_html = generate_html(None, Image.open(section_image_path))
                    if section_type == 4 and "<table>" in generated_html:
                        section_type = 3
                        if not export_only:
                            section_obj.type = 3
                            section_obj.save()

                    if section_type == 4:
                        if not check_for_image(Image.open(section_image_path)):
                            section_type = 0
                            if not export_only:
                                section_obj.type = 0
                                section_obj.save()
                else:
                    generated_html = generate_html(None, Image.open(section_image_path))
                    if "<table>" in generated_html:
                        section_type = 3
                        if not export_only:
                            section_obj.type = 3
                            section_obj.save()
                        generated_html = generate_html(None, Image.open(section_image_path))

            if export_html_path:
                if export_only:
                    export_results.append({
                        "page_number": section_obj["page_number"],
                        "section_number": section_obj["section_number"],
                        "type": section_type,
                        "html": generated_html,
                    })
                    print(f"COLLECTING: Exporting HTML for page {section_obj['page_number']} section {section_obj['section_number']}")
                    return

                export_results.append({
                    "page_number": section_obj.image.image_number + 1,
                    "section_number": section_obj.section_number,
                    "type": section_type,
                    "html": generated_html,
                })

            if export_only:
                return

            # Save markdown
            SectionData(
                section=section_obj,
                data_type=1,
                date_modified=datetime.datetime.utcnow(),
                content=generated_markdown,
                is_generated=False,
                denseDataType=denseDataType,
                section_data_instruction=""
            ).save()

            # Save html
            SectionData(
                section=section_obj,
                data_type=2,
                date_modified=datetime.datetime.utcnow(),
                content=generated_html,
                is_generated=False,
                section_data_instruction="",
                denseDataType=denseDataType,
            ).save()

            print(f"STORING: Storing data for document: {document_id} section: {section_obj.id}")

            generate_and_store_section_embedding(section_obj)
        except Exception as e:
            # Keep going even if one section fails
            if export_html_path and export_only:
                print(f"Error processing export section {section_obj.get('section_path')}: {e}")
            else:
                print(f"Error processing section {section_obj.id}: {e}")

    # Process with up to 16 threads
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(_process_one_section, sec) for sec in sections_to_process]
        for f in as_completed(futures):
            # Re-raise to surface unexpected errors in logs (already printed inside)
            try:
                f.result()
            except Exception:
                pass

    if export_html_path:
        write_combined_html_output(
            export_results,
            export_html_path,
            processing_context.get("document_title", "Processed PDF"),
        )
        return export_html_path

    # Update document status after all sections are processed
    try:
        document = DocumentModel.objects.get(id=document_id)
        document.file_status = 3
        document.save()
    except DocumentModel.DoesNotExist:
        print(f"Document with id {document_id} does not exist.")




def get_base64_image_from_section(section):
    """
    Given a Section object, this function retrieves its associated image file and returns it as a base64 encoded string.
    """
    print("================================= SECTION DATA")
    print(section)
    
    # Construct the full file path. Adjust the path if your storage setup differs.
    section_id_str = str(section.id)
    file_path = os.path.join(settings.MEDIA_ROOT, "sections", section_id_str + ".png")
    
    # Open the file in binary mode and encode its contents to base64
    try:
        with open(file_path, "rb") as image_file:
            encoded_bytes = base64.b64encode(image_file.read())
        encoded_string = encoded_bytes.decode('utf-8')
        return encoded_string
    except FileNotFoundError:
        # Handle the case where the file is not found
        raise Exception(f"File not found: {file_path}")


def generate_updated_section_data(data_type, base64_image, user_text, generaed_text, instruction=""):
    messages = [
        {
        "role": "system",
        "content": [
            {
            "type": "text",
            "text":  f"You will be given an image and a corresponding AI generated data and user updated data. The data tries to replicate the image in {data_type} format.  The AI generated data is wrong or incomplete and user generated data is correct or complete. Your task is to understand what is the difference in the two data. The user has corrected the AI generated data. Your task is to understand how user has corrected or updateed the data and if there are any other fixes needed in any other position in the data, update the data. \n\n Please output the new fixed data only in {data_type} format. Nothing else."
            },
        ],
        },
        {
        "role": "user",
        "content": [
            {
            "type": "text",
            "text":  f"AI Generated text: {generaed_text}\n\n User Updated text: {user_text}. "+(f"User has also provided an instruction on how to make the changes. Use it to better correct the generated text. User's instruction: {instruction}" if (instruction!="") else "")+f"\n\n Please output the new fixed data only in {data_type} format. Nothing else. Please modify the user updated text and fix it. It should have some changes."
            },
            {
            "type": "image_url",
            "image_url": {
                        "url": f"data:image/png;base64,{base64_image}"
            },
            },
        ],
        },
        ]
    

    response = client.chat.completions.create(
        model="gpt-5.4-mini",
        messages=messages
    )

    content = response.choices[0].message.content

    prefix = f"```{data_type}"
    if content.startswith(prefix):
        content = content[len(prefix):].lstrip()
        
    prefix = f"{data_type}"
    if content.startswith(prefix):
        content = content[len(prefix):].lstrip()

        
    prefix = "\n"
    if content.startswith(prefix):
        content = content[len(prefix):].lstrip()

    if content.endswith("\r\n"):
        content = content[:-2]
    if content.endswith("\n"):
        content = content[:-1]

    content = content.replace("```", "")


    return content



def generate_updated_section_data_two_step(data_type, img_1, init_text_1, user_text_1, instruction, result_1,
                                           img_2, init_text_2):
    messages = [
        {
        "role": "system",
        "content": [
            {
            "type": "text",
            "text":  f"You will be given an image and a corresponding AI generated data and user updated data. The data tries to replicate the image in {data_type} format.  The AI generated data is wrong or incomplete and user generated data is correct or complete. Your task is to understand what is the difference in the two data. The user has corrected the AI generated data. Your task is to understand how user has corrected or updateed the data and if there are any other fixes needed in any other position in the data, update the data. \n\n Please output the new fixed data only in {data_type} format. Nothing else."
            },
        ],
        },
        {
        "role": "user",
        "content": [
            {
            "type": "text",
            "text":  f"AI Generated text: {init_text_1}\n\n User Updated text: {user_text_1}. "+(f"User has also provided an instruction on how to make the changes. Use it to better correct the generated text. User's instruction: {instruction}" if (instruction!="") else "")+f"\n\n Please output the new fixed data only in {data_type} format. Nothing else."
            },
            {
            "type": "image_url",
            "image_url": {
                        "url": f"data:image/png;base64,{img_1}"
            },
            },
        ],
        },
        {
        "role": "assistant",
        "content": [
            {
            "type": "text",
            "text":  result_1
            },
        ],
        },
        {
        "role": "user",
        "content": [
            {
            "type": "text",
            "text":  f"AI Generated text: {init_text_2}\n\n Looking at this provided new image and AI generated text, make the similar changes as done above following the instruction. " +(f"User has also provided an instruction on how to make the changes. Use it to better correct the generated text. User's instruction: {instruction}" if (instruction!="") else "")+f"\n\n Please output the new fixed data only in {data_type} format. Nothing else."
            },
            {
            "type": "image_url",
            "image_url": {
                        "url": f"data:image/png;base64,{img_2}"
            },
            },
        ],
        },
        ]
    

    response = client.chat.completions.create(
        model="gpt-5.4-mini",
        messages=messages
    )

    content = response.choices[0].message.content

    prefix = f"```{data_type}"
    if content.startswith(prefix):
        content = content[len(prefix):].lstrip()
        
    prefix = f"{data_type}"
    if content.startswith(prefix):
        content = content[len(prefix):].lstrip()

        
    prefix = "\n"
    if content.startswith(prefix):
        content = content[len(prefix):].lstrip()

    if content.endswith("\r\n"):
        content = content[:-2]
    if content.endswith("\n"):
        content = content[:-1]

    content = content.replace("```", "")


    return content

class UpdateSectionDataView(APIView):
    """
    API endpoint that updates the data content of a section.
    """

    def post(self, request, *args, **kwargs):
        section_id = request.query_params.get("sectionID")
        updated_using_history = (
            request.query_params.get("updateUsingHistory", "false").lower() == "true"
        )

        if not section_id:
            return Response({"error": "Missing section id"}, status=status.HTTP_400_BAD_REQUEST)

        data = request.data
        data_type = data.get("data_type")  # expected: "markdown" or "html"
        content = data.get("content")
        section_data_instruction = data.get("section_data_instruction") or ""
        update_type = data.get("updateType")

        if data_type == "markdown":
            data_type_num = 1
        elif data_type == "html":
            data_type_num = 2
        else:
            return Response(
                {"error": f"Unsupported data_type: {data_type}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if content is None:
            return Response(
                {"error": "Missing content"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            section_object = Section.objects.get(id=section_id)
        except Section.DoesNotExist:
            return Response(
                {"error": "Section not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        gen_section_data_object = (
            SectionData.objects.filter(
                section=section_object,
                data_type=data_type_num,
                is_generated=False,
            )
            .order_by("-date_modified")
            .first()
        )

        if not gen_section_data_object:
            return Response(
                {"error": "No existing generated section data found for this section"},
                status=status.HTTP_404_NOT_FOUND,
            )

        if updated_using_history:
            updated_history_sd = SectionData(
                section=section_object,
                data_type=gen_section_data_object.data_type,
                date_modified=datetime.datetime.utcnow(),
                content=content,
                is_generated=False,
                section_data_instruction="",
            )
            updated_history_sd.save()

            response_data = [{
                "sectionID": str(section_id),
                "section_data_id": str(updated_history_sd.id),
                "content": updated_history_sd.content,
                "data_type": updated_history_sd.data_type,
                "date_modified": updated_history_sd.date_modified.isoformat(),
            }]
            return Response(response_data, status=status.HTTP_200_OK)

        # Save the user-edited version
        user_written_section_data_object = SectionData(
            section=section_object,
            data_type=gen_section_data_object.data_type,
            date_modified=datetime.datetime.utcnow(),
            content=content,
            is_generated=True,
            section_data_instruction=section_data_instruction,
        )
        user_written_section_data_object.save()

        # Generate corrected version for the directly edited section
        new_generated_section_data_object = SectionData(
            section=section_object,
            data_type=gen_section_data_object.data_type,
            date_modified=datetime.datetime.utcnow(),
            content=generate_updated_section_data(
                data_type,
                get_base64_image_from_section(section_object),
                content,
                gen_section_data_object.content,
                section_data_instruction,
            ),
            is_generated=False,
            section_data_instruction=section_data_instruction,
        )
        new_generated_section_data_object.save()

        response_section_data = []

        def process_related_section(
            sec,
            sec_data_type_num,
            img_1,
            init_text_1,
            user_text_1,
            instruction,
            result_1,
            img_2,
            init_text_2,
            user_written_sd_obj,
        ):
            """
            Worker function.
            Returns a response dict instead of mutating shared state.
            """
            try:
                updated_content = generate_updated_section_data_two_step(
                    sec_data_type_num,
                    img_1,
                    init_text_1,
                    user_text_1,
                    instruction,
                    result_1,
                    img_2,
                    init_text_2,
                )

                prev_sd = SectionData(
                    section=sec,
                    data_type=sec_data_type_num,
                    date_modified=datetime.datetime.utcnow(),
                    content=init_text_2,
                    is_generated=True,
                    section_data_instruction=instruction,
                    is_inDirectUpdate=True,
                    is_inDirectUpdate_SectionData=user_written_sd_obj,
                )
                prev_sd.save()

                new_sd = SectionData(
                    section=sec,
                    data_type=sec_data_type_num,
                    date_modified=datetime.datetime.utcnow(),
                    content=updated_content,
                    is_generated=False,
                    section_data_instruction="",
                )
                new_sd.save()

                return {
                    "sectionID": str(sec.id),
                    "section_data_id": str(new_sd.id),
                    "content": new_sd.content,
                    "data_type": new_sd.data_type,
                    "date_modified": new_sd.date_modified.isoformat(),
                }

            except Exception as e:
                logger.exception(f"Failed to update section {sec.id}: {e}")
                return None

        if update_type in {"type", "document"}:
            document = section_object.image.document
            image_ids = ImageModel.objects(document=document).distinct("id")

            if update_type == "type":
                sections = Section.objects(
                    image__in=image_ids,
                    id__ne=section_object.id,
                    type=section_object.type,
                )
            else:
                sections = Section.objects(
                    image__in=image_ids,
                    id__ne=section_object.id,
                )

            related_section_data = {}
            for sec in sections:
                prev_data = (
                    SectionData.objects(
                        section=sec,
                        data_type=gen_section_data_object.data_type,
                        is_generated=False,
                    )
                    .order_by("-date_modified")
                    .first()
                )
                if prev_data:
                    related_section_data[sec] = prev_data

            img1 = get_base64_image_from_section(section_object)

            work_items = []
            for sec, prev_data in related_section_data.items():
                img2 = get_base64_image_from_section(sec)
                work_items.append(
                    (
                        sec,
                        gen_section_data_object.data_type,  # always numeric
                        img1,
                        gen_section_data_object.content,
                        content,
                        section_data_instruction,
                        new_generated_section_data_object.content,
                        img2,
                        prev_data.content,
                        user_written_section_data_object,
                    )
                )

            with ThreadPoolExecutor(max_workers=16) as executor:
                futures = [
                    executor.submit(
                        process_related_section,
                        sec,
                        sec_data_type_num,
                        img_1,
                        init_text_1,
                        user_text_1,
                        instruction,
                        result_1,
                        img_2,
                        init_text_2,
                        user_written_sd_obj,
                    )
                    for (
                        sec,
                        sec_data_type_num,
                        img_1,
                        init_text_1,
                        user_text_1,
                        instruction,
                        result_1,
                        img_2,
                        init_text_2,
                        user_written_sd_obj,
                    ) in work_items
                ]

                for future in as_completed(futures):
                    try:
                        result = future.result()
                        if result is not None:
                            response_section_data.append(result)
                    except Exception as e:
                        logger.exception(f"Thread future failed: {e}")

        response_section_data.append(
            {
                "sectionID": str(section_id),
                "section_data_id": str(new_generated_section_data_object.id),
                "content": new_generated_section_data_object.content,
                "data_type": new_generated_section_data_object.data_type,
                "date_modified": new_generated_section_data_object.date_modified.isoformat(),
            }
        )

        return Response(response_section_data, status=status.HTTP_200_OK)
