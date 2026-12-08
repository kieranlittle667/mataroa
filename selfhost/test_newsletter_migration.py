from datetime import date

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from categories.models import Category
from main.models import Comment, Page, Post, User
from posttags.models import Tag


class NewsletterMigrationTests(TransactionTestCase):
    def test_forward_and_reverse_keep_posts_dates_tags_comments_and_login(self):
        try:
            MigrationExecutor(connection).migrate([("selfhost", None)])
            owner = User.objects.create_user(
                username="paige", password="migration-password", blog_title="Kept title"
            )
            post = Post.objects.create(
                owner=owner,
                title="Kept post",
                slug="kept-post",
                body="Kept body",
                published_at=date(2015, 6, 18),
            )
            page = Page.objects.create(
                owner=owner, title="Kept page", slug="about", body="Kept page body"
            )
            comment = Comment.objects.create(
                post=post, name="Reader", body="Kept comment", is_approved=True
            )
            category = Category.objects.create(
                owner=owner, name="Kept category", slug="kept-category"
            )
            tag = Tag.objects.create(owner=owner, name="Kept tag", slug="kept-tag")
            post.categories.add(category)
            post.tags.add(tag)
            password_hash = owner.password
            for target in [("selfhost", "0001_initial"), ("selfhost", None)]:
                MigrationExecutor(connection).migrate([target])
                owner.refresh_from_db()
                post.refresh_from_db()
                page.refresh_from_db()
                comment.refresh_from_db()
                self.assertEqual(owner.password, password_hash)
                self.assertEqual(owner.blog_title, "Kept title")
                self.assertEqual(post.body, "Kept body")
                self.assertEqual(post.published_at, date(2015, 6, 18))
                self.assertEqual(page.body, "Kept page body")
                self.assertEqual(comment.body, "Kept comment")
                self.assertTrue(comment.is_approved)
                self.assertEqual(list(post.tags.all()), [tag])
                self.assertEqual(list(post.categories.all()), [category])
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes("selfhost"))
