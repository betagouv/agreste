from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import models
from django.db.models import BooleanField, QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext_lazy as _
from modelcluster.fields import ParentalKey, ParentalManyToManyField
from wagtail.admin.panels import FieldPanel, MultiFieldPanel
from wagtail.api import APIField
from wagtail.contrib.routable_page.models import path
from wagtail.fields import StreamField
from wagtail.models import Orderable
from wagtail.search import index

from publications.blocks.nomenclature import NomenclatureStreamBlock
from publications.forms import PublicationPageCopyForm
from publications.taxonomy import (
    AbstractTaxonomy,
    get_taxonomies_for_index,
    list_taxonomies_for_index,
)
from sites_conformes.blog.models import BlogEntryPage, BlogIndexPage, Person
from sites_conformes.core.models import Tag
from sites_conformes.core.services.url_params import get_param_int, get_param_year


class Collection(AbstractTaxonomy):
    class Meta(AbstractTaxonomy.Meta):
        verbose_name = _("Collection")
        verbose_name_plural = _("Collections")


class Theme(AbstractTaxonomy):
    class Meta(AbstractTaxonomy.Meta):
        verbose_name = _("Theme")
        verbose_name_plural = _("Themes")


class StatisticalSource(AbstractTaxonomy):
    class Meta(AbstractTaxonomy.Meta):
        verbose_name = _("Statistical source")
        verbose_name_plural = _("Statistical sources")


class ReferenceYear(AbstractTaxonomy):
    class Meta(AbstractTaxonomy.Meta):
        verbose_name = _("Reference year")
        verbose_name_plural = _("Reference years")


class GeographicLevel(AbstractTaxonomy):
    class Meta(AbstractTaxonomy.Meta):
        verbose_name = _("Geographic level")
        verbose_name_plural = _("Geographic levels")


class Modality(AbstractTaxonomy):
    class Meta(AbstractTaxonomy.Meta):
        verbose_name = _("Modality")
        verbose_name_plural = _("Modalities")


class CollectionPublication(Orderable):
    """Through table linking collections to publication pages."""

    collection = models.ForeignKey(
        Collection, related_name="+", verbose_name=_("Collection"), on_delete=models.CASCADE
    )
    page = ParentalKey("PublicationPage", related_name="entry_collections")  # type: ignore
    panels = [FieldPanel("collection")]

    def __str__(self):
        return str(self.collection)


class ThemePublication(Orderable):
    """Through table linking themes to publication pages."""

    theme = models.ForeignKey(Theme, related_name="+", verbose_name=_("Theme"), on_delete=models.CASCADE)
    page = ParentalKey("PublicationPage", related_name="entry_themes")  # type: ignore
    panels = [FieldPanel("theme")]

    def __str__(self):
        return str(self.theme)


class StatisticalSourcePublication(Orderable):
    """Through table linking statistical sources to publication pages."""

    statistical_source = models.ForeignKey(
        StatisticalSource,
        related_name="+",
        verbose_name=_("Statistical source"),
        on_delete=models.CASCADE,
    )
    page = ParentalKey("PublicationPage", related_name="entry_statistical_sources")  # type: ignore
    panels = [FieldPanel("statistical_source")]

    def __str__(self):
        return str(self.statistical_source)


class ReferenceYearPublication(Orderable):
    """Through table linking reference years to publication pages."""

    reference_year = models.ForeignKey(
        ReferenceYear, related_name="+", verbose_name=_("Reference year"), on_delete=models.CASCADE
    )
    page = ParentalKey("PublicationPage", related_name="entry_reference_years")  # type: ignore
    panels = [FieldPanel("reference_year")]

    def __str__(self):
        return str(self.reference_year)


class GeographicLevelPublication(Orderable):
    """Through table linking geographic levels to publication pages."""

    geographic_level = models.ForeignKey(
        GeographicLevel, related_name="+", verbose_name=_("Geographic level"), on_delete=models.CASCADE
    )
    page = ParentalKey("PublicationPage", related_name="entry_geographic_levels")  # type: ignore
    panels = [FieldPanel("geographic_level")]

    def __str__(self):
        return str(self.geographic_level)


