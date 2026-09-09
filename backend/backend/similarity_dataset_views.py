import datetime
import json
import mimetypes
import random
from pathlib import Path

from bson import ObjectId
from django.conf import settings
from django.http import FileResponse, Http404
from PIL import Image, ImageOps
from rest_framework import status
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import DocumentModel, ImageModel, Section


APP_DIR = Path(settings.BASE_DIR).parent / "similarity_match_dataset_generator"
DEFAULT_APP_FILE = "index.html"
MAX_SAMPLES_PER_DOCUMENT = 10
THUMBNAIL_SIZE = (640, 640)
DATASET_STATE_PATH = APP_DIR / "exports" / "similarity_relevance_state.json"

_dataset_session = None


def _load_persisted_state():
    if not DATASET_STATE_PATH.is_file():
        return {"generated_at": None, "annotations": {}, "skips": {}}

    try:
        payload = json.loads(DATASET_STATE_PATH.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return {"generated_at": None, "annotations": {}, "skips": {}}

    annotations = {
        entry["sample_id"]: entry
        for entry in payload.get("annotations", [])
        if isinstance(entry, dict) and entry.get("sample_id")
    }
    skips = {
        entry["sample_id"]: entry
        for entry in payload.get("skips", [])
        if isinstance(entry, dict) and entry.get("sample_id")
    }
    return {
        "generated_at": payload.get("generated_at"),
        "annotations": annotations,
        "skips": skips,
    }


def _persist_state(session):
    DATASET_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": session["generated_at"],
        "annotations": list(session["annotations"].values()),
        "skips": list(session["skips"].values()),
    }
    temporary_path = DATASET_STATE_PATH.with_suffix(".tmp")
    temporary_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    temporary_path.replace(DATASET_STATE_PATH)


def _section_image_url(section_id):
    return f"{settings.MEDIA_URL}sections/{section_id}.png"


def _serialize_section(section):
    return {
        "section_id": str(section.id),
        "image_id": str(section.image.id),
        "page_number": section.image.image_number + 1,
        "section_number": section.section_number,
        "type": section.type,
        "bbox": {
            "top": section.top,
            "left": section.left,
            "width": section.width,
            "height": section.height,
        },
        "image_url": _section_image_url(section.id),
    }


def _build_document_samples(document):
    images = list(ImageModel.objects(document=document).order_by("image_number"))
    if not images:
        return None

    image_by_id = {str(image.id): image for image in images}
    sections = list(Section.objects(image__in=list(image_by_id.values())).order_by("section_number"))
    if not sections:
        return None

    sections_by_image = {}
    for section in sections:
        image_id = str(section.image.id)
        sections_by_image.setdefault(image_id, []).append(section)

    candidate_pages = [image for image in images if sections_by_image.get(str(image.id))]
    if not candidate_pages:
        return None

    shuffled_pages = candidate_pages[:]
    random.shuffle(shuffled_pages)
    sampled_pages = shuffled_pages[:MAX_SAMPLES_PER_DOCUMENT]

    serialized_candidates = [_serialize_section(section) for section in sections]
    samples = []
    for image in sampled_pages:
        page_sections = sections_by_image.get(str(image.id), [])
        if not page_sections:
            continue

        target_section = random.choice(page_sections)
        target_section_id = str(target_section.id)
        sample_id = f"{document.id}:{image.id}:{target_section.id}"
        candidates = [
            section_data
            for section_data in serialized_candidates
            if section_data["section_id"] != target_section_id
        ]
        random.shuffle(candidates)
        samples.append(
            {
                "sample_id": sample_id,
                "document_id": str(document.id),
                "document_filename": document.filename,
                "source_page_number": image.image_number + 1,
                "target": _serialize_section(target_section),
                "candidates": candidates,
            }
        )

    if not samples:
        return None

    return {
        "document_id": str(document.id),
        "filename": document.filename,
        "sample_count": len(samples),
        "samples": samples,
    }


