"""Faceted search filter tests.

Structured like ``publications.tests.test_publication_index_page``: shared filter
cases drive result filtering, sidebar visibility, and combination behaviour.

Blog-specific filters (e.g. category) are not covered here: this project uses
publications, not a standalone blog.
"""

import zoneinfo
from datetime import datetime
from itertools import combinations
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import dsfr
from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse
from django.utils.formats import date_format
from django.utils.translation import gettext, ngettext
from wagtail.models import Page, Site
from wagtail.rich_text import RichText
from wagtail.test.utils import WagtailPageTestCase

from faceted_search.facets import (
    ENABLED_FACETS,
    FacetSelection,
    PageTypeFacetValue,
    compute_facet_result_counts,
    get_facet_context,
    get_facet_selection_from_form,
)
from faceted_search.forms import FacetedSearchForm
from faceted_search.search import RANK_BY_RELEVANCE
from faceted_search.views import FacetedSearchResultsView
from publications.models import PublicationPageType
from publications.tests.factories import (
    CollectionFactory,
    GeographicLevelFactory,
    ModalityFactory,
    PublicationIndexPageFactory,
    PublicationPageFactory,
    ReferenceYearFactory,
    StatisticalSourceFactory,
    ThemeFactory,
)
from publications.tests.test_publication_index_page import PublicationIndexPageFilterTestBase
from sites_conformes.blog.tests.factories import TagFactory
from sites_conformes.core.models import ContentPage
from sites_conformes.core.search_view_loader import get_search_results_view

FILTER_CASES = [
    {
        "name": "collection",
        "relation": "collections",
    },
    {
        "name": "theme",
        "relation": "themes",
    },
    {
        "name": "tag",
        "relation": "tags",
    },
]

_TREE_FACETS = frozenset({"collection", "theme"})


def _all_facets_disabled() -> dict[str, bool]:
    return dict.fromkeys(ENABLED_FACETS, False)


def validated_form_for(request, site) -> FacetedSearchForm:
    """Bind and validate the search form the way the view does."""
    form = FacetedSearchForm(request.GET, locale=site.root_page.localized.locale)
    if not form.is_valid():
        raise Http404(form.errors.as_text())
    return form


def facet_selection_for(request, site) -> FacetSelection:
    """Resolve the facet selection of a request the way the view does."""
    return get_facet_selection_from_form(validated_form_for(request, site))


def get_post_titles_in_response(response) -> list[str]:
    return [
        link.get_text(strip=True)
        for link in BeautifulSoup(response.content, "html.parser").select("#search-results .agr-search-results a")
    ]


class FacetedSearchTestBase(PublicationIndexPageFilterTestBase):
    filter_cases = FILTER_CASES
    search_query = "Post"

    @classmethod
    def setup_taxonomy_filter_fixtures(cls):
        super().setup_taxonomy_filter_fixtures()
        cls.post_with_page_type_data = cls.entry_page_factory(
            parent=cls.index,
            owner=cls.admin,
            page_type=PublicationPageType.DATA,
        )
        cls.post_with_page_type_source = cls.entry_page_factory(
            parent=cls.index,
            owner=cls.admin,
            page_type=PublicationPageType.SOURCE,
        )

    def search_url(self, query=None, **params):
        query = self.search_query if query is None else query
        url = reverse("cms_search")
        return f"{url}?{urlencode({'q': query, **params}, doseq=True)}"

    def search_request(self, query=None, **params):
        """Build a GET request for the search URL without rendering the view."""
        request = RequestFactory().get(self.search_url(query=query, **params))
        request.user = AnonymousUser()
        return request


class FacetedSearchViewRegistrationTest(SimpleTestCase):
    def test_faceted_search_registers_its_view(self):
        self.assertIs(get_search_results_view().view_class, FacetedSearchResultsView)


class FacetedSearchRegistrationTest(FacetedSearchTestBase):
    def test_search_uses_faceted_template(self):
        response = self.client.get(self.search_url())
        template_names = [template.name for template in response.templates]
        self.assertIn("faceted_search/search_results.html", template_names)


