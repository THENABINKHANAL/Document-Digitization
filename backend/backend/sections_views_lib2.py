import os
import cv2
import numpy as np
import layoutparser as lp
import datetime
from PIL import Image as PilImage
from django.conf import settings
from .models import ImageModel, Section, DocumentModel
from .section_data_views import process_section_data
from .remote_ml import RemoteLayoutModel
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
def merge_overlapping_boxes(boxes, merge_thresh=0.7):
    """
    Given a list of boxes (each = [x1, y1, x2, y2]),
    repeatedly merge any two boxes whose IoU > merge_thresh.
    Returns a new list of boxes where no two boxes overlap above merge_thresh.
    """
    if len(boxes) == 0:
        return []

    boxes = np.array(boxes, dtype=float)  # shape = (N, 4)
    # We will build a mask indicating which box-indices remain to be processed.
    remaining = set(range(len(boxes)))
    merged_boxes = []

    while remaining:
        i = remaining.pop()
        # Start a "cluster" with box i
        cluster_indices = {i}
        queue = [i]

        # BFS‐style: for each new box in cluster, look for others > merge_thresh
        while queue:
            current = queue.pop()
            x1_c, y1_c, x2_c, y2_c = boxes[current]
            area_c = (x2_c - x1_c + 1) * (y2_c - y1_c + 1)

            to_add = []
            for j in list(remaining):
                x1_j, y1_j, x2_j, y2_j = boxes[j]
                # Compute IoU between box current and box j:
                xx1 = max(x1_c, x1_j)
                yy1 = max(y1_c, y1_j)
                xx2 = min(x2_c, x2_j)
                yy2 = min(y2_c, y2_j)

                w = max(0.0, xx2 - xx1 + 1)
                h = max(0.0, yy2 - yy1 + 1)
                inter = w * h
                area_j = (x2_j - x1_j + 1) * (y2_j - y1_j + 1)
                union = area_c + area_j - inter
                iou = inter / union if union > 0 else 0

                if iou > merge_thresh:
                    to_add.append(j)
                    remaining.remove(j)

            # Add all newly found neighbors into cluster and queue
            for idx in to_add:
                cluster_indices.add(idx)
                queue.append(idx)

        # Merge all boxes in this cluster into one bounding box
        cluster_boxes = boxes[list(cluster_indices), :]
        x1_merge = np.min(cluster_boxes[:, 0])
        y1_merge = np.min(cluster_boxes[:, 1])
        x2_merge = np.max(cluster_boxes[:, 2])
        y2_merge = np.max(cluster_boxes[:, 3])
        merged_boxes.append([x1_merge, y1_merge, x2_merge, y2_merge])

    return merged_boxes


def non_max_suppression(blocks, overlap_thresh=0.0, merge_thresh=0.7):
    """
    blocks: list of (x1, y1, x2, y2, typ) tuples
    merge_thresh: IoU threshold above which two boxes are first merged into their union
    overlap_thresh: IoU threshold above which, after merging, one box is suppressed
    
    Returns: filtered list of (x1, y1, x2, y2, typ)
    """
    # 1) Drop any box with normalized height > 0.95
    filtered = []
    for b in blocks:
        x1, y1, x2, y2, typ = b
        height = abs(y2 - y1)
        if height <= 0.95:
            filtered.append(b)
    blocks = filtered

    if not blocks:
        return []

    # Separate geometry from types
    coords = [ [b[0], b[1], b[2], b[3]] for b in blocks ]
    types  = [ b[4] for b in blocks ]

    # 2) Merge overlapping boxes (by geometry only)
    merged_coords = merge_overlapping_boxes(coords, merge_thresh=merge_thresh)

    # Since some types may have been different among merged boxes, 
    # you can decide on a heuristic for 'typ'. 
    # For simplicity, we'll just assign 'typ' = None for merged boxes (or pick the first).
    merged_blocks = [ (x1, y1, x2, y2, None) for (x1, y1, x2, y2) in merged_coords ]

    # 3) Now run a standard NMS on the merged set, using overlap_thresh
    arr = np.array([[b[0], b[1], b[2], b[3]] for b in merged_blocks])
    x1 = arr[:, 0]
    y1 = arr[:, 1]
    x2 = arr[:, 2]
    y2 = arr[:, 3]

    areas = (x2 - x1 + 1) * (y2 - y1 + 1)
    order = areas.argsort()[::-1]  # largest‐area first

    keep_indices = []
    while order.size > 0:
        i = order[0]
        keep_indices.append(i)

        # Compute intersections with the rest
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])

        w = np.maximum(0.0, xx2 - xx1 + 1)
        h = np.maximum(0.0, yy2 - yy1 + 1)
        inter = w * h

        rem_areas = areas[order[1:]]
        union = areas[i] + rem_areas - inter
        iou = inter / union

        # Keep only those with IoU ≤ overlap_thresh
        inds = np.where(iou <= overlap_thresh)[0]
        order = order[inds + 1]  # shift by 1 because order[0] was consumed

    # Reconstruct the final list of (x1, y1, x2, y2, typ)
    result = []
    for idx in keep_indices:
        x1_m, y1_m, x2_m, y2_m, typ_m = merged_blocks[idx]
        result.append((x1_m, y1_m, x2_m, y2_m, typ_m))

    return result

