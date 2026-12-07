"""Public search for the configured blog's published posts."""

from django import forms
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_safe

from main.models import Post


class SearchForm(forms.Form):
    q = forms.CharField(
        label="Search posts",
        required=False,
        max_length=200,
        widget=forms.TextInput(
            attrs={"type": "search", "aria-describedby": "search-help"}
        ),
        error_messages={"max_length": "Enter a search of 200 characters or fewer."},
    )


@require_safe
def post_search(request):
    form = SearchForm(request.GET)
    query = ""
    page = None
    if form.is_valid():
        query = form.cleaned_data["q"]
        if query:
            posts = Post.objects.select_related("owner").filter(
                owner=request.blog_user,
                published_at__isnull=False,
                published_at__lte=timezone.now().date(),
            )
            for word in query.split():
                posts = posts.filter(Q(title__icontains=word) | Q(body__icontains=word))
            page = Paginator(
                posts.order_by("-published_at", "-created_at", "-pk"), 20
            ).get_page(request.GET.get("page"))
    return render(
        request,
        "selfhost/search.html",
        {
            "blog_user": request.blog_user,
            "form": form,
            "query": query,
            "page_obj": page,
        },
    )
