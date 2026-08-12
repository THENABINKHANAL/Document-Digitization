import datetime
import hashlib
import hmac
import os
from urllib.parse import quote

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _get_signature_key(secret_key: str, datestamp: str, region: str, service: str) -> bytes:
    k_date = _sign(("AWS4" + secret_key).encode("utf-8"), datestamp)
    k_region = hmac.new(k_date, region.encode("utf-8"), hashlib.sha256).digest()
    k_service = hmac.new(k_region, service.encode("utf-8"), hashlib.sha256).digest()
    return hmac.new(k_service, b"aws4_request", hashlib.sha256).digest()


def _uri_encode(value: str) -> str:
    return quote(value, safe="-_.~")


class TranscribePresignView(APIView):
    def get(self, request):
        region = os.getenv("AWS_TRANSCRIBE_REGION") or os.getenv("AWS_REGION") or "us-east-2"
        language_code = request.query_params.get(
            "languageCode",
            os.getenv("AWS_TRANSCRIBE_LANGUAGE_CODE", "en-US"),
        )
        sample_rate = request.query_params.get(
            "sampleRate",
            os.getenv("AWS_TRANSCRIBE_SAMPLE_RATE", "16000"),
        )
        media_encoding = request.query_params.get("mediaEncoding", "pcm")

        access_key = os.getenv("AWS_ACCESS_KEY_ID")
        secret_key = os.getenv("AWS_SECRET_ACCESS_KEY")
        session_token = os.getenv("AWS_SESSION_TOKEN")

        if not access_key or not secret_key:
            return Response(
                {"error": "AWS credentials are not configured for Transcribe presigning."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        service = "transcribe"
        method = "GET"
        host = f"transcribestreaming.{region}.amazonaws.com:8443"
        canonical_uri = "/stream-transcription-websocket"
        endpoint = f"wss://{host}{canonical_uri}"

        now = datetime.datetime.now(datetime.timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        datestamp = now.strftime("%Y%m%d")
        credential_scope = f"{datestamp}/{region}/{service}/aws4_request"

        query_items = {
            "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
            "X-Amz-Credential": f"{access_key}/{credential_scope}",
            "X-Amz-Date": amz_date,
            "X-Amz-Expires": "300",
            "X-Amz-SignedHeaders": "host",
            "language-code": language_code,
            "media-encoding": media_encoding,
            "sample-rate": str(sample_rate),
        }

        if session_token:
            query_items["X-Amz-Security-Token"] = session_token

        canonical_querystring = "&".join(
            f"{_uri_encode(key)}={_uri_encode(query_items[key])}"
            for key in sorted(query_items)
        )

        canonical_headers = f"host:{host}\n"
        signed_headers = "host"
        payload_hash = hashlib.sha256(b"").hexdigest()
        canonical_request = "\n".join(
            [
                method,
                canonical_uri,
                canonical_querystring,
                canonical_headers,
                signed_headers,
                payload_hash,
            ]
        )

        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )

        signing_key = _get_signature_key(secret_key, datestamp, region, service)
        signature = hmac.new(
            signing_key,
            string_to_sign.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        presigned_url = f"{endpoint}?{canonical_querystring}&X-Amz-Signature={signature}"

        return Response(
            {
                "url": presigned_url,
                "region": region,
                "languageCode": language_code,
                "sampleRate": int(sample_rate),
                "mediaEncoding": media_encoding,
            }
        )