def post_process(sorted_blocks, img_width, img_height):

    sorted_blocks = convert_blocks(sorted_blocks)

    #sorted_blocks = non_max_suppression(sorted_blocks)



    order = ['Table', 'Figure', 'Text']
    extended = resolve_overlaps(sorted_blocks, order)  
    
    sorted_blocks = sorted(extended, key=lambda b: (b[1], b[0]))
    extended = []
    for block in sorted_blocks:
        x1, y1, x2, y2, typ = block
        overlapping = any(
            (other[0] < x1) and 
            (not (other[1] >= y2 or other[3] <= y1))
            for other in sorted_blocks
            if other is not block
        )
        if not overlapping:
            x1 = 0.0

        overlapping = any(
            (other[1] < y1) and 
            (not (other[0] >= x2 or other[2] <= x1))
            for other in sorted_blocks
            if other is not block
        )
        if not overlapping:
            y1 = 0.0

        overlapping = any(
            (other[2] > x2) and 
            (not (other[1] >= y2 or other[3] <= y1))
            for other in sorted_blocks
            if other is not block
        )
        if not overlapping:
            x2 = img_width

        overlapping = any(
            (other[3] > y2) and 
            (not (other[0] >= x2 or other[2] <= x1))
            for other in sorted_blocks
            if other is not block
        )
        if not overlapping:
            y2 = img_height

        extended.append((x1, y1, x2, y2, typ))
    
    
    blocks = [list(b) for b in extended]

    for i, (x1, y1, x2, y2, typ) in enumerate(blocks):
        # skip if already flush to the top
        if y1 == 0.0:
            continue

        # find candidates above that *horizontally* overlap
        candidates = [
            (j, b) for j, b in enumerate(blocks)
            if j != i
            and b[3] <= y1                            # bottom of b is at or above this top
            and b[2] > x1 and b[0] < x2              # some horizontal overlap
        ]
        if not candidates:
            continue

        # pick the one with the largest b[3] (i.e. closest above)
        j_top, top_block = max(candidates, key=lambda item: item[1][3])
        y2_top = top_block[3]

        # compute half the gap
        gap = y1 - y2_top
        half = gap / 2

        # pull this block upward by half
        blocks[i][1] = y1 - half
        # push the top block downward by half
        blocks[j_top][3] = y2_top + half

    # convert back to tuples if you like
    extended = [tuple(b) for b in blocks]

    # — after your edge‐extensions you have:
    blocks = [list(b) for b in extended]

    # — 1) push/pull against the nearest‐above neighbor (you already have this) —
    for i, (x1, y1, x2, y2, typ) in enumerate(blocks):
        if y1 == 0.0:
            continue
        # find blocks whose bottom is ≤ this top, and that overlap horizontally
        candidates = [
            (j, b) for j, b in enumerate(blocks)
            if j != i
            and b[3] <= y1
            and b[2] > x1 and b[0] < x2
        ]
        if not candidates:
            continue
        j_top, top_block = max(candidates, key=lambda item: item[1][3])
        y2_top = top_block[3]
        gap = y1 - y2_top
        half = gap / 2
        blocks[i][1] = y1 - half
        blocks[j_top][3] = y2_top + half

    # — 2) half‐gap logic on the LEFT —
    for i, (x1, y1, x2, y2, typ) in enumerate(blocks):
        if x1 == 0.0:
            continue
        # find blocks whose right‐edge is ≤ this left, and that overlap vertically
        candidates = [
            (j, b) for j, b in enumerate(blocks)
            if j != i
            and b[2] <= x1
            and b[3] > y1 and b[1] < y2
        ]
        if not candidates:
            continue
        # nearest left = one with the largest b[2]
        j_left, left_block = max(candidates, key=lambda item: item[1][2])
        x2_left = left_block[2]
        gap = x1 - x2_left
        half = gap / 2
        # pull this block left by half
        blocks[i][0] = x1 - half
        # push the left neighbor right by half
        blocks[j_left][2] = x2_left + half

    # — 3) half‐gap logic on the RIGHT —
    for i, (x1, y1, x2, y2, typ) in enumerate(blocks):
        if x2 == img_width:
            continue
        # find blocks whose left‐edge is ≥ this right, overlapping vertically
        candidates = [
            (j, b) for j, b in enumerate(blocks)
            if j != i
            and b[0] >= x2
            and b[3] > y1 and b[1] < y2
        ]
        if not candidates:
            continue
        # nearest right = one with the smallest b[0]
        j_right, right_block = min(candidates, key=lambda item: item[1][0])
        x1_right = right_block[0]
        gap = x1_right - x2
        half = gap / 2
        # push this block right by half
        blocks[i][2] = x2 + half
        # pull the right neighbor left by half
        blocks[j_right][0] = x1_right - half

    # — finally, back to tuples if you prefer —

    # 1) Merge blocks vertically (top/bottom) if they share the same type and identical x1,x2
    blocks = [list(b) for b in extended]
    merged = True
    while merged:
        merged = False
        for i in range(len(blocks)):
            for j in range(i + 1, len(blocks)):
                x1_i, y1_i, x2_i, y2_i, typ_i = blocks[i]
                x1_j, y1_j, x2_j, y2_j, typ_j = blocks[j]
                # same type, same left/right, and one is directly above or below the other
                if (
                    typ_i == typ_j 
                    and x1_i == x1_j 
                    and x2_i == x2_j 
                    and (y2_i == y1_j or y2_j == y1_i)
                ):
                    new_y1 = min(y1_i, y1_j)
                    new_y2 = max(y2_i, y2_j)
                    # update block i to be the merged block
                    blocks[i] = [x1_i, new_y1, x2_i, new_y2, typ_i]
                    # remove block j
                    del blocks[j]
                    merged = True
                    break
            if merged:
                break

    # 2) Merge blocks horizontally (left/right) if they share the same type and identical y1,y2
    merged = True
    while merged:
        merged = False
        for i in range(len(blocks)):
            for j in range(i + 1, len(blocks)):
                x1_i, y1_i, x2_i, y2_i, typ_i = blocks[i]
                x1_j, y1_j, x2_j, y2_j, typ_j = blocks[j]
                # same type, same top/bottom, and one is directly to the left or right of the other
                if (
                    typ_i == typ_j 
                    and y1_i == y1_j 
                    and y2_i == y2_j 
                    and (x2_i == x1_j or x2_j == x1_i)
                ):
                    new_x1 = min(x1_i, x1_j)
                    new_x2 = max(x2_i, x2_j)
                    # update block i to be the merged block
                    blocks[i] = [new_x1, y1_i, new_x2, y2_i, typ_i]
                    # remove block j
                    del blocks[j]
                    merged = True
                    break
            if merged:
                break

    # convert back to tuples for the return
    extended = [tuple(b) for b in blocks]

    return tuple_to_dict(extended)

