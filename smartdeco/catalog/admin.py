from django.contrib import admin

from .models import Category, Product, Style


@admin.register(Style)
class StyleAdmin(admin.ModelAdmin):
    list_display = ("name", "example_image")
    search_fields = ("name",)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "price", "stock", "active")
    list_filter = ("category", "active")
    search_fields = ("name", "supplier")
    exclude = ("embedding",)
