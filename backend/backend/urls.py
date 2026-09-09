"""
URL configuration for backend project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from .document_views import DocumentUploadView, DocumentListView, DocumentDetaillView
from .section_data_views import UpdateSectionDataView
from .sections_views_lib2 import SectionHistoryView
from .section_embeddings_views import SectionSemanticSearchView, SectionDocumentSimilarityView
from .vis_views import VisualizationAPIView
from .review_views import ReviewView
from .transcribe_views import TranscribePresignView
from .similarity_dataset_views import (
    SimilarityDatasetSessionView,
    SimilarityDatasetSaveView,
    SimilarityDatasetSkipView,
    SimilarityDatasetStateView,
    SimilarityDatasetThumbnailView,
    SimilarityDatasetAppView,
)
urlpatterns = [
    path("admin/", admin.site.urls),
    path('api/upload-document/', DocumentUploadView.as_view(), name='upload-document'),
    path('api/documents/', DocumentListView.as_view(), name='get-documents'),
    path('api/document/<str:document_id>/', DocumentDetaillView.as_view(), name='delete-document'),
    path('api/document/<str:document_id>/', DocumentDetaillView.as_view(), name='get-document'),
    path('api/update-section-data', UpdateSectionDataView.as_view(), name='update-section-data'),
    path('api/get_answer', SectionSemanticSearchView.as_view(), name='post-semantic-search'),
    path('api/sections/document-similarity', SectionDocumentSimilarityView.as_view(), name='section-document-similarity'),
    path('api/get_vis', VisualizationAPIView.as_view(), name='post-visualization'),
    path('api/reviews', ReviewView.as_view(), name='save-review'),
    path('api/transcribe/presign', TranscribePresignView.as_view(), name='transcribe-presign'),
    path('api/similarity-dataset/session', SimilarityDatasetSessionView.as_view(), name='similarity-dataset-session'),
    path('api/similarity-dataset/save', SimilarityDatasetSaveView.as_view(), name='similarity-dataset-save'),
    path('api/similarity-dataset/skip', SimilarityDatasetSkipView.as_view(), name='similarity-dataset-skip'),
    path('api/similarity-dataset/state', SimilarityDatasetStateView.as_view(), name='similarity-dataset-state'),
    path('api/similarity-dataset/thumbnail/<str:section_id>', SimilarityDatasetThumbnailView.as_view(), name='similarity-dataset-thumbnail'),
    path(
        'api/sections/history',
        SectionHistoryView.as_view(),
        name='section-history'
    ),
    path('similarity-match-dataset/', SimilarityDatasetAppView.as_view(), name='similarity-dataset-app'),
    path('similarity-match-dataset/<path:asset_path>', SimilarityDatasetAppView.as_view(), name='similarity-dataset-app-asset'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
