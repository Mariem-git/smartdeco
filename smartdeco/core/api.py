"""Réponses d'erreur homogènes pour l'API REST."""

from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_handler

from .errors import DomainError


def exception_handler(exc, context):
    if isinstance(exc, DomainError):
        return Response({"error": exc.code, "message": exc.message, "details": exc.details}, status=exc.status)
    if isinstance(exc, DjangoValidationError):
        return Response(
            {
                "error": "validation",
                "message": "Données invalides",
                "details": exc.message_dict if hasattr(exc, "message_dict") else exc.messages,
            },
            status=422,
        )
    response = drf_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, exceptions.ValidationError):
        response.data = {"error": "validation", "message": "Données invalides", "details": response.data}
        response.status_code = 422
    elif isinstance(exc, (Http404, exceptions.NotFound)):
        response.data = {"error": "not_found", "message": "Ressource introuvable"}
    elif isinstance(exc, (PermissionDenied, exceptions.PermissionDenied)):
        response.data = {"error": "forbidden", "message": "Accès refusé"}
    elif isinstance(exc, (exceptions.NotAuthenticated, exceptions.AuthenticationFailed)):
        response.data = {"error": "unauthorized", "message": "Authentification requise"}
        response.status_code = status.HTTP_401_UNAUTHORIZED
    return response