def process_sections(document_id=None, processing_context=None):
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
    processing_context = processing_context or {}
    export_html_path = processing_context.get("export_html_path")
    export_only = processing_context.get("export_only", False)

    # Ensure the sections folder exists.
    sections_folder = processing_context.get("sections_output_folder", os.path.join(settings.MEDIA_ROOT, 'sections'))
    os.makedirs(sections_folder, exist_ok=True)


    config_path  = "./lpmodel/models/config_publaynet.yaml"
    weights_path = "./lpmodel/models/model_final.pth"

    if not os.path.isfile(config_path):
        raise FileNotFoundError(f"Cannot find config: {config_path}")
    if not os.path.isfile(weights_path):
        raise FileNotFoundError(f"Cannot find weights: {weights_path}")
    score_threshold = 0.95

    label_map={0: "Text", 1: "Title", 2: "List", 3: "Table", 4: "Figure"}
    reverse_label_map = {value: key for key, value in label_map.items()}

    def create_local_model():
        return lp.Detectron2LayoutModel(
            config_path,
            model_path=weights_path,
            label_map=label_map,
            extra_config=["MODEL.ROI_HEADS.SCORE_THRESH_TEST", score_threshold],
            device="cpu",
        )

    if settings.ML_PROCESSING_BACKEND == "remote":
        lpModel = RemoteLayoutModel(create_local_model)
    elif settings.ML_PROCESSING_BACKEND == "local":
        lpModel = create_local_model()
    else:
        raise ValueError("ML_PROCESSING_BACKEND must be local or remote")


    cur_section_number = 0

    # Retrieve all images for the given document.
    if export_html_path and export_only:
        images_qs = processing_context.get("image_records", [])
    else:
        images_qs = ImageModel.objects(document=document_id)

    export_sections = []
    for img_obj in images_qs:
        if export_html_path and export_only:
            image_path = img_obj["image_path"]
            page_number = img_obj["page_number"]
            img_width = img_obj["width"]
            img_height = img_obj["height"]
        else:
            image_path = os.path.join(settings.MEDIA_ROOT, 'images', f"{img_obj.id}.png")

        if not os.path.exists(image_path):
            print(f"Image file {image_path} not found.")
            continue

        # Open the image using PIL.
        img_cv2 = cv2.imread(image_path)
        if img_cv2 is None:
            raise RuntimeError(f"Failed to load {image_path} via cv2.imread()")
        pil_img = PilImage.open(image_path)
        if not export_html_path:
            img_width, img_height = pil_img.size



        # Detect layout objects.
        if isinstance(lpModel, RemoteLayoutModel):
            layout = lpModel.detect(image_path, img_cv2)
        else:
            layout = lpModel.detect(img_cv2)


        #print("------------------")
        #print(sorted_blocks)
        #print("------------------")
        sorted_blocks = post_process(layout, img_width, img_height)
        #sorted_blocks = tuple_to_dict(convert_blocks(layout))

        #filtered_blocks = [
        #    block
        #    for block in sorted_blocks
        #    if block.get("type") in ("Table", "Figure")
        #]
        #sorted_blocks = filtered_blocks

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

            if export_html_path and export_only:
                section_filename = f"page_{page_number:04d}_section_{cur_section_number:04d}.png"
                section_path = os.path.join(sections_folder, section_filename)
                section_img.save(section_path, "PNG")
                export_sections.append({
                    "page_number": page_number,
                    "section_number": cur_section_number,
                    "type": section_type,
                    "section_path": section_path,
                })
                print(f"Saved section image {section_filename} to {section_path}")
                continue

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

    if isinstance(lpModel, RemoteLayoutModel):
        lpModel.close()

    if export_html_path and export_only:
        processing_context["sections_to_process"] = export_sections
        return process_section_data(document_id=None, processing_context=processing_context)

    process_section_data(document_id=document_id, processing_context=processing_context)

    try:
        document = DocumentModel.objects.get(id=document_id)
    except DocumentModel.DoesNotExist:
        print(f"Document with id {document_id} does not exist.")
        return
