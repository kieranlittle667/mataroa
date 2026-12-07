from django.conf import settings
from django.http import Http404, HttpResponsePermanentRedirect
from functools import lru_cache
import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from django.urls import resolve
from main import models
from selfhost.visibility import PRIVATE_STATUSES

# v1.5 expects one blog subdomain per user. Route the sole configured custom
# domain as a blog only for blog views, keeping author views on the same host.
BLOG_VIEWS = {
    'category_index', 'category_detail', 'tag_index', 'tag_detail', 'post_search',
    'index', 'post_detail', 'post_detail_p', 'post_detail_redir_a',
    'post_detail_redir_b', 'post_update', 'post_delete', 'rss_feed', 'sitemap',
    'comment_create', 'comment_create_author', 'comment_delete', 'comment_approve',
    'notification_subscribe', 'notification_unsubscribe', 'notification_confirm',
    'notification_unsubscribe_key', 'page_detail', 'page_update', 'page_delete',
}

def single_blog(get_response):
    def middleware(request):
        request.get_host()  # validate ALLOWED_HOSTS before routing
        if resolve(request.path_info).url_name in BLOG_VIEWS:
            try:
                user = models.User.objects.get(username=settings.SELFHOST_BLOG_USERNAME)
            except models.User.DoesNotExist:
                raise Http404
            if resolve(request.path_info).url_name in {'post_detail', 'post_detail_p', 'comment_create', 'comment_create_author'}:
                slug = resolve(request.path_info).kwargs.get('slug')
                post = models.Post.objects.select_related("management_state").filter(owner=user, slug=slug).first()
                if post is not None and request.user != user and (not post.is_published or getattr(getattr(post, "management_state", None), "status", None) in PRIVATE_STATUSES):
                    raise Http404
            request.subdomain = user.username
            request.blog_user = user
            request.theme_zialucia = user.theme_zialucia
            request.theme_sansserif = user.theme_sansserif
        elif request.user.is_authenticated:
            request.theme_zialucia = request.user.theme_zialucia
            request.theme_sansserif = request.user.theme_sansserif
        return get_response(request)
    return middleware

def no_cache(get_response):
    def middleware(request):
        if request.path.startswith(('/accounts/create/', '/accounts/humanity-diagnostics/', '/billing/', '/webhook/', '/admin/', '/dja/', '/moderation/')):
            raise Http404
        response = get_response(request)
        response['Cache-Control'] = 'private, no-store, max-age=0'
        response['CDN-Cache-Control'] = 'no-store'
        response['Cloudflare-CDN-Cache-Control'] = 'no-store'
        response['Pragma'] = 'no-cache'
        # Normalize v1.5 redirects that still assume username.main-domain.
        if response.has_header('Location'):
            location = urlsplit(response['Location'])
            if location.hostname == settings.SELFHOST_BLOG_USERNAME + '.' + settings.CANONICAL_HOST:
                response['Location'] = urlunsplit((location.scheme, settings.CANONICAL_HOST, location.path, location.query, location.fragment))
        return response
    return middleware


@lru_cache(maxsize=4)
def _redirects(filename):
    if not filename:
        return {}
    mapping = json.loads(Path(filename).read_text(encoding="utf-8"))
    if not isinstance(mapping, dict):
        raise ValueError("Redirect file must be an object")
    for source, target in mapping.items():
        for path in (source, target):
            parts = urlsplit(path)
            if not path.startswith("/") or path.startswith("//") or parts.netloc or parts.scheme or parts.query or parts.fragment or "\\" in path or any(ord(c) < 32 for c in path):
                raise ValueError("Redirects must use local paths")
        if source == target or target in mapping:
            raise ValueError("Redirect chains/loops are not accepted")
    return mapping


def wordpress_redirects(get_response):
    def middleware(request):
        request.get_host()
        mapping = _redirects(settings.SELFHOST_REDIRECTS_FILE)
        target = mapping.get(request.path_info)
        if target and request.method in {"GET", "HEAD"}:
            query = request.META.get("QUERY_STRING", "")
            return HttpResponsePermanentRedirect(target + ("?" + query if query else ""))
        return get_response(request)
    return middleware
