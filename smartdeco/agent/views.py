from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from smartdeco.core.runtime import get_ai_settings


def assistant(request):
    """Chat de l'agent conseiller : clients connectés, ou visiteurs en mode limité."""
    if request.user.is_authenticated and not request.user.is_client:
        raise PermissionDenied
    return render(request, "agent/chat.html", {"is_visitor": not request.user.is_authenticated, "project_id": request.GET.get("projet", ""),
                                               "conversation_id": request.GET.get("conversation", ""),
                                               "visitor_limit": get_ai_settings()["visitor_messages_per_day"]})
