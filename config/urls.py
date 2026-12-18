from django.contrib import admin
from django.urls import include, path

from smartdeco.accounts import views as accounts
from smartdeco.agent import views as agent
from smartdeco.catalog import views as catalog
from smartdeco.core import views as core
from smartdeco.dashboard import views as gestion
from smartdeco.projects import views as projects
from smartdeco.proposals import views as architect

core_urls = ([path("", core.home, name="home"), path("sante/", core.health, name="health")], "core")
accounts_urls = (
    [
        path("connexion/", accounts.login_view, name="login"),
        path("deconnexion/", accounts.logout_view, name="logout"),
        path("inscription/", accounts.register_view, name="register"),
        path("verifier/<str:token>/", accounts.verify_view, name="verify"),
        path("mot-de-passe-oublie/", accounts.forgot_view, name="forgot"),
        path("reinitialiser/<str:token>/", accounts.reset_view, name="reset"),
        path("auth/google/", accounts.google_start, name="google"),
        path("auth/google/retour/", accounts.google_callback, name="google_callback"),
        path("profil/", accounts.profile_view, name="profile"),
    ],
    "accounts",
)
catalog_urls = (
    [path("catalogue/", catalog.catalog_view, name="list"), path("catalogue/<int:pk>/", catalog.product_view, name="detail")],
    "catalog",
)
projects_urls = (
    [
        path("projets/", projects.project_list, name="list"),
        path("projets/nouveau/", projects.project_new, name="new"),
        path("projets/<int:pk>/", projects.project_detail, name="detail"),
        path("projets/<int:pk>/action/", projects.project_action, name="action"),
        path("projets/<int:pk>/moodboard.pdf", projects.export_pdf, name="pdf"),
        path("images/<int:pk>/", projects.image_file, name="image_file"),
        path("partage/<str:token>/", projects.share_view, name="share"),
        path("partage/<str:token>/image/<int:pk>/", projects.share_image, name="share_image"),
        path("partage/<str:token>/moodboard.pdf", projects.share_pdf, name="share_pdf"),
    ],
    "projects",
)
agent_urls = ([path("assistant/", agent.assistant, name="chat")], "agent")
architect_urls = (
    [path("architecte/", architect.dashboard, name="dashboard"), path("architecte/projets/<int:pk>/", architect.project, name="project")],
    "architect",
)
gestion_urls = (
    [
        path("", gestion.dashboard, name="dashboard"),
        path("indicateurs/", gestion.indicators, name="indicators"),
        path("produits/", gestion.products, name="products"),
        path("produits/nouveau/", gestion.product_edit, name="product_new"),
        path("produits/<int:pk>/", gestion.product_edit, name="product_edit"),
        path("produits/import/", gestion.product_import, name="product_import"),
        path("produits/taxonomie/", gestion.taxonomy, name="taxonomy"),
        path("produits/embeddings/", gestion.embeddings, name="embeddings"),
        path("comptes/", gestion.users, name="users"),
        path("architectes/", gestion.architects, name="architects"),
        path("parametres/", gestion.ai_settings, name="settings"),
    ],
    "gestion",
)

urlpatterns = [
    path("", include(core_urls)),
    path("", include(accounts_urls)),
    path("", include(catalog_urls)),
    path("", include(projects_urls)),
    path("", include(agent_urls)),
    path("", include(architect_urls)),
    path("gestion/", include(gestion_urls)),
    path("api/", include("config.api_urls")),
    path("i18n/", include("django.conf.urls.i18n")),
    path("django-admin/", admin.site.urls),
]
