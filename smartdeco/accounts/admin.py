from django.contrib import admin

from .models import ArchitectProfile, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "name", "role", "status", "city", "date_joined")
    list_filter = ("role", "status")
    search_fields = ("email", "name")
    exclude = ("password",)


@admin.register(ArchitectProfile)
class ArchitectProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "city", "validated", "active", "available")
    list_filter = ("validated", "active", "available")
