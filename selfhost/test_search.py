from datetime import timedelta
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from django.core import mail
from django.test import Client, TestCase
from django.utils import timezone

from main.models import Post, User


class SearchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="paige", blog_title="Test blog")
        other = User.objects.create_user(username="other")
        today = timezone.now().date()
        cls.post = Post.objects.create(
            owner=cls.owner,
            title="Walking with dogs",
            slug="walking",
            body="A quiet afternoon near the river.",
            published_at=today,
        )
        cls.older = Post.objects.create(
            owner=cls.owner,
            title="Reading notes",
            slug="reading",
            body="A book about walking by the river.",
            published_at=today - timedelta(days=1),
        )
        for owner, slug, date in [
            (cls.owner, "draft", None),
            (cls.owner, "scheduled", today + timedelta(days=1)),
            (other, "another-blog", today),
        ]:
            Post.objects.create(
                owner=owner, title="Private river story", slug=slug, published_at=date
            )

    def setUp(self):
        self.client = Client(
            HTTP_HOST="blogtest.kieranl.me", HTTP_X_FORWARDED_PROTO="https"
        )

    def search(self, query=None, **extra):
        return self.client.get(
            "/search/",
            {**({"q": query} if query is not None else {}), **extra},
            secure=True,
        )

    def results(self, query, **extra):
        return list(self.search(query, **extra).context["page_obj"])

    def test_matches_titles_and_body_case_insensitively(self):
        self.assertEqual(self.results("DOGS"), [self.post])
        self.assertEqual(self.results("river"), [self.post, self.older])

    def test_every_word_must_match_across_title_and_body(self):
        self.assertEqual(self.results("  dogs   river  "), [self.post])
        self.assertEqual(self.results("dogs missing"), [])

    def test_excludes_drafts_scheduled_posts_and_other_authors(self):
        self.assertEqual(self.results("river"), [self.post, self.older])
        self.client.force_login(self.owner)
        self.assertEqual(self.results("Private"), [])

    def test_empty_search_does_not_list_posts(self):
        for query in [None, "", "   "]:
            response = self.search(query)
            self.assertEqual(response.status_code, 200)
            self.assertIsNone(response.context["page_obj"])
            self.assertNotContains(response, self.post.title)
            self.assertContains(response, 'role="search"')

    def test_no_results_explains_what_to_do(self):
        response = self.search("unfindable")
        self.assertContains(response, "0 results")
        self.assertContains(
            response, "No posts found. Try fewer words or a different spelling."
        )

    def test_long_input_is_rejected_with_associated_error(self):
        response = self.search("x" * 201)
        self.assertContains(response, "Enter a search of 200 characters or fewer.")
        self.assertContains(response, 'aria-invalid="true"')
        self.assertContains(response, 'aria-describedby="search-help search-errors"')
        self.assertIsNone(response.context["page_obj"])

    def test_query_is_escaped_in_page_title_input_and_result_message(self):
        response = self.search('<script>alert("test")</script>')
        self.assertNotContains(response, "<script>")
        self.assertContains(response, "&lt;script&gt;")
        self.assertContains(response, 'name="robots" content="noindex,follow"')

    def test_results_are_heading_links_with_dates_outside(self):
        class Outline(HTMLParser):
            def __init__(self):
                super().__init__()
                self.in_heading = False
                self.links = []
                self.date_inside = False

            def handle_starttag(self, tag, attrs):
                if tag == "h2":
                    self.in_heading = True
                if self.in_heading and tag == "a":
                    self.links.append(dict(attrs)["href"])
                if self.in_heading and tag == "time":
                    self.date_inside = True

            def handle_endtag(self, tag):
                if tag == "h2":
                    self.in_heading = False

        outline = Outline()
        response = self.search("river")
        outline.feed(response.content.decode())
        self.assertEqual(outline.links, [self.post.url_path, self.older.url_path])
        self.assertFalse(outline.date_inside)
        self.assertContains(response, '<label for="id_q">Search posts</label>')
        self.assertContains(response, '<button type="submit">Search</button>')

    def test_pagination_preserves_query_and_has_stable_order(self):
        for i in range(25):
            Post.objects.create(
                owner=self.owner, title=f"Tea & cake {i}", slug=f"tea-{i}"
            )
        response = self.search("tea & cake")
        self.assertEqual(len(response.context["page_obj"]), 20)
        self.assertContains(response, "25 results")

        class Links(HTMLParser):
            links = []

            def handle_starttag(self, tag, attrs):
                if tag == "a":
                    self.links.append(dict(attrs).get("href", ""))

        links = Links()
        links.feed(response.content.decode())
        next_link = next(x for x in links.links if "page=2" in x)
        self.assertEqual(
            parse_qs(urlsplit(next_link).query), {"q": ["tea & cake"], "page": ["2"]}
        )
        second = self.search("tea & cake", page=2)
        first_ids = {p.id for p in response.context["page_obj"]}
        second_ids = {p.id for p in second.context["page_obj"]}
        self.assertEqual(len(second_ids), 5)
        self.assertFalse(first_ids & second_ids)
        for page in ["invalid", "-1", "999999999999999999999"]:
            self.assertEqual(self.search("tea & cake", page=page).status_code, 200)

    def test_navigation_exposes_search(self):
        self.assertContains(self.client.get("/", secure=True), 'action="/search/"')
        for path in ["/categories/", "/tags/", self.post.url_path]:
            self.assertContains(self.client.get(path, secure=True), 'href="/search/"')

    def test_search_is_read_only_and_sends_no_email(self):
        before = list(Post.objects.order_by("pk").values())
        self.search("river")
        self.assertEqual(list(Post.objects.order_by("pk").values()), before)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(
            self.client.post("/search/", {"q": "river"}, secure=True).status_code, 405
        )