def _build_session():
    documents = []
    for document in DocumentModel.objects.all().order_by("id"):
        payload = _build_document_samples(document)
        if payload:
            documents.append(payload)

    persisted_state = _load_persisted_state()
    return {
        "generated_at": datetime.datetime.utcnow().isoformat(),
        "documents": documents,
        "annotations": persisted_state["annotations"],
        "skips": persisted_state["skips"],
    }


def _get_session(regenerate=False):
    global _dataset_session
    if regenerate or _dataset_session is None:
        _dataset_session = _build_session()
    return _dataset_session


def _find_sample(session, sample_id):
    for document in session["documents"]:
        for sample in document["samples"]:
            if sample["sample_id"] == sample_id:
                return document, sample
    return None, None


def _safe_app_path(asset_path):
    requested = (APP_DIR / asset_path).resolve()
    app_root = APP_DIR.resolve()
    if app_root not in requested.parents and requested != app_root:
        raise Http404("Invalid app path.")
    if not requested.exists() or not requested.is_file():
        raise Http404("App asset not found.")
    return requested


class SimilarityDatasetSessionView(APIView):
    def get(self, request, *args, **kwargs):
        regenerate = str(request.query_params.get("regenerate", "")).lower() in {"1", "true", "yes"}
        session = _get_session(regenerate=regenerate)
        documents = []
        for document in session["documents"]:
            samples = []
            for sample in document["samples"]:
                annotation = session["annotations"].get(sample["sample_id"])
                skip_info = session["skips"].get(sample["sample_id"])
                samples.append(
                    {
                        **sample,
                        "is_saved": annotation is not None,
                        "saved_at": annotation["saved_at"] if annotation else None,
                        "is_skipped": skip_info is not None,
                        "skipped_at": skip_info["skipped_at"] if skip_info else None,
                    }
                )

            documents.append(
                {
                    "document_id": document["document_id"],
                    "filename": document["filename"],
                    "sample_count": document["sample_count"],
                    "saved_count": sum(1 for sample in samples if sample["is_saved"]),
                    "skipped_count": sum(1 for sample in samples if sample["is_skipped"]),
                    "samples": samples,
                }
            )

        return Response(
            {
                "generated_at": session["generated_at"],
                "document_count": len(documents),
                "annotation_count": len(session["annotations"]),
                "documents": documents,
            },
            status=status.HTTP_200_OK,
        )


