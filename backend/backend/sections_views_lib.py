import os
import cv2
import numpy as np
import layoutparser as lp
import datetime
from PIL import Image as PilImage
from django.conf import settings
from .models import ImageModel, Section, DocumentModel
from .section_data_views import process_section_data
from .layout_postprocessing import expand_layout_boxes
from typing import List, Tuple

Rect = Tuple[float, float, float, float, str]

def shrink_rect(r: Rect, p: Rect) -> Rect:
    """
    Shrink rectangle r so it no longer overlaps p.
    Chooses the minimal shrink along the smaller overlap dimension.
    """
    x1, y1, x2, y2, label = r
    px1, py1, px2, py2, _ = p

    # compute intersection
    ix1, iy1 = max(x1, px1), max(y1, py1)
    ix2, iy2 = min(x2, px2), min(y2, py2)
    if ix1 >= ix2 or iy1 >= iy2:
        # no overlap
        return r

    overlap_w = ix2 - ix1
    overlap_h = iy2 - iy1

    # shrink along smaller dimension
    if overlap_w < overlap_h:
        # shrink horizontally
        # decide whether to cut off left or right
        if x1 < px1 < x2:
            # p intrudes from the right side → move r.x2 to p.x1
            x2 = px1
        else:
            # p intrudes from the left side → move r.x1 to p.x2
            x1 = px2
    else:
        # shrink vertically
        if y1 < py1 < y2:
            # p intrudes from below → move r.y2 to p.y1
            y2 = py1
        else:
            # p intrudes from above → move r.y1 to p.y2
            y1 = py2

    # ensure we didn’t invert the box
    if x2 <= x1 or y2 <= y1:
        # fully overlapped → zero‐area box, drop it by returning a degenerate rect
        return (0,0,0,0,label)
    return (x1, y1, x2, y2, label)

def resolve_overlaps(rects: List[Rect], priority: List[str]) -> List[Rect]:
    """
    Return a new list of rects where no two boxes overlap.
    Higher-priority labels (earlier in `priority`) keep their full region,
    and lower-priority or later boxes are shrunk to avoid overlap.
    """
    # build a map from label → priority index (smaller is higher priority)
    prio_map = {label: i for i, label in enumerate(priority)}
    # if a label isn’t in the map, give it lowest priority
    default_prio = len(priority)

    # attach original index for tie-breaking among equals
    rects_with_idx = [
        (r[0], r[1], r[2], r[3], r[4], i)
        for i, r in enumerate(rects)
    ]

    # sort by (priority, original index)
    rects_with_idx.sort(key=lambda r: (prio_map.get(r[4], default_prio), r[5]))

    kept: List[Rect] = []
    for x1, y1, x2, y2, label, _ in rects_with_idx:
        curr = (x1, y1, x2, y2, label)
        # shrink against each already‐kept rect
        for prev in kept:
            curr = shrink_rect(curr, prev)
            # if it collapsed entirely, stop
            if curr[0] == curr[2] or curr[1] == curr[3]:
                break
        # add it if it still has area
        if curr[0] < curr[2] and curr[1] < curr[3]:
            kept.append(curr)

    return kept

def convert_blocks(blocks):
    # Assume each block has .coordinates (list of 4 floats) and .type (string)
    result = [
        (
            block.coordinates[0],
            block.coordinates[1],
            block.coordinates[2],
            block.coordinates[3],
            block.type
        )
        for block in blocks
    ]
    return result

# Example usage:
class Block:
    def __init__(self, coordinates, block_type):
        self.coordinates = coordinates
        self.type = block_type

def tuple_to_dict(block_tuples):
    result = []
    for block_tuple in block_tuples:
        left, top, right, bottom, block_type = block_tuple
        block_dict = {
            "coordinates": [left, top, right, bottom],
            "type": block_type
        }
        result.append(block_dict)
    return result

def non_max_suppression(blocks, overlap_thresh=0.3):
    """
    blocks: list of (x1, y1, x2, y2, typ) tuples
    overlap_thresh: IoU threshold above which one box is suppressed
    returns: filtered list of blocks
    """
    if not blocks:
        return []

    # convert to array for vectorized ops
    arr = np.array([[b[0], b[1], b[2], b[3]] for b in blocks])
    types = [b[4] for b in blocks]

    x1 = arr[:,0]
    y1 = arr[:,1]
    x2 = arr[:,2]
    y2 = arr[:,3]

    # compute areas
    areas = (x2 - x1 + 1) * (y2 - y1 + 1)
    # if you had scores, sort by score; here we just sort by area (largest first)
    order = areas.argsort()[::-1]

    keep = []
    while order.size > 0:
        i = order[0]
        keep.append(i)

        # compute intersection coords
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])

        # compute width/height of overlap
        w = np.maximum(0.0, xx2 - xx1 + 1)
        h = np.maximum(0.0, yy2 - yy1 + 1)
        inter = w * h

        # compute IoU = inter / (area_i + area_j - inter)
        rem_areas = areas[order[1:]]
        union = (areas[i] + rem_areas - inter)
        iou = inter / union

        # keep only those with IoU ≤ threshold
        inds = np.where(iou <= overlap_thresh)[0]
        order = order[inds + 1]  # +1 because we sliced off order[0] earlier

    # reconstruct list of boxes we kept
    return [blocks[idx] for idx in keep]

