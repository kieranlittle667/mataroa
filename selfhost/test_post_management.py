from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from categories.models import Category
from main.models import Comment, Image, Post, User
from posttags.models import Tag
from selfhost.models import PostVisibility
from selfhost.newsletter import send_due

HOST = {"HTTP_HOST": "blogtest.kieranl.me", "HTTP_X_FORWARDED_PROTO": "https"}


class PostManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            username="paige",
            blog_title="Test blog",
            comments_on=True,
            notifications_on=True,
        )
        cls.other = User.objects.create_user(username="other")
        today = timezone.now().date()
        cls.post = Post.objects.create(
            owner=cls.owner,
            title="River walk",
            slug="river-walk",
            body="Original river body",
            published_at=today,
        )
        cls.draft = Post.objects.create(
            owner=cls.owner, title="River draft", slug="river-draft", published_at=None
        )
        cls.future = Post.objects.create(
            owner=cls.owner,
            title="River future",
            slug="river-future",
            published_at=today + timedelta(days=3),
        )
        cls.foreign = Post.objects.create(
            owner=cls.other,
            title="Other blog river",
            slug="other-river",
            published_at=today,
        )
        cls.category = Category.objects.create(owner=cls.owner, name="Walks")
        cls.tag = Tag.objects.create(owner=cls.owner, name="River")
        cls.post.categories.add(cls.category)
        cls.post.tags.add(cls.tag)
        cls.comment = Comment.objects.create(
            post=cls.post, body="Kept comment", is_approved=True
        )
        cls.image = Image.objects.create(
            owner=cls.owner,
            name="Kept image",
            slug="kept-image",
            extension="png",
            data=b"kept image",
        )

    def setUp(self):
        self.guest = Client(**HOST)
        self.author = Client(**HOST)
        self.author.force_login(self.owner)

    def review(self, action, posts=None, client=None):
        return (client or self.author).post(
            "/dashboard/posts/bulk/",
            {"action": action, "posts": [p.pk for p in (posts or [self.post])]},
            secure=True,
        )

    def apply(self, action, posts=None):
        posts = posts or [self.post]
        review = self.review(action, posts)
        self.assertEqual(review.status_code, 200)
        return self.author.post(
            "/dashboard/posts/bulk/",
            {
                "action": action,
                "posts": [p.pk for p in posts],
                "token": review.context["token"],
                "confirm": "yes",
            },
            secure=True,
        )

    def test_home_is_paginated_with_heading_links_and_no_duplicate_posts(self):
        for i in range(43):
            Post.objects.create(owner=self.owner, title=f"Walk {i}", slug=f"walk-{i}")
        pages = [self.guest.get("/", {"page": n}, secure=True) for n in [1, 2, 3]]
        ids = [[p.pk for p in page.context["posts"]] for page in pages]
        self.assertEqual([len(x) for x in ids], [20, 20, 4])
        self.assertEqual(len(set(sum(ids, []))), 44)
        self.assertEqual(
            set(sum(ids, [])),
            set(
                Post.objects.filter(
                    owner=self.owner, published_at__lte=timezone.now().date()
                ).values_list("pk", flat=True)
            ),
        )
        self.assertContains(pages[0], 'aria-label="Post pages"')
        self.assertContains(pages[0], 'class="post-list-heading"')
        self.assertContains(pages[1], "Previous page")
        self.assertContains(pages[1], "Next page")
        for page in ["bad", "-1", "99999"]:
            self.assertEqual(
                self.guest.get("/", {"page": page}, secure=True).status_code, 200
            )

    def test_home_does_not_expose_drafts_or_scheduled_posts_even_to_owner(self):
        for client in [self.guest, self.author]:
            response = client.get("/", secure=True)
            self.assertNotContains(response, self.draft.title)
            self.assertNotContains(response, self.future.title)
        self.assertContains(
            self.author.get("/", secure=True),
            "Manage posts, drafts and scheduled posts",
        )

    def test_management_requires_login_and_only_lists_own_posts(self):
        self.assertEqual(
            self.guest.get("/dashboard/posts/", secure=True).status_code, 302
        )
        self.assertEqual(self.review("hide", client=self.guest).status_code, 302)
        response = self.author.get("/dashboard/posts/", secure=True)
        self.assertContains(response, self.post.title)
        self.assertContains(response, self.draft.title)
        self.assertNotContains(response, self.foreign.title)
        self.assertContains(response, 'aria-label="Select River walk"')
        self.assertContains(
            self.author.get("/dashboard/", secure=True), 'href="/dashboard/posts/"'
        )

    def test_review_does_not_change_posts_and_cancel_returns_to_list(self):
        before = list(Post.objects.values())
        response = self.review("delete")
        self.assertContains(response, "permanently deletes")
        self.assertContains(response, self.post.title)
        self.assertContains(response, "Cancel")
        self.assertEqual(list(Post.objects.values()), before)
        self.assertFalse(PostVisibility.objects.exists())

    def test_hide_and_archive_preserve_dates_content_relations_and_comments(self):
        before = Post.objects.filter(pk=self.post.pk).values().get()
        for action, status in [("hide", "hidden"), ("archive", "archived")]:
            self.assertEqual(self.apply(action).status_code, 302)
            self.assertEqual(PostVisibility.objects.get(post=self.post).status, status)
            self.assertEqual(
                Post.objects.filter(pk=self.post.pk).values().get(), before
            )
            self.assertEqual(list(self.post.categories.all()), [self.category])
            self.assertEqual(list(self.post.tags.all()), [self.tag])
            self.assertTrue(Comment.objects.filter(pk=self.comment.pk).exists())

    def test_private_posts_are_removed_from_every_public_surface(self):
        for action in ["hide", "archive"]:
            self.apply(action)
            for path in [
                "/",
                "/search/?q=river",
                "/rss/",
                "/sitemap.xml",
                "/categories/",
                "/tags/",
            ]:
                response = self.guest.get(path, secure=True)
                self.assertEqual(response.status_code, 200, (action, path))
                self.assertNotContains(response, self.post.title)
                self.assertNotContains(response, self.post.url_path)
            for path in [
                self.post.url_path,
                "/p/river-walk/",
                self.category.get_absolute_url(),
                self.tag.get_absolute_url(),
            ]:
                self.assertEqual(
                    self.guest.get(path, secure=True).status_code, 404, (action, path)
                )
            self.assertEqual(
                self.guest.post(
                    "/blog/river-walk/comments/create/",
                    {"body": "Must not be posted"},
                    secure=True,
                ).status_code,
                404,
            )
            owner = self.author.get(self.post.url_path, secure=True)
            self.assertContains(owner, "only visible to you")
            self.assertContains(owner, self.post.body)

    def test_category_and_tag_counts_ignore_private_posts(self):
        visible = Post.objects.create(
            owner=self.owner, title="Visible walk", slug="visible-walk"
        )
        visible.categories.add(self.category)
        visible.tags.add(self.tag)
        self.apply("hide")
        for path in ["/categories/", "/tags/"]:
            self.assertContains(self.guest.get(path, secure=True), "1 post")
        for path in [self.category.get_absolute_url(), self.tag.get_absolute_url()]:
            response = self.guest.get(path, secure=True)
            self.assertContains(response, visible.title)
            self.assertNotContains(response, self.post.title)

    def test_restore_keeps_original_date_and_never_queues_a_newsletter(self):
        self.apply("archive")
        self.assertEqual(self.apply("restore").status_code, 302)
        self.post.refresh_from_db()
        state = PostVisibility.objects.get(post=self.post)
        self.assertEqual(state.status, "visible")
        self.assertTrue(state.suppress_newsletter)
        self.assertIsNone(self.post.broadcasted_at)
        self.assertContains(self.guest.get("/", secure=True), self.post.title)
        with (
            override_settings(SELFHOST_MAIL_ENABLED=True),
            patch("selfhost.newsletter.newsletter_connection") as smtp,
        ):
            send_due(dryrun=False)
        smtp.assert_not_called()
        self.post.refresh_from_db()
        self.assertIsNone(self.post.broadcasted_at)

    def test_hidden_posts_are_not_queued_for_newsletters(self):
        self.apply("hide")
        with (
            override_settings(SELFHOST_MAIL_ENABLED=True),
            patch("selfhost.newsletter.newsletter_connection") as smtp,
        ):
            send_due(dryrun=False)
        smtp.assert_not_called()
        self.post.refresh_from_db()
        self.assertIsNone(self.post.broadcasted_at)

    def test_restore_keeps_drafts_and_scheduled_posts_unpublished(self):
        self.apply("archive", [self.draft, self.future])
        self.apply("restore", [self.draft, self.future])
        self.draft.refresh_from_db()
        self.future.refresh_from_db()
        self.assertIsNone(self.draft.published_at)
        self.assertGreater(self.future.published_at, timezone.now().date())
        self.assertNotContains(self.guest.get("/", secure=True), self.draft.title)
        self.assertEqual(
            self.guest.get(self.future.url_path, secure=True).status_code, 404
        )

    def test_bulk_delete_removes_selected_posts_comments_and_links_only(self):
        self.apply("archive")
        self.assertEqual(self.apply("delete").status_code, 302)
        self.assertFalse(Post.objects.filter(pk=self.post.pk).exists())
        self.assertFalse(Comment.objects.filter(pk=self.comment.pk).exists())
        self.assertFalse(PostVisibility.objects.filter(post_id=self.post.pk).exists())
        self.assertTrue(Post.objects.filter(pk=self.draft.pk).exists())
        self.assertTrue(Post.objects.filter(pk=self.foreign.pk).exists())
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())
        self.assertTrue(Tag.objects.filter(pk=self.tag.pk).exists())
        self.assertTrue(Image.objects.filter(pk=self.image.pk).exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_foreign_or_missing_selection_rejects_whole_action(self):
        self.assertEqual(
            self.review("delete", [self.post, self.foreign]).status_code, 400
        )
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())
        for data in [
            {"action": "hide"},
            {"action": "invalid", "posts": [self.post.pk]},
        ]:
            self.assertEqual(
                self.author.post(
                    "/dashboard/posts/bulk/", data, secure=True
                ).status_code,
                400,
            )
        self.assertFalse(PostVisibility.objects.exists())

    def test_confirmations_cannot_change_action_posts_or_owner(self):
        token = self.review("hide").context["token"]
        for action, ids in [("delete", [self.post.pk]), ("hide", [self.draft.pk])]:
            response = self.author.post(
                "/dashboard/posts/bulk/",
                {"action": action, "posts": ids, "token": token, "confirm": "yes"},
                secure=True,
            )
            self.assertEqual(response.status_code, 400)
        self.assertFalse(PostVisibility.objects.exists())
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())
        response = self.author.post(
            "/dashboard/posts/bulk/",
            {
                "action": "hide",
                "posts": [self.post.pk],
                "token": "invalid",
                "confirm": "yes",
            },
            secure=True,
        )
        self.assertEqual(response.status_code, 400)

    def test_changed_post_requires_new_confirmation(self):
        token = self.review("delete").context["token"]
        Post.objects.filter(pk=self.post.pk).update(title="Changed since review")
        response = self.author.post(
            "/dashboard/posts/bulk/",
            {
                "action": "delete",
                "posts": [self.post.pk],
                "token": token,
                "confirm": "yes",
            },
            secure=True,
        )
        self.assertEqual(response.status_code, 400)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_filters_and_management_pagination(self):
        self.apply("archive")
        for status, expected in [
            ("archived", [self.post]),
            ("draft", [self.draft]),
            ("scheduled", [self.future]),
            ("published", []),
        ]:
            response = self.author.get(
                "/dashboard/posts/", {"status": status}, secure=True
            )
            self.assertEqual(list(response.context["page_obj"]), expected)
        for i in range(25):
            Post.objects.create(
                owner=self.owner, title=f"Tea & cake {i}", slug=f"tea-{i}"
            )
        response = self.author.get(
            "/dashboard/posts/", {"q": "tea & cake", "status": "published"}, secure=True
        )
        self.assertEqual(len(response.context["page_obj"]), 20)
        self.assertContains(response, "q=tea+%26+cake")
        self.assertContains(response, "page=2")
        response = self.author.get(
            "/dashboard/posts/", {"status": "invalid"}, secure=True
        )
        self.assertFalse(response.context["page_obj"].object_list)

    def test_restore_rejects_posts_that_are_not_hidden_or_archived(self):
        self.assertEqual(self.review("restore").status_code, 400)
        self.assertFalse(PostVisibility.objects.exists())

    def test_editing_private_post_keeps_it_private_and_shows_notice(self):
        self.apply("archive")
        response = self.author.get(
            reverse("post_update", args=[self.post.slug]), secure=True
        )
        self.assertContains(response, "Saving edits keeps it private.")
        self.assertEqual(PostVisibility.objects.get(post=self.post).status, "archived")

    def test_bulk_requires_post_and_csrf(self):
        self.assertEqual(
            self.author.get("/dashboard/posts/bulk/", secure=True).status_code, 405
        )
        csrf = Client(
            enforce_csrf_checks=True, HTTP_ORIGIN="https://blogtest.kieranl.me", **HOST
        )
        csrf.force_login(self.owner)
        self.assertEqual(self.review("hide", client=csrf).status_code, 403)
        csrf.get("/dashboard/posts/", secure=True)
        response = csrf.post(
            "/dashboard/posts/bulk/",
            {
                "action": "hide",
                "posts": [self.post.pk],
                "csrfmiddlewaretoken": csrf.cookies["mataroa_csrftoken"].value,
            },
            secure=True,
        )
        self.assertEqual(response.status_code, 200)


class PostVisibilityMigrationTests(TransactionTestCase):
    def test_forward_reverse_leave_original_posts_unchanged(self):
        executor = MigrationExecutor(connection)
        executor.migrate([("selfhost", "0001_initial")])
        try:
            owner = User.objects.create_user(username="paige", password="kept-password")
            post = Post.objects.create(
                owner=owner,
                title="Kept original",
                slug="kept",
                published_at=timezone.now().date() - timedelta(days=400),
            )
            comment = Comment.objects.create(post=post, body="Kept comment")
            before = list(Post.objects.values())
            password = owner.password
            for target in ["0002_postvisibility", "0001_initial"]:
                MigrationExecutor(connection).migrate([("selfhost", target)])
                self.assertEqual(list(Post.objects.values()), before)
                owner.refresh_from_db()
                self.assertEqual(owner.password, password)
                self.assertTrue(Comment.objects.filter(pk=comment.pk).exists())
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes("selfhost"))