class FacetedSearchContextTest(FacetedSearchTestBase):
    """Test that``get_facet_context`` builds sidebar lists according to ``enabled_facets``.
    We use a dummy request rather than a real client request, to save test running time."""

    def test_enabled_filter_flags_populate_context_lists(self):
        """Test that when a given filter is enabled, the context also has the filter activated,
        and it includes the taxonomy item for that filter."""
        request = RequestFactory().get("/")

        def tree_nodes(tree):
            for node in tree:
                yield node.value
                yield from tree_nodes(node.children)

        for case in self.filter_cases:
            facet = case["name"]
            expected_item = getattr(self, facet)
            enabled_flags = {**_all_facets_disabled(), facet: True}

            with self.subTest(facet):
                context = get_facet_context(
                    request, selection=FacetSelection(), rank_by=RANK_BY_RELEVANCE, enabled_facets=enabled_flags
                )
                self.assertTrue(context["enabled_facets"][facet])
                if facet in _TREE_FACETS:
                    self.assertIn(expected_item, list(tree_nodes(context[f"{facet}_tree"])))
                else:
                    self.assertIn(expected_item, list(context[f"{facet}s"]))

        with self.subTest("author"):
            enabled_flags = {**_all_facets_disabled(), "author": True}
            context = get_facet_context(
                request, selection=FacetSelection(), rank_by=RANK_BY_RELEVANCE, enabled_facets=enabled_flags
            )
            self.assertTrue(context["enabled_facets"]["author"])
            self.assertIn(self.author, list(context["authors"]))

        with self.subTest("source"):
            enabled_flags = {**_all_facets_disabled(), "source": True}
            context = get_facet_context(
                request, selection=FacetSelection(), rank_by=RANK_BY_RELEVANCE, enabled_facets=enabled_flags
            )
            self.assertTrue(context["enabled_facets"]["source"])
            self.assertIn(self.organization, list(context["sources"]))

        with self.subTest("page_type"):
            enabled_flags = {**_all_facets_disabled(), "page_type": True}
            context = get_facet_context(
                request, selection=FacetSelection(), rank_by=RANK_BY_RELEVANCE, enabled_facets=enabled_flags
            )
            self.assertTrue(context["enabled_facets"]["page_type"])
            self.assertIn(PageTypeFacetValue(PublicationPageType.DATA, "Data"), context["page_types"])
            self.assertIn(PageTypeFacetValue(PublicationPageType.SOURCE, "Source"), context["page_types"])
            # No ``q`` → no counts in the sidebar (``result_count`` stays unset).
            for option in context["page_types"]:
                self.assertIsNone(option.result_count)

    def test_collection_and_theme_filter_context_is_hierarchical(self):
        parent_collection = CollectionFactory(locale=self.index.locale, name="Parent collection")
        child_collection = CollectionFactory(
            locale=self.index.locale,
            name="Child collection",
            parent=parent_collection,
        )
        parent_theme = ThemeFactory(locale=self.index.locale, name="Parent theme")
        child_theme = ThemeFactory(locale=self.index.locale, name="Child theme", parent=parent_theme)
        self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            collections=[child_collection],
            themes=[child_theme],
        )
        request = RequestFactory().get("/")
        context = get_facet_context(request, selection=FacetSelection(), rank_by=RANK_BY_RELEVANCE)

        collection_parent = next(node for node in context["collection_tree"] if node.value == parent_collection)
        theme_parent = next(node for node in context["theme_tree"] if node.value == parent_theme)
        self.assertEqual([node.value for node in collection_parent.children], [child_collection])
        self.assertEqual([node.value for node in theme_parent.children], [child_theme])

    def test_disabled_filter_flags_omit_context_lists(self):
        request = RequestFactory().get("/")
        context = get_facet_context(
            request, selection=FacetSelection(), rank_by=RANK_BY_RELEVANCE, enabled_facets=_all_facets_disabled()
        )

        for case in self.filter_cases:
            facet = case["name"]

            with self.subTest(facet):
                self.assertFalse(context["enabled_facets"][facet])
                if facet in _TREE_FACETS:
                    self.assertNotIn(f"{facet}_tree", context)
                else:
                    self.assertNotIn(f"{facet}s", context)

        self.assertFalse(context["enabled_facets"]["author"])
        self.assertNotIn("authors", context)
        self.assertFalse(context["enabled_facets"]["source"])
        self.assertNotIn("sources", context)
        self.assertFalse(context["enabled_facets"]["page_type"])
        self.assertNotIn("page_types", context)

    def test_show_search_facets_follows_enabled_flags(self):
        request = RequestFactory().get("/")
        enabled_flags = {**_all_facets_disabled(), "collection": True}
        context = get_facet_context(
            request, selection=FacetSelection(), rank_by=RANK_BY_RELEVANCE, enabled_facets=enabled_flags
        )
        self.assertTrue(context["show_search_facets"])

        context = get_facet_context(
            request, selection=FacetSelection(), rank_by=RANK_BY_RELEVANCE, enabled_facets=_all_facets_disabled()
        )
        self.assertFalse(context["show_search_facets"])

        # Enabled sidebar facet with no values still shows the sidebar.
        enabled_flags = {**_all_facets_disabled(), "category": True}
        context = get_facet_context(
            request, selection=FacetSelection(), rank_by=RANK_BY_RELEVANCE, enabled_facets=enabled_flags
        )
        self.assertEqual(context["categories"], [])
        self.assertTrue(context["show_search_facets"])

        # Date is a real sidebar section, so enabling it alone shows the filters.
        enabled_flags = {**_all_facets_disabled(), "date": True}
        context = get_facet_context(
            request, selection=FacetSelection(), rank_by=RANK_BY_RELEVANCE, enabled_facets=enabled_flags
        )
        self.assertTrue(context["show_search_facets"])