class ModalityPublication(Orderable):
    """Through table linking modalities to publication pages."""

    modality = models.ForeignKey(Modality, related_name="+", verbose_name=_("Modality"), on_delete=models.CASCADE)
    page = ParentalKey("PublicationPage", related_name="entry_modalities")  # type: ignore
    panels = [FieldPanel("modality")]

    def __str__(self):
        return str(self.modality)


class PublicationPageType(models.TextChoices):
    PUBLICATION = "publication", _("Publication")
    DATA = "data", _("Data")
    SOURCE = "source", _("Source")
    OTHER = "other", _("Other")


class PublicationPage(BlogEntryPage):
    disaron_id = models.CharField(
        _("Disaron identifier (former Agreste)"),
        max_length=255,
        unique=True,
        help_text=_("Unique publication identifier. Shown at the bottom of the page."),
    )
    issue_number = models.CharField(
        _("Issue number"),
        max_length=64,
        blank=True,
        default="",
    )
    page_type = models.CharField(
        _("Type of page"),
        max_length=255,
        choices=PublicationPageType.choices,
        default=PublicationPageType.OTHER,
    )
    collections = ParentalManyToManyField(
        "Collection",
        through="CollectionPublication",
        blank=True,
        verbose_name=_("Collections"),
    )
    themes = ParentalManyToManyField(
        "Theme",
        through="ThemePublication",
        blank=True,
        verbose_name=_("Themes"),
    )
    statistical_sources = ParentalManyToManyField(
        "StatisticalSource",
        through="StatisticalSourcePublication",
        blank=True,
        verbose_name=_("Statistical sources"),
    )
    reference_years = ParentalManyToManyField(
        "ReferenceYear",
        through="ReferenceYearPublication",
        blank=True,
        verbose_name=_("Reference years"),
    )
    geographic_levels = ParentalManyToManyField(
        "GeographicLevel",
        through="GeographicLevelPublication",
        blank=True,
        verbose_name=_("Geographic levels"),
    )
    modalities = ParentalManyToManyField(
        "Modality",
        through="ModalityPublication",
        blank=True,
        verbose_name=_("Modalities"),
    )
    nomenclatures = StreamField(
        NomenclatureStreamBlock,
        blank=True,
        default=list,
        use_json_field=True,
        verbose_name=_("Nomenclatures"),
    )

    parent_page_types = ["publications.PublicationIndexPage"]
    subpage_types = []
    template = "publications/publication_page.html"
    # Keep the parent exclusions. disaron_id is unique, so a copy must not reuse it.
    # Wagtail then writes the saved value into every copied revision, as it does for id.
    exclude_fields_in_copy = BlogEntryPage.exclude_fields_in_copy + ["disaron_id"]
    copy_form_class = PublicationPageCopyForm

    content_panels = [
        FieldPanel("page_type"),
        *BlogEntryPage.content_panels,
        FieldPanel("disaron_id"),
        FieldPanel("issue_number"),
    ]
    search_fields = BlogEntryPage.search_fields + [
        index.SearchField("disaron_id"),
        # The search in admin pages uses AutocompleteField, not SearchField.
        index.AutocompleteField("disaron_id"),
        # Sorting in the admin pages requires a FilterField.
        index.FilterField("disaron_id"),
    ]

    settings_panels = BlogEntryPage.settings_panels[:]
    _tags_panel_index = next(
        i for i, panel in enumerate(settings_panels) if getattr(panel, "heading", None) == _("Tags and Categories")
    )
    settings_panels[_tags_panel_index] = MultiFieldPanel(
        [
            FieldPanel("collections"),
            FieldPanel("themes"),
            FieldPanel("statistical_sources"),
            FieldPanel("reference_years"),
            FieldPanel("geographic_levels"),
            FieldPanel("modalities"),
            FieldPanel("tags"),
        ],
        heading=_("Metadata"),
    )
    settings_panels.append(FieldPanel("nomenclatures"))

    api_fields = [
        # Exclude blog_categories from the API fields
        field
        for field in BlogEntryPage.api_fields
        if field.name not in ("blog_categories",)
    ] + [
        APIField("collections"),
        APIField("themes"),
        APIField("statistical_sources"),
        APIField("reference_years"),
        APIField("geographic_levels"),
        APIField("modalities"),
        APIField("disaron_id"),
        APIField("issue_number"),
        APIField("page_type"),
    ]

    def clean(self):
        if isinstance(self.disaron_id, str):
            self.disaron_id = self.disaron_id.strip()
        if isinstance(self.issue_number, str):
            self.issue_number = self.issue_number.strip()
        if not self.disaron_id:
            raise ValidationError({"disaron_id": _("This field cannot be blank.")})
        super().clean()

    class Meta:
        verbose_name = _("Publication page")