def post_process(sorted_blocks, img_width, img_height):
    """Merge horizontal overlaps, then expand regions to cover the page."""
    return expand_layout_boxes(sorted_blocks, img_width, img_height)

def process_sections(document_id):
    """
    For each image associated with the document, this function:
      - Runs the LayoutParser model to detect sections.
      - Extracts the bounding box of each detected section.
      - Crops the section from the image.
      - Saves the cropped section in the media/sections folder with a filename equal to the Section id.
      - Creates a Section record in the database with the bounding box coordinates, section type, and timestamp.
    
    Args:
        document_id (int): The ID of the document whose images will be processed.
    """
    # Ensure the sections folder exists.
    sections_folder = os.path.join(settings.MEDIA_ROOT, 'sections')
    os.makedirs(sections_folder, exist_ok=True)

    local_config = os.path.join(settings.BASE_DIR, 'publaynet_models', 'faster_rcnn_R_50_FPN_3x', 'config.yml')

    # Initialize the LayoutParser model with PubLayNet configuration.
    lpModel = lp.models.Detectron2LayoutModel(
        local_config,
        extra_config=["MODEL.ROI_HEADS.SCORE_THRESH_TEST", 0.95],
        label_map={0: "Text", 1: "Title", 2: "List", 3: "Table", 4: "Figure"}
    )
    label_map={0: "Text", 1: "Title", 2: "List", 3: "Table", 4: "Figure"}
    reverse_label_map = {value: key for key, value in label_map.items()}

    cur_section_number = 0

    # Retrieve all images for the given document.
    images_qs = ImageModel.objects(document=document_id)
    for img_obj in images_qs:
        # Construct the full path to the saved image (assuming images are stored as "<image_id>.jpg" in media/images).
        image_path = os.path.join(settings.MEDIA_ROOT, 'images', f"{img_obj.id}.png")
        if not os.path.exists(image_path):
            print(f"Image file {image_path} not found for Image ID {img_obj.id}.")
            continue

        img_cv2 = cv2.imread(image_path)
        if img_cv2 is None:
            raise RuntimeError(f"Failed to load {image_path} via cv2.imread()")
        # Open the image using PIL.
        pil_img = PilImage.open(image_path)
        img_width, img_height = pil_img.size


        # Detect layout objects.
        layout = lpModel.detect(img_cv2)


        #print("------------------")
        #print(sorted_blocks)
        #print("------------------")
        sorted_blocks = post_process(layout, img_width, img_height)
        #sorted_blocks = tuple_to_dict(convert_blocks(layout))

        # Sort blocks for this layout by top then left.
        sorted_blocks = sorted(sorted_blocks, key=lambda block: (block["coordinates"][1], block["coordinates"][0]))

        if len(sorted_blocks)==0:
            sorted_blocks = [{
                "coordinates": [0,0, img_width, img_height],
                "type": "Text"
            }]
        # Process each sorted block.
        for block in sorted_blocks:
            # Expecting block.coordinates to return [x1, y1, x2, y2].
            coords = block["coordinates"]
            if not coords or len(coords) != 4:
                print(f"Invalid coordinates for block: {coords}")
                continue

            left = coords[0]
            top = coords[1]
            right = coords[2]
            bottom = coords[3]
            section_width = right - left
            section_height = bottom - top


            section_type = reverse_label_map[block["type"]]

            # Crop the section from the original PIL image.
            section_img = pil_img.crop((left, top, right, bottom))
            cur_section_number += 1

            # Create a new Section record in the database. Save it first to generate an ID.
            new_section = Section(
                image=img_obj,
                left=left / img_obj.width,
                top=top / img_obj.height,
                width=section_width / img_obj.width,
                height=section_height / img_obj.height,
                type=section_type,
                date_created=datetime.datetime.utcnow(),
                section_number=cur_section_number
            )
            new_section.save()
            # Use the new section's ID as the file name.
            section_filename = f"{new_section.id}.png"
            section_path = os.path.join(sections_folder, section_filename)

            # Save the cropped section image to disk.
            section_img.save(section_path, "PNG")
            print(f"Saved section image {section_filename} to {section_path}")

    #process_section_data(document_id=document_id)

    try:
        document = DocumentModel.objects.get(id=document_id)
    except DocumentModel.DoesNotExist:
        print(f"Document with id {document_id} does not exist.")
        return
##
    document.file_status = 3
    document.save()