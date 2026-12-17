from django.contrib import admin

from .models import GenerationJob, Image, Project


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "architect", "status", "mode", "budget", "updated_at")
    list_filter = ("status", "mode")
    search_fields = ("name",)


@admin.register(GenerationJob)
class GenerationJobAdmin(admin.ModelAdmin):
    list_display = ("id", "project", "type", "status", "progress", "duration_ms", "created_at")
    list_filter = ("type", "status")


admin.site.register(Image)
