from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils.text import slugify


class Tag(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120)
    description = models.TextField(blank=True, max_length=500)
    posts = models.ManyToManyField("main.Post", related_name="tags", blank=True)

    class Meta:
        ordering = ["name", "id"]
        verbose_name_plural = "tags"
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "slug"], name="tag_owner_slug_unique"
            ),
            models.UniqueConstraint(
                Lower("name"), "owner", name="tag_owner_name_unique"
            ),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:100] or "tag"
            self.slug = base
            suffix = 2
            while (
                type(self)
                .objects.filter(owner_id=self.owner_id, slug=self.slug)
                .exclude(pk=self.pk)
                .exists()
            ):
                self.slug = f"{base}-{suffix}"
                suffix += 1
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("posttags:tag_detail", kwargs={"slug": self.slug})
