"""Paginated public posts and owner-only bulk post actions."""

import hashlib
import json

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe

from main.models import AnalyticPage, Page, Post
from selfhost.models import PostVisibility
from selfhost.visibility import (
    PRIVATE_STATUSES,
    lock_newsletter,
    post_status,
    public_posts,
)

STATUSES = [
    ("all", "All posts"),
    ("published", "Published"),
    ("draft", "Drafts"),
    ("scheduled", "Scheduled"),
    ("hidden", "Hidden"),
    ("archived", "Archived"),
]
ACTIONS = [
    ("hide", "Hide"),
    ("archive", "Archive"),
    ("restore", "Restore"),
    ("delete", "Delete permanently"),
]
SALT = "selfhost.bulk-posts.v1"


@require_safe
def blog_index(request):
    posts = (
        public_posts(request.blog_user)
        .defer("body")
        .order_by("-published_at", "-created_at", "-pk")
    )
    page = Paginator(posts, 20).get_page(request.GET.get("page"))
    if request.user != request.blog_user:
        AnalyticPage.objects.create(user=request.blog_user, path="index")
    return render(
        request,
        "main/blog_index.html",
        {
            "blog_user": request.blog_user,
            "posts": page,
            "page_obj": page,
            "pages": Page.objects.filter(
                owner=request.blog_user, is_hidden=False
            ).defer("body"),
        },
    )


class FilterForm(forms.Form):
    q = forms.CharField(label="Search posts", max_length=200, required=False)
    status = forms.ChoiceField(label="Status", choices=STATUSES, required=False)


class BulkForm(forms.Form):
    action = forms.ChoiceField(label="Action", choices=ACTIONS)
    posts = forms.ModelMultipleChoiceField(queryset=Post.objects.none())

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["posts"].queryset = Post.objects.filter(owner=owner)

    def clean_posts(self):
        posts = self.cleaned_data["posts"]
        if posts.count() > 100:
            raise forms.ValidationError("Select no more than 100 posts at a time.")
        if (
            self.cleaned_data.get("action") == "restore"
            and posts.exclude(management_state__status__in=PRIVATE_STATUSES).exists()
        ):
            raise forms.ValidationError("Restore is only for hidden or archived posts.")
        return posts


def fingerprint(posts):
    rows = [
        (p.pk, p.title, p.slug, p.updated_at, p.published_at, post_status(p))
        for p in posts
    ]
    return hashlib.sha256(json.dumps(rows, default=str).encode()).hexdigest()


def management_context(request):
    form = FilterForm(request.GET)
    posts = Post.objects.filter(owner=request.user).select_related("management_state")
    if form.is_valid():
        q = form.cleaned_data["q"]
        status = form.cleaned_data["status"] or "all"
        for word in q.split():
            posts = posts.filter(Q(title__icontains=word) | Q(body__icontains=word))
        if status in PRIVATE_STATUSES:
            posts = posts.filter(management_state__status=status)
        elif status != "all":
            posts = posts.exclude(management_state__status__in=PRIVATE_STATUSES)
            if status == "draft":
                posts = posts.filter(published_at__isnull=True)
            elif status == "scheduled":
                posts = posts.filter(published_at__gt=timezone.now().date())
            else:
                posts = posts.filter(published_at__lte=timezone.now().date())
    else:
        posts = posts.none()
    page = Paginator(posts.order_by("-created_at", "-pk"), 20).get_page(
        request.GET.get("page")
    )
    for post in page:
        post.management_label = post_status(post).capitalize()
    query = request.GET.copy()
    query.pop("page", None)
    return {
        "filter_form": form,
        "page_obj": page,
        "list_query": query.urlencode(),
        "actions": ACTIONS,
    }


@login_required
@require_safe
def manage_posts(request):
    return render(request, "selfhost/post_manage.html", management_context(request))


@login_required
@require_POST
def bulk_posts(request):
    form = BulkForm(request.POST, owner=request.user)
    if form.is_valid():
        action = form.cleaned_data["action"]
        ids = sorted(form.cleaned_data["posts"].values_list("pk", flat=True))
        if "confirm" not in request.POST:
            posts = list(
                Post.objects.filter(owner=request.user, pk__in=ids)
                .select_related("management_state")
                .order_by("pk")
            )
            token = signing.dumps(
                {
                    "owner": request.user.pk,
                    "action": action,
                    "ids": ids,
                    "fingerprint": fingerprint(posts),
                },
                salt=SALT,
            )
            return render(
                request,
                "selfhost/post_bulk_confirm.html",
                {
                    "posts": posts,
                    "action": action,
                    "action_label": dict(ACTIONS)[action],
                    "token": token,
                },
            )
        try:
            approved = signing.loads(
                request.POST.get("token", ""), salt=SALT, max_age=900
            )
        except signing.BadSignature:
            form.add_error(
                None,
                "The confirmation has expired or is invalid. Select your posts again.",
            )
        else:
            with transaction.atomic():
                lock_newsletter()
                posts = list(
                    Post.objects.filter(owner=request.user, pk__in=ids)
                    .select_related("management_state")
                    .select_for_update(of=("self",))
                    .order_by("pk")
                )
                expected = {
                    "owner": request.user.pk,
                    "action": action,
                    "ids": ids,
                    "fingerprint": fingerprint(posts),
                }
                if approved != expected or len(posts) != len(ids):
                    form.add_error(
                        None,
                        "The selected posts have changed. Review your selection again.",
                    )
                else:
                    if action == "delete":
                        Post.objects.filter(owner=request.user, pk__in=ids).delete()
                    else:
                        status = {
                            "hide": "hidden",
                            "archive": "archived",
                            "restore": "visible",
                        }[action]
                        for post in posts:
                            if (
                                action == "restore"
                                and post_status(post) not in PRIVATE_STATUSES
                            ):
                                continue
                            state, _ = PostVisibility.objects.get_or_create(post=post)
                            state.status = status
                            if action == "restore":
                                state.suppress_newsletter = True
                            state.save()
                    past = {
                        "hide": "hidden",
                        "archive": "archived",
                        "restore": "restored",
                        "delete": "deleted",
                    }[action]
                    messages.success(
                        request,
                        f"{len(ids)} post{'s' if len(ids) != 1 else ''} {past}.",
                    )
                    return redirect("post_manage")
    return render(
        request,
        "selfhost/post_manage.html",
        {**management_context(request), "bulk_form": form},
        status=400,
    )
