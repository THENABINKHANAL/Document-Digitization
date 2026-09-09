from .sections_views_lib2 import process_sections


def process_images(document_id=None, processing_context=None):
    """Continue to layout parsing; the layout model now handles page rotation."""
    return process_sections(
        document_id=document_id,
        processing_context=processing_context or {},
    )
