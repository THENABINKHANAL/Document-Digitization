import os
import math
import datetime
import tempfile
import shutil
import shutil as shutil_lib
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.generics import ListAPIView
from .serializers import DocumentSerializer
import math
from pdf2image import convert_from_path
from PIL import Image as PilImage
from django.conf import settings
from .models import DocumentModel, ImageModel, Section, SectionData, SectionEmbedding, SectionImageEmbedding
import threading
from .images_views import process_images


def create_document_from_local_pdf(source_pdf_path):
    filename = os.path.basename(source_pdf_path)
    filename_parts = filename.rsplit('.', 1)
    if len(filename_parts) > 1:
        name_without_ext = filename_parts[0]
        extension = filename_parts[1]
    else:
        name_without_ext = filename
        extension = ''

    document = DocumentModel(
        filename=name_without_ext,
        size_in_kb=math.ceil(os.path.getsize(source_pdf_path) / 1024),
        extension=extension,
        file_status=1,
        upload_instruction="",
        original_pdf_process_instruction="",
    )
    document.save()

    file_directory = os.path.join(settings.MEDIA_ROOT, 'documents')
    os.makedirs(file_directory, exist_ok=True)

    new_filename = f"{document.id}.{extension}" if extension else str(document.id)
    stored_pdf_path = os.path.join(file_directory, new_filename)
    shutil_lib.copy2(source_pdf_path, stored_pdf_path)

    return document, stored_pdf_path


def process_pdf(file_path, document_id=None, dpi=300, processing_context=None):
    processing_context = processing_context or {}
    if document_id and "upload_instruction" not in processing_context:
        try:
            document = DocumentModel.objects.get(id=document_id)
            processing_context["upload_instruction"] = document.upload_instruction or ""
        except DocumentModel.DoesNotExist:
            processing_context["upload_instruction"] = ""
    poppler_path = os.path.join(settings.BASE_DIR, 'poppler-23.11.0', 'Library', 'bin')
    pages = convert_from_path(file_path, dpi=dpi, poppler_path=poppler_path)
    if not pages:
        print("No pages found in the PDF!")
        return
    page_count = len(pages)

    export_html_path = processing_context.get("export_html_path")
    export_only = processing_context.get("export_only", False)
    if export_html_path and export_only:
        created_temp_root = False
        temp_root = processing_context.get("temp_root")
        if not temp_root:
            temp_root = tempfile.mkdtemp(prefix="pdf_export_", dir=settings.MEDIA_ROOT)
            processing_context["temp_root"] = temp_root
            created_temp_root = True

        images_output_folder = processing_context.get("images_output_folder")
        if not images_output_folder:
            images_output_folder = os.path.join(temp_root, "images")
            os.makedirs(images_output_folder, exist_ok=True)
            processing_context["images_output_folder"] = images_output_folder

        try:
            image_records = []
            for i, page in enumerate(pages):
                width, height = page.size
                new_image_path = os.path.join(images_output_folder, f"page_{i:04d}.png")
                page.save(new_image_path, "PNG")
                image_records.append({
                    "page_number": i + 1,
                    "image_number": i,
                    "width": width,
                    "height": height,
                    "image_path": new_image_path,
                })

            processing_context["image_records"] = image_records
            process_images(document_id=None, processing_context=processing_context)
            return {"page_count": page_count}
        finally:
            if created_temp_root:
                shutil.rmtree(temp_root, ignore_errors=True)

    images_output_folder = os.path.join(settings.MEDIA_ROOT, 'images')
    os.makedirs(images_output_folder, exist_ok=True)

    try:
        document = DocumentModel.objects.get(id=document_id)
    except DocumentModel.DoesNotExist:
        print(f"Document with id {document_id} does not exist.")
        return

    for i, page in enumerate(pages):
        width, height = page.size

        image_obj = ImageModel(
            document=document,
            image_number=i,
            width=width,
            height=height
        )
        image_obj.save()
        new_image_filename = f"{image_obj.id}.png"
        new_image_path = os.path.join(images_output_folder, new_image_filename)

        page.save(new_image_path, "PNG")


    document.file_status = 2
    document.save()

    process_images(document_id=document_id, processing_context=processing_context)
    return {"page_count": page_count}



class DocumentUploadView(APIView):
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request, format=None):
        uploaded_file = request.FILES.get('file')
        upload_instruction = (request.data.get('upload_instruction') or '').strip()
        if not uploaded_file:
            return Response({"error": "No file provided."}, status=status.HTTP_400_BAD_REQUEST)
        
        # Safely split filename and extension.
        original_filename = uploaded_file.name
        filename_parts = original_filename.rsplit('.', 1)
        if len(filename_parts) > 1:
            name_without_ext = filename_parts[0]
            extension = filename_parts[1]
        else:
            name_without_ext = original_filename
            extension = ''

        # Prepare data for the document model (file field is not part of the serializer)
        data = {
            'filename': name_without_ext,
            'size_in_kb': math.ceil(uploaded_file.size / 1024),
            'extension': extension,
            'file_status': 1,
            'upload_instruction': upload_instruction,
            'original_pdf_process_instruction': upload_instruction,
        }

        serializer = DocumentSerializer(data=data)
        if serializer.is_valid():
            # Save document data (this creates an instance and assigns an id)
            instance = serializer.save()

            # Build the target directory path (MEDIA_ROOT/documents)
            file_directory = os.path.join(settings.MEDIA_ROOT, 'documents')
            os.makedirs(file_directory, exist_ok=True)

            # Construct the new filename using the document id (include extension if available)
            new_filename = f"{instance.id}.{extension}" if extension else str(instance.id)
            file_path = os.path.join(file_directory, new_filename)

            # Save the uploaded file to disk
            with open(file_path, 'wb+') as destination:
                for chunk in uploaded_file.chunks():
                    destination.write(chunk)

            thread = threading.Thread(
                target=process_pdf,
                args=(file_path, instance.id),
                kwargs={"processing_context": {"upload_instruction": upload_instruction}},
            )
            thread.daemon = True  # Optional: ensures the thread won't prevent the process from exiting.
            thread.start()

            return Response(serializer.data, status=status.HTTP_201_CREATED)
        
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class DocumentListView(ListAPIView):
    serializer_class = DocumentSerializer
    pagination_class = None

    def get_queryset(self):
        return DocumentModel.objects.all().order_by('-id')