class FacetedSearchQueryTest(FacetedSearchTestBase):
    """Full-text search combined with facet filters (``facet_before_search``).
    Posts should match the search query and the given filter. Other combinations should not match."""

    def test_single_filter_single_value(self):
        for case in self.filter_cases:
            facet = case["name"]
            taxonomy = getattr(self, facet)
            filtered_url = self.search_url(**{facet: taxonomy.slug})
            matching_post_title = getattr(self, f"post_with_{facet}").title
            other_post_title = getattr(self, f"post_with_other_{facet}").title

            with self.subTest(facet):
                post_without_search_match = self.entry_page_factory(
                    parent=self.index,
                    owner=self.admin,
                    title="Annual Report",
                    slug=f"annual-report-no-search-match-{facet}",
                    **{case["relation"]: [taxonomy]},
                )
                response = self.client.get(filtered_url)
                self.assertEqual(response.status_code, 200)
                post_titles = get_post_titles_in_response(response)
                self.assertIn(matching_post_title, post_titles)
                self.assertNotIn(other_post_title, post_titles)
                self.assertNotIn(post_without_search_match.title, post_titles)

    def test_facet_without_query_filters_all_results(self):
        extra_post = self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Annual Report",
            slug="annual-report-empty-query-theme",
            themes=[self.theme],
        )
        url = f"{reverse('cms_search')}?{urlencode({'theme': self.theme.slug})}"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        post_titles = get_post_titles_in_response(response)
        self.assertIn(self.post_with_theme.title, post_titles)
        self.assertIn(extra_post.title, post_titles)
        self.assertNotIn(self.post_with_other_theme.title, post_titles)

    def test_single_filter_multiple_values(self):
        for case in self.filter_cases:
            facet = case["name"]
            taxonomy = getattr(self, facet)
            other_taxonomy = getattr(self, f"other_{facet}")

            with self.subTest(facet):
                post_without_search_match = self.entry_page_factory(
                    parent=self.index,
                    owner=self.admin,
                    title="Annual Report",
                    slug=f"annual-report-no-search-match-{facet}-multiple",
                    **{case["relation"]: [taxonomy, other_taxonomy]},
                )
                response = self.client.get(self.search_url(**{facet: [taxonomy.slug, other_taxonomy.slug]}))
                self.assertEqual(response.status_code, 200)
                post_titles = get_post_titles_in_response(response)
                self.assertIn(getattr(self, f"post_with_{facet}").title, post_titles)
                self.assertIn(getattr(self, f"post_with_other_{facet}").title, post_titles)
                self.assertNotIn(post_without_search_match.title, post_titles)

    def test_author_filter_single_value(self):
        post_without_search_match = self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Annual Report",
            slug="annual-report-no-search-match-author",
            authors=[self.author],
        )
        response = self.client.get(self.search_url(author=self.author.id))
        self.assertEqual(response.status_code, 200)
        post_titles = get_post_titles_in_response(response)
        self.assertIn(self.post_with_author.title, post_titles)
        self.assertNotIn(self.post_with_other_author.title, post_titles)
        self.assertNotIn(post_without_search_match.title, post_titles)

    def test_author_filter_multiple_values(self):
        response = self.client.get(self.search_url(author=[self.author.id, self.other_author.id]))
        self.assertEqual(response.status_code, 200)
        post_titles = get_post_titles_in_response(response)
        self.assertIn(self.post_with_author.title, post_titles)
        self.assertIn(self.post_with_other_author.title, post_titles)

    def test_source_filter_single_value(self):
        post_without_search_match = self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Annual Report",
            slug="annual-report-no-search-match-source",
            authors=[self.author],
        )
        response = self.client.get(self.search_url(source=self.organization.slug))
        self.assertEqual(response.status_code, 200)
        post_titles = get_post_titles_in_response(response)
        self.assertIn(self.post_with_author.title, post_titles)
        self.assertNotIn(self.post_with_other_author.title, post_titles)
        self.assertNotIn(post_without_search_match.title, post_titles)

    def test_source_filter_multiple_values(self):
        response = self.client.get(self.search_url(source=[self.organization.slug, self.other_organization.slug]))
        self.assertEqual(response.status_code, 200)
        post_titles = get_post_titles_in_response(response)
        self.assertIn(self.post_with_author.title, post_titles)
        self.assertIn(self.post_with_other_author.title, post_titles)

    def test_invalid_filter_value_returns_404(self):
        response = self.client.get(self.search_url(collection="nonexistent"))
        self.assertEqual(response.status_code, 404)

    def test_invalid_filter_multiple_values_returns_404(self):
        response = self.client.get(self.search_url(collection=[self.collection.slug, "nonexistent"]))
        self.assertEqual(response.status_code, 404)

    def test_invalid_page_type_returns_404(self):
        response = self.client.get(self.search_url(page_type="not-a-type"))
        self.assertEqual(response.status_code, 404)

    def test_page_type_filter_single_value(self):
        post_without_search_match = self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Annual Report",
            slug="annual-report-no-search-match-page-type",
            page_type=PublicationPageType.DATA,
        )
        response = self.client.get(self.search_url(page_type=PublicationPageType.DATA))
        self.assertEqual(response.status_code, 200)
        post_titles = get_post_titles_in_response(response)
        self.assertIn(self.post_with_page_type_data.title, post_titles)
        self.assertNotIn(self.post_with_page_type_source.title, post_titles)
        self.assertNotIn(post_without_search_match.title, post_titles)

    def test_page_type_filter_multiple_values(self):
        response = self.client.get(self.search_url(page_type=[PublicationPageType.DATA, PublicationPageType.SOURCE]))
        self.assertEqual(response.status_code, 200)
        post_titles = get_post_titles_in_response(response)
        self.assertIn(self.post_with_page_type_data.title, post_titles)
        self.assertIn(self.post_with_page_type_source.title, post_titles)

    def test_invalid_author_id_returns_404(self):
        response = self.client.get(self.search_url(author="not-an-id"))
        self.assertEqual(response.status_code, 404)

    def _dated_post(self, title, slug, year, month=1, day=1):
        return self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title=title,
            slug=slug,
            date=datetime(year, month, day, 12, 0, 0, tzinfo=zoneinfo.ZoneInfo("Europe/Paris")),
        )

    def test_invalid_date_returns_404(self):
        response = self.client.get(self.search_url(date_from="not-a-date"))
        self.assertEqual(response.status_code, 404)

    def test_date_from_filters_inclusive(self):
        older = self._dated_post("Post from 2023", "post-from-2023", 2023)
        response = self.client.get(self.search_url(date_from="2024-01-01"))
        self.assertEqual(response.status_code, 200)
        post_titles = get_post_titles_in_response(response)
        self.assertIn(self.post_with_collection.title, post_titles)
        self.assertNotIn(older.title, post_titles)

    def test_date_to_filters_inclusive(self):
        older = self._dated_post("Post from 2023", "post-from-2023", 2023)
        response = self.client.get(self.search_url(date_to="2023-12-31"))
        self.assertEqual(response.status_code, 200)
        post_titles = get_post_titles_in_response(response)
        self.assertIn(older.title, post_titles)
        self.assertNotIn(self.post_with_collection.title, post_titles)

    def test_date_range_filters_both_bounds(self):
        older = self._dated_post("Post from 2023", "post-from-2023", 2023)
        newer = self._dated_post("Post from 2025", "post-from-2025", 2025)
        mid = self._dated_post("Post from June 2024", "post-from-june-2024", 2024, 6, 15)
        bounds = {"date_from": "2024-01-01", "date_to": "2024-12-31"}

        def titles_for(query):
            response = self.client.get(self.search_url(query=query, **bounds))
            self.assertEqual(response.status_code, 200)
            return get_post_titles_in_response(response)

        # Query each title so pagination (10/page) cannot hide the match among "Post N" fixtures.
        self.assertIn(self.post_with_collection.title, titles_for(self.post_with_collection.title))
        self.assertIn(mid.title, titles_for(mid.title))
        self.assertNotIn(older.title, titles_for(older.title))
        self.assertNotIn(newer.title, titles_for(newer.title))

    def test_date_range_same_day_is_inclusive(self):
        response = self.client.get(self.search_url(date_from="2024-01-01", date_to="2024-01-01"))
        self.assertEqual(response.status_code, 200)
        post_titles = get_post_titles_in_response(response)
        self.assertIn(self.post_with_collection.title, post_titles)

    def test_uses_OR_within_filter(self):
        """Test that multiple values within a single filter use OR semantics."""
        response = self.client.get(self.search_url(collection=[self.collection.slug, self.other_collection.slug]))
        self.assertEqual(response.status_code, 200)
        post_titles = get_post_titles_in_response(response)
        """Test that posts that match any of the values are included in the results."""
        self.assertIn(self.post_with_collection.title, post_titles)
        self.assertIn(self.post_with_other_collection.title, post_titles)

    def test_uses_AND_across_filters(self):
        """Test that multiple values across filters use AND semantics."""
        matching = self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            collections=[self.collection],
            themes=[self.theme],
        )
        response = self.client.get(
            self.search_url(
                collection=[self.collection.slug, self.other_collection.slug],
                theme=[self.theme.slug, self.other_theme.slug],
            )
        )
        self.assertEqual(response.status_code, 200)
        post_titles = get_post_titles_in_response(response)
        self.assertIn(matching.title, post_titles)
        """Test that posts that match only one filter are not included in the results."""
        self.assertNotIn(self.post_with_collection.title, post_titles)
        self.assertNotIn(self.post_with_theme.title, post_titles)


