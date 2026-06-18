import datetime

from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from mongoengine.errors import DoesNotExist, ValidationError

from .models import Review, SectionData


def _parse_review_date(raw_value):
    if not raw_value:
        return datetime.datetime.utcnow()

    if isinstance(raw_value, datetime.datetime):
        return raw_value

    if isinstance(raw_value, str):
        dt = parse_datetime(raw_value)
        if dt is not None:
            return dt

        d = parse_date(raw_value)
        if d is not None:
            return datetime.datetime.combine(d, datetime.time.min)

        # Handle common ISO format with trailing Z in case parse_datetime misses it
        try:
            return datetime.datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
        except ValueError:
            pass

    raise ValueError("Invalid date format")


def _infer_review_metadata(section_data):
    """
    Infer review metadata from SectionData history.

    updateType mapping:
      1 = Prompt
      2 = Example (history / example-based)
      3 = PromptAndExample (indirect propagated update)
    """

    # "Use history" path creates a final (non-generated) record immediately after another final record.
    last_saved_data = SectionData.objects(
                    section=section_data.section,
                    is_generated=False,
                    data_type=section_data.data_type,
                    date_modified__lte=section_data.date_modified,
                    id__ne=section_data.id
                ).order_by('-date_modified').first()


    indirect_updates_qs = SectionData.objects(
        is_generated=False,
        is_inDirectUpdate=True,
        is_inDirectUpdate_SectionData=section_data
    )
    has_multisection_change = indirect_updates_qs.count() > 0

    if last_saved_data is not None and last_saved_data.content != section_data.content:
        if section_data.section_data_instruction:
            return 3, has_multisection_change
        else:
            return 2, has_multisection_change
    return 1, has_multisection_change


def _build_review_summary():
    summary = {
        1: {"updateType": 1, "totalReviews": 0, "isMultiSectionChange": 0},
        2: {"updateType": 2, "totalReviews": 0, "isMultiSectionChange": 0},
        3: {"updateType": 3, "totalReviews": 0, "isMultiSectionChange": 0},
    }

    for review in Review.objects():
        update_type = review.updateType
        if update_type not in summary:
            summary[update_type] = {
                "updateType": update_type,
                "totalReviews": 0,
                "isMultiSectionChange": 0,
            }

        summary[update_type]["totalReviews"] += 1
        if review.isMultiSectionChange:
            summary[update_type]["isMultiSectionChange"] += 1

    return [summary[key] for key in sorted(summary.keys())]


class ReviewView(APIView):
    """
    Save a review for a SectionData record.
    Expected body:
      - section_data_id
      - review_text
      - score (or sxore)
      - date (optional; ISO string)
      - issue
    """

    def get(self, request, *args, **kwargs):
        issues = Review.objects.distinct("issue")
        unique_issues = sorted(
            [issue for issue in issues if isinstance(issue, str) and issue.strip()],
            key=str.lower
        )

        return Response(
            {"issues": unique_issues},
            status=status.HTTP_200_OK
        )

    def post(self, request, *args, **kwargs):
        data = request.data or {}

        section_data_id = data.get("section_data_id") or data.get("sectionDataId")
        review_text = data.get("review_text") or data.get("reviewText")
        score = data.get("score", data.get("sxore"))
        issue = data.get("issue")
        raw_date = data.get("date")

        missing_fields = [
            field_name for field_name, value in (
                ("section_data_id", section_data_id),
                ("review_text", review_text),
                ("score", score),
                ("issue", issue),
            )
            if value in (None, "")
        ]
        if missing_fields:
            return Response(
                {"error": f"Missing required fields: {', '.join(missing_fields)}"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            section_data = SectionData.objects.get(id=section_data_id)
        except (DoesNotExist, ValidationError, ValueError):
            return Response(
                {"error": f"SectionData with id={section_data_id} not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        try:
            review_date = _parse_review_date(raw_date)
        except ValueError:
            return Response(
                {"error": "Invalid date. Use an ISO datetime/date string."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            score_value = int(score)
        except (TypeError, ValueError):
            return Response(
                {"error": "score must be a number."},
                status=status.HTTP_400_BAD_REQUEST
            )

        update_type, is_multi_section_change = _infer_review_metadata(section_data)

        review = Review(
            section_data=section_data,
            review_text=review_text,
            score=score_value,
            date=review_date,
            issue=issue,
            updateType=update_type,
            isMultiSectionChange=is_multi_section_change,
        )
        review.save()

        return Response(
            {
                "reviewCounts": _build_review_summary(),
            },
            status=status.HTTP_201_CREATED
        )
