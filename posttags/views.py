from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from selfhost.visibility import PRIVATE_STATUSES, public_posts

from .forms import TagForm
from .models import Tag


def public_tags(owner):
    return (
        Tag.objects.filter(owner=owner)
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


class TagIndex(ListView):
    template_name = "posttags/index.html"
    context_object_name = "tags"

    def get_queryset(self):
        return public_tags(self.request.blog_user)

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            "blog_user": self.request.blog_user,
        }


class TagDetail(ListView):
    template_name = "posttags/detail.html"
    context_object_name = "posts"

    def get_queryset(self):
        self.tag = get_object_or_404(
            public_tags(self.request.blog_user), slug=self.kwargs["slug"]
        )
        return public_posts(self.request.blog_user).filter(tags=self.tag)

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            "blog_user": self.request.blog_user,
            "tag": self.tag,
        }


class TagManage(LoginRequiredMixin, ListView):
    template_name = "posttags/manage.html"
    context_object_name = "tags"

    def get_queryset(self):
        return Tag.objects.filter(owner=self.request.user).annotate(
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


class OwnerTagFormMixin(LoginRequiredMixin):
    model = Tag
    form_class = TagForm
    template_name = "posttags/form.html"
    success_url = reverse_lazy("posttags:manage")

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "owner": self.request.user}

    def get_queryset(self):
        return Tag.objects.filter(owner=self.request.user)

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Tag saved.")
        return response


class TagCreate(OwnerTagFormMixin, CreateView):
    pass


class TagUpdate(OwnerTagFormMixin, UpdateView):
    pass


class TagDelete(LoginRequiredMixin, DeleteView):
    model = Tag
    template_name = "posttags/confirm_delete.html"
    success_url = reverse_lazy("posttags:manage")

    def get_queryset(self):
        return Tag.objects.filter(owner=self.request.user)

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Tag deleted. Its posts have been kept.")
        return response
