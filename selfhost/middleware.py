from django.http import Http404
from django.urls import resolve
from main import models

# v1.5 expects one blog subdomain per user. Route the sole configured custom
# domain as a blog only for blog views, keeping author views on the same host.
BLOG_VIEWS = {
    'category_index', 'category_detail', 'tag_index', 'tag_detail',
    'index', 'post_detail', 'post_detail_p', 'post_detail_redir_a',
    'post_detail_redir_b', 'post_update', 'post_delete', 'rss_feed', 'sitemap',
    'comment_create', 'comment_create_author', 'comment_delete', 'comment_approve',
    'notification_subscribe', 'notification_unsubscribe',
    'notification_unsubscribe_key', 'page_detail', 'page_update', 'page_delete',
}

def single_blog(get_response):
    def middleware(request):
        request.get_host()  # validate ALLOWED_HOSTS before routing
        if resolve(request.path_info).url_name in BLOG_VIEWS:
            try:
                user = models.User.objects.get(username='paige')
            except models.User.DoesNotExist:
                raise Http404
            if resolve(request.path_info).url_name in {'post_detail', 'post_detail_p', 'comment_create', 'comment_create_author'}:
                slug = resolve(request.path_info).kwargs.get('slug')
                post = models.Post.objects.filter(owner=user, slug=slug).first()
                if post is not None and not post.is_published and request.user != user:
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
            response['Location'] = response['Location'].replace('paige.blogtest.kieranl.me', 'blogtest.kieranl.me')
        return response
    return middleware
