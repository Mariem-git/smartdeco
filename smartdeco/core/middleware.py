class SecurityHeadersMiddleware:
    """En-têtes de sécurité (CSP contre le XSS, référent, permissions)."""

    CSP = "; ".join(
        [
            "default-src 'self'",
            "img-src 'self' data: blob: https:",
            "script-src 'self'",
            "style-src 'self' 'unsafe-inline'",
            "connect-src 'self'",
            "frame-ancestors 'none'",
            "form-action 'self' https://accounts.google.com",
        ]
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Content-Security-Policy", self.CSP)
        response.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
        return response


class DomainErrorMiddleware:
    """
    Pages HTML : une erreur métier levée par un service devient un message affiché à l'utilisateur
    (formulaire renvoyé) ou une page 403/404. L'API a son propre gestionnaire (core.api).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exc):
        from django.contrib import messages
        from django.core.exceptions import PermissionDenied
        from django.http import Http404
        from django.shortcuts import redirect
        from django.utils.http import url_has_allowed_host_and_scheme

        from .errors import DomainError, Forbidden, NotFound

        if request.path.startswith("/api/") or not isinstance(exc, DomainError):
            return None
        if isinstance(exc, NotFound):
            raise Http404(exc.message)
        if isinstance(exc, Forbidden) and request.method == "GET":
            raise PermissionDenied(exc.message)
        messages.error(request, exc.message)
        back = request.META.get("HTTP_REFERER") or "/"
        if not url_has_allowed_host_and_scheme(back, {request.get_host()}, request.is_secure()):
            back = "/"
        return redirect(back)
