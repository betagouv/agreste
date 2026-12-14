import zoneinfo
from datetime import datetime

from django.contrib.auth import get_user_model
from wagtail.models import Page

from publications.models import PublicationIndexPage, PublicationPage
from sites_conformes.blog.models import Person
from sites_conformes.blog.tests.factories import CategoryFactory
from sites_conformes.blog.tests.test_routes import BlogIndexRoutesTestCase
from sites_conformes.blog.tests.test_views import BlogTestCase
from sites_conformes.core.models import ContentPage, Tag

User = get_user_model()


class PublicationTestCase(BlogTestCase):
    """Reuses BlogTestCase tests through inheritance. Also copies what can't
    be inherited : setUp and test_deep_blog_works"""

    def setUp(self):
        self.home = Page.objects.get(slug="home")
        self.admin = User.objects.create_superuser("test", "test@test.test", "pass")
        self.admin.save()
        self.blog_index_page = self.home.add_child(
            instance=PublicationIndexPage(
                title="Actualités",
                slug="actualités",
                owner=self.admin,
            )
        )
        self.blog_index_page.save()

        self.paris_tz = zoneinfo.ZoneInfo("Europe/Paris")
        self.blog_post = self.blog_index_page.add_child(
            instance=PublicationPage(
                title="J’accuse",
                date=datetime(1898, 6, 13, 6, 0, 0, tzinfo=self.paris_tz),
                owner=self.admin,
                disaron_id="Jaccuse0001",
            )
        )

        self.emile = Person.objects.create(name="Émile Zola")
        self.blog_post.authors.add(self.emile)
        self.blog_post.save()

    def test_deep_blog_works(self):
        new_parent = self.home.add_child(
            instance=ContentPage(
                title="Page intermédiaire",
                owner=self.admin,
            )
        )
        deep_blog_index_page = new_parent.add_child(
            instance=PublicationIndexPage(
                title="Nouveau blog",
                slug="nouveau-blog",
                owner=self.admin,
            )
        )
        deep_blog_index_page.save()

        new_blog_post = deep_blog_index_page.add_child(
            instance=PublicationPage(
                title="Livres d’aujourd’hui et de demain",
                date=datetime(1869, 9, 7, 6, 0, 0, tzinfo=self.paris_tz),
                owner=self.admin,
                disaron_id="Livres0001",
            )
        )
        new_blog_post.authors.add(self.emile)
        new_blog_post.save()

        self.assertPageIsRenderable(deep_blog_index_page)

        self.assertPageIsRenderable(new_blog_post)

        response = self.client.get(deep_blog_index_page.url + "rss/")
        self.assertEqual(response.status_code, 200)


class PublicationIndexRoutesTestCase(BlogIndexRoutesTestCase):
    """Reuses BlogIndexRoutesTestCase with publication pages."""

    def setUp(self):
        home = Page.objects.get(slug="home")
        self.admin = User.objects.create_superuser("test", "test@test.test", "pass")
        self.blog_index_page = home.add_child(
            instance=PublicationIndexPage(title="Actualités", slug="actualites", owner=self.admin)
        )

        self.blog_post = self.blog_index_page.add_child(
            instance=PublicationPage(
                title="J’accuse",
                date=datetime(1898, 1, 13, 6, 0, 0, tzinfo=zoneinfo.ZoneInfo("Europe/Paris")),
                owner=self.admin,
                disaron_id="Jaccuse0001",
            )
        )
        self.category = CategoryFactory(name="Presse")
        self.blog_post.blog_categories.add(self.category)
        self.blog_post.tags.add(Tag.objects.create(name="Écrits", slug="ecrits"))
        self.blog_post.save_revision().publish()

    def test_feed_limit(self):
        # Override of BlogIndexRoutesTestCase.test_feed_limit: child must be PublicationPage.
        self.blog_index_page.add_child(
            instance=PublicationPage(
                title="Germinal",
                date=datetime(1885, 3, 2, 6, 0, 0, tzinfo=zoneinfo.ZoneInfo("Europe/Paris")),
                owner=self.admin,
                disaron_id="Germinal0001",
            )
        ).save_revision().publish()

        for route, item_tag in [("rss/", "<item>"), ("atom/", "<entry>")]:
            with self.subTest(route=route):
                response = self.client.get(self.blog_index_page.url + route)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, item_tag, count=2)

                response = self.client.get(self.blog_index_page.url + route, {"limit": "1"})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, item_tag, count=1)
