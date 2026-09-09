# section_embeddings_views.py

import math
from collections import defaultdict
from django.http import JsonResponse
from bson import ObjectId
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from pymongo.errors import OperationFailure
from dotenv import load_dotenv
from openai import OpenAI

from .models import (
    get_embeddings,
    SectionEmbedding,
    SectionImageEmbedding,
    Section,
    SectionData,
    ImageModel,
)

# Initialize OpenAI client
load_dotenv()
client = OpenAI()


def _cosine_similarity(vec_a, vec_b):
    """Return cosine similarity for two dense vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return None

    dot_product = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))

    if norm_a == 0 or norm_b == 0:
        return None

    return dot_product / (norm_a * norm_b)


def _latest_section_data(section, data_type):
    return (
        SectionData.objects(
            section=section,
            is_change_from_user=False,
            data_type=data_type,
        )
        .order_by("-date_modified")
        .first()
    )


def _best_similarity(source_vectors, candidate_vectors):
    best_score = None
    for source_vector in source_vectors:
        source_embedding = getattr(source_vector, "embedding", source_vector)
        for candidate_vector in candidate_vectors:
            candidate_embedding = getattr(candidate_vector, "embedding", candidate_vector)
            score = _cosine_similarity(source_embedding, candidate_embedding)
            if score is None:
                continue
            if best_score is None or score > best_score:
                best_score = score
    return best_score


TEXT_SIMILARITY_WEIGHT = 0.10
IMAGE_SIMILARITY_WEIGHT = 0.90


def _combine_similarity_scores(
    text_score,
    image_score,
    text_weight=TEXT_SIMILARITY_WEIGHT,
    image_weight=IMAGE_SIMILARITY_WEIGHT,
):
    weighted_parts = []
    total_weight = 0.0

    if text_score is not None:
        weighted_parts.append(text_score * text_weight)
        total_weight += text_weight

    if image_score is not None:
        weighted_parts.append(image_score * image_weight)
        total_weight += image_weight

    if total_weight == 0:
        return None

    return sum(weighted_parts) / total_weight


def RAG(question, data_arr):
    data_block = "\n\n" + "-"*56 + "\n\n".join(data_arr) + "\n\n" + "-"*56

    print(data_block)
    query = (
        f"""Use the below data from forestry related documents to answer the subsequent question. "
        "If the answer cannot be found, write \"I don't know.\"\n\n"
        "Data From forestry documents:\n"""
        f"{data_block}"  
        f"""\n\n"
        f"Question: {question}"""
    )

    response = client.chat.completions.create(
        messages=[
            {'role': 'system', 'content': 'You answer questions using provided data from forestry documents.'},
            {'role': 'user', 'content': query},
        ],
        model="o4-mini",
    )

    return response.choices[0].message.content


