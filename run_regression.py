import pathlib, shutil, subprocess, sys, os, json, datetime, base64

p = pathlib.Path(__file__).resolve().parent
app = p / "work/app"
from prepare_test_app import prepare

app = prepare(p)
shutil.copytree(p / "selfhost", app / "selfhost", dirs_exist_ok=True)
shutil.copytree(p / "categories", app / "categories", dirs_exist_ok=True)
shutil.copytree(p / "posttags", app / "posttags", dirs_exist_ok=True)
subprocess.run([sys.executable, str(p / "build_patch.py")], cwd=app, check=True)
subprocess.run([sys.executable, str(p / "category_patch.py")], cwd=app, check=True)
subprocess.run([sys.executable, str(p / "tags_patch.py")], cwd=app, check=True)
sys.path.insert(0, str(app))
os.chdir(app)
os.environ.update(
    DJANGO_SETTINGS_MODULE="selfhost.settings",
    SECRET_KEY="local-validation-only",
    DOMAIN="blogtest.kieranl.me",
    DATABASE_URL="postgres://unused:unused@localhost/unused",
)
from django.conf import settings

settings.DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": str(p / "work/validation.sqlite3"),
    }
}
import django

django.setup()
from django.core.management import call_command

call_command("migrate", verbosity=0)
from django.test import Client
from django.core.files.uploadedfile import SimpleUploadedFile
from main.models import User, Post, Image

User.objects.all().delete()
u = User.objects.create_user(
    username="paige",
    password="local-validation-password",
    blog_title="Paige's blog",
    custom_domain="blogtest.kieranl.me",
    is_grandfathered=True,
    is_approved=True,
    notifications_on=False,
)
guest = Client(HTTP_HOST="blogtest.kieranl.me", HTTP_X_FORWARDED_PROTO="https")
author = Client(
    enforce_csrf_checks=True,
    HTTP_HOST="blogtest.kieranl.me",
    HTTP_X_FORWARDED_PROTO="https",
)
checks = {}


def check(name, value):
    assert value, name
    checks[name] = "passed"


def get(path, c=guest):
    return c.get(path, secure=True)


def post(path, data, c=author):
    r = get(path, c)
    token = c.cookies["mataroa_csrftoken"].value
    return c.post(
        path,
        data,
        secure=True,
        HTTP_X_CSRFTOKEN=token,
        HTTP_ORIGIN="https://blogtest.kieranl.me",
    )


check("public home", get("/").status_code == 200)
r = post(
    "/accounts/login/", {"username": "paige", "password": "local-validation-password"}
)
check("login with CSRF", r.status_code == 302)
check("dashboard", get("/dashboard/", author).status_code == 200)
r = post(
    "/new/post/",
    {"title": "Private draft", "body": "Private draft body", "published_at": ""},
)
check("draft creation", r.status_code == 302)
draft = Post.objects.get(title="Private draft")
url = draft.url_path
check("draft correct URL", draft.get_absolute_url() == "//blogtest.kieranl.me" + url)
check("author draft preview", get(url, author).status_code == 200)
check("anonymous draft denied", get(url).status_code == 404)
check("draft absent from RSS", b"Private draft" not in get("/rss/").content)
scheduled = Post.objects.create(
    owner=u,
    title="Scheduled private",
    slug="scheduled-private",
    body="Future secret",
    published_at=datetime.date.today() + datetime.timedelta(days=5),
)
check("anonymous scheduled post denied", get(scheduled.url_path).status_code == 404)
check(
    "owner scheduled post preview", get(scheduled.url_path, author).status_code == 200
)
check("scheduled absent from RSS", b"Scheduled private" not in get("/rss/").content)
check(
    "missing CSRF rejected",
    author.post(
        "/new/post/", {"title": "Rejected", "body": "body"}, secure=True
    ).status_code
    == 403,
)

r = post(
    url + "edit/",
    {
        "title": "Public test",
        "slug": draft.slug,
        "body": "Edited body",
        "published_at": datetime.date.today().isoformat(),
    },
)
check("edit and publish", r.status_code == 302)
check(
    "public published post",
    get(url).status_code == 200 and b"Edited body" in get(url).content,
)
check("RSS published post", b"Public test" in get("/rss/").content)
check("API unauthorized", get("/api/posts/").status_code == 403)
r = guest.get("/api/posts/", secure=True, HTTP_AUTHORIZATION="Bearer " + u.api_key)
check(
    "API token and public URLs",
    r.status_code == 200
    and b"blogtest.kieranl.me" in r.content
    and b"paige.blogtest" not in r.content,
)
r = post(
    "/images/",
    {
        "file": SimpleUploadedFile(
            "test.png",
            base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aWQ0AAAAASUVORK5CYII="
            ),
            content_type="image/png",
        )
    },
)
check("image upload", r.status_code == 302 and Image.objects.count() == 1)
i = Image.objects.get()
check("raw image", get("/images/" + i.slug + ".png").status_code == 200)
for path in [
    "/accounts/create/",
    "/accounts/humanity-diagnostics/00000000-0000-0000-0000-000000000000/",
    "/billing/overview/",
    "/dja/",
    "/moderation/index/",
]:
    check("blocked " + path, get(path).status_code == 404)
check(
    "invalid Host denied",
    Client(HTTP_HOST="evil.invalid").get("/", secure=True).status_code == 400,
)
check(
    "cache prevention",
    get("/dashboard/", author)["Cache-Control"] == "private, no-store, max-age=0"
    and get("/")["Cloudflare-CDN-Cache-Control"] == "no-store",
)
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes

u.refresh_from_db()
setup = (
    "/accounts/reset/"
    + urlsafe_base64_encode(force_bytes(u.pk))
    + "/"
    + default_token_generator.make_token(u)
    + "/"
)
check("password setup link", get(setup).status_code == 302)
(p / "work/validation-results.json").write_text(
    json.dumps(
        {"scope": "Isolated selfhost regression checks with SQLite", "checks": checks},
        indent=2,
    )
)
print(json.dumps(checks, indent=2))
