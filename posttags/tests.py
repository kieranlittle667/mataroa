import json
from datetime import timedelta

from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from main.models import Comment, Image, Post, User

from .models import Tag

HOST = {"HTTP_HOST": "blogtest.kieranl.me", "HTTP_X_FORWARDED_PROTO": "https"}


class TagTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="paige",
            password="test-password",
            blog_title="Test blog",
            custom_domain="blogtest.kieranl.me",
            notifications_on=False,
        )
        self.other = User.objects.create_user(
            username="other", password="other-password"
        )
        self.author = Client(**HOST)
        self.author.force_login(self.owner)
        self.guest = Client(**HOST)
        self.tag = Tag.objects.create(
            owner=self.owner, name="Reading", description="Books and reading."
        )
        self.foreign = Tag.objects.create(owner=self.other, name="Other private tag")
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
        self.tag.posts.set([self.post, self.draft, self.scheduled])

    def get(self, path, client=None):
        return (client or self.author).get(path, secure=True)

    def post_form(self, path, data, client=None):
        return (client or self.author).post(path, data, secure=True)

    def api(self, method, path, data=None, user=None):
        return getattr(self.guest, method)(
            path,
            data=(data or {})
            if method == "get"
            else json.dumps(data)
            if data is not None
            else "",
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
            "/dashboard/tags/",
            "/dashboard/tags/new/",
            f"/dashboard/tags/{self.tag.pk}/edit/",
            f"/dashboard/tags/{self.tag.pk}/delete/",
        ]:
            with self.subTest(path=path):
                self.assertEqual(self.get(path, self.guest).status_code, 302)

    def test_management_lists_only_own_tags(self):
        response = self.get("/dashboard/tags/")
        self.assertContains(response, "Reading")
        self.assertNotContains(response, "Other private tag")

    def test_create_tag_via_form(self):
        response = self.post_form(
            "/dashboard/tags/new/", {"name": "Weekend walks", "description": "Outside."}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            Tag.objects.get(owner=self.owner, name="Weekend walks").slug,
            "weekend-walks",
        )

    def test_rename_keeps_url(self):
        response = self.post_form(
            f"/dashboard/tags/{self.tag.pk}/edit/",
            {"name": "Books", "description": "Updated."},
        )
        self.assertEqual(response.status_code, 302)
        self.tag.refresh_from_db()
        self.assertEqual(self.tag.slug, "reading")
        self.assertContains(self.get("/tags/reading/", self.guest), "Books")

    def test_duplicate_names_are_rejected_case_insensitively(self):
        response = self.post_form(
            "/dashboard/tags/new/", {"name": " reading ", "description": ""}
        )
        self.assertContains(response, "You already have a tag with this name.")
        self.assertEqual(Tag.objects.filter(owner=self.owner).count(), 1)

    def test_database_rejects_duplicate_names(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Tag.objects.create(owner=self.owner, name="READING", slug="another-slug")

    def test_same_name_allowed_for_different_owners(self):
        Tag.objects.create(owner=self.other, name="Reading")
        self.assertEqual(Tag.objects.filter(name="Reading").count(), 2)

    def test_slug_collisions_get_distinct_urls(self):
        a = Tag.objects.create(owner=self.owner, name="Tea & coffee")
        b = Tag.objects.create(owner=self.owner, name="Tea coffee")
        self.assertEqual(a.slug, "tea-coffee")
        self.assertEqual(b.slug, "tea-coffee-2")

    def test_non_ascii_name_gets_valid_fallback_url(self):
        a = Tag.objects.create(owner=self.owner, name="読書")
        self.assertEqual(a.slug, "tag")

    def test_editor_uses_labelled_native_checkboxes(self):
        response = self.get("/blog/published/edit/")
        self.assertContains(response, "<legend>Tags</legend>", html=True)
        self.assertContains(response, 'type="checkbox"')
        self.assertContains(response, 'aria-describedby="tags-help tags-errors"')
        self.assertNotContains(response, "Other private tag")

    def test_create_post_with_multiple_tags(self):
        second = Tag.objects.create(owner=self.owner, name="Life")
        response = self.post_form(
            "/new/post/",
            {
                "title": "A new draft",
                "body": "Draft body",
                "published_at": "",
                "tags": [self.tag.pk, second.pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        post = Post.objects.get(owner=self.owner, title="A new draft")
        self.assertSetEqual(
            set(post.tags.values_list("pk", flat=True)), {self.tag.pk, second.pk}
        )
        self.assertEqual(self.get(post.url_path, self.guest).status_code, 404)
        self.assertEqual(self.get(post.url_path).status_code, 200)

    def test_edit_post_updates_tags_and_preserves_comments(self):
        second = Tag.objects.create(owner=self.owner, name="Life")
        comment = Comment.objects.create(post=self.post, body="Existing comment")
        response = self.post_form(
            "/blog/published/edit/", self.post_data(tags=[second.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(self.post.tags.all()), [second])
        self.post.refresh_from_db()
        self.assertEqual(self.post.body, "Original body")
        self.assertTrue(Comment.objects.filter(pk=comment.pk).exists())

    def test_edit_can_remove_all_tags(self):
        response = self.post_form("/blog/published/edit/", self.post_data())
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.post.tags.exists())

    def test_other_owner_tag_rejected_without_changing_post(self):
        response = self.post_form(
            "/blog/published/edit/",
            self.post_data(tags=[self.foreign.pk], body="Malicious change"),
        )
        self.assertEqual(response.status_code, 200)
        self.post.refresh_from_db()
        self.assertEqual(self.post.body, "Original body")
        self.assertEqual(list(self.post.tags.all()), [self.tag])

    def test_tag_management_cannot_edit_or_delete_other_owners(self):
        for action in ["edit", "delete"]:
            path = f"/dashboard/tags/{self.foreign.pk}/{action}/"
            with self.subTest(action=action):
                self.assertEqual(self.get(path).status_code, 404)
                self.assertEqual(
                    self.post_form(path, {"name": "Stolen"}).status_code, 404
                )
        self.assertTrue(Tag.objects.filter(pk=self.foreign.pk).exists())

    def test_delete_requires_post_and_keeps_posts(self):
        path = f"/dashboard/tags/{self.tag.pk}/delete/"
        self.assertContains(self.get(path), "The posts themselves will remain.")
        self.assertTrue(Tag.objects.filter(pk=self.tag.pk).exists())
        self.assertEqual(self.post_form(path, {}).status_code, 302)
        self.assertFalse(Tag.objects.filter(pk=self.tag.pk).exists())
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())
        self.assertTrue(Post.objects.filter(pk=self.draft.pk).exists())

    def test_existing_post_delete_removes_assignments_but_keeps_tags(self):
        response = self.post_form("/blog/published/delete/", {})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Post.objects.filter(pk=self.post.pk).exists())
        self.assertTrue(Tag.objects.filter(pk=self.tag.pk).exists())
        self.assertTrue(Post.objects.filter(pk=self.draft.pk).exists())
        self.assertEqual(
            self.get(self.tag.get_absolute_url(), self.guest).status_code, 404
        )

    def test_form_mutations_enforce_csrf(self):
        client = Client(enforce_csrf_checks=True, **HOST)
        client.force_login(self.owner)
        for path in [
            "/dashboard/tags/new/",
            f"/dashboard/tags/{self.tag.pk}/edit/",
            f"/dashboard/tags/{self.tag.pk}/delete/",
        ]:
            with self.subTest(path=path):
                response = client.post(
                    path,
                    {"name": "Wrong"},
                    secure=True,
                    HTTP_ORIGIN="https://blogtest.kieranl.me",
                )
                self.assertEqual(response.status_code, 403)

    def test_tag_create_and_post_assignment_with_valid_csrf(self):
        client = Client(enforce_csrf_checks=True, **HOST)
        client.force_login(self.owner)
        self.get("/dashboard/tags/new/", client)
        headers = {
            "HTTP_ORIGIN": "https://blogtest.kieranl.me",
            "HTTP_X_CSRFTOKEN": client.cookies["mataroa_csrftoken"].value,
        }
        response = client.post(
            "/dashboard/tags/new/", {"name": "CSRF tag"}, secure=True, **headers
        )
        self.assertEqual(response.status_code, 302)
        tag = Tag.objects.get(owner=self.owner, name="CSRF tag")
        self.get("/blog/published/edit/", client)
        response = client.post(
            "/blog/published/edit/",
            self.post_data(tags=[tag.pk]),
            secure=True,
            **headers,
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(self.post.tags.all()), [tag])

    def test_public_counts_include_only_published_posts(self):
        response = self.get("/tags/", self.guest)
        tag = response.context["tags"].get(pk=self.tag.pk)
        self.assertEqual(tag.published_count, 1)
        self.assertContains(response, "Reading")
        self.assertNotContains(response, "Private draft")
        self.assertNotContains(response, "Future post")

    def test_empty_draft_only_and_future_only_tags_hidden(self):
        for name, posts in [
            ("Empty private topic", []),
            ("Draft private topic", [self.draft]),
            ("Future private topic", [self.scheduled]),
        ]:
            tag = Tag.objects.create(owner=self.owner, name=name)
            tag.posts.set(posts)
            with self.subTest(name=name):
                self.assertNotContains(self.get("/tags/", self.guest), name)
                self.assertEqual(
                    self.get(tag.get_absolute_url(), self.guest).status_code, 404
                )
                self.assertEqual(self.get(tag.get_absolute_url()).status_code, 404)
                self.assertContains(self.get("/dashboard/tags/"), name)

    def test_tag_archive_omits_drafts_even_for_author(self):
        for client in [self.guest, self.author]:
            response = self.get("/tags/reading/", client)
            self.assertContains(response, "Published post")
            self.assertNotContains(response, "Private draft")
            self.assertNotContains(response, "Future post")

    def test_foreign_tag_not_public_on_paiges_blog(self):
        foreign_post = Post.objects.create(
            owner=self.other,
            title="Foreign post",
            slug="foreign",
            published_at=timezone.now().date(),
        )
        self.foreign.posts.add(foreign_post)
        self.assertEqual(
            self.get(self.foreign.get_absolute_url(), self.guest).status_code, 404
        )

    def test_defensive_archive_owner_filter(self):
        foreign_post = Post.objects.create(
            owner=self.other,
            title="Foreign private content",
            slug="foreign",
            published_at=timezone.now().date(),
        )
        self.tag.posts.add(foreign_post)
        self.assertNotContains(
            self.get(self.tag.get_absolute_url(), self.guest), "Foreign private content"
        )

    def test_post_tag_links_and_navigation(self):
        self.assertContains(self.get("/", self.guest), 'href="/tags/"')
        response = self.get("/blog/published/", self.guest)
        self.assertContains(response, 'aria-label="Post tags"')
        self.assertContains(response, 'href="/tags/reading/"')
        self.assertContains(self.get("/dashboard/"), 'href="/dashboard/tags/"')

    def test_unassigned_posts_keep_working(self):
        self.post.tags.clear()
        self.assertContains(self.get("/blog/published/", self.guest), "Original body")
        self.assertContains(self.get("/", self.guest), "Published post")

    def test_tag_text_is_escaped(self):
        tag = Tag.objects.create(
            owner=self.owner,
            name="<script>alert(1)</script>",
            description='<img src=x onerror="alert(2)">',
        )
        tag.posts.add(self.post)
        response = self.get(tag.get_absolute_url(), self.guest)
        self.assertContains(response, "&lt;script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertNotContains(response, '<img src=x onerror="alert(2)">')

    def test_tag_pages_keep_cache_prevention(self):
        for path in ["/tags/", "/tags/reading/", "/dashboard/tags/"]:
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
        self.assertFalse(Post.objects.get(slug=response.json()["slug"]).tags.exists())
        rss = self.get("/rss/", self.guest)
        self.assertContains(rss, "Published post")
        self.assertNotContains(rss, "Private draft")
        self.assertNotContains(rss, "Future post")

    def test_legacy_api_edit_preserves_tag_assignments(self):
        response = self.api(
            "patch", "/api/posts/published/", {"body": "Edited by an existing client"}
        )
        self.assertTrue(response.json()["ok"])
        self.assertEqual(list(self.post.tags.all()), [self.tag])

    def test_api_requires_bearer_token(self):
        for path in [
            "/api/tags/",
            f"/api/tags/{self.tag.pk}/",
            "/api/posts/published/tags/",
        ]:
            self.assertEqual(self.get(path, self.guest).status_code, 403)

    def test_api_tag_crud_keeps_url_and_posts(self):
        response = self.api(
            "post", "/api/tags/", {"name": "API tag", "description": "From a client"}
        )
        self.assertEqual(response.status_code, 201)
        tag = response.json()["tag"]
        self.assertEqual(tag["url"], "/tags/api-tag/")
        detail = f"/api/tags/{tag['id']}/"
        response = self.api("patch", detail, {"name": "Renamed"})
        self.assertEqual(response.json()["tag"]["slug"], "api-tag")
        self.assertEqual(response.json()["tag"]["description"], "From a client")
        self.assertEqual(self.api("get", detail).status_code, 200)
        self.assertEqual(self.api("delete", detail).status_code, 200)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_api_lists_only_own_tags(self):
        response = self.api("get", "/api/tags/")
        self.assertEqual([c["id"] for c in response.json()["tags"]], [self.tag.pk])

    def test_api_assigns_and_clears_tags(self):
        path = "/api/posts/published/tags/"
        response = self.api("put", path, {"tag_ids": [self.tag.pk, self.tag.pk]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [c["id"] for c in self.api("get", path).json()["tags"]], [self.tag.pk]
        )
        self.assertEqual(self.api("put", path, {"tag_ids": []}).status_code, 200)
        self.assertFalse(self.post.tags.exists())

    def test_api_invalid_ids_leave_assignments_unchanged(self):
        for data in [
            {"tag_ids": [self.foreign.pk]},
            {"tag_ids": [True]},
            {"tag_ids": ["1"]},
            {"tag_ids": [1.5]},
            {"tag_ids": [-1]},
            {"tag_ids": None},
            {},
        ]:
            with self.subTest(data=data):
                self.assertEqual(
                    self.api("put", "/api/posts/published/tags/", data).status_code, 400
                )
                self.assertEqual(list(self.post.tags.all()), [self.tag])

    def test_api_does_not_access_other_owner_objects(self):
        for method in ["get", "patch", "delete"]:
            with self.subTest(method=method):
                self.assertEqual(
                    self.api(
                        method, f"/api/tags/{self.foreign.pk}/", {"name": "Stolen"}
                    ).status_code,
                    404,
                )
        post = Post.objects.create(
            owner=self.other, title="Other draft", slug="other-draft", published_at=None
        )
        self.assertEqual(
            self.api(
                "put", "/api/posts/other-draft/tags/", {"tag_ids": []}
            ).status_code,
            404,
        )
        self.assertTrue(Post.objects.filter(pk=post.pk).exists())

    def test_api_rejects_malformed_json_and_duplicate_tag(self):
        response = self.guest.post(
            "/api/tags/",
            data="{broken",
            content_type="application/json",
            secure=True,
            HTTP_AUTHORIZATION="Bearer " + self.owner.api_key,
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            self.api("post", "/api/tags/", ["wrong-shape"]).status_code, 400
        )
        self.assertEqual(
            self.api("post", "/api/tags/", {"name": "READING"}).status_code, 400
        )

    def test_no_email_or_new_javascript_added(self):
        with self.settings(
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
        ):
            from django.core import mail

            self.post_form("/dashboard/tags/new/", {"name": "No email"})
            self.post_form("/blog/published/edit/", self.post_data(tags=[self.tag.pk]))
            self.assertFalse(mail.outbox)
        response = self.get("/dashboard/tags/new/")
        self.assertNotContains(response, "<script")

    def test_editor_has_progressive_accessible_search_without_a_submitted_search_field(
        self,
    ):
        response = self.get("/blog/published/edit/")
        self.assertContains(
            response, '<label for="tag-search">Search tags</label>', html=True
        )
        self.assertContains(response, '<div id="tag-search-controls" hidden>')
        self.assertContains(response, 'aria-controls="id_tags"')
        self.assertContains(response, 'aria-live="polite"')
        self.assertContains(response, 'id="tag-search-clear"')
        self.assertNotContains(response, 'name="tag-search"')
        self.assertContains(response, "Selected tags remain visible.")

    def test_large_library_renders_native_checkboxes_and_preserves_selected_tags(self):
        Tag.objects.bulk_create(
            [
                Tag(owner=self.owner, name=f"Topic {number:04}", slug=f"topic-{number}")
                for number in range(1186)
            ]
        )
        response = self.get("/blog/published/edit/")
        self.assertEqual(len(response.context["form"].fields["tags"].queryset), 1187)
        self.assertContains(response, 'name="tags"', count=1187)
        self.assertEqual(list(response.context["form"].initial["tags"]), [self.tag])

    def test_invalid_editor_submission_retains_tag_selection(self):
        response = self.post_form(
            "/blog/published/edit/", self.post_data(title="", tags=[self.tag.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            list(response.context["form"].data.getlist("tags")), [str(self.tag.pk)]
        )
        self.assertEqual(list(self.post.tags.all()), [self.tag])


class AdditiveMigrationTests(TransactionTestCase):
    def test_migration_forward_and_reverse_preserve_existing_blog_data(self):
        user = User.objects.create_user(username="paige", password="preserved")
        post = Post.objects.create(
            owner=user,
            title="Keep me",
            slug="keep",
            body="Existing body",
            published_at=None,
        )
        comment = Comment.objects.create(post=post, body="Existing comment")
        image = Image.objects.create(
            owner=user,
            name="existing",
            slug="existing",
            extension="png",
            data=b"image bytes",
        )
        from categories.models import Category

        category = Category.objects.create(owner=user, name="Existing category")
        post.categories.add(category)
        published = Post.objects.create(
            owner=user,
            title="Old publication",
            slug="old-date",
            published_at="2009-04-23",
        )
        password = user.password
        executor = MigrationExecutor(connection)
        executor.migrate([("posttags", None)])
        try:
            self.assertEqual(Post.objects.get(pk=post.pk).body, "Existing body")
            executor = MigrationExecutor(connection)
            executor.migrate([("posttags", "0001_initial")])
            user.refresh_from_db()
            self.assertEqual(user.password, password)
            self.assertEqual(list(post.categories.all()), [category])
            self.assertEqual(
                str(Post.objects.get(pk=published.pk).published_at), "2009-04-23"
            )
            self.assertTrue(Comment.objects.filter(pk=comment.pk).exists())
            self.assertEqual(bytes(Image.objects.get(pk=image.pk).data), b"image bytes")
            self.assertFalse(Post.objects.get(pk=post.pk).tags.exists())
        finally:
            MigrationExecutor(connection).migrate([("posttags", "0001_initial")])


class TagCategoryIntegrationTests(TestCase):
    def setUp(self):
        from categories.models import Category

        self.owner = User.objects.create_user(
            username="paige", password="test-password", notifications_on=False
        )
        self.other = User.objects.create_user(username="someone-else")
        self.author = Client(**HOST)
        self.author.force_login(self.owner)
        self.post = Post.objects.create(
            owner=self.owner,
            title="Original",
            slug="both",
            body="Kept body",
            published_at="2010-06-03",
        )
        self.category = Category.objects.create(owner=self.owner, name="Books")
        self.tag = Tag.objects.create(owner=self.owner, name="Fantasy")
        self.post.categories.add(self.category)
        self.post.tags.add(self.tag)

    def data(self, **changes):
        return {
            "title": "Original",
            "slug": "both",
            "body": "Kept body",
            "published_at": "2010-06-03",
            "categories": [self.category.pk],
            "tags": [self.tag.pk],
            **changes,
        }

    def api(self, method, path, data):
        return getattr(self.author, method)(
            path,
            json.dumps(data),
            content_type="application/json",
            secure=True,
            HTTP_AUTHORIZATION="Bearer " + self.owner.api_key,
        )

    def test_editor_saves_both_relations_and_preserves_date_and_comments(self):
        from categories.models import Category

        category = Category.objects.create(owner=self.owner, name="Life")
        tag = Tag.objects.create(owner=self.owner, name="Walking")
        comment = Comment.objects.create(
            post=self.post, body="Keep comment", is_approved=True
        )
        response = self.author.post(
            "/blog/both/edit/",
            self.data(
                categories=[self.category.pk, category.pk], tags=[self.tag.pk, tag.pk]
            ),
            secure=True,
        )
        self.assertEqual(response.status_code, 302)
        self.assertSetEqual(set(self.post.categories.all()), {self.category, category})
        self.assertSetEqual(set(self.post.tags.all()), {self.tag, tag})
        self.post.refresh_from_db()
        self.assertEqual(str(self.post.published_at), "2010-06-03")
        self.assertEqual(Comment.objects.get(pk=comment.pk).body, "Keep comment")

    def test_clearing_tags_keeps_categories(self):
        response = self.author.post("/blog/both/edit/", self.data(tags=[]), secure=True)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.post.tags.exists())
        self.assertEqual(list(self.post.categories.all()), [self.category])

    def test_clearing_categories_keeps_tags(self):
        response = self.author.post(
            "/blog/both/edit/", self.data(categories=[]), secure=True
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.post.categories.exists())
        self.assertEqual(list(self.post.tags.all()), [self.tag])

    def test_invalid_foreign_tag_does_not_change_either_relation_or_content(self):
        foreign = Tag.objects.create(owner=self.other, name="Foreign")
        response = self.author.post(
            "/blog/both/edit/",
            self.data(tags=[foreign.pk], categories=[], body="Do not save"),
            secure=True,
        )
        self.assertEqual(response.status_code, 200)
        self.post.refresh_from_db()
        self.assertEqual(self.post.body, "Kept body")
        self.assertEqual(list(self.post.categories.all()), [self.category])
        self.assertEqual(list(self.post.tags.all()), [self.tag])

    def test_category_api_and_tag_api_do_not_modify_other_relation(self):
        self.assertEqual(
            self.api("put", "/api/posts/both/tags/", {"tag_ids": []}).status_code, 200
        )
        self.assertEqual(list(self.post.categories.all()), [self.category])
        self.post.tags.add(self.tag)
        self.assertEqual(
            self.api(
                "put", "/api/posts/both/categories/", {"category_ids": []}
            ).status_code,
            200,
        )
        self.assertEqual(list(self.post.tags.all()), [self.tag])

    def test_legacy_api_edit_preserves_both_relations(self):
        response = self.api("patch", "/api/posts/both/", {"body": "Legacy edit"})
        self.assertTrue(response.json()["ok"])
        self.assertEqual(list(self.post.tags.all()), [self.tag])
        self.assertEqual(list(self.post.categories.all()), [self.category])

    def test_delete_tag_keeps_category_and_post(self):
        response = self.author.post(
            f"/dashboard/tags/{self.tag.pk}/delete/", secure=True
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(self.post.categories.all()), [self.category])
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_post_and_home_show_both_namespaces(self):
        guest = Client(**HOST)
        response = guest.get("/blog/both/", secure=True)
        self.assertContains(response, 'aria-label="Post categories"')
        self.assertContains(response, 'aria-label="Post tags"')
        self.assertContains(response, 'href="/tags/fantasy/"')
        self.assertContains(response, 'href="/categories/books/"')
        response = guest.get("/", secure=True)
        self.assertContains(response, 'href="/categories/"')
        self.assertContains(response, 'href="/tags/"')

    def test_create_post_with_both_tags_and_categories(self):
        response = self.author.post(
            "/new/post/", self.data(title="Both new", slug="new-both"), secure=True
        )
        self.assertEqual(response.status_code, 302)
        post = Post.objects.get(title="Both new")
        self.assertEqual(list(post.categories.all()), [self.category])
        self.assertEqual(list(post.tags.all()), [self.tag])
        self.assertEqual(str(post.published_at), "2010-06-03")

    def test_assignment_failure_rolls_back_post_and_categories(self):
        from unittest.mock import patch

        with (
            patch.object(
                Post.tags.related_manager_cls,
                "set",
                side_effect=RuntimeError("simulated failure"),
            ),
            self.assertRaises(RuntimeError),
        ):
            self.author.post(
                "/blog/both/edit/",
                self.data(body="Must roll back", categories=[]),
                secure=True,
            )
        self.post.refresh_from_db()
        self.assertEqual(self.post.body, "Kept body")
        self.assertEqual(list(self.post.categories.all()), [self.category])
        self.assertEqual(list(self.post.tags.all()), [self.tag])
