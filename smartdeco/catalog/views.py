from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render

from smartdeco.projects.models import Project

from . import services
from .models import Category, Product, Style


def catalog_view(request):
    params = request.GET.dict()
    if params.get("in_stock") == "":
        params.pop("in_stock")
    products = services.search(params)
    pager = Paginator(products, 24)
    page = pager.get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    my_projects = []
    if request.user.is_authenticated and request.user.is_client:
        my_projects = Project.objects.filter(user=request.user, deleted_at__isnull=True, archived=False).order_by("-updated_at")[:20]
    return render(
        request,
        "catalog/list.html",
        {
            "page": page,
            "total": pager.count,
            "categories": Category.objects.all(),
            "styles": Style.objects.all(),
            "f": request.GET,
            "query": query.urlencode(),
            "my_projects": my_projects,
        },
    )


def product_view(request, pk):
    p = get_object_or_404(Product.objects.select_related("category").prefetch_related("styles"), pk=pk, active=True)
    similar = services.search({"category": p.category_id})[:5]
    return render(request, "catalog/detail.html", {"p": p, "similar": [x for x in similar if x.pk != p.pk][:4]})
