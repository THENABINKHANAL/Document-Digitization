import datetime
import re
from dotenv import load_dotenv

from openai import OpenAI

from mongoengine import (
    Document,
    StringField,
    FloatField,
    IntField,
    DateTimeField,
    ReferenceField,
    BooleanField,
    ListField,
    CASCADE,
    NULLIFY,
    ValidationError
)

# You can define constants for file status choices.
FILE_STATUS_CHOICES = (
    (1, "Uploaded"),
    (2, "Extracted"),
    (3, "Processed"),
    (4, "Failed"),
)
MAX_SPLITS = 5  # maximum recursive splits for token errors
    
load_dotenv()

client = OpenAI()

def _embed_text(text, model="text-embedding-3-small"):
    """
    Collapse single newlines while preserving markdown structure,
    then request an embedding vector from OpenAI.
    """


    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
    resp = client.embeddings.create(input=[text], model=model)
    return resp.data[0].embedding

def get_embeddings(text, model="text-embedding-3-small"):
    """
    Return a list of embedding vectors for `text`. If the full text exceeds
    token limits, iteratively split into 2..MAX_SPLITS chunks and retry.
    Returns an empty list on failure.
    """
    # First try the entire text
    try:
        return [_embed_text(text, model)]
    except Exception:
        pass

    words = text.split()
    # Iteratively increase chunk count
    for parts_count in range(2, MAX_SPLITS + 1):
        part_size = len(words) // parts_count
        embeddings = []
        success = True
        for i in range(parts_count):
            start = i * part_size
            end = (i + 1) * part_size if i < parts_count - 1 else len(words)
            chunk = " ".join(words[start:end])
            try:
                embeddings.append(_embed_text(chunk, model))
            except Exception:
                success = False
                break
        if success:
            return embeddings
    return []

class DocumentModel(Document):
    """Represents a document file."""
    filename = StringField(max_length=255, required=True)
    size_in_kb = FloatField(required=True)
    extension = StringField(max_length=10, required=True)
    date_uploaded = DateTimeField(default=datetime.datetime.utcnow)
    file_status = IntField(default=1, choices=FILE_STATUS_CHOICES)

    def __str__(self):
        return self.filename

class ImageModel(Document):
    """Represents an image associated with a Document."""
    document = ReferenceField(DocumentModel, reverse_delete_rule=CASCADE, required=True)
    image_number = IntField(required=True)
    width = IntField(required=True)
    height = IntField(required=True)

    def __str__(self):
        return f"Image {self.image_number} of {self.document.filename}"

class Section(Document):
    """Represents a section (or region) on an image."""
    image = ReferenceField(ImageModel, reverse_delete_rule=CASCADE, required=True)
    left = FloatField(required=True)
    top = FloatField(required=True)
    width = FloatField(required=True)
    height = FloatField(required=True)
    type = IntField(required=True)
    date_created = DateTimeField(required=True)
    section_number = IntField(required=True)

    def __str__(self):
        return f"Section {self.id} for {self.image}"

class SectionData(Document):
    """Represents data associated with a Section."""
    section = ReferenceField(Section, reverse_delete_rule=CASCADE, required=True)
    data_type = IntField(required=True)
    date_modified = DateTimeField(required=True)
    content = StringField(required=False)
    status = IntField(default=0)
    is_generated = BooleanField(default=False)
    section_data_instruction = StringField()
    denseDataType = StringField()
    is_inDirectUpdate = BooleanField(default=False, required=False)
    # now a ReferenceField to another SectionData (nullable; clears on delete)
    is_inDirectUpdate_SectionData = ReferenceField(
        'self',
        reverse_delete_rule=NULLIFY,
        required=False
    )

    def __str__(self):
        return f"SectionData {self.id} for {self.section}"

UPDATE_TYPE = (
    (1, "Prompt"),
    (2, "Example"),
    (3, "PromptAndExample"),
)

class Review(Document):
    """Represents a review for a SectionData entry."""
    section_data = ReferenceField(SectionData, reverse_delete_rule=CASCADE, required=True)
    review_text = StringField(required=True)
    score = IntField(required=True)
    date = DateTimeField(default=datetime.datetime.utcnow)
    issue = StringField(required=True)
    updateType = IntField(choices=UPDATE_TYPE)
    isMultiSectionChange = BooleanField(required=True)

    def __str__(self):
        return f"Review {self.id} for SectionData {self.section_data.id}"

class ContextMap(Document):
    """Linking document between SectionData and Section."""
    section_data = ReferenceField(SectionData, reverse_delete_rule=CASCADE, required=True)
    section = ReferenceField(Section, reverse_delete_rule=CASCADE, required=True)

    def __str__(self):
        return f"ContextMap: SectionData {self.section_data.id} - Section {self.section.id}"

class SectionEmbedding(Document):
    """
    Stores embedding vectors for each Section.
    Allows multiple embeddings per section (no unique constraint on `section`).
    """
    section = ReferenceField(Section, reverse_delete_rule=CASCADE, required=True)
    embedding = ListField(FloatField(), required=True)
    model_name = StringField(required=True, default="text-embedding-3-small")
    created_at = DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        'indexes': [
            'embedding',  # configure as vector index in Atlas
        ]
    }

    def __str__(self):
        return f"Embedding for Section {self.section.id} ({self.model_name})"

def generate_embeddings(section, delete_previous=False):
    """
    Generate and store embeddings for the newest ungenerated SectionData of type 1.
    Allows multiple embeddings per section when splitting is needed.
    If delete_previous=True, removes any existing embeddings for this section first.
    Returns the number of embeddings saved.
    """


    # Optionally delete any existing embeddings for this section
    if delete_previous:
        SectionEmbedding.objects(section=section).delete()

    sd = SectionData.objects(
        section=section,
        is_generated=False,
        data_type=1
    ).order_by('-date_modified').first()

    if not sd or not sd.content:
        return 0

    vectors = get_embeddings(sd.content)
    if not vectors:
        return 0

    for vec in vectors:
        SectionEmbedding(
            section=section,
            embedding=vec,
            model_name="text-embedding-3-small"
        ).save()

    # Mark this SectionData as generated
    sd.is_generated = True
    sd.save()

    return len(vectors)