class DocumentDetaillView(APIView):
    """
    GET already handled by GetDocumentView; here we add DELETE to remove a document,
    its DB children (via CASCADE) and its files on disk.
    """
    def delete(self, request, document_id):
        # 1. Fetch document
        try:
            document = DocumentModel.objects.get(id=document_id)
        except DocumentModel.DoesNotExist:
            return Response({"error": "Document not found."}, status=status.HTTP_404_NOT_FOUND)

        # 2. Delete associated files on disk:
        #    a) PDF file
        #    b) Generated images
        # Note: match the logic/path used when saving
        # PDF path:
        extension = document.extension or ''
        filename = f"{document.id}.{extension}" if extension else str(document.id)
        pdf_path = os.path.join(settings.MEDIA_ROOT, 'documents', filename)
        if os.path.exists(pdf_path):
            try:
                os.remove(pdf_path)
            except Exception as e:
                # Log but continue deletion
                print(f"Error deleting PDF file {pdf_path}: {e}")

        # Images folder
        images_folder = os.path.join(settings.MEDIA_ROOT, 'images')
        # Gather image files by ImageModel instances
        images = ImageModel.objects(document=document)
        for img in images:
            image_filename = f"{img.id}.png"
            image_path = os.path.join(images_folder, image_filename)
            if os.path.exists(image_path):
                try:
                    os.remove(image_path)
                except Exception as e:
                    print(f"Error deleting image file {image_path}: {e}")

        # 3. Delete embeddings for all sections in this document.
        image_ids = images.distinct("id")
        section_ids = Section.objects(image__in=image_ids).distinct("id")
        if section_ids:
            SectionEmbedding.objects(section__in=section_ids).delete()
            SectionImageEmbedding.objects(section__in=section_ids).delete()

        # 4. Delete document (DB). Cascade rules delete child docs.
        try:
            document.delete()
        except Exception as e:
            return Response({"error": f"Failed to delete document: {e}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(status=status.HTTP_204_NO_CONTENT)
    
    def get(self, request, document_id):
        try:
            document = DocumentModel.objects.get(id=document_id)
        except DocumentModel.DoesNotExist:
            return Response({"error": "Document not found."}, status=status.HTTP_404_NOT_FOUND)
        
        # Build the document data
        document_data = {
            "id": str(document.id),
            "filename": document.filename,
            "size_in_kb": document.size_in_kb,
            "extension": document.extension,
            "date_uploaded": document.date_uploaded.isoformat() if document.date_uploaded else None,
            "file_status": document.file_status,
            "upload_instruction": document.upload_instruction or "",
            "original_pdf_process_instruction": document.original_pdf_process_instruction or "",
            "images": []
        }
        
        # Retrieve all images associated with the document
        images = ImageModel.objects(document=document)
        for image in images:
            image_data = {
                "id": str(image.id),
                "image_number": image.image_number,
                "width": image.width,
                "height": image.height,
                "sections": []
            }
            
            # Retrieve sections for each image
            sections = Section.objects(image=image)
            for section in sections:
                section_data = {
                    "id": str(section.id),
                    "left": section.left,
                    "top": section.top,
                    "width": section.width,
                    "height": section.height,
                    "type": section.type,
                    "date_created": section.date_created.isoformat() if section.date_created else None,
                    "section_number": section.section_number,
                    "section_data": []
                }
                
                non_generated_data = SectionData.objects(section=section, is_generated=False)

                data_types = non_generated_data.distinct('data_type')
                
                for dt in data_types:
                    # For each data_type, get the most recent SectionData by date_modified
                    latest_item = SectionData.objects(section=section, is_generated=False, data_type=dt).order_by('-date_modified').first()
                    if latest_item:
                        section_data["section_data"].append({
                            "id": str(latest_item.id),
                            "data_type": latest_item.data_type,
                            "date_modified": latest_item.date_modified.isoformat() if latest_item.date_modified else None,
                            "content": latest_item.content,
                            "status": latest_item.status,
                            "is_generated": latest_item.is_generated,
                            "section_data_instruction": latest_item.section_data_instruction,
                        })
                image_data["sections"].append(section_data)
            document_data["images"].append(image_data)
        
        return Response(document_data, status=status.HTTP_200_OK)
