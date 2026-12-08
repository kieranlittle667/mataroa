from django.http import HttpResponse
from django.urls import path, re_path, include
from django.conf import settings
from django.contrib import admin
from django.views.static import serve
from main.urls import urlpatterns as upstream
from categories import views as category_views
from selfhost import newsletter, post_management
from selfhost.search import post_search
from selfhost.login import ProtectedLogin

post_views = {
    "post_create": category_views.CategorizedPostCreate,
    "post_update": category_views.CategorizedPostUpdate,
    "post_detail": category_views.CategorizedPostDetail,
    "post_detail_p": category_views.CategorizedPostDetail,
}
upstream = [path(str(p.pattern), post_views[p.name].as_view(), name=p.name) if getattr(p, "name", None) in post_views else p for p in upstream]

def health(request):
    from django.db import connection
    with connection.cursor() as c:
        c.execute('SELECT 1')
    return HttpResponse('ok', content_type='text/plain')

upstream = [path(str(p.pattern), newsletter.subscribe, name=p.name) if getattr(p, "name", None) == "notification_subscribe" else path(str(p.pattern), newsletter.unsubscribe, name=p.name) if getattr(p, "name", None) == "notification_unsubscribe_key" else path(str(p.pattern), newsletter.unsubscribe_by_email, name=p.name) if getattr(p, "name", None) == "notification_unsubscribe" else p for p in upstream]
urlpatterns = [
    path("accounts/login/", ProtectedLogin.as_view(), name="login"),
    path("", post_management.blog_index, name="index"),
    path("dashboard/posts/", post_management.manage_posts, name="post_manage"),
    path("dashboard/posts/bulk/", post_management.bulk_posts, name="post_bulk"),
    path("search/", post_search, name="post_search"),
    path("newsletter/confirm/<str:token>/", newsletter.confirm, name="notification_confirm"),
    path("", include("posttags.urls")),
    path("", include("categories.urls")),
    path("healthz", health),
    path("dja/", admin.site.urls),
    re_path(r"^static/(?P<path>.*)$", serve, {"document_root": settings.STATIC_ROOT}),
] + [p for p in upstream if getattr(p, "name", None) != "index"]