class FacetedSearchCombinationTest(FacetedSearchTestBase):
    """Test that two filters can be combined in the search URL."""

    def test_two_filters_single_value(self):
        for case_a, case_b in combinations(self.filter_cases, 2):
            facet_a = case_a["name"]
            facet_b = case_b["name"]
            search_params = {
                facet_a: getattr(self, facet_a).slug,
                facet_b: getattr(self, facet_b).slug,
            }
            post_kwargs = {
                case_a["relation"]: [getattr(self, facet_a)],
                case_b["relation"]: [getattr(self, facet_b)],
            }

            with self.subTest(f"{facet_a}+{facet_b}"):
                matching = self.entry_page_factory(parent=self.index, owner=self.admin, **post_kwargs)
                post_without_search_match = self.entry_page_factory(
                    parent=self.index,
                    owner=self.admin,
                    title="Annual Report",
                    slug=f"annual-report-no-search-match-{facet_a}-{facet_b}",
                    **post_kwargs,
                )
                response = self.client.get(self.search_url(**search_params))
                post_titles = get_post_titles_in_response(response)
                self.assertIn(matching.title, post_titles)
                self.assertNotIn(post_without_search_match.title, post_titles)
                for case in (case_a, case_b):
                    """Test that posts that match only one filter are not included in the results."""
                    case_name = case["name"]
                    self.assertNotIn(getattr(self, f"post_with_{case_name}").title, post_titles)
                    self.assertNotIn(getattr(self, f"post_with_other_{case_name}").title, post_titles)

    def test_two_filters_multiple_values(self):
        # Example: facet_a="collection", values_a=[self.collection, self.other_collection],
        # facet_b="theme", values_b=[self.theme, self.other_theme].
        for case_a, case_b in combinations(self.filter_cases, 2):
            facet_a = case_a["name"]
            facet_b = case_b["name"]
            values_a = [getattr(self, facet_a), getattr(self, f"other_{facet_a}")]
            values_b = [getattr(self, facet_b), getattr(self, f"other_{facet_b}")]
            matching = self.entry_page_factory(
                parent=self.index,
                owner=self.admin,
                **{
                    case_a["relation"]: values_a,
                    case_b["relation"]: values_b,
                },
            )
            post_without_search_match = self.entry_page_factory(
                parent=self.index,
                owner=self.admin,
                title="Annual Report",
                slug=f"annual-report-no-search-match-{facet_a}-{facet_b}-multiple",
                **{
                    case_a["relation"]: values_a,
                    case_b["relation"]: values_b,
                },
            )
            response = self.client.get(
                self.search_url(
                    **{
                        facet_a: [taxonomy.slug for taxonomy in values_a],
                        facet_b: [taxonomy.slug for taxonomy in values_b],
                    }
                )
            )
            self.assertEqual(response.status_code, 200)
            post_titles = get_post_titles_in_response(response)
            self.assertIn(matching.title, post_titles)
            self.assertNotIn(post_without_search_match.title, post_titles)
            """ Test that posts that match only one filter are not included in the results."""
            self.assertNotIn(getattr(self, f"post_with_{facet_a}").title, post_titles)
            self.assertNotIn(getattr(self, f"post_with_other_{facet_a}").title, post_titles)
            self.assertNotIn(getattr(self, f"post_with_{facet_b}").title, post_titles)
            self.assertNotIn(getattr(self, f"post_with_other_{facet_b}").title, post_titles)


class FacetedSearchGetFacetSelectionTest(FacetedSearchTestBase):
    """Test the facet selection resolved from the search form.
    We use a dummy request rather than a real client request, to save test running time."""

    def test_get_facet_selection_from_request__single_value(self):
        request = RequestFactory().get(
            "/",
            {
                "collection": self.collection.slug,
                "tag": self.tag.slug,
                "page_type": PublicationPageType.DATA,
            },
        )
        site = Site.objects.get(is_default_site=True)
        selection = facet_selection_for(request, site)
        self.assertEqual(selection.collections, [self.collection])
        self.assertEqual(selection.tags, [self.tag])
        self.assertEqual(selection.page_types, [PageTypeFacetValue(PublicationPageType.DATA, "Data")])

    def test_get_facet_selection_from_request__multiple_values(self):
        request = RequestFactory().get("/", {"collection": [self.collection.slug, self.other_collection.slug]})
        site = Site.objects.get(is_default_site=True)
        selection = facet_selection_for(request, site)
        self.assertEqual(selection.collections, [self.collection, self.other_collection])

    def test_get_facet_selection_from_request__invalid_author_id_raises_404(self):
        request = RequestFactory().get("/", {"author": "not-an-id"})
        site = Site.objects.get(is_default_site=True)
        with self.assertRaises(Http404):
            facet_selection_for(request, site)

    def test_get_facet_selection_from_request__invalid_date_raises_404(self):
        request = RequestFactory().get("/", {"date_from": "not-a-date"})
        site = Site.objects.get(is_default_site=True)
        with self.assertRaises(Http404):
            facet_selection_for(request, site)


def _tree_taxonomies(nodes):
    for node in nodes:
        yield node.value
        yield from _tree_taxonomies(node.children)


