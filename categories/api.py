import json

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from main.models import Post
from main.views.api import _authenticate_token

from .forms import CategoryForm
from .models import Category


def serialize(category):
    return {
        "id": category.pk,
        "name": category.name,
        "slug": category.slug,
        "description": category.description,
        "url": category.get_absolute_url(),
    }


def read_json(request):
    try:
        data = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def denied():
    return JsonResponse({"ok": False, "error": "Not authorized."}, status=403)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def categories(request):
    user = _authenticate_token(request)
    if not user:
        return denied()
    if request.method == "GET":
        return JsonResponse(
            {"ok": True, "categories": [serialize(c) for c in Category.objects.filter(owner=user)]}
        )
    data = read_json(request)
    if data is None:
        return JsonResponse({"ok": False, "error": "Expected a JSON object."}, status=400)
    form = CategoryForm(data, owner=user)
    if not form.is_valid():
        return JsonResponse({"ok": False, "errors": form.errors.get_json_data()}, status=400)
    category = form.save()
    return JsonResponse({"ok": True, "category": serialize(category)}, status=201)


@csrf_exempt
@require_http_methods(["GET", "PATCH", "DELETE"])
def category(request, pk):
    user = _authenticate_token(request)
    if not user:
        return denied()
    instance = Category.objects.filter(owner=user, pk=pk).first()
    if instance is None:
        return JsonResponse({"ok": False, "error": "Category not found."}, status=404)
    if request.method == "DELETE":
        instance.delete()
        return JsonResponse({"ok": True})
    if request.method == "PATCH":
        data = read_json(request)
        if data is None:
            return JsonResponse({"ok": False, "error": "Expected a JSON object."}, status=400)
        values = {"name": instance.name, "description": instance.description}
        values.update({k: v for k, v in data.items() if k in values})
        form = CategoryForm(values, owner=user, instance=instance)
        if not form.is_valid():
            return JsonResponse({"ok": False, "errors": form.errors.get_json_data()}, status=400)
        instance = form.save()
    return JsonResponse({"ok": True, "category": serialize(instance)})


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def post_categories(request, slug):
    user = _authenticate_token(request)
    if not user:
        return denied()
    post = Post.objects.filter(owner=user, slug=slug).first()
    if post is None:
        return JsonResponse({"ok": False, "error": "Post not found."}, status=404)
    if request.method == "PUT":
        data = read_json(request)
        ids = data.get("category_ids") if data is not None else None
        if not isinstance(ids, list) or any(type(pk) is not int or pk < 1 for pk in ids):
            return JsonResponse(
                {"ok": False, "error": "category_ids must be a list of positive integers."},
                status=400,
            )
        ids = set(ids)
        selected = list(Category.objects.filter(owner=user, pk__in=ids))
        if len(selected) != len(ids):
            return JsonResponse(
                {"ok": False, "error": "Choose categories belonging to this account."}, status=400
            )
        with transaction.atomic():
            post.categories.set(selected)
    return JsonResponse(
        {"ok": True, "categories": [serialize(c) for c in post.categories.filter(owner=user)]}
    )
