import os
import shutil
import cv2
import numpy as np
import pytesseract
from PIL import Image as PilImage  # PIL image for file I/O
from django.conf import settings
from .models import ImageModel  # Your Image model
from bson import ObjectId
from .sections_views_lib2 import process_sections
import io
from PIL import Image


def getImageRotation(img):
    """
    Determine the best rotation for an image based on OCR confidence.
    
    Args:
        img (PIL.Image.Image): The input image.
    
    Returns:
        int: The rotation angle (in degrees) that yields the highest OCR confidence.
    """
    # First, validate the incoming PIL Image by attempting to save to an in-memory buffer.
    try:
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        # Optionally, you could reload to ensure PIL can reopen it:
        # Image.open(buf).verify()
    except Exception as e:
        raise ValueError(f"Input PIL image appears invalid or corrupted: {e}")

    orientations = [0, 90, 180, 270]
    best_orientation = 0
    best_confidence = -1

    # Ensure PIL is in RGB mode before converting to OpenCV BGR
    if img.mode != "RGB":
        img = img.convert("RGB")

    # Convert from PIL (RGB) to OpenCV (BGR)
    try:
        original_img = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    except Exception as e:
        raise ValueError(f"Failed to convert PIL image to OpenCV format: {e}")

    custom_config = r'--psm 6 --oem 3 -c tessedit_char_blacklist="§"'

    for angle in orientations:
        # Rotate the OpenCV image
        if angle == 0:
            rotated_img = original_img
        elif angle == 90:
            rotated_img = cv2.rotate(original_img, cv2.ROTATE_90_CLOCKWISE)
        elif angle == 180:
            rotated_img = cv2.rotate(original_img, cv2.ROTATE_180)
        else:  # 270 degrees
            rotated_img = cv2.rotate(original_img, cv2.ROTATE_90_COUNTERCLOCKWISE)

        # Convert back to RGB numpy array
        rotated_rgb = cv2.cvtColor(rotated_img, cv2.COLOR_BGR2RGB)

        # Convert to PIL Image for pytesseract
        try:
            pil_for_ocr = Image.fromarray(rotated_rgb)
        except Exception as e:
            # If conversion fails, skip this orientation
            print(f"[Rotation {angle}] Failed to create PIL image from array: {e}")
            continue

        # Optionally validate the rotated image too
        try:
            buf2 = io.BytesIO()
            pil_for_ocr.save(buf2, format='PNG')
            buf2.seek(0)
            # Image.open(buf2).verify()
        except Exception as e:
            print(f"[Rotation {angle}] Rotated image seems invalid/corrupted: {e}")
            continue

        # Use pytesseract to compute OCR data with custom configuration.
        try:
            data = pytesseract.image_to_data(
                pil_for_ocr,
                config=custom_config,
                output_type=pytesseract.Output.DICT
            )
        except pytesseract.TesseractError as e:
            # Log relevant details and skip this orientation
            print(f"[Rotation {angle}] TesseractError: image size={pil_for_ocr.size}, mode={pil_for_ocr.mode}, error={e}")
            continue

        # Calculate average confidence for words that were recognized.
        # data['conf'] entries may be strings; skip '-1' which means no recognition.
        try:
            confidences = [float(conf) for conf in data.get('conf', []) if conf != '-1']
        except Exception as e:
            print(f"[Rotation {angle}] Unexpected format in confidences: {e}")
            confidences = []
        avg_conf = float(np.mean(confidences)) if confidences else 0.0

        # Update best if this orientation is better
        if avg_conf > best_confidence:
            best_confidence = avg_conf
            best_orientation = angle

    if best_confidence > 60:
        # You may also log the chosen orientation and confidence:
        print(f"Chosen rotation: {best_orientation}° with average OCR confidence {best_confidence:.2f}")
        return best_orientation
    else:
        return 0


def process_images(document_id=None, processing_context=None):
    """
    Processes all images for a given document:
    
      - Opens each saved image from disk.
      - Uses OCR-based analysis (getImageRotation) to determine if the image requires rotation.
      - If a rotation is needed, rotates the image and updates its width and height accordingly.
    
    Args:
        document_id (int): The ID of the document whose images need processing.
    """
    processing_context = processing_context or {}
    tesseract_path = settings.TESSERACT_CMD or shutil.which("tesseract")
    if not tesseract_path:
        raise RuntimeError("Tesseract executable not found. Set TESSERACT_CMD in .env.")
    pytesseract.pytesseract.tesseract_cmd = tesseract_path

    export_html_path = processing_context.get("export_html_path")
    export_only = processing_context.get("export_only", False)
    images_folder = processing_context.get("images_output_folder", os.path.join(settings.MEDIA_ROOT, 'images'))

    if export_html_path and export_only:
        image_records = processing_context.get("image_records", [])
        for image_record in image_records:
            image_path = image_record["image_path"]
            if not os.path.exists(image_path):
                print(f"File {image_path} not found.")
                continue

            pil_img = PilImage.open(image_path)
            rotation = getImageRotation(pil_img)
            if rotation != 0:
                img_array = np.array(pil_img)
                if rotation == 90:
                    rotated_array = cv2.rotate(img_array, cv2.ROTATE_90_CLOCKWISE)
                elif rotation == 180:
                    rotated_array = cv2.rotate(img_array, cv2.ROTATE_180)
                elif rotation == 270:
                    rotated_array = cv2.rotate(img_array, cv2.ROTATE_90_COUNTERCLOCKWISE)
                else:
                    rotated_array = img_array

                rotated_pil = PilImage.fromarray(rotated_array)
                rotated_pil.save(image_path, "PNG")
                new_width, new_height = rotated_pil.size
                image_record["width"] = new_width
                image_record["height"] = new_height

        return process_sections(document_id=None, processing_context=processing_context)

    images_qs = ImageModel.objects(document=ObjectId(document_id))

    for image_obj in images_qs:
        image_path = os.path.join(images_folder, f"{image_obj.id}.png")
        if not os.path.exists(image_path):
            print(f"File {image_path} not found for Image ID {image_obj.id}.")
            continue

        pil_img = PilImage.open(image_path)
        
        rotation = getImageRotation(pil_img)
        if rotation != 0:

            img_array = np.array(pil_img)
            if rotation == 90:
                rotated_array = cv2.rotate(img_array, cv2.ROTATE_90_CLOCKWISE)
            elif rotation == 180:
                rotated_array = cv2.rotate(img_array, cv2.ROTATE_180)
            elif rotation == 270:
                rotated_array = cv2.rotate(img_array, cv2.ROTATE_90_COUNTERCLOCKWISE)
            else:
                rotated_array = img_array

            rotated_pil = PilImage.fromarray(rotated_array)
            
            rotated_pil.save(image_path, "PNG")
            
            new_width, new_height = rotated_pil.size
            image_obj.width = new_width
            image_obj.height = new_height
            image_obj.save()

    return process_sections(document_id=document_id, processing_context=processing_context)