class FacetedSearchCountComputingTest(FacetedSearchTestBase):
    """``result_count(V in F) = |q ∧ other facets ∧ F={V} only|``.

    See ``faceted_search/result_counts.md``. Shared M2M facets use one semantic
    case; tags/sources get thin smokes for their unique aggregators.
    We use a dummy request rather than a real client request, to save test running time.
    """

    def test_aggregation_can_exceed_one_per_value(self):
        """Page.ordering by path must not collapse GROUP BY aggregations to 1."""
        for index in range(3):
            self.entry_page_factory(
                parent=self.index,
                owner=self.admin,
                title=f"Post shared theme {index}",
                slug=f"post-shared-theme-{index}",
                themes=[self.theme],
            )
        request = self.search_request()  # no selected facets
        site = Site.objects.get(is_default_site=True)
        selection = facet_selection_for(request, site)
        counts = compute_facet_result_counts(
            request,
            site,
            self.search_query,
            selection,
            rank_by=RANK_BY_RELEVANCE,
            enabled_facets={**_all_facets_disabled(), "theme": True},
        )
        # fixture post_with_theme + 3 new posts
        self.assertGreaterEqual(counts["theme"].get(self.theme.pk), 4)

    def test_respects_other_facets_and_ignores_same_facet(self):
        # collection A + theme T
        self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Post result count A T",
            slug="post-result-count-a-t",
            collections=[self.collection],
            themes=[self.theme],
        )
        # collection B + theme T
        self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Post result count B T",
            slug="post-result-count-b-t",
            collections=[self.other_collection],
            themes=[self.theme],
        )
        # collection A + other theme
        self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Post result count A other theme",
            slug="post-result-count-a-other-theme",
            collections=[self.collection],
            themes=[self.other_theme],
        )
        # selected: theme=T, collection=A
        request = self.search_request(theme=self.theme.slug, collection=self.collection.slug)
        site = Site.objects.get(is_default_site=True)
        selection = facet_selection_for(request, site)
        counts = compute_facet_result_counts(
            request,
            site,
            self.search_query,
            selection,
            rank_by=RANK_BY_RELEVANCE,
            enabled_facets={**_all_facets_disabled(), "collection": True, "theme": True},
        )

        # Theme facet ignores selected theme; keeps collection=A → posts with A (theme T and other)
        self.assertEqual(counts["theme"].get(self.theme.pk), 1)
        self.assertEqual(counts["theme"].get(self.other_theme.pk), 1)
        # Collection facet ignores selected collection; keeps theme=T → A and B both count
        self.assertEqual(counts["collection"].get(self.collection.pk), 1)
        self.assertEqual(counts["collection"].get(self.other_collection.pk), 1)

    def test_tags_counts(self):
        """``_counts_for_tags`` path (not shared M2M helper)."""
        for index in range(2):
            self.entry_page_factory(
                parent=self.index,
                owner=self.admin,
                title=f"Post tag count {index}",
                slug=f"post-tag-count-{index}",
                tags=[self.tag],
            )
        request = self.search_request()
        site = Site.objects.get(is_default_site=True)
        selection = facet_selection_for(request, site)
        counts = compute_facet_result_counts(
            request,
            site,
            self.search_query,
            selection,
            rank_by=RANK_BY_RELEVANCE,
            enabled_facets={**_all_facets_disabled(), "tag": True},
        )
        # fixture post_with_tag + 2 new posts
        self.assertEqual(counts["tag"].get(self.tag.pk), 3)

    def test_sources_count(self):
        """``_counts_for_sources`` path (authors__organization)."""
        for index in range(2):
            self.entry_page_factory(
                parent=self.index,
                owner=self.admin,
                title=f"Post source count {index}",
                slug=f"post-source-count-{index}",
                authors=[self.author],
            )
        request = self.search_request()
        site = Site.objects.get(is_default_site=True)
        selection = facet_selection_for(request, site)
        counts = compute_facet_result_counts(
            request,
            site,
            self.search_query,
            selection,
            rank_by=RANK_BY_RELEVANCE,
            enabled_facets={**_all_facets_disabled(), "source": True},
        )
        # fixture post_with_author + 2 new posts
        self.assertEqual(counts["source"].get(self.organization.pk), 3)

    def test_page_type_counts(self):
        for index in range(2):
            self.entry_page_factory(
                parent=self.index,
                owner=self.admin,
                title=f"Post page-type count {index}",
                slug=f"post-page-type-count-{index}",
                page_type=PublicationPageType.DATA,
            )
        request = self.search_request()
        site = Site.objects.get(is_default_site=True)
        selection = facet_selection_for(request, site)
        counts = compute_facet_result_counts(
            request,
            site,
            self.search_query,
            selection,
            rank_by=RANK_BY_RELEVANCE,
            enabled_facets={**_all_facets_disabled(), "page_type": True},
        )
        # fixture post_with_page_type_data + 2 new posts
        self.assertEqual(counts["page_type"].get(PublicationPageType.DATA), 3)


class FacetedSearchCountZeroesTest(FacetedSearchTestBase):
    """With ``query``, hide unselected zeroes; keep selected zeroes."""

    def test_hides_unselected_zeroes(self):
        self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Post count context",
            slug="post-count-context",
            collections=[self.collection],
            themes=[self.theme],
        )
        request = self.search_request(theme=self.theme.slug)
        site = Site.objects.get(is_default_site=True)
        context = get_facet_context(
            request,
            selection=facet_selection_for(request, site),
            rank_by=RANK_BY_RELEVANCE,
            query=self.search_query,
            enabled_facets={**_all_facets_disabled(), "collection": True, "theme": True},
        )

        collection_pks = {taxonomy.pk for taxonomy in _tree_taxonomies(context["collection_tree"])}
        self.assertIn(self.collection.pk, collection_pks)
        # other_collection has posts for q but not with theme=T → excluded from sidebar
        self.assertNotIn(self.other_collection.pk, collection_pks)

    def test_keeps_selected_zeroes(self):
        # other_collection is selected but has no pages under theme=T → count 0, still shown
        request = self.search_request(theme=self.theme.slug, collection=self.other_collection.slug)
        site = Site.objects.get(is_default_site=True)
        context = get_facet_context(
            request,
            selection=facet_selection_for(request, site),
            rank_by=RANK_BY_RELEVANCE,
            query=self.search_query,
            enabled_facets={**_all_facets_disabled(), "collection": True, "theme": True},
        )

        collections_by_pk = {taxonomy.pk: taxonomy for taxonomy in _tree_taxonomies(context["collection_tree"])}
        self.assertIn(self.other_collection.pk, collections_by_pk)
        self.assertEqual(collections_by_pk[self.other_collection.pk].result_count, 0)
        current_by_pk = {taxonomy.pk: taxonomy for taxonomy in context["selected_collections"]}
        self.assertEqual(current_by_pk[self.other_collection.pk].result_count, 0)


class FacetedSearchCountRenderingTest(FacetedSearchTestBase):
    """Sidebar labels render as ``Name (N)`` (see also ``FacetLabelTest``)."""

    def test_search_page_shows_exact_result_count_label(self):
        response = self.client.get(self.search_url())
        self.assertEqual(response.status_code, 200)
        soup = BeautifulSoup(response.content, "html.parser")
        labels = [
            label.get_text(strip=True) for label in soup.select(".fr-accordions-group .fr-checkbox-group .fr-label")
        ]
        # Only post_with_collection uses self.collection among "Post*" fixtures
        self.assertIn(f"{self.collection.name} (1)", labels)


class FacetedSearchAccordionStateTest(FacetedSearchTestBase):
    """Every filter accordion starts open, and they can all be open at once."""

    def test_accordions_are_independent(self):
        response = self.client.get(self.search_url())
        soup = BeautifulSoup(response.content, "html.parser")
        group = soup.select_one(".fr-accordions-group")
        self.assertIsNotNone(group)
        # Without this, DSFR closes the other accordions when one is opened.
        self.assertEqual(group["data-fr-group"], "false")

    def test_accordions_start_expanded(self):
        response = self.client.get(self.search_url())
        soup = BeautifulSoup(response.content, "html.parser")
        accordions = soup.select(".fr-accordions-group .fr-accordion")
        self.assertGreater(len(accordions), 1)
        for accordion in accordions:
            with self.subTest(accordion=accordion.select_one(".fr-accordion__btn").get_text(strip=True)):
                button = accordion.select_one(".fr-accordion__btn")
                self.assertEqual(button["aria-expanded"], "true")
                # The modifier keeps the panel open before (and without) DSFR's JS.
                panel = accordion.select_one(f"#{button['aria-controls']}")
                self.assertIn("fr-collapse--expanded", panel["class"])