##
    document.file_status = 3
    document.save()

from dataclasses import dataclass
from typing import Optional
import datetime
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from .models import Section, SectionData
from bson.dbref import DBRef
from mongoengine.errors import DoesNotExist, ValidationError

@dataclass
class SectionHistory:
    section_id: str = None
    updated_using_history: bool = None
    section_data: SectionData = None
    user_update: Optional[SectionData] = None
    indirect_update_obj: Optional["SectionHistory"] = None   # <<-- quoted
    previous_state: Optional[SectionData] = None

    def to_dict(self) -> dict:
        base = {
            "section_id": self.section_id,
            "updated_using_history": self.updated_using_history,
            "section_data": {
                "id": str(self.section_data.id),
                "data_type": self.section_data.data_type,
                "date_modified": self.section_data.date_modified.isoformat(),
                "content": self.section_data.content,
                "status": self.section_data.status,
                "section_data_instruction": self.section_data.section_data_instruction,
                "denseDataType": self.section_data.denseDataType,
            },
            "user_update": None,
            "indirect_update_obj": None,
            "previous_state": None,
        }

        if self.user_update:
            base["user_update"] = {
                "id": str(self.user_update.id),
                "data_type": self.user_update.data_type,
                "date_modified": self.user_update.date_modified.isoformat(),
                "content": self.user_update.content,
                "status": self.user_update.status,
                "section_data_instruction": self.user_update.section_data_instruction,
                "denseDataType": self.user_update.denseDataType,
            }

        if self.indirect_update_obj:
            base["indirect_update_obj"] = self.indirect_update_obj.to_dict()

        if self.previous_state:
            base["previous_state"] = {
                "id": str(self.previous_state.id),
                "data_type": self.previous_state.data_type,
                "date_modified": self.previous_state.date_modified.isoformat(),
                "content": self.previous_state.content,
                "status": self.previous_state.status,
                "section_data_instruction": self.previous_state.section_data_instruction,
                "denseDataType": self.previous_state.denseDataType,
            }

        return base

    

