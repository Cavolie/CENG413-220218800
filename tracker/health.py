from django.db import DatabaseError, connection
from django.http import JsonResponse


class HealthProbes:
    """Answer platform probes, including requests sent directly to the pod IP."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/healthz":
            return JsonResponse({"status": "ok"})
        if request.path == "/readyz":
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
            except DatabaseError:
                return JsonResponse({"status": "database unavailable"}, status=503)
            return JsonResponse({"status": "ready"})
        return self.get_response(request)
