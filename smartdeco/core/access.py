"""
Matrice des droits (section 2) appliquée à un projet :
- client : lecture/écriture sur ses projets ;
- architecte : lecture sur les projets qui lui sont assignés ;
- admin : lecture seule.
"""

from django.utils.translation import gettext as _

from .errors import Forbidden, NotFound


def can_access_project(user, project, access: str) -> bool:
    if user.is_client:
        return project.user_id == user.id
    if user.is_architect:
        return project.architect_id == user.id and access == "read"
    if user.is_admin:
        return access == "read"
    return False


def load_project(user, project_id, access: str = "read", include_deleted: bool = False):
    from smartdeco.projects.models import Project

    project = Project.objects.filter(pk=project_id).first()
    if not project or (project.deleted_at and not include_deleted):
        raise NotFound(_("Projet introuvable"))
    if not can_access_project(user, project, access):
        raise Forbidden(_("Accès refusé"))
    return project


def load_proposal_for_architect(user, proposal_id):
    from smartdeco.proposals.models import Proposal

    proposal = Proposal.objects.select_related("project").filter(pk=proposal_id).first()
    if not proposal:
        raise NotFound(_("Proposition introuvable"))
    if not user.is_architect or proposal.project.architect_id != user.id:
        raise Forbidden(_("Accès refusé"))
    return proposal
