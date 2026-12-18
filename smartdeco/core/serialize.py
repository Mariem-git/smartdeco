"""Conversion des objets en JSON pour l'API (sans champs sensibles)."""


def dt(v):
    return v.isoformat() if v else None


def user(u, private=False):
    d = {"id": u.id, "name": u.name, "role": u.role, "city": u.city}
    if private:
        d.update(
            email=u.email,
            status=u.status,
            preferred_styles=u.preferred_styles,
            average_budget=u.average_budget,
            favorite_colors=u.favorite_colors,
            photo_consent=u.photo_consent,
            google=bool(u.google_id),
            created_at=dt(u.date_joined),
        )
        prof = getattr(u, "architect_profile", None) if u.is_architect else None
        if prof:
            d["architect_profile"] = architect(prof, with_user=False)
    return d


def architect(a, with_user=True):
    d = {
        "user_id": a.user_id,
        "bio": a.bio,
        "specialties": a.specialties,
        "city": a.city,
        "available": a.available,
        "portfolio": a.portfolio,
        "validated": a.validated,
        "active": a.active,
    }
    if with_user:
        d["name"] = a.user.name
    return d


def product(p):
    return {
        "id": p.id,
        "name": p.name,
        "description": p.description,
        "price": p.price,
        "width_cm": p.width_cm,
        "depth_cm": p.depth_cm,
        "height_cm": p.height_cm,
        "material": p.material,
        "color": p.color,
        "color_hex": p.color_hex,
        "stock": p.stock,
        "supplier": p.supplier,
        "buy_url": p.buy_url,
        "images": p.images,
        "category": {"id": p.category_id, "name": p.category.name},
        "styles": [{"id": s.id, "name": s.name} for s in p.styles.all()],
        "active": p.active,
        "has_embedding": p.embedding is not None,
    }


def image(i):
    return {
        "id": i.id,
        "url": i.url,
        "type": i.type,
        "version": i.version,
        "parent_id": i.parent_id,
        "width": i.width,
        "height": i.height,
        "quality_score": i.quality_score,
        "thumb": i.thumb,
        "feedback_reason": i.feedback_reason,
        "created_at": dt(i.created_at),
    }


def job(j):
    return {
        "id": j.id,
        "project_id": j.project_id,
        "type": j.type,
        "status": j.status,
        "progress": j.progress,
        "step": j.step,
        "duration_ms": j.duration_ms,
        "error": j.error,
        "result": j.result,
        "created_at": dt(j.created_at),
    }


def project(p, detail=False):
    d = {
        "id": p.id,
        "name": p.name,
        "room_type": p.room_type,
        "budget": p.budget,
        "wishes": p.wishes,
        "style": p.style,
        "surface": p.surface,
        "keep_furniture": p.keep_furniture,
        "liked_colors": p.liked_colors,
        "avoid_colors": p.avoid_colors,
        "palette": p.palette,
        "mode": p.mode,
        "status": p.status,
        "archived": p.archived,
        "deleted_at": dt(p.deleted_at),
        "user_id": p.user_id,
        "architect": {"id": p.architect_id, "name": p.architect.name} if p.architect_id else None,
        "created_at": dt(p.created_at),
        "updated_at": dt(p.updated_at),
    }
    if detail:
        d["analysis"] = p.analysis
        d["images"] = [image(i) for i in p.images.all()]
        d["proposals"] = [proposal(x) for x in p.proposals.order_by("-version")]
        d["jobs"] = [job(j) for j in p.jobs.all()[:5]]
    else:
        d["thumbnail"] = next((image(i)["url"] for i in sorted(p.images.all(), key=lambda i: i.created_at, reverse=True)), None)
    return d


def proposal(x):
    items = list(x.items.select_related("product__category"))
    return {
        "id": x.id,
        "project_id": x.project_id,
        "version": x.version,
        "status": x.status,
        "note": x.note,
        "palette": x.palette,
        "image_id": x.image_id,
        "estimated_budget": x.estimated_budget,
        "checks": x.checks,
        "architect": {"id": x.architect_id, "name": x.architect.name} if x.architect_id else None,
        "items": [
            {
                "id": i.id,
                "product": {
                    "id": i.product_id,
                    "name": i.product.name,
                    "price": i.product.price,
                    "category": i.product.category.name,
                    "image": i.product.image,
                    "color_hex": i.product.color_hex,
                    "buy_url": i.product.buy_url,
                    "width_cm": i.product.width_cm,
                    "depth_cm": i.product.depth_cm,
                },
                "quantity": i.quantity,
                "comment": i.comment,
                "subtotal": i.subtotal,
            }
            for i in items
        ],
        "total": sum(i.subtotal for i in items),
        "comments": [
            {
                "id": c.id,
                "author": {"id": c.author_id, "name": c.author.name, "role": c.author.role},
                "content": c.content,
                "created_at": dt(c.created_at),
            }
            for c in x.comments.select_related("author")
        ],
        "created_at": dt(x.created_at),
        "updated_at": dt(x.updated_at),
    }


def shopping(s):
    def alt(p):
        return {"id": p.id, "name": p.name, "price": p.price, "image": p.image} if p else None

    return {
        "items": [
            {
                "product": {
                    "id": r["item"].product_id,
                    "name": r["item"].product.name,
                    "price": r["item"].product.price,
                    "category": r["item"].product.category.name,
                    "buy_url": r["item"].product.buy_url,
                    "image": r["item"].product.image,
                },
                "quantity": r["item"].quantity,
                "frozen": r["item"].frozen,
                "subtotal": r["subtotal"],
                "alternatives": {"cheaper": alt(r["cheaper"]), "premium": alt(r["premium"])},
            }
            for r in s["items"]
        ],
        "total": s["total"],
        "budget": s["budget"],
        "remaining": s["remaining"],
        "frozen": s["frozen"],
    }
