import logging

from django.core.exceptions import ImproperlyConfigured


logger = logging.getLogger(__name__)


def migrate_section_data_user_flag():
    """Rename the legacy SectionData user-change flag safely and idempotently."""
    from .models import SectionData

    collection = SectionData._get_collection()
    old_field = "is_generated"
    new_field = "is_change_from_user"

    records_with_both = list(
        collection.find(
            {old_field: {"$exists": True}, new_field: {"$exists": True}},
            {old_field: 1, new_field: 1},
        )
    )
    conflicting_ids = [
        str(record["_id"])
        for record in records_with_both
        if record[old_field] != record[new_field]
    ]
    if conflicting_ids:
        preview = ", ".join(conflicting_ids[:10])
        raise ImproperlyConfigured(
            "SectionData user-change migration found conflicting old and new "
            f"values in {len(conflicting_ids)} record(s): {preview}"
        )

    if records_with_both:
        duplicate_ids = [record["_id"] for record in records_with_both]
        collection.update_many(
            {"_id": {"$in": duplicate_ids}},
            {"$unset": {old_field: ""}},
        )

    result = collection.update_many(
        {old_field: {"$exists": True}, new_field: {"$exists": False}},
        {"$rename": {old_field: new_field}},
    )
    if records_with_both or result.modified_count:
        logger.info(
            "SectionData user flag migration renamed %d record(s) and cleaned "
            "%d duplicate legacy field(s).",
            result.modified_count,
            len(records_with_both),
        )

    return {
        "renamed": result.modified_count,
        "duplicates_cleaned": len(records_with_both),
    }
