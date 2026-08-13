from rest_framework import serializers
from rest_framework_mongoengine import serializers as me_serializers
from .models import DocumentModel, Review

class DocumentSerializer(me_serializers.DocumentSerializer):
    upload_instruction = serializers.CharField(required=False, allow_blank=True, default="")
    original_pdf_process_instruction = serializers.CharField(required=False, allow_blank=True, default="")

    class Meta:
        model = DocumentModel
        fields = '__all__'


class ReviewSerializer(me_serializers.DocumentSerializer):
    class Meta:
        model = Review
        fields = '__all__'