class SectionHistoryView(APIView):
    """
    API endpoint that returns all generated SectionData for a given section.
    """

    def get(self, request, *args, **kwargs):
        # 1) grab sectionID from query params
        section_id = request.query_params.get('sectionID')
        if not section_id:
            return Response(
                {"error": "Missing sectionID query parameter."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # 2) fetch Section, 404 if not found
        try:
            section = Section.objects.get(id=section_id)
        except (Section.DoesNotExist, ValueError):
            return Response(
                {"error": f"Section with id={section_id} not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        # 3) query for is_generated=True, most recent first
        generated_qs = SectionData.objects.filter(
            section=section,
            is_generated=False,
            data_type=2
        ).order_by('-date_modified')

        # 4) serialize into list of dicts
        history = []
        for sd in generated_qs:
            section_history = SectionHistory()
            section_history.section_id = section_id
            section_history.section_data = sd
            last_saved_data= SectionData.objects(
                section=sd.section,
                data_type=2,
                date_modified__lte=sd.date_modified,
                id__ne=sd.id
            ).order_by('-date_modified').first()
            if last_saved_data and not last_saved_data.is_generated:
                section_history.updated_using_history = True
            else:
                section_history.updated_using_history = False
                section_history.previous_state = SectionData.objects(
                    section=sd.section,
                    is_generated=False,
                    data_type=2,
                    date_modified__lte=sd.date_modified,
                    id__ne=sd.id
                ).order_by('-date_modified').first()

                section_history.user_update = SectionData.objects(
                        section=sd.section,
                        is_generated=True,
                        data_type=2,
                        date_modified__lte=sd.date_modified,
                        id__ne=sd.id
                    ).order_by('-date_modified').first()

                if section_history.user_update:
                    raw_ref = section_history.user_update._data.get('is_inDirectUpdate_SectionData')
                    new_sd = None
                    if raw_ref is not None:
                        # pull out the actual id (DBRef.id or raw value)
                        ref_id = raw_ref.id if isinstance(raw_ref, DBRef) else raw_ref

                        try:
                            new_sd = SectionData.objects.get(id=ref_id)
                        except (DoesNotExist, ValidationError):
                            # either no document found or ref_id wasn't a valid ObjectId
                            new_sd = None

                    if new_sd:
                        indirectHistory = SectionHistory()
                        indirectHistory.section_id = str(new_sd.section.id)
                        indirectHistory.user_update = new_sd
                        indirectHistory.previous_state = SectionData.objects(
                            section=new_sd.section,
                            is_generated=False,
                            data_type=2,
                            date_modified__lte=new_sd.date_modified,
                            id__ne=new_sd.id
                        ).order_by('-date_modified').first()
                        indirectHistory.section_data = SectionData.objects(
                            section=new_sd.section,
                            is_generated=False,
                            data_type=2,
                            date_modified__gte=new_sd.date_modified,
                            id__ne=new_sd.id
                        ).order_by('date_modified').first()

                        section_history.indirect_update_obj = indirectHistory



            history.append(section_history.to_dict())

        # 5) return
        return Response(
            {"sectionID": section_id, "history": history},
            status=status.HTTP_200_OK
        )
