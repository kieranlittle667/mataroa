from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from main.views import general
from selfhost.visibility import PRIVATE_STATUSES, post_status, public_posts

from .forms import CategoryForm, PostCategoryForm, PostCategoryUpdateForm
from .models import Category


def public_categories(owner):
    return (
        Category.objects.filter(owner=owner)
        .annotate(
            published_count=Count(
                "posts",
                filter=Q(
                    posts__owner=owner,
                    posts__published_at__isnull=False,
                    posts__published_at__lte=timezone.now().date(),
                )
                & ~Q(posts__management_state__status__in=PRIVATE_STATUSES),
                distinct=True,
            )
        )
        .filter(published_count__gt=0)
    )


class CategoryIndex(ListView):
    template_name = "categories/index.html"
    context_object_name = "categories"

    def get_queryset(self):
        return public_categories(self.request.blog_user)

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            "blog_user": self.request.blog_user,
        }


class CategoryDetail(ListView):
    template_name = "categories/detail.html"
    context_object_name = "posts"

    def get_queryset(self):
        self.category = get_object_or_404(
            public_categories(self.request.blog_user), slug=self.kwargs["slug"]
        )
        return public_posts(self.request.blog_user).filter(categories=self.category)

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            "blog_user": self.request.blog_user,
            "category": self.category,
        }


class CategoryManage(LoginRequiredMixin, ListView):
    template_name = "categories/manage.html"
    context_object_name = "categories"

    def get_queryset(self):
        return Category.objects.filter(owner=self.request.user).annotate(
            post_count=Count(
                "posts", filter=Q(posts__owner=self.request.user), distinct=True
            ),
            published_count=Count(
                "posts",
                filter=Q(
                    posts__owner=self.request.user,
                    posts__published_at__isnull=False,
                    posts__published_at__lte=timezone.now().date(),
                )
                & ~Q(posts__management_state__status__in=PRIVATE_STATUSES),
                distinct=True,
            ),
        )


class OwnerCategoryFormMixin(LoginRequiredMixin):
    model = Category
    form_class = CategoryForm
    template_name = "categories/form.html"
    success_url = reverse_lazy("categories:manage")

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "owner": self.request.user}

    def get_queryset(self):
        return Category.objects.filter(owner=self.request.user)

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Category saved.")
        return response


class CategoryCreate(OwnerCategoryFormMixin, CreateView):
    pass


class CategoryUpdate(OwnerCategoryFormMixin, UpdateView):
    pass


class CategoryDelete(LoginRequiredMixin, DeleteView):
    model = Category
    template_name = "categories/confirm_delete.html"
    success_url = reverse_lazy("categories:manage")

    def get_queryset(self):
        return Category.objects.filter(owner=self.request.user)

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Category deleted. Its posts have been kept.")
        return response


class PostCategoryMixin:
    fields = None

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "owner": self.request.user}

    def form_valid(self, form):
        with transaction.atomic():
            response = super().form_valid(form)
            self.object.categories.set(form.cleaned_data["categories"])
            self.object.tags.set(form.cleaned_data["tags"])
        return response


class CategorizedPostCreate(PostCategoryMixin, general.PostCreate):
    form_class = PostCategoryForm


class CategorizedPostUpdate(PostCategoryMixin, general.PostUpdate):
    form_class = PostCategoryUpdateForm


class CategorizedPostDetail(general.PostDetail):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["post_categories"] = self.object.categories.filter(
            owner=self.object.owner
        )
        context["post_tags"] = self.object.tags.filter(owner=self.object.owner)
        context["private_post_status"] = (
            post_status(self.object)
            if post_status(self.object) in PRIVATE_STATUSES
            else ""
        )
        return context