class FacetedSearchSelectionCountTest(FacetedSearchTestBase):
    """Accordion heads show how many options are selected, even when closed."""

    def _selection_text(self, count):
        return ngettext("%(counter)s option selected", "%(counter)s options selected", count) % {"counter": count}

    def test_no_selection_omits_count_from_accordion_heads(self):
        response = self.client.get(self.search_url())
        soup = BeautifulSoup(response.content, "html.parser")
        self.assertEqual(soup.select(".fr-accordions-group .agr-facet-accordion__selection"), [])

    def test_theme_selection_count_appears_under_theme_title_only(self):
        response = self.client.get(self.search_url(theme=[self.theme.slug, self.other_theme.slug]))
        soup = BeautifulSoup(response.content, "html.parser")
        theme_btn = soup.select_one("#filter-theme").find_parent("section").select_one(".fr-accordion__btn")
        self.assertEqual(
            theme_btn.select_one(".agr-facet-accordion__selection").get_text(strip=True),
            self._selection_text(2),
        )
        collection_btn = soup.select_one("#filter-collection").find_parent("section").select_one(".fr-accordion__btn")
        self.assertIsNone(collection_btn.select_one(".agr-facet-accordion__selection"))

    def test_date_selection_count_for_one_bound(self):
        response = self.client.get(self.search_url(date_from="2024-01-15"))
        soup = BeautifulSoup(response.content, "html.parser")
        date_btn = soup.select_one("#filter-date").find_parent("section").select_one(".fr-accordion__btn")
        self.assertEqual(
            date_btn.select_one(".agr-facet-accordion__selection").get_text(strip=True),
            self._selection_text(1),
        )

    def test_page_type_selection_count_appears_under_page_type_title(self):
        response = self.client.get(self.search_url(page_type=[PublicationPageType.DATA, PublicationPageType.SOURCE]))
        soup = BeautifulSoup(response.content, "html.parser")
        page_type_btn = soup.select_one("#filter-page-type").find_parent("section").select_one(".fr-accordion__btn")
        self.assertEqual(
            page_type_btn.select_one(".agr-facet-accordion__selection").get_text(strip=True),
            self._selection_text(2),
        )


class FacetedSearchDateFacetTest(FacetedSearchTestBase):
    """Publication date range: two native date inputs in the sidebar."""

    def test_date_accordion_has_start_and_end_inputs(self):
        response = self.client.get(self.search_url())
        soup = BeautifulSoup(response.content, "html.parser")
        panel = soup.select_one("#filter-date")
        self.assertIsNotNone(panel)
        title = panel.find_parent("section").select_one(".agr-facet-accordion__title")
        self.assertEqual(title.get_text(strip=True), gettext("Publication date"))
        date_from = panel.select_one("#id_date_from")
        date_to = panel.select_one("#id_date_to")
        self.assertEqual(date_from["type"], "date")
        self.assertEqual(date_to["type"], "date")
        self.assertEqual(date_from["form"], "faceted-search-form")
        self.assertEqual(date_to["form"], "faceted-search-form")
        self.assertEqual(date_from["onchange"], "this.form.submit()")
        self.assertEqual(date_to["onchange"], "this.form.submit()")
        self.assertIn(gettext("Start date"), panel.get_text())
        self.assertIn(gettext("End date"), panel.get_text())
        self.assertEqual(panel.select(".fr-hint-text"), [])

    def test_selected_dates_are_prefilled(self):
        response = self.client.get(self.search_url(date_from="2024-01-15", date_to="2024-06-30"))
        soup = BeautifulSoup(response.content, "html.parser")
        self.assertEqual(soup.select_one("#id_date_from")["value"], "2024-01-15")
        self.assertEqual(soup.select_one("#id_date_to")["value"], "2024-06-30")


class FacetedSearchResetFiltersTest(FacetedSearchTestBase):
    """Sidebar reset drops facets and keeps the text query."""

    def test_reset_link_keeps_query_and_drops_facets(self):
        response = self.client.get(
            self.search_url(theme=self.theme.slug, collection=self.collection.slug, date_from="2024-01-01")
        )
        soup = BeautifulSoup(response.content, "html.parser")
        link = soup.find("a", string=gettext("Reset filters"))
        self.assertIsNotNone(link)
        self.assertIn("fr-btn--secondary", link["class"])
        parsed = urlparse(link["href"])
        self.assertEqual(parsed.path, reverse("cms_search"))
        self.assertEqual(parse_qs(parsed.query), {"q": [self.search_query]})