class SectionSemanticSearchView(APIView):
    """
    POST /api/sections/semantic-search/
    Body: { "question": "your query text" }
    Returns top 5 matching sections by cosine similarity.
    """
    def post(self, request, *args, **kwargs):
        payload = request.data
        question = payload.get("question")
        if not question:
            return Response(
                {"error": "Missing 'question' field."},
                status=status.HTTP_400_BAD_REQUEST
            )



        # generate embedding(s) for the query
        vectors = get_embeddings(question)

        if not vectors:
            return Response(
                {"error": "Failed to generate embedding for question."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
        query_vector = vectors[0]

        pipeline = [
            {
                "$vectorSearch": {
                    "index": "sectionEmbeddings",
                    "path": "embedding",
                    "queryVector": query_vector,
                    "limit": 5,
                    "numCandidates": 100,
                    "exact": False
                }
            },

            {"$project": {"score": {"$meta": "vectorSearchScore"}, "section": 1}}

        ]



        coll = SectionEmbedding._get_collection()



        try:
            results = list(coll.aggregate(pipeline))
        except OperationFailure as e:
            # detect if vectorSearch not enabled
            details = getattr(e, 'details', {}) or {}
            errmsg = str(e).lower()
            if details.get('codeName') == 'SearchNotEnabled' or 'not enabled' in errmsg:
                return Response(
                    {"error": (
                        "Vector search is not enabled in this MongoDB deployment. "
                        "Please configure Atlas Search or use an AtlasCLI local deployment."
                    )},
                    status=status.HTTP_501_NOT_IMPLEMENTED
                )
            return Response(
                {"error": f"Vector search failed: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
        except Exception as e:
            return Response(
                {"error": f"Vector search failed: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


        # map and fetch section info
        score_map = {res["section"]: res["score"] for res in results}
        section_ids = [res["section"] for res in results]

        matched = []
        md_data= []
        for sec_oid in section_ids:
            sec = Section.objects(id=ObjectId(sec_oid)).first()
            if not sec:
                continue
            sd = (
                SectionData.objects(
                    section=sec,
                    is_change_from_user=False,
                    data_type=1
                )
                .order_by("-date_modified")
                .first()
            )
            if sd is None:
                continue
            md_data.append(sd.content)
            sd2 = (
                SectionData.objects(
                    section=sec,
                    is_change_from_user=False,
                    data_type=2
                )
                .order_by("-date_modified")
                .first()
            )
            matched.append({
                "section_id": str(sec.id),
                "image_id":   str(sec.image.id),
                "content":    sd2.content if sd2 else None,
                "score":      score_map.get(sec_oid),
                "bbox": {
                  "top":    sec.top,
                  "left":   sec.left,
                  "width":  sec.width,
                  "height": sec.height
                }
            })

        matched.sort(key=lambda x: x.get("score", 0), reverse=True)
        answer = RAG(question, md_data)
        return Response(
            {"matches": matched, "answer": answer},
            status=status.HTTP_200_OK
        )


class SectionDocumentSimilarityView(APIView):
    """
    POST /api/sections/document-similarity
    Body: { "section_id": "<section id>", "include_self": false, "limit": 50 }
    Returns similarity between the given section and other sections in the same document.
    """

    def post(self, request, *args, **kwargs):
        payload = request.data
        section_id = payload.get("section_id") or payload.get("sectionID")
        include_self = bool(payload.get("include_self", False))
        limit = payload.get("limit")

        if not section_id:
            return Response(
                {"error": "Missing 'section_id' field."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            source_section = Section.objects.get(id=ObjectId(section_id))
        except Exception:
            return Response(
                {"error": f"Section with id={section_id} not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            limit = int(limit) if limit is not None else None
        except (TypeError, ValueError):
            return Response(
                {"error": "'limit' must be an integer if provided."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if limit is not None and limit < 1:
            return Response(
                {"error": "'limit' must be greater than 0."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        source_embeddings = list(SectionEmbedding.objects(section=source_section))
        source_image_embeddings = list(SectionImageEmbedding.objects(section=source_section))
        if not source_embeddings and not source_image_embeddings:
            return Response(
                {"error": "No text or image embeddings found for the requested section."},
                status=status.HTTP_404_NOT_FOUND,
            )

        source_document = source_section.image.document
        image_ids = ImageModel.objects(document=source_document).distinct("id")
        document_sections = list(Section.objects(image__in=image_ids))

        embeddings_by_section_id = defaultdict(list)
        for emb in SectionEmbedding.objects(section__in=document_sections):
            embeddings_by_section_id[str(emb.section.id)].append(emb.embedding)

        image_embeddings_by_section_id = defaultdict(list)
        for emb in SectionImageEmbedding.objects(section__in=document_sections):
            image_embeddings_by_section_id[str(emb.section.id)].append(emb.embedding)

        matches = []
        source_section_id = str(source_section.id)

        for candidate_section in document_sections:
            candidate_section_id = str(candidate_section.id)
            if not include_self and candidate_section_id == source_section_id:
                continue

            candidate_embeddings = embeddings_by_section_id.get(candidate_section_id, [])
            candidate_image_embeddings = image_embeddings_by_section_id.get(candidate_section_id, [])
            if not candidate_embeddings and not candidate_image_embeddings:
                continue

            text_score = _best_similarity(source_embeddings, candidate_embeddings)
            image_score = _best_similarity(source_image_embeddings, candidate_image_embeddings)
            combined_score = _combine_similarity_scores(text_score, image_score)

            if combined_score is None:
                continue

            markdown_data = _latest_section_data(candidate_section, 1)
            html_data = _latest_section_data(candidate_section, 2)

            matches.append(
                {
                    "section_id": candidate_section_id,
                    "image_id": str(candidate_section.image.id),
                    "page_number": candidate_section.image.image_number + 1,
                    "section_number": candidate_section.section_number,
                    "type": candidate_section.type,
                    "score": combined_score,
                    "combined_score": combined_score,
                    "text_score": text_score,
                    "image_score": image_score,
                    "content": html_data.content if html_data else None,
                    "markdown": markdown_data.content if markdown_data else None,
                    "embedding_count": len(candidate_embeddings),
                    "image_embedding_count": len(candidate_image_embeddings),
                    "bbox": {
                        "top": candidate_section.top,
                        "left": candidate_section.left,
                        "width": candidate_section.width,
                        "height": candidate_section.height,
                    },
                }
            )

        matches.sort(key=lambda item: item["score"], reverse=True)
        if limit is not None:
            matches = matches[:limit]

        return Response(
            {
                "source_section_id": source_section_id,
                "document_id": str(source_document.id),
                "source_embedding_count": len(source_embeddings),
                "source_image_embedding_count": len(source_image_embeddings),
                "score_weights": {
                    "text": TEXT_SIMILARITY_WEIGHT,
                    "image": IMAGE_SIMILARITY_WEIGHT,
                },
                "matches": matches,
            },
            status=status.HTTP_200_OK,
        )
