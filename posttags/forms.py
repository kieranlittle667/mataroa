from django import forms

from .models import Tag


class TagForm(forms.ModelForm):
    class Meta:
        model = Tag
        fields = ["name", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 4, "cols": 60})}
        help_texts = {"description": "Optional. Shown on this tag's public page."}

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.instance.owner = owner

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if (
            Tag.objects.filter(owner=self.owner, name__iexact=name)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError("You already have a tag with this name.")
        return name