class SimilarityDatasetSaveView(APIView):
    def post(self, request, *args, **kwargs):
        session = _get_session()
        sample_id = request.data.get("sample_id")
        selected_section_ids = request.data.get("selected_section_ids")

        if not sample_id:
            return Response({"error": "Missing 'sample_id'."}, status=status.HTTP_400_BAD_REQUEST)
        if not isinstance(selected_section_ids, list):
            return Response(
                {"error": "'selected_section_ids' must be a list."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        _, sample = _find_sample(session, sample_id)
        if sample is None:
            return Response({"error": "Sample not found."}, status=status.HTTP_404_NOT_FOUND)

        candidate_ids = [candidate["section_id"] for candidate in sample["candidates"]]
        selected_id_set = set(selected_section_ids)
        if len(selected_id_set) != len(selected_section_ids):
            return Response(
                {"error": "'selected_section_ids' cannot contain duplicates."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not selected_id_set.issubset(set(candidate_ids)):
            return Response(
                {"error": "Every selected section must be a candidate in this sample."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        saved_at = datetime.datetime.utcnow().isoformat()
        session["annotations"][sample_id] = {
            "task_type": "binary_relevance_selection",
            "sample_id": sample_id,
            "document_id": sample["document_id"],
            "target_section_id": sample["target"]["section_id"],
            "candidate_section_ids": candidate_ids,
            "selected_section_ids": [
                section_id for section_id in candidate_ids if section_id in selected_id_set
            ],
            "non_relevant_section_ids": [
                section_id for section_id in candidate_ids if section_id not in selected_id_set
            ],
            "saved_at": saved_at,
        }
        session["skips"].pop(sample_id, None)
        _persist_state(session)

        return Response(
            {
                "sample_id": sample_id,
                "saved_at": saved_at,
                "annotation": session["annotations"][sample_id],
            },
            status=status.HTTP_200_OK,
        )


class SimilarityDatasetSkipView(APIView):
    def post(self, request, *args, **kwargs):
        session = _get_session()
        sample_id = request.data.get("sample_id")
        if not sample_id:
            return Response({"error": "Missing 'sample_id'."}, status=status.HTTP_400_BAD_REQUEST)

        _, sample = _find_sample(session, sample_id)
        if sample is None:
            return Response({"error": "Sample not found."}, status=status.HTTP_404_NOT_FOUND)

        skipped_at = datetime.datetime.utcnow().isoformat()
        session["skips"][sample_id] = {
            "sample_id": sample_id,
            "document_id": sample["document_id"],
            "target_section_id": sample["target"]["section_id"],
            "skipped_at": skipped_at,
        }
        _persist_state(session)

        return Response(
            {
                "sample_id": sample_id,
                "skipped_at": skipped_at,
            },
            status=status.HTTP_200_OK,
        )


class SimilarityDatasetStateView(APIView):
    renderer_classes = [JSONRenderer]

    def perform_content_negotiation(self, request, force=False):
        return JSONRenderer(), "application/json"

    def get(self, request, *args, **kwargs):
        if _dataset_session is None:
            persisted_state = _load_persisted_state()
            generated_at = persisted_state["generated_at"]
            annotations = persisted_state["annotations"]
            skips = persisted_state["skips"]
        else:
            generated_at = _dataset_session["generated_at"]
            annotations = _dataset_session["annotations"]
            skips = _dataset_session["skips"]

        return Response(
            {
                "generated_at": generated_at,
                "annotations": list(annotations.values()),
                "skips": list(skips.values()),
            },
            status=status.HTTP_200_OK,
        )


class SimilarityDatasetThumbnailView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request, section_id, *args, **kwargs):
        if not ObjectId.is_valid(section_id):
            raise Http404("Invalid section id.")

        source_path = Path(settings.MEDIA_ROOT) / "sections" / f"{section_id}.png"
        if not source_path.is_file():
            raise Http404("Section image not found.")

        thumbnail_dir = Path(settings.MEDIA_ROOT) / "section_thumbnails"
        thumbnail_dir.mkdir(parents=True, exist_ok=True)
        thumbnail_path = thumbnail_dir / f"{section_id}.jpg"

        if not thumbnail_path.exists() or thumbnail_path.stat().st_mtime < source_path.stat().st_mtime:
            with Image.open(source_path) as source_image:
                thumbnail = ImageOps.exif_transpose(source_image)
                thumbnail.thumbnail(THUMBNAIL_SIZE, Image.Resampling.LANCZOS)
                if thumbnail.mode != "RGB":
                    rgb_thumbnail = Image.new("RGB", thumbnail.size, "white")
                    if "A" in thumbnail.getbands():
                        rgb_thumbnail.paste(thumbnail, mask=thumbnail.getchannel("A"))
                    else:
                        rgb_thumbnail.paste(thumbnail)
                    thumbnail = rgb_thumbnail
                thumbnail.save(thumbnail_path, format="JPEG", quality=82, optimize=True)

        return FileResponse(thumbnail_path.open("rb"), content_type="image/jpeg")


class SimilarityDatasetAppView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request, asset_path=DEFAULT_APP_FILE, *args, **kwargs):
        asset_path = asset_path or DEFAULT_APP_FILE
        file_path = _safe_app_path(asset_path)
        content_type, _ = mimetypes.guess_type(str(file_path))
        return FileResponse(file_path.open("rb"), content_type=content_type or "application/octet-stream")