class FacetedSearchTreeCheckboxTest(FacetedSearchTestBase):
    """Parent/child checkboxes: HTML only. Cascade and indeterminate live in facet_tree.js."""

    def _theme_tree_fixtures(self):
        parent = ThemeFactory(locale=self.index.locale, name="Parent theme", slug="parent-theme")
        child_a = ThemeFactory(locale=self.index.locale, name="Child theme A", slug="child-theme-a", parent=parent)
        child_b = ThemeFactory(locale=self.index.locale, name="Child theme B", slug="child-theme-b", parent=parent)
        self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Post with child theme A",
            slug="post-with-child-theme-a",
            themes=[child_a],
        )
        self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Post with child theme B",
            slug="post-with-child-theme-b",
            themes=[child_b],
        )
        return parent, child_a, child_b

    def test_tree_checkboxes_have_no_inline_onchange(self):
        parent, child_a, _child_b = self._theme_tree_fixtures()
        response = self.client.get(self.search_url())
        soup = BeautifulSoup(response.content, "html.parser")
        parent_input = soup.select_one(f"#facet-theme-{parent.slug}")
        child_input = soup.select_one(f"#facet-theme-{child_a.slug}")
        self.assertIsNotNone(parent_input)
        self.assertIsNotNone(child_input)
        self.assertFalse(parent_input.has_attr("onchange"))
        self.assertFalse(child_input.has_attr("onchange"))

    def test_tree_script_is_included(self):
        response = self.client.get(self.search_url())
        soup = BeautifulSoup(response.content, "html.parser")
        self.assertTrue(soup.select_one('script[src*="facet_tree.js"]'))

    def test_all_selected_children_and_parent_render_checked(self):
        parent, child_a, child_b = self._theme_tree_fixtures()
        response = self.client.get(self.search_url(theme=[parent.slug, child_a.slug, child_b.slug]))
        soup = BeautifulSoup(response.content, "html.parser")
        for slug in (parent.slug, child_a.slug, child_b.slug):
            with self.subTest(slug=slug):
                checkbox = soup.select_one(f"#facet-theme-{slug}")
                self.assertIsNotNone(checkbox)
                self.assertTrue(checkbox.has_attr("checked"))

    def test_partial_child_selection_leaves_parent_unchecked(self):
        parent, child_a, child_b = self._theme_tree_fixtures()
        response = self.client.get(self.search_url(theme=child_a.slug))
        soup = BeautifulSoup(response.content, "html.parser")
        parent_input = soup.select_one(f"#facet-theme-{parent.slug}")
        child_a_input = soup.select_one(f"#facet-theme-{child_a.slug}")
        child_b_input = soup.select_one(f"#facet-theme-{child_b.slug}")
        self.assertIsNotNone(parent_input)
        self.assertFalse(parent_input.has_attr("checked"))
        self.assertTrue(child_a_input.has_attr("checked"))
        self.assertFalse(child_b_input.has_attr("checked"))

    def _toggle(self, soup, slug):
        return soup.select_one(f'[aria-controls="facet-theme-{slug}-children"]')

    def _panel(self, soup, slug):
        return soup.select_one(f"#facet-theme-{slug}-children")

    def test_parent_starts_collapsed_when_nothing_selected(self):
        parent, _, _ = self._theme_tree_fixtures()
        response = self.client.get(self.search_url())
        soup = BeautifulSoup(response.content, "html.parser")
        toggle = self._toggle(soup, parent.slug)
        panel = self._panel(soup, parent.slug)
        self.assertIsNotNone(toggle)
        self.assertEqual(toggle["aria-expanded"], "false")
        self.assertNotIn("fr-collapse--expanded", panel.get("class", []))

    def test_parent_starts_open_when_child_selected(self):
        parent, child_a, _child_b = self._theme_tree_fixtures()
        other_parent = ThemeFactory(locale=self.index.locale, name="Other parent theme", slug="other-parent-theme")
        other_child = ThemeFactory(
            locale=self.index.locale, name="Other child theme", slug="other-child-theme", parent=other_parent
        )
        self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Post with other child theme",
            slug="post-with-other-child-theme",
            themes=[other_child],
        )
        response = self.client.get(self.search_url(theme=child_a.slug))
        soup = BeautifulSoup(response.content, "html.parser")
        toggle = self._toggle(soup, parent.slug)
        panel = self._panel(soup, parent.slug)
        self.assertEqual(toggle["aria-expanded"], "true")
        self.assertIn("fr-collapse--expanded", panel["class"])
        other_toggle = self._toggle(soup, other_parent.slug)
        other_panel = self._panel(soup, other_parent.slug)
        self.assertEqual(other_toggle["aria-expanded"], "false")
        self.assertNotIn("fr-collapse--expanded", other_panel.get("class", []))

    def test_parent_starts_open_when_parent_selected(self):
        parent, _, _ = self._theme_tree_fixtures()
        response = self.client.get(self.search_url(theme=parent.slug))
        soup = BeautifulSoup(response.content, "html.parser")
        toggle = self._toggle(soup, parent.slug)
        panel = self._panel(soup, parent.slug)
        self.assertEqual(toggle["aria-expanded"], "true")
        self.assertIn("fr-collapse--expanded", panel["class"])

    def test_leaf_has_no_collapse_button(self):
        _parent, child_a, _child_b = self._theme_tree_fixtures()
        response = self.client.get(self.search_url())
        soup = BeautifulSoup(response.content, "html.parser")
        self.assertIsNone(self._toggle(soup, child_a.slug))
        self.assertIsNone(self._panel(soup, child_a.slug))


class FacetedSearchDsfrCheckboxBackportTest(SimpleTestCase):
    """Fail when django-dsfr ships DSFR 1.15+ so the CSS backport can be deleted."""

    def test_upstream_dsfr_does_not_style_indeterminate_checkboxes(self):
        css = Path(dsfr.__file__).resolve().parent / "static/dsfr/dist/component/checkbox/checkbox.min.css"
        self.assertTrue(css.is_file(), f"Missing bundled DSFR checkbox CSS at {css}")
        self.assertNotIn(
            ":indeterminate",
            css.read_text(),
            "django-dsfr now styles :indeterminate checkboxes. "
            "Delete the DSFR 1.15 backport in faceted_search/static/faceted_search/css/faceted_search.css "
            "and this test.",
        )

    def test_backport_sets_background_image_with_dash_svg(self):
        """1.14 only paints `--data-uri-svg` when background-image lists it (see :checked)."""
        css = (Path(__file__).resolve().parents[1] / "static/faceted_search/css/faceted_search.css").read_text()
        start = css.index(":indeterminate")
        end = css.index("end backport")
        block = css[start:end]
        self.assertIn("background-image", block)
        self.assertIn("var(--data-uri-svg)", block)
        self.assertIn("M5 11h14v2H5v-2Z", block)


