# section_embeddings_views.py

import json
from django.http import JsonResponse
from bson import ObjectId
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from pymongo.errors import OperationFailure
from dotenv import load_dotenv
from openai import OpenAI

from .models import get_embeddings, SectionEmbedding, Section, SectionData

# Initialize OpenAI client
load_dotenv()
client = OpenAI()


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
                    is_generated=False,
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
                    is_generated=False,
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
