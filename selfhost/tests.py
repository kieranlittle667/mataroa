"""Migration and domain safeguards, using synthetic content only."""

import hashlib
import json
import tempfile
from pathlib import Path

from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings

from categories.models import Category
from main.models import Comment, Image, Page, Post, User
from posttags.models import Tag
from selfhost.middleware import _redirects, no_cache, wordpress_redirects
from selfhost.wordpress_import import FORMAT, import_bundle


@override_settings(
    CANONICAL_HOST="a5ramblings.uk",
    EMAIL_BACKEND="django.core.mail.backends.dummy.EmailBackend",
)
class ImportTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.user = User.objects.create_user(
            username="paige",
            password="unchanged",
            notifications_on=False,
            mail_export_on=False,
        )
        (self.root / "image.jpeg").write_bytes(b"synthetic-image")
        self.bundle = {
            "format": FORMAT,
            "target_domain": "a5ramblings.uk",
            "blog_title": "Synthetic Blog",
            "blog_byline": "Synthetic description",
            "categories": [
                {"source_id": "1", "name": "Books", "slug": "books", "description": ""}
            ],
            "tags": [
                {
                    "source_id": "2",
                    "name": "Reading",
                    "slug": "reading",
                    "description": "",
                }
            ],
            "posts": [
                {
                    "source_id": "10",
                    "title": "Old post",
                    "slug": "old-post",
                    "body": "<p>Original text</p>",
                    "published_at": "2015-06-18",
                    "created_gmt": "2015-06-17 23:30:00",
                    "modified_gmt": "2015-06-19 10:00:00",
                    "category_ids": ["1"],
                    "tag_ids": ["2"],
                }
            ],
            "pages": [{"title": "About", "slug": "about", "body": "Original page"}],
            "comments": [
                {
                    "source_id": 600,
                    "post_source_id": "10",
                    "body": "Original comment",
                    "name": "Reader",
                    "email": "reader@example.com",
                    "approved": True,
                    "is_author": False,
                    "created_gmt": "2015-06-20 10:00:00",
                }
            ],
            "media": [
                {
                    "name": "Original",
                    "slug": "wp-11",
                    "extension": "jpeg",
                    "file": "image.jpeg",
                    "sha256": hashlib.sha256(b"synthetic-image").hexdigest(),
                }
            ],
        }

    def write(self):
        path = self.root / "bundle.json"
        path.write_text(json.dumps(self.bundle), encoding="utf-8")
        return path, hashlib.sha256(path.read_bytes()).hexdigest()

    def apply(self):
        path, digest = self.write()
        return import_bundle(path, "paige", True, digest)

    def test_import_preserves_dates_relations_media_and_login(self):
        self.assertTrue(self.apply()["applied"])
        post = Post.objects.get()
        self.assertEqual(str(post.published_at), "2015-06-18")
        self.assertEqual(str(post.created_at.date()), "2015-06-18")
        self.assertEqual(post.categories.get().name, "Books")
        self.assertEqual(post.tags.get().name, "Reading")
        self.assertIsNotNone(post.broadcasted_at)
        self.assertEqual(bytes(Image.objects.get().data), b"synthetic-image")
        self.assertEqual(Comment.objects.get().pk, 600)
        self.assertEqual(Page.objects.count(), 1)
        next_comment = Comment.objects.create(post=post, body="Next")
        self.assertGreater(next_comment.pk, 600)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("unchanged"))
        self.assertFalse(self.user.notifications_on)
        with self.assertRaisesMessage(ValueError, "existing content"):
            self.apply()

    def test_dry_run_has_no_writes(self):
        path, digest = self.write()
        self.assertFalse(import_bundle(path, "paige")["applied"])
        self.assertFalse(Post.objects.exists())
        self.assertFalse(Tag.objects.exists())

    def test_review_hash_required_and_checked(self):
        path, digest = self.write()
        for checksum in (None, "wrong"):
            with self.assertRaises(ValueError):
                import_bundle(path, "paige", True, checksum)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_email_must_be_disabled(self):
        with self.assertRaisesMessage(ValueError, "disabled"):
            self.apply()

    def test_author_mail_must_be_disabled(self):
        self.user.notifications_on = True
        self.user.save()
        with self.assertRaisesMessage(ValueError, "Disable author"):
            self.apply()
        self.assertFalse(Post.objects.exists())

    def test_wrong_domain_rejected(self):
        self.bundle["target_domain"] = "other.example.com"
        with self.assertRaisesMessage(ValueError, "target domain"):
            self.apply()

    def test_modified_media_rejected(self):
        (self.root / "image.jpeg").write_bytes(b"changed")
        with self.assertRaisesMessage(ValueError, "hash mismatch"):
            self.apply()

    def test_media_path_cannot_leave_bundle(self):
        self.bundle["media"][0]["file"] = "../outside.jpeg"
        with self.assertRaisesMessage(ValueError, "path/hash mismatch"):
            self.apply()

    def test_failure_rolls_back_everything(self):
        self.bundle["comments"][0]["email"] = "invalid-email"
        with self.assertRaises(ValidationError):
            self.apply()
        for model in (Post, Page, Category, Tag, Comment, Image):
            self.assertFalse(model.objects.exists())


class DomainTests(TestCase):
    @override_settings(
        ALLOWED_HOSTS=["a5ramblings.uk"],
        CANONICAL_HOST="a5ramblings.uk",
        SELFHOST_BLOG_USERNAME="paige",
    )
    def test_redirect_normalization_uses_instance_domain(self):
        request = RequestFactory().get("/", HTTP_HOST="a5ramblings.uk")
        for old, expected in [
            (
                "https://paige.a5ramblings.uk/blog/a/?x=1#c",
                "https://a5ramblings.uk/blog/a/?x=1#c",
            ),
            ("https://elsewhere.example/a", "https://elsewhere.example/a"),
        ]:
            response = HttpResponse(status=302, headers={"Location": old})
            result = no_cache(lambda request, response=response: response)(request)
            self.assertEqual(result["Location"], expected)
            self.assertIn("no-store", result["Cache-Control"])

    @override_settings(ALLOWED_HOSTS=["a5ramblings.uk"])
    def test_legacy_redirect_preserves_query_and_avoids_post_redirect(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "redirects.json"
            path.write_text(json.dumps({"/2015/old/": "/blog/old/"}))
            with override_settings(SELFHOST_REDIRECTS_FILE=str(path)):
                middleware = wordpress_redirects(
                    lambda request: HttpResponse("unchanged")
                )
                request = RequestFactory().get(
                    "/2015/old/?x=1", HTTP_HOST="a5ramblings.uk"
                )
                self.assertEqual(middleware(request)["Location"], "/blog/old/?x=1")
                request.method = "POST"
                self.assertEqual(middleware(request).status_code, 200)
        _redirects.cache_clear()

    def test_external_and_chained_redirects_rejected(self):
        for mapping in (
            {"/old/": "//external.example/"},
            {"/old/": "/new/", "/new/": "/old/"},
        ):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "redirects.json"
                path.write_text(json.dumps(mapping))
                with self.assertRaises(ValueError):
                    _redirects(str(path))
        _redirects.cache_clear()
