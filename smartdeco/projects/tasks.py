import logging
import time

from celery import shared_task

from .models import GenerationJob, Image, Project

log = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=2, default_retry_delay=5, acks_late=True)
def run_job(self, job_id: int):
    """Exécute une tâche IA lourde : brouillon complet ou rendu. Progression enregistrée pour l'affichage en direct."""
    job = GenerationJob.objects.filter(pk=job_id).first()
    if not job or job.status == GenerationJob.Status.DONE:
        return None
    t0 = time.time()

    def progress(pct: int, step: str):
        GenerationJob.objects.filter(pk=job_id).update(progress=pct, step=step, status=GenerationJob.Status.RUNNING)

    progress(2, "Démarrage")
    try:
        if job.type == GenerationJob.Type.DRAFT:
            from .pipeline import run_draft

            result = run_draft(job, progress)
        elif job.type == GenerationJob.Type.RENDER:
            from smartdeco.ai import services as ai

            project = Project.objects.get(pk=job.project_id)
            original = project.images.filter(type=Image.Type.ORIGINAL).order_by("-version").first()
            progress(20, "Rendu complet en cours")
            key = ai.render(original.file, f"projects/{project.id}/render/{job.id}.webp", project.style or "contemporain", project.wishes)
            img = Image.objects.create(
                project=project,
                type=Image.Type.RENDER,
                file=key,
                version=project.images.filter(type=Image.Type.RENDER).count() + 1,
                parent=original,
            )
            result = {"image_id": img.id}
        else:
            result = {}
        GenerationJob.objects.filter(pk=job_id).update(
            status=GenerationJob.Status.DONE, progress=100, step="Terminé", result=result, duration_ms=int((time.time() - t0) * 1000)
        )
        return result
    except Exception as exc:  # noqa: BLE001
        log.exception("Tâche %s en échec", job_id)
        if self.request.retries < self.max_retries:
            GenerationJob.objects.filter(pk=job_id).update(step=f"Nouvel essai ({self.request.retries + 1})")
            raise self.retry(exc=exc) from exc
        GenerationJob.objects.filter(pk=job_id).update(
            status=GenerationJob.Status.FAILED, error=str(exc)[:2000], step="Échec", duration_ms=int((time.time() - t0) * 1000)
        )
        if job.type == GenerationJob.Type.DRAFT:
            Project.objects.filter(pk=job.project_id, status=Project.Status.DRAFTING).update(status=Project.Status.DRAFT_READY)
        return None


@shared_task
def purge_trash():
    from .services import purge_trash as purge

    return purge()
