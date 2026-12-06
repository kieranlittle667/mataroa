import json
from datetime import timedelta

from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone
from main.models import Comment, Image, Post, User

from .models import Category

HOST = {"HTTP_HOST": "blogtest.kieranl.me", "HTTP_X_FORWARDED_PROTO": "https"}


class CategoryTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="paige",
            password="test-password",
            blog_title="Test blog",
            custom_domain="blogtest.kieranl.me",
            notifications_on=False,
        )
        self.other = User.objects.create_user(username="other", password="other-password")
        self.author = Client(**HOST)
        self.author.force_login(self.owner)
        self.guest = Client(**HOST)
        self.category = Category.objects.create(
            owner=self.owner, name="Reading", description="Books and reading."
        )
        self.foreign = Category.objects.create(owner=self.other, name="Other private category")
        self.post = Post.objects.create(
            owner=self.owner,
            title="Published post",
            slug="published",
            body="Original body",
            published_at=timezone.now().date(),
        )
        self.draft = Post.objects.create(
            owner=self.owner,
            title="Private draft",
            slug="private-draft",
            body="Private body",
            published_at=None,
        )
        self.scheduled = Post.objects.create(
            owner=self.owner,
            title="Future post",
            slug="future",
            published_at=timezone.now().date() + timedelta(days=3),
        )
        self.category.posts.set([self.post, self.draft, self.scheduled])

    def get(self, path, client=None):
        return (client or self.author).get(path, secure=True)

    def post_form(self, path, data, client=None):
        return (client or self.author).post(path, data, secure=True)

    def api(self, method, path, data=None, user=None):
        return getattr(self.guest, method)(
            path,
            data=(data or {}) if method == "get" else json.dumps(data) if data is not None else "",
            content_type="application/json",
            secure=True,
            HTTP_AUTHORIZATION="Bearer " + (user or self.owner).api_key,
        )

    def post_data(self, **changes):
        return {
            "title": self.post.title,
            "slug": self.post.slug,
            "body": self.post.body,
            "published_at": str(self.post.published_at),
            **changes,
        }

    def test_management_requires_login(self):
        for path in [
            "/dashboard/categories/",
            "/dashboard/categories/new/",
            f"/dashboard/categories/{self.category.pk}/edit/",
            f"/dashboard/categories/{self.category.pk}/delete/",
        ]:
            with self.subTest(path=path):
                self.assertEqual(self.get(path, self.guest).status_code, 302)

    def test_management_lists_only_own_categories(self):
        response = self.get("/dashboard/categories/")
        self.assertContains(response, "Reading")
        self.assertNotContains(response, "Other private category")

    def test_create_category_via_form(self):
        response = self.post_form(
            "/dashboard/categories/new/", {"name": "Weekend walks", "description": "Outside."}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            Category.objects.get(owner=self.owner, name="Weekend walks").slug, "weekend-walks"
        )

    def test_rename_keeps_url(self):
        response = self.post_form(
            f"/dashboard/categories/{self.category.pk}/edit/",
            {"name": "Books", "description": "Updated."},
        )
        self.assertEqual(response.status_code, 302)
        self.category.refresh_from_db()
        self.assertEqual(self.category.slug, "reading")
        self.assertContains(self.get("/categories/reading/", self.guest), "Books")

    def test_duplicate_names_are_rejected_case_insensitively(self):
        response = self.post_form(
            "/dashboard/categories/new/", {"name": " reading ", "description": ""}
        )
        self.assertContains(response, "You already have a category with this name.")
        self.assertEqual(Category.objects.filter(owner=self.owner).count(), 1)

    def test_database_rejects_duplicate_names(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Category.objects.create(owner=self.owner, name="READING", slug="another-slug")

    def test_same_name_allowed_for_different_owners(self):
        Category.objects.create(owner=self.other, name="Reading")
        self.assertEqual(Category.objects.filter(name="Reading").count(), 2)

    def test_slug_collisions_get_distinct_urls(self):
        a = Category.objects.create(owner=self.owner, name="Tea & coffee")
        b = Category.objects.create(owner=self.owner, name="Tea coffee")
        self.assertEqual(a.slug, "tea-coffee")
        self.assertEqual(b.slug, "tea-coffee-2")

    def test_non_ascii_name_gets_valid_fallback_url(self):
        a = Category.objects.create(owner=self.owner, name="読書")
        self.assertEqual(a.slug, "category")

    def test_editor_uses_labelled_native_checkboxes(self):
        response = self.get("/blog/published/edit/")
        self.assertContains(response, "<legend>Categories</legend>", html=True)
        self.assertContains(response, 'type="checkbox"')
        self.assertContains(response, 'aria-describedby="categories-help categories-errors"')
        self.assertNotContains(response, "Other private category")

    def test_create_post_with_multiple_categories(self):
        second = Category.objects.create(owner=self.owner, name="Life")
        response = self.post_form(
            "/new/post/",
            {
                "title": "A new draft",
                "body": "Draft body",
                "published_at": "",
                "categories": [self.category.pk, second.pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        post = Post.objects.get(owner=self.owner, title="A new draft")
        self.assertSetEqual(
            set(post.categories.values_list("pk", flat=True)), {self.category.pk, second.pk}
        )
        self.assertEqual(self.get(post.url_path, self.guest).status_code, 404)
        self.assertEqual(self.get(post.url_path).status_code, 200)

    def test_edit_post_updates_categories_and_preserves_comments(self):
        second = Category.objects.create(owner=self.owner, name="Life")
        comment = Comment.objects.create(post=self.post, body="Existing comment")
        response = self.post_form("/blog/published/edit/", self.post_data(categories=[second.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(self.post.categories.all()), [second])
        self.post.refresh_from_db()
        self.assertEqual(self.post.body, "Original body")
        self.assertTrue(Comment.objects.filter(pk=comment.pk).exists())

    def test_edit_can_remove_all_categories(self):
        response = self.post_form("/blog/published/edit/", self.post_data())
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.post.categories.exists())

    def test_other_owner_category_rejected_without_changing_post(self):
        response = self.post_form(
            "/blog/published/edit/",
            self.post_data(categories=[self.foreign.pk], body="Malicious change"),
        )
        self.assertEqual(response.status_code, 200)
        self.post.refresh_from_db()
        self.assertEqual(self.post.body, "Original body")
        self.assertEqual(list(self.post.categories.all()), [self.category])

    def test_category_management_cannot_edit_or_delete_other_owners(self):
        for action in ["edit", "delete"]:
            path = f"/dashboard/categories/{self.foreign.pk}/{action}/"
            with self.subTest(action=action):
                self.assertEqual(self.get(path).status_code, 404)
                self.assertEqual(self.post_form(path, {"name": "Stolen"}).status_code, 404)
        self.assertTrue(Category.objects.filter(pk=self.foreign.pk).exists())

    def test_delete_requires_post_and_keeps_posts(self):
        path = f"/dashboard/categories/{self.category.pk}/delete/"
        self.assertContains(self.get(path), "The posts themselves will remain.")
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())
        self.assertEqual(self.post_form(path, {}).status_code, 302)
        self.assertFalse(Category.objects.filter(pk=self.category.pk).exists())
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())
        self.assertTrue(Post.objects.filter(pk=self.draft.pk).exists())

    def test_existing_post_delete_removes_assignments_but_keeps_categories(self):
        response = self.post_form("/blog/published/delete/", {})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Post.objects.filter(pk=self.post.pk).exists())
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())
        self.assertTrue(Post.objects.filter(pk=self.draft.pk).exists())
        self.assertEqual(self.get(self.category.get_absolute_url(), self.guest).status_code, 404)

    def test_form_mutations_enforce_csrf(self):
        client = Client(enforce_csrf_checks=True, **HOST)
        client.force_login(self.owner)
        for path in [
            "/dashboard/categories/new/",
            f"/dashboard/categories/{self.category.pk}/edit/",
            f"/dashboard/categories/{self.category.pk}/delete/",
        ]:
            with self.subTest(path=path):
                response = client.post(
                    path, {"name": "Wrong"}, secure=True, HTTP_ORIGIN="https://blogtest.kieranl.me"
                )
                self.assertEqual(response.status_code, 403)

    def test_category_create_and_post_assignment_with_valid_csrf(self):
        client = Client(enforce_csrf_checks=True, **HOST)
        client.force_login(self.owner)
        self.get("/dashboard/categories/new/", client)
        headers = {
            "HTTP_ORIGIN": "https://blogtest.kieranl.me",
            "HTTP_X_CSRFTOKEN": client.cookies["mataroa_csrftoken"].value,
        }
        response = client.post(
            "/dashboard/categories/new/", {"name": "CSRF category"}, secure=True, **headers
        )
        self.assertEqual(response.status_code, 302)
        category = Category.objects.get(owner=self.owner, name="CSRF category")
        self.get("/blog/published/edit/", client)
        response = client.post(
            "/blog/published/edit/",
            self.post_data(categories=[category.pk]),
            secure=True,
            **headers,
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(self.post.categories.all()), [category])

    def test_public_counts_include_only_published_posts(self):
        response = self.get("/categories/", self.guest)
        category = response.context["categories"].get(pk=self.category.pk)
        self.assertEqual(category.published_count, 1)
        self.assertContains(response, "Reading")
        self.assertNotContains(response, "Private draft")
        self.assertNotContains(response, "Future post")

    def test_empty_draft_only_and_future_only_categories_hidden(self):
        for name, posts in [
            ("Empty private topic", []),
            ("Draft private topic", [self.draft]),
            ("Future private topic", [self.scheduled]),
        ]:
            category = Category.objects.create(owner=self.owner, name=name)
            category.posts.set(posts)
            with self.subTest(name=name):
                self.assertNotContains(self.get("/categories/", self.guest), name)
                self.assertEqual(self.get(category.get_absolute_url(), self.guest).status_code, 404)
                self.assertEqual(self.get(category.get_absolute_url()).status_code, 404)
                self.assertContains(self.get("/dashboard/categories/"), name)

    def test_category_archive_omits_drafts_even_for_author(self):
        for client in [self.guest, self.author]:
            response = self.get("/categories/reading/", client)
            self.assertContains(response, "Published post")
            self.assertNotContains(response, "Private draft")
            self.assertNotContains(response, "Future post")

    def test_foreign_category_not_public_on_paiges_blog(self):
        foreign_post = Post.objects.create(
            owner=self.other,
            title="Foreign post",
            slug="foreign",
            published_at=timezone.now().date(),
        )
        self.foreign.posts.add(foreign_post)
        self.assertEqual(self.get(self.foreign.get_absolute_url(), self.guest).status_code, 404)

    def test_defensive_archive_owner_filter(self):
        foreign_post = Post.objects.create(
            owner=self.other,
            title="Foreign private content",
            slug="foreign",
            published_at=timezone.now().date(),
        )
        self.category.posts.add(foreign_post)
        self.assertNotContains(
            self.get(self.category.get_absolute_url(), self.guest), "Foreign private content"
        )

    def test_post_category_links_and_navigation(self):
        self.assertContains(self.get("/", self.guest), 'href="/categories/"')
        response = self.get("/blog/published/", self.guest)
        self.assertContains(response, 'aria-label="Post categories"')
        self.assertContains(response, 'href="/categories/reading/"')
        self.assertContains(self.get("/dashboard/"), 'href="/dashboard/categories/"')

    def test_unassigned_posts_keep_working(self):
        self.post.categories.clear()
        self.assertContains(self.get("/blog/published/", self.guest), "Original body")
        self.assertContains(self.get("/", self.guest), "Published post")

    def test_category_text_is_escaped(self):
        category = Category.objects.create(
            owner=self.owner,
            name="<script>alert(1)</script>",
            description='<img src=x onerror="alert(2)">',
        )
        category.posts.add(self.post)
        response = self.get(category.get_absolute_url(), self.guest)
        self.assertContains(response, "&lt;script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertNotContains(response, '<img src=x onerror="alert(2)">')

    def test_category_pages_keep_cache_prevention(self):
        for path in ["/categories/", "/categories/reading/", "/dashboard/categories/"]:
            response = self.get(path)
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(response["Cloudflare-CDN-Cache-Control"], "no-store")

    def test_existing_api_and_rss_work_without_schema_changes(self):
        response = self.api("get", "/api/posts/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"ok", "post_list"})
        response = self.api(
            "post", "/api/posts/", {"title": "Legacy API draft", "body": "API body"}
        )
        self.assertTrue(response.json()["ok"])
        self.assertFalse(Post.objects.get(slug=response.json()["slug"]).categories.exists())
        rss = self.get("/rss/", self.guest)
        self.assertContains(rss, "Published post")
        self.assertNotContains(rss, "Private draft")
        self.assertNotContains(rss, "Future post")

    def test_legacy_api_edit_preserves_category_assignments(self):
        response = self.api(
            "patch", "/api/posts/published/", {"body": "Edited by an existing client"}
        )
        self.assertTrue(response.json()["ok"])
        self.assertEqual(list(self.post.categories.all()), [self.category])

    def test_api_requires_bearer_token(self):
        for path in [
            "/api/categories/",
            f"/api/categories/{self.category.pk}/",
            "/api/posts/published/categories/",
        ]:
            self.assertEqual(self.get(path, self.guest).status_code, 403)

    def test_api_category_crud_keeps_url_and_posts(self):
        response = self.api(
            "post", "/api/categories/", {"name": "API category", "description": "From a client"}
        )
        self.assertEqual(response.status_code, 201)
        category = response.json()["category"]
        self.assertEqual(category["url"], "/categories/api-category/")
        detail = f"/api/categories/{category['id']}/"
        response = self.api("patch", detail, {"name": "Renamed"})
        self.assertEqual(response.json()["category"]["slug"], "api-category")
        self.assertEqual(response.json()["category"]["description"], "From a client")
        self.assertEqual(self.api("get", detail).status_code, 200)
        self.assertEqual(self.api("delete", detail).status_code, 200)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_api_lists_only_own_categories(self):
        response = self.api("get", "/api/categories/")
        self.assertEqual([c["id"] for c in response.json()["categories"]], [self.category.pk])

    def test_api_assigns_and_clears_categories(self):
        path = "/api/posts/published/categories/"
        response = self.api("put", path, {"category_ids": [self.category.pk, self.category.pk]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [c["id"] for c in self.api("get", path).json()["categories"]], [self.category.pk]
        )
        self.assertEqual(self.api("put", path, {"category_ids": []}).status_code, 200)
        self.assertFalse(self.post.categories.exists())

    def test_api_invalid_ids_leave_assignments_unchanged(self):
        for data in [
            {"category_ids": [self.foreign.pk]},
            {"category_ids": [True]},
            {"category_ids": ["1"]},
            {"category_ids": [1.5]},
            {"category_ids": [-1]},
            {"category_ids": None},
            {},
        ]:
            with self.subTest(data=data):
                self.assertEqual(
                    self.api("put", "/api/posts/published/categories/", data).status_code, 400
                )
                self.assertEqual(list(self.post.categories.all()), [self.category])

    def test_api_does_not_access_other_owner_objects(self):
        for method in ["get", "patch", "delete"]:
            with self.subTest(method=method):
                self.assertEqual(
                    self.api(
                        method, f"/api/categories/{self.foreign.pk}/", {"name": "Stolen"}
                    ).status_code,
                    404,
                )
        post = Post.objects.create(
            owner=self.other, title="Other draft", slug="other-draft", published_at=None
        )
        self.assertEqual(
            self.api("put", "/api/posts/other-draft/categories/", {"category_ids": []}).status_code,
            404,
        )
        self.assertTrue(Post.objects.filter(pk=post.pk).exists())

    def test_api_rejects_malformed_json_and_duplicate_category(self):
        response = self.guest.post(
            "/api/categories/",
            data="{broken",
            content_type="application/json",
            secure=True,
            HTTP_AUTHORIZATION="Bearer " + self.owner.api_key,
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.api("post", "/api/categories/", ["wrong-shape"]).status_code, 400)
        self.assertEqual(self.api("post", "/api/categories/", {"name": "READING"}).status_code, 400)

    def test_no_email_or_new_javascript_added(self):
        with self.settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
            from django.core import mail

            self.post_form("/dashboard/categories/new/", {"name": "No email"})
            self.post_form("/blog/published/edit/", self.post_data(categories=[self.category.pk]))
            self.assertFalse(mail.outbox)
        response = self.get("/dashboard/categories/new/")
        self.assertNotContains(response, "<script")


class AdditiveMigrationTests(TransactionTestCase):
    def test_migration_forward_and_reverse_preserve_existing_blog_data(self):
        user = User.objects.create_user(username="paige", password="preserved")
        post = Post.objects.create(
            owner=user, title="Keep me", slug="keep", body="Existing body", published_at=None
        )
        comment = Comment.objects.create(post=post, body="Existing comment")
        image = Image.objects.create(
            owner=user, name="existing", slug="existing", extension="png", data=b"image bytes"
        )
        password = user.password
        executor = MigrationExecutor(connection)
        executor.migrate([("categories", None)])
        try:
            self.assertEqual(Post.objects.get(pk=post.pk).body, "Existing body")
            executor = MigrationExecutor(connection)
            executor.migrate([("categories", "0001_initial")])
            user.refresh_from_db()
            self.assertEqual(user.password, password)
            self.assertTrue(Comment.objects.filter(pk=comment.pk).exists())
            self.assertEqual(bytes(Image.objects.get(pk=image.pk).data), b"image bytes")
            self.assertFalse(Post.objects.get(pk=post.pk).categories.exists())
        finally:
            MigrationExecutor(connection).migrate([("categories", "0001_initial")])
