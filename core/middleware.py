from django.conf import settings
from django.http import HttpResponse


class LimitBodyMiddleware:
    """Refuse large requests early, including file uploads."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            return HttpResponse("Bad request.", status=400)
        if length > settings.MAX_REQUEST_BODY_BYTES:
            return HttpResponse("Request too large.", status=413)
        return self.get_response(request)
