from django.contrib import admin

from .models import Proposal, ProposalComment, ProposalItem, ShoppingItem


class ItemInline(admin.TabularInline):
    model = ProposalItem
    extra = 0


@admin.register(Proposal)
class ProposalAdmin(admin.ModelAdmin):
    list_display = ("project", "version", "status", "architect", "estimated_budget")
    list_filter = ("status",)
    inlines = [ItemInline]


admin.site.register(ProposalComment)
admin.site.register(ShoppingItem)
