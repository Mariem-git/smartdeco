from django.contrib.postgres.fields import ArrayField
from django.db import models
from pgvector.django import HnswIndex, VectorField

EMBEDDING_DIM = 512  # CLIP ViT-B/32


class Style(models.Model):
    """Table 5."""

    name = models.CharField(max_length=60, unique=True)
    keywords = ArrayField(models.CharField(max_length=40), default=list, blank=True)
    example_image = models.URLField(blank=True)
    palette = ArrayField(models.CharField(max_length=7), default=list, blank=True)

    class Meta:
        db_table = "styles"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Category(models.Model):
    """Table 6."""

    name = models.CharField(max_length=60, unique=True)

    class Meta:
        db_table = "categories"
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Product(models.Model):
    """Table 7 — produit réel du catalogue, avec son embedding CLIP (pgvector)."""

    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    price = models.PositiveIntegerField("prix (DT)")
    width_cm = models.PositiveIntegerField(null=True, blank=True)
    depth_cm = models.PositiveIntegerField(null=True, blank=True)
    height_cm = models.PositiveIntegerField(null=True, blank=True)
    material = models.CharField("matière", max_length=60, blank=True)
    color = models.CharField("couleur", max_length=40, blank=True)
    color_hex = models.CharField(max_length=7, blank=True)
    stock = models.PositiveIntegerField(default=0)
    supplier = models.CharField("fournisseur", max_length=120, blank=True)
    buy_url = models.URLField("lien d'achat", blank=True)
    images = ArrayField(models.URLField(), default=list, blank=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    styles = models.ManyToManyField(Style, through="ProductStyle", related_name="products", blank=True)
    active = models.BooleanField(default=True)
    embedding = VectorField(dimensions=EMBEDDING_DIM, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "products"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["category", "active"]),
            HnswIndex(name="products_embedding_hnsw", fields=["embedding"], m=16, ef_construction=64, opclasses=["vector_cosine_ops"]),
        ]

    def __str__(self):
        return self.name

    @property
    def image(self):
        return self.images[0] if self.images else ""

    @property
    def dimensions(self):
        if self.width_cm and self.depth_cm:
            return f"{self.width_cm}×{self.depth_cm}" + (f"×{self.height_cm}" if self.height_cm else "") + " cm"
        return ""


class ProductStyle(models.Model):
    """Table 8 — liaison produit / style."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    style = models.ForeignKey(Style, on_delete=models.CASCADE)

    class Meta:
        db_table = "product_styles"
        unique_together = [("product", "style")]

    def __str__(self):
        return f"{self.product_id} / {self.style_id}"
