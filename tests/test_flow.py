"""Parcours complets via l'API REST et les pages, avec base PostgreSQL de test et modèle de langage simulé."""

import io

import pytest
from django.core import mail
from PIL import Image

pytestmark = pytest.mark.django_db


def photo_bytes():
    img = Image.new("RGB", (320, 240), (205, 195, 180))
    for y in range(150, 240):
        for x in range(320):
            img.putpixel((x, y), (120, 85, 55))
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    buf.seek(0)
    buf.name = "salon.jpg"
    return buf


def new_project(cli, **kw):
    data = {"name": "Salon test", "budget": 2500, "style": "chaleureux", "room_type": "salon", "surface": 20, **kw}
    r = cli.post("/api/projects", data, format="json")
    assert r.status_code == 201, r.content
    return r.json()["id"]


def run_draft(cli, pid, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        r = cli.post(f"/api/projects/{pid}/draft")
    assert r.status_code == 202, r.content
    job = cli.get(f"/api/jobs/{r.json()['id']}").json()
    assert job["status"] == "DONE", job
    return cli.get(f"/api/projects/{pid}").json()


def test_full_flow_client_architect(api, fake_llm, django_capture_on_commit_callbacks):
    fake_llm(["Note de présentation."] * 3)
    client, architect = api("client"), api("architecte")
    pid = new_project(client)
    assert client.post(f"/api/projects/{pid}/images", {"file": photo_bytes()}, format="multipart").status_code == 201

    d = run_draft(client, pid, django_capture_on_commit_callbacks)
    draft = d["proposals"][0]
    assert draft["status"] == "AI_DRAFT" and draft["items"]
    assert draft["total"] <= 2500, "le budget n'est jamais dépassé"
    cats = [i["product"]["category"] for i in draft["items"]]
    assert len(cats) == len(set(cats)), "un produit par catégorie"
    assert any(i["type"] == "RECOLORED" for i in d["images"])
    assert d["palette"]["colors"]

    assert client.post(f"/api/projects/{pid}/request-architect", {}, format="json").status_code == 200
    rev = architect.get(f"/api/projects/{pid}").json()["proposals"][0]
    assert rev["status"] == "IN_REVIEW" and rev["version"] == 2

    # L'architecte retire le produit le plus cher et double le moins cher : la quantité doit être prise en compte partout.
    priciest = max(rev["items"], key=lambda i: i["product"]["price"])
    cheapest = min(rev["items"], key=lambda i: i["product"]["price"])
    items = [
        {"product_id": i["product"]["id"], "quantity": 2 if i is cheapest else 1, "comment": "x2" if i is cheapest else ""}
        for i in rev["items"]
        if i is not priciest
    ]
    r = architect.patch(f"/api/proposals/{rev['id']}", {"items": items, "note": "Ajusté"}, format="json")
    assert r.status_code == 200, r.content
    edited = r.json()
    assert next(i for i in edited["items"] if i["product"]["id"] == cheapest["product"]["id"])["quantity"] == 2
    assert edited["total"] == draft["total"] - priciest["product"]["price"] + cheapest["product"]["price"]
    assert edited["checks"]["ok"]

    assert architect.post(f"/api/proposals/{rev['id']}/send").status_code == 200
    assert client.get(f"/api/projects/{pid}").json()["status"] == "PROPOSAL_SENT"
    assert len(mail.outbox) >= 2  # brouillon prêt, projet assigné, proposition envoyée

    r = client.post(f"/api/proposals/{rev['id']}/respond", {"decision": "accept"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "ACCEPTED"
    shop = client.get(f"/api/projects/{pid}/shopping-list").json()
    assert shop["frozen"] and shop["total"] == edited["total"]
    assert next(i for i in shop["items"] if i["product"]["id"] == cheapest["product"]["id"])["quantity"] == 2

    pdf = client.get(f"/api/projects/{pid}/export")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    share = client.post(f"/api/projects/{pid}/share", {"days": 7}, format="json").json()
    from django.test import Client

    assert Client().get(share["path"]).status_code == 200


def test_changes_requested_creates_new_version(api, fake_llm, django_capture_on_commit_callbacks):
    fake_llm(["Note."] * 3)
    client, architect = api("client"), api("architecte")
    pid = new_project(client)
    run_draft(client, pid, django_capture_on_commit_callbacks)
    client.post(f"/api/projects/{pid}/request-architect", {}, format="json")
    rev = architect.get(f"/api/projects/{pid}").json()["proposals"][0]
    architect.post(f"/api/proposals/{rev['id']}/send")
    assert (
        client.post(f"/api/proposals/{rev['id']}/respond", {"decision": "changes"}, format="json").status_code == 400
    )  # commentaire exigé
    assert (
        client.post(f"/api/proposals/{rev['id']}/respond", {"decision": "changes", "comment": "Plus de vert"}, format="json").status_code
        == 200
    )
    props = architect.get(f"/api/projects/{pid}").json()["proposals"]
    assert [p["status"] for p in props[:2]] == ["IN_REVIEW", "CHANGES_REQUESTED"]
    assert props[1]["comments"][0]["content"] == "Plus de vert"


def test_send_blocked_when_over_budget(api, fake_llm, django_capture_on_commit_callbacks):
    fake_llm(["Note."] * 3)
    client, architect = api("client"), api("architecte")
    pid = new_project(client, budget=800)
    run_draft(client, pid, django_capture_on_commit_callbacks)
    client.post(f"/api/projects/{pid}/request-architect", {}, format="json")
    rev = architect.get(f"/api/projects/{pid}").json()["proposals"][0]
    from smartdeco.catalog.models import Product

    sofa = Product.objects.get(name="Canapé d'angle Oslo")
    r = architect.patch(f"/api/proposals/{rev['id']}", {"items": [{"product_id": sofa.id, "quantity": 1}]}, format="json")
    assert r.status_code == 200 and not r.json()["checks"]["ok"]
    r = architect.post(f"/api/proposals/{rev['id']}/send")
    assert r.status_code == 400 and r.json()["details"]["alerts"][0]["code"] == "budget"


def test_rights_matrix(api, users):
    client, architect, admin = api("client"), api("architecte"), api("admin")
    pid = new_project(client)
    assert admin.get(f"/api/projects/{pid}").status_code == 200  # admin : lecture
    assert admin.patch(f"/api/projects/{pid}", {"name": "x"}, format="json").status_code == 403
    assert architect.get(f"/api/projects/{pid}").status_code == 403  # non assigné
    assert architect.post("/api/projects", {"name": "x", "budget": 100}, format="json").status_code == 403
    assert client.get("/api/admin/stats").status_code == 403
    from smartdeco.accounts.models import User

    other = User.objects.create_user("autre@test.tn", "MotDePasse!2026", name="Autre", status="ACTIVE")
    from rest_framework.test import APIClient

    c2 = APIClient()
    c2.force_authenticate(other)
    assert c2.get(f"/api/projects/{pid}").status_code == 403
    assert APIClient().get(f"/api/projects/{pid}").status_code == 401


def test_trash_restore_and_duplicate(api):
    client = api("client")
    pid = new_project(client)
    assert client.delete(f"/api/projects/{pid}").status_code == 204
    assert client.get("/api/projects").json()["total"] == 0
    assert client.get("/api/projects?view=trash").json()["total"] == 1
    assert client.patch(f"/api/projects/{pid}", {"restore": True}, format="json").status_code == 200
    dup = client.post(f"/api/projects/{pid}/duplicate").json()
    assert dup["name"].endswith("(copie)")


def test_project_list_with_photo(api, users):
    from django.test import Client

    client = api("client")
    pid = new_project(client)
    client.post(f"/api/projects/{pid}/images", {"file": photo_bytes()}, format="multipart")
    web = Client()
    web.force_login(users["client"])
    html = web.get("/projets/").content.decode()
    assert "/images/" in html


def test_photo_requires_consent(api, users):
    users["client"].photo_consent = False
    users["client"].save()
    client = api("client")
    pid = new_project(client)
    r = client.post(f"/api/projects/{pid}/images", {"file": photo_bytes()}, format="multipart")
    assert r.status_code == 400 and "photos" in r.json()["message"]


def test_recolor_creates_new_version(api, users, fake_llm, django_capture_on_commit_callbacks):
    client = api("client")
    pid = new_project(client)
    img = client.post(f"/api/projects/{pid}/images", {"file": photo_bytes()}, format="multipart").json()
    r = client.post(f"/api/images/{img['id']}/recolor", {"targets": [{"zone": "wall", "hex": "#9CAF88"}]}, format="json")
    assert r.status_code == 201, r.content
    assert r.json()["type"] == "RECOLORED" and r.json()["parent_id"] == img["id"]
    from django.test import Client

    web = Client()
    web.force_login(users["client"])
    assert web.get(r.json()["url"]).status_code == 200
    web.force_login(users["architecte"])
    assert web.get(r.json()["url"]).status_code == 404, "photo privée"
    assert client.post(f"/api/images/{r.json()['id']}/feedback", {"thumb": -1, "reason": "colors"}, format="json").json()["thumb"] == -1


def test_draft_quota(api, settings, fake_llm, django_capture_on_commit_callbacks):
    fake_llm(["Note."] * 5)
    from smartdeco.core.runtime import update_ai_settings

    update_ai_settings({"drafts_per_day": 1})
    client = api("client")
    pid = new_project(client)
    run_draft(client, pid, django_capture_on_commit_callbacks)
    r = client.post(f"/api/projects/{pid}/draft")
    assert r.status_code == 429


# ---------------------------------------------------------------- agent conseiller


def test_agent_creates_project_after_confirmation_and_cites_real_products(api, fake_llm):
    from smartdeco.catalog.models import Product

    def cite(messages):
        import json

        found = json.loads([m for m in messages if m["role"] == "tool"][-1]["content"])["products"]
        return f"Voici : [[p:{found[0]['id']}]] et un produit inventé [[p:999999]]."

    fake = fake_llm(
        [
            "Quelle est la surface de la pièce ?",
            "Je résume : salon chaleureux, 1800 DT. Je crée le projet ?",
            {
                "tool": "create_project",
                "args": {
                    "client_confirmed": True,
                    "name": "Salon cosy",
                    "budget": 1800,
                    "style": "chaleureux",
                    "room_type": "salon",
                    "surface": 20,
                },
            },
            {"tool": "search_catalog", "args": {"text": "salon chaleureux", "budget": 1800, "limit": 3}},
            cite,
        ]
    )
    client = api("client")
    conv = client.post("/api/agent/conversations", {}, format="json").json()
    r1 = client.post(f"/api/agent/conversations/{conv['id']}/messages", {"content": "Salon chaleureux, 1800 DT"}, format="multipart").json()
    assert r1["state"]["questions_asked"] == 1 and r1["project_id"] is None
    r2 = client.post(f"/api/agent/conversations/{conv['id']}/messages", {"content": "20 m²"}, format="multipart").json()
    assert r2["state"]["questions_asked"] == 1, "la demande de confirmation n'est pas une question"
    r3 = client.post(f"/api/agent/conversations/{conv['id']}/messages", {"content": "Oui"}, format="multipart").json()
    assert r3["project_id"]
    text = r3["message"]["content"]
    real = r3["message"]["products"][0]
    assert Product.objects.filter(pk=real["id"], price=real["price"]).exists()
    assert "999999" not in text and f"{real['price']} DT" in text
    assert "search_catalog" in fake.calls[0]["tools"]
    hist = client.get(f"/api/agent/conversations/{conv['id']}").json()
    assert hist["project_id"] == r3["project_id"] and len(hist["messages"]) == 6
    assert client.post(f"/api/agent/conversations/{conv['id']}/rating", {"rating": 4}, format="json").json()["rating"] == 4
    # Correction manuelle du projet par le client : comptée dans les indicateurs.
    client.patch(f"/api/projects/{r3['project_id']}", {"budget": 2000}, format="json")
    ind = api("admin").get("/api/admin/indicators").json()
    by_key = {i["key"]: i for i in ind["agent"]}
    assert by_key["agent_no_correction"]["value"] == 0 and by_key["agent_citations"]["value"] == 50.0
    assert by_key["agent_satisfaction"]["value"] == 4


def test_agent_refuses_creation_without_confirmation(api, fake_llm):
    fake_llm(
        [
            {"tool": "create_project", "args": {"client_confirmed": False, "name": "X", "budget": 900, "style": "naturel"}},
            "Pouvez-vous confirmer ?",
        ]
    )
    client = api("client")
    conv = client.post("/api/agent/conversations", {}, format="json").json()
    r = client.post(f"/api/agent/conversations/{conv['id']}/messages", {"content": "Chambre 900 DT"}, format="multipart").json()
    assert r["project_id"] is None
    from smartdeco.projects.models import Project

    assert not Project.objects.exists()


def test_visitor_mode_is_limited(fake_llm):
    from django.test import Client

    fake = fake_llm(["Bonjour !", "Encore ?"])
    c = Client()
    conv = c.post("/api/agent/conversations", {}, content_type="application/json").json()
    r = c.post(f"/api/agent/conversations/{conv['id']}/messages", {"content": "Bonjour"})
    assert r.status_code == 200
    assert fake.calls[0]["tools"] == ["search_catalog"] and "MODE VISITEUR" in fake.calls[0]["messages"][0]["content"]
    assert Client().get(f"/api/agent/conversations/{conv['id']}").status_code == 403  # autre visiteur


def test_correct_message_regenerates(api, fake_llm):
    fake_llm(["Réponse 1", "Réponse corrigée"])
    client = api("client")
    conv = client.post("/api/agent/conversations", {}, format="json").json()
    client.post(f"/api/agent/conversations/{conv['id']}/messages", {"content": "Salon 1000 DT"}, format="multipart")
    msg = client.get(f"/api/agent/conversations/{conv['id']}").json()["messages"][0]
    r = client.post(
        f"/api/agent/conversations/{conv['id']}/messages/{msg['id']}/correct", {"content": "Salon 1500 DT"}, format="json"
    ).json()
    assert r["message"]["content"] == "Réponse corrigée"
    msgs = client.get(f"/api/agent/conversations/{conv['id']}").json()["messages"]
    assert [m["content"] for m in msgs] == ["Salon 1500 DT", "Réponse corrigée"]


# ---------------------------------------------------------------- comptes, catalogue, pages


def test_register_login_reset(db, seeded):
    from django.test import Client

    c = Client()
    r = c.post(
        "/inscription/",
        {"role": "CLIENT", "name": "Nour", "email": "nour@test.tn", "password": "Decoration!2026", "password2": "Decoration!2026"},
    )
    assert r.status_code == 302
    c.post("/deconnexion/")
    r = c.post("/api/auth/login", {"email": "nour@test.tn", "password": "Decoration!2026"}, content_type="application/json")
    assert r.status_code == 200 and r.json()["access"]
    c.post("/mot-de-passe-oublie/", {"email": "nour@test.tn"})
    link = next(line for line in mail.outbox[-1].body.splitlines() if "/reinitialiser/" in line)
    path = link[link.index("/reinitialiser/") :]
    assert c.post(path, {"password": "Nouveau!Mot2026", "password2": "Nouveau!Mot2026"}).status_code == 302
    assert c.post(path, {"password": "Encore!Mot2026", "password2": "Encore!Mot2026"}).status_code == 200  # lien à usage unique
    assert c.post("/connexion/", {"email": "nour@test.tn", "password": "Nouveau!Mot2026"}).status_code == 302


def test_suspended_user_cannot_login(users, api):
    api("admin").patch(f"/api/admin/users/{users['client'].id}", {"status": "SUSPENDED"}, format="json")
    from django.test import Client

    r = Client().post("/api/auth/login", {"email": "client@smartdeco.tn", "password": "SmartDeco2026"}, content_type="application/json")
    assert r.status_code == 403


def test_architect_registration_requires_validation(db, seeded):
    from rest_framework.test import APIClient

    from smartdeco.proposals.services import list_architects

    r = APIClient().post(
        "/api/auth/register",
        {"name": "Amel", "email": "amel@test.tn", "password": "Architecte!2026", "role": "ARCHITECT", "specialties": ["bureau"]},
        format="json",
    )
    assert r.status_code == 201
    assert not list_architects().filter(user__email="amel@test.tn").exists()


def test_catalog_search_and_csv_import(api, db):
    anon_items = api("client").get("/api/products?max_price=100").json()["items"]
    assert anon_items and all(p["price"] <= 100 for p in anon_items)
    found = api("client").get("/api/products?q=rotin").json()["items"]
    assert any("rotin" in p["name"].lower() or p["material"] == "rotin" for p in found)
    csv = "name,price,category,styles,color\nTabouret Zitouna,75,Chaises,tunisien;bohème,bois\nSans prix,,Chaises,,\n"
    from django.core.files.uploadedfile import SimpleUploadedFile

    r = api("admin").post("/api/products/import", {"file": SimpleUploadedFile("c.csv", csv.encode())}, format="multipart").json()
    assert r["created"] == 1 and len(r["errors"]) == 1
    assert api("client").post("/api/products/import", {"csv": csv}, format="json").status_code == 403


@pytest.mark.parametrize("lang", ["fr", "ar", "en"])
def test_pages_render_in_three_languages(users, lang):
    from django.test import Client

    c = Client(HTTP_ACCEPT_LANGUAGE=lang)
    for url in ["/", "/catalogue/", "/assistant/", "/connexion/", "/inscription/"]:
        assert c.get(url).status_code == 200, url
    c.force_login(users["client"])
    for url in ["/projets/", "/projets/nouveau/", "/profil/"]:
        assert c.get(url).status_code == 200, url
    html = c.get("/").content.decode()
    assert f'lang="{lang}"' in html and (('dir="rtl"' in html) == (lang == "ar"))
    a = Client(HTTP_ACCEPT_LANGUAGE=lang)
    a.force_login(users["admin"])
    for url in [
        "/gestion/",
        "/gestion/indicateurs/",
        "/gestion/produits/",
        "/gestion/comptes/",
        "/gestion/architectes/",
        "/gestion/parametres/",
    ]:
        assert a.get(url).status_code == 200, url
    ar = Client(HTTP_ACCEPT_LANGUAGE=lang)
    ar.force_login(users["architecte"])
    assert ar.get("/architecte/").status_code == 200