class FacetedSearchResultsDisplayTest(FacetedSearchTestBase):
    """Test that search result items display metadata (date, themes, collections)."""

    def _result_item(self, title, **params):
        # Search the exact title so pagination cannot hide it among other "Post …" hits.
        params.setdefault("query", title)
        response = self.client.get(self.search_url(**params))
        soup = BeautifulSoup(response.content, "html.parser")
        link = soup.find("a", string=title)
        self.assertIsNotNone(link, f"No search result link for {title!r}")
        return link.find_parent("li")

    def test_search_results_show_publication_date(self):
        result_li = self._result_item(self.post_with_collection.title)
        self.assertIn(date_format(self.post_with_collection.date, "j F Y"), result_li.get_text())

    def test_search_results_show_root_collection_in_detail_not_as_tag(self):
        self.post_with_collection.issue_number = "12"
        self.post_with_collection.save()
        result_li = self._result_item(self.post_with_collection.title)
        detail = result_li.select_one(".fr-card__detail")
        self.assertIsNotNone(detail)
        detail_text = " ".join(detail.get_text().split())
        self.assertIn(f"{self.collection.name} | n° 12", detail_text)
        self.assertEqual(result_li.select(".fr-tag"), [])

    def test_search_results_show_themes_as_tags(self):
        result_li = self._result_item(self.post_with_theme.title)
        theme_tags = [tag.get_text(strip=True) for tag in result_li.select(".fr-tag")]
        self.assertIn(self.theme.name, theme_tags)

    def test_search_results_show_page_type_as_badge(self):
        result_li = self._result_item(self.post_with_page_type_data.title)
        badges = [badge.get_text(strip=True) for badge in result_li.select(".fr-badge")]
        self.assertEqual(badges, [gettext("Data")])

    def test_search_results_omit_page_type_badge_for_other(self):
        result_li = self._result_item(self.post_with_collection.title)
        self.assertEqual(self.post_with_collection.page_type, PublicationPageType.OTHER)
        self.assertEqual(result_li.select(".fr-badge"), [])

    def test_search_results_show_collection_in_detail_and_theme_as_tag(self):
        post = self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Post with collection and theme",
            slug="post-with-collection-and-theme",
            collections=[self.collection],
            themes=[self.theme],
        )
        result_li = self._result_item(post.title)
        self.assertIn(self.collection.name, result_li.select_one(".fr-card__detail").get_text())
        self.assertEqual([tag.get_text(strip=True) for tag in result_li.select(".fr-tag")], [self.theme.name])

    def test_search_results_show_child_collection_when_parent_also_assigned(self):
        parent = CollectionFactory(locale=self.index.locale, name="Parent collection")
        child = CollectionFactory(locale=self.index.locale, name="Child collection", parent=parent)
        post = self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Post parent and child collections",
            slug="post-parent-and-child-collections",
            collections=[parent, child],
        )
        result_li = self._result_item(post.title)
        detail_text = result_li.select_one(".fr-card__detail").get_text()
        self.assertIn(child.name, detail_text)
        self.assertNotIn(parent.name, detail_text)

    def test_search_results_separate_multiple_collections_with_a_bar(self):
        post = self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Post with two collections",
            slug="post-with-two-collections",
            collections=[self.collection, self.other_collection],
        )
        detail_text = " ".join(self._result_item(post.title).select_one(".fr-card__detail").get_text().split())
        self.assertIn(self.collection.name, detail_text)
        self.assertIn(self.other_collection.name, detail_text)
        self.assertTrue(
            f"{self.collection.name} | {self.other_collection.name}" in detail_text
            or f"{self.other_collection.name} | {self.collection.name}" in detail_text
        )
        published = f"{gettext('Published on')} {date_format(post.date, 'j F Y')}"
        self.assertIn(f"{published} | ", detail_text)

    def test_search_results_truncate_themes_when_more_than_four(self):
        extra_themes = [ThemeFactory(locale=self.index.locale) for _ in range(4)]
        post = self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Post with many themes",
            slug="post-with-many-themes",
            themes=[self.theme, self.other_theme] + extra_themes,
        )
        result_li = self._result_item(post.title)
        tags = [tag.get_text(strip=True) for tag in result_li.select(".fr-tag")]
        all_theme_names = {self.theme.name, self.other_theme.name} | {theme.name for theme in extra_themes}
        displayed_themes = [tag for tag in tags if tag in all_theme_names]
        self.assertEqual(len(displayed_themes), 4)
        self.assertIn("+2", tags)

    def test_search_description_is_escaped(self):
        post = self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Post with html description",
            slug="post-with-html-description",
            search_description="<script>alert(1)</script>plain text",
        )
        result_li = self._result_item(post.title)
        self.assertIsNone(result_li.find("script"))
        self.assertIn("<script>alert(1)</script>plain text", result_li.get_text())

    def test_content_page_result_omits_date_collections_and_tags(self):
        page = self.home.add_child(
            instance=ContentPage(
                title="Post content page",
                slug="post-content-page-result",
                body=[("paragraph", RichText("<p>Post content for search.</p>"))],
                search_description="A plain description",
                owner=self.admin,
            )
        )
        page.save_revision().publish()
        result_li = self._result_item(page.title)
        self.assertIsNotNone(result_li.select_one(".fr-card"))
        self.assertIsNone(result_li.select_one(".fr-card__detail"))
        self.assertEqual(result_li.select(".fr-tag"), [])
        self.assertEqual(result_li.select(".fr-badge"), [])
        self.assertEqual(result_li.select_one(".fr-card__desc").get_text(strip=True), "A plain description")
        self.assertIsNone(result_li.select_one(".agr-result-metadata"))

    def test_search_results_show_metadata(self):
        source = StatisticalSourceFactory(locale=self.index.locale, name="SSP")
        year = ReferenceYearFactory(locale=self.index.locale, name="2024")
        level = GeographicLevelFactory(locale=self.index.locale, name="National")
        modality = ModalityFactory(locale=self.index.locale, name="Survey")
        post = self.entry_page_factory(
            parent=self.index,
            owner=self.admin,
            title="Post with metadata taxonomies",
            slug="post-with-metadata-taxonomies",
            statistical_sources=[source],
            reference_years=[year],
            geographic_levels=[level],
            modalities=[modality],
        )
        metadata = self._result_item(post.title).select_one(".agr-result-metadata")
        labeled_values = {
            "Source": source.name,
            "Années de référence": year.name,
            "Niveaux géographiques": level.name,
            "Modalités": modality.name,
        }
        for label, value in labeled_values.items():
            term = metadata.find("span", class_="agr-result-metadata__label", string=f"{label}\u00a0:")
            row = term.parent
            self.assertIn("fr-card__detail", row["class"])
            description = term.find_next_sibling("span", class_="agr-result-metadata__value")
            self.assertEqual(description.get_text(strip=True), value)
            self.assertIsNone(description.find("a"))


class FacetCountsWithRankingTest(WagtailPageTestCase):
    """Facet counts follow ``searchable_pages`` (ContentPages drop out for ``rank_by=date``).

    Uses RequestFactory only — no full page render.
    """

    search_query = "Report"

    @classmethod
    def setUpTestData(cls):
        cls.home = Page.objects.get(slug="home")
        cls.admin = get_user_model().objects.create_superuser("rank-counts", "rank@test.test", "pass")
        cls.index = PublicationIndexPageFactory(parent=cls.home, owner=cls.admin)
        cls.tag = TagFactory(name="Report-only tag", slug="report-only-tag")
        cls.theme = ThemeFactory(locale=cls.index.locale, name="Report theme", slug="report-theme")

        content_page = cls.home.add_child(
            instance=ContentPage(
                title="Report content page",
                body=[("paragraph", RichText("<p>Report content for search.</p>"))],
                slug="report-content-for-counts",
                owner=cls.admin,
            )
        )
        content_page.tags.add(cls.tag)
        content_page.save_revision().publish()

        PublicationPageFactory(
            parent=cls.index,
            owner=cls.admin,
            title="Report publication",
            slug="report-publication-for-counts",
            themes=[cls.theme],
        )

    def _counts(self, **params):
        request = RequestFactory().get("/search/", {"q": self.search_query, **params})
        request.user = AnonymousUser()
        site = Site.objects.get(is_default_site=True)
        form = validated_form_for(request, site)
        return compute_facet_result_counts(
            request,
            site,
            self.search_query,
            get_facet_selection_from_form(form),
            rank_by=form.cleaned_data["rank_by"],
            enabled_facets={**dict.fromkeys(ENABLED_FACETS, False), "tag": True, "theme": True},
        )

    def test_date_ranking_excludes_content_pages_from_tag_counts(self):
        relevance = self._counts()
        self.assertEqual(relevance["tag"].get(self.tag.pk, 0), 1)
        self.assertEqual(relevance["theme"].get(self.theme.pk, 0), 1)

        by_date = self._counts(rank_by="date")
        self.assertEqual(by_date["tag"].get(self.tag.pk, 0), 0)
        self.assertEqual(by_date["theme"].get(self.theme.pk, 0), 1)
