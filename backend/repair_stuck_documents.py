import argparse
import os


def parse_args():
    parser = argparse.ArgumentParser(
        description="Repair documents stuck in file_status=2 by rerunning server-side processing from saved images."
    )
    parser.add_argument(
        "--document-id",
        action="append",
        default=[],
        help="Specific document id to repair. Can be provided multiple times.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of stuck documents to repair.",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")

    import django

    django.setup()

    from backend.models import DocumentModel, ImageModel, Section
    from backend.images_views import process_images

    if args.document_id:
        documents = [DocumentModel.objects.get(id=document_id) for document_id in args.document_id]
    else:
        documents = list(DocumentModel.objects(file_status=2).order_by("date_uploaded"))
        if args.limit is not None:
            documents = documents[: args.limit]

    for document in documents:
        image_count = ImageModel.objects(document=document).count()
        section_count = Section.objects(image__in=ImageModel.objects(document=document).scalar("id")).count()

        print(
            f"Repairing document_id={document.id} "
            f"filename={document.filename} images={image_count} sections={section_count}"
        )

        if image_count == 0:
            print(f"SKIPPED: document_id={document.id} has no saved images")
            continue

        process_images(document_id=str(document.id), processing_context={})

        document.reload()
        print(f"DONE: document_id={document.id} file_status={document.file_status}")


if __name__ == "__main__":
    main()