class PublicationIndexPage(BlogIndexPage):
    filter_by_collection = models.BooleanField(_("Filter by collection"), default=True)
    filter_by_theme = models.BooleanField(_("Filter by theme"), default=True)

    settings_panels = BlogIndexPage.settings_panels[:]
    _filters_panel_index = next(
        i for i, panel in enumerate(settings_panels) if getattr(panel, "heading", None) == _("Show filters")
    )
    settings_panels[_filters_panel_index] = MultiFieldPanel(
        [
            FieldPanel("filter_by_collection"),
            FieldPanel("filter_by_theme"),
            FieldPanel("filter_by_tag"),
            FieldPanel("filter_by_author"),
            FieldPanel("filter_by_source"),
        ],
        heading=_("Show filters"),
    )

    subpage_types = ["publications.PublicationPage"]
    template = "publications/publication_index_page.html"

    class Meta:
        verbose_name = _("Publication index")

    @property
    def posts(self):
        posts = PublicationPage.objects.descendant_of(self).live().defer("nomenclatures")
        posts = (
            posts.order_by("-date")
            .select_related("owner")
            .prefetch_related("tags", "collections", "themes", "date__year")
        )
        return posts

    def get_context(self, request, *args, **kwargs):
        context = super(BlogIndexPage, self).get_context(request, *args, **kwargs)
        posts = self.posts

        extra_breadcrumbs = None
        extra_title = ""

        tag = None
        collection = None
        theme = None
        source = None
        author = None

        tag_slug = request.GET.get("tag")
        if tag_slug:
            tag = get_object_or_404(Tag, slug=tag_slug)
            posts = posts.filter(tags=tag)
            extra_breadcrumbs = {
                "links": [
                    {"url": self.get_url(), "title": self.title},
                    {
                        "url": f"{self.get_url()}{self.reverse_subpage('tags_list')}",
                        "title": _("Tags"),
                    },
                ],
                "current": tag,
            }
            extra_title = _("Posts tagged with %(tag)s") % {"tag": tag}

        collection_slug = request.GET.get("collection")
        if collection_slug:
            collection = get_object_or_404(Collection, slug=collection_slug, locale=self.locale)
            posts = posts.filter(collections=collection)
            extra_breadcrumbs = {
                "links": [
                    {"url": self.get_url(), "title": self.title},
                    {
                        "url": f"{self.get_url()}{self.reverse_subpage('collections_list')}",
                        "title": _("Collections"),
                    },
                ],
                "current": collection.name,
            }
            extra_title = _("Posts in collection %(collection)s") % {"collection": collection.name}

        theme_slug = request.GET.get("theme")
        if theme_slug:
            theme = get_object_or_404(Theme, slug=theme_slug, locale=self.locale)
            posts = posts.filter(themes=theme)
            extra_breadcrumbs = {
                "links": [
                    {"url": self.get_url(), "title": self.title},
                    {
                        "url": f"{self.get_url()}{self.reverse_subpage('themes_list')}",
                        "title": _("Themes"),
                    },
                ],
                "current": theme.name,
            }
            extra_title = _("Posts in theme %(theme)s") % {"theme": theme.name}

        source_slug = request.GET.get("source")
        if source_slug:
            from sites_conformes.blog.models import Organization

            source = get_object_or_404(Organization, slug=source_slug)
            posts = posts.filter(authors__organization=source)
            extra_breadcrumbs = {
                "links": [
                    {"url": self.get_url(), "title": self.title},
                ],
                "current": _("Posts written by") + f" {source.name}",
            }
            extra_title = _("Posts written by") + f" {source.name}"

        author = get_param_int(request, "author")
        if author:
            author = get_object_or_404(Person, id=author)
            extra_breadcrumbs = {
                "links": [
                    {"url": self.get_url(), "title": self.title},
                ],
                "current": _("Posts written by") + f" {author.name}",
            }
            posts = posts.filter(authors=author)
            extra_title = _("Posts written by") + f" {author.name}"

        year = get_param_year(request)
        if year:
            posts = posts.filter(date__year=year)
            extra_title = _("Posts published in %(year)s") % {"year": year}

        page_number = request.GET.get("page")
        paginator = Paginator(posts, self.posts_per_page)
        posts = paginator.get_page(page_number)

        context["posts"] = posts
        context["current_collection"] = collection
        context["current_theme"] = theme
        context["current_tag"] = tag
        context["current_source"] = source
        context["current_author"] = author
        context["year"] = year
        context["paginator"] = paginator
        context["extra_title"] = extra_title

        context["collections"] = self.get_collections()
        context["themes"] = self.get_themes()
        context["authors"] = self.get_authors()
        context["sources"] = self.get_sources()
        context["tags"] = self.get_tags()

        if extra_breadcrumbs:
            context["extra_breadcrumbs"] = extra_breadcrumbs

        return context

    def get_collections(self) -> QuerySet:
        return get_taxonomies_for_index(self, Collection, "collections")

    def get_themes(self) -> QuerySet:
        return get_taxonomies_for_index(self, Theme, "themes")

    def list_collections(self) -> list:
        return list_taxonomies_for_index(
            self, prefix="coll", slug_path="collections__slug", name_path="collections__name"
        )

    def list_themes(self) -> list:
        return list_taxonomies_for_index(self, prefix="theme", slug_path="themes__slug", name_path="themes__name")

    @property
    def show_filters(self) -> bool | BooleanField:
        return (
            self.filter_by_collection
            or self.filter_by_theme
            or self.filter_by_tag
            or self.filter_by_author
            or self.filter_by_source
        )

    def feed_posts(self, feed, request):
        posts = self.posts

        collection = request.GET.get("collection")
        if collection:
            collection = get_object_or_404(Collection, slug=collection, locale=self.locale)
            posts = posts.filter(collections=collection)

        theme = request.GET.get("theme")
        if theme:
            theme = get_object_or_404(Theme, slug=theme, locale=self.locale)
            posts = posts.filter(themes=theme)

        limit = get_param_int(
            request, "limit", default=self.feed_posts_limit, min_value=1, max_value=self.feed_posts_limit
        )

        for post in posts[:limit]:
            feed.add_item(
                post.title,
                post.full_url,
                pubdate=post.date,
                description=post.search_description,
            )

        return feed

    @path("collections/", name="collections_list")
    def collections_list(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        extra_title = _("Collections")
        collections = self.list_collections()

        extra_breadcrumbs = {
            "links": [
                {"url": self.get_url(), "title": self.title},
            ],
            "current": _("Collections"),
        }

        return self.render(
            request,
            context_overrides={
                "collections": collections,
                "page": self,
                "extra_title": extra_title,
                "extra_breadcrumbs": extra_breadcrumbs,
            },
            template="publications/collections_list_page.html",
        )

    @path("themes/", name="themes_list")
    def themes_list(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        extra_title = _("Themes")
        themes = self.list_themes()

        extra_breadcrumbs = {
            "links": [
                {"url": self.get_url(), "title": self.title},
            ],
            "current": _("Themes"),
        }

        return self.render(
            request,
            context_overrides={
                "themes": themes,
                "page": self,
                "extra_title": extra_title,
                "extra_breadcrumbs": extra_breadcrumbs,
            },
            template="publications/themes_list_page.html",
        )
