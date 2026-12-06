from django import forms

from main.models import Post
from posttags.models import Tag

from .models import Category


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 4, "cols": 60})}
        help_texts = {"description": "Optional. Shown on this category's public page."}

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.instance.owner = owner

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if (
            Category.objects.filter(owner=self.owner, name__iexact=name)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError("You already have a category with this name.")
        return name


class PostCategoryForm(forms.ModelForm):
    categories = forms.ModelMultipleChoiceField(
        queryset=Category.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple(
            attrs={"aria-describedby": "categories-help categories-errors"}
        ),
    )

    tags = forms.ModelMultipleChoiceField(
        queryset=Tag.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple(
            attrs={"aria-describedby": "tags-help tags-errors"}
        ),
    )

    class Meta:
        model = Post
        fields = ["title", "published_at", "body"]

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["categories"].queryset = Category.objects.filter(owner=owner)
        self.fields["tags"].queryset = Tag.objects.filter(owner=owner)
        if self.instance.pk:
            self.initial["tags"] = self.instance.tags.filter(owner=owner)
            self.initial["categories"] = self.instance.categories.filter(owner=owner)


class PostCategoryUpdateForm(PostCategoryForm):
    class Meta(PostCategoryForm.Meta):
        fields = ["title", "slug", "published_at", "body"]
