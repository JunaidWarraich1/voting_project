from datetime import timedelta

from django import forms
from django.utils import timezone

from polls.models import Poll


class PollForm(forms.Form):
    title = forms.CharField(max_length=200)
    options = forms.CharField(
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 8}),
        help_text="One option per line, 2 to 10 options.",
    )
    type = forms.ChoiceField(choices=Poll.Type.choices)
    voting_mode = forms.ChoiceField(choices=Poll.Mode.choices, label="Who can vote")
    max_picks = forms.IntegerField(
        min_value=1, max_value=10, initial=1, help_text="Only used for 'Pick several'."
    )
    closes_at = forms.DateTimeField(
        label="Closes at (Pakistan time)",
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
    )

    def clean_options(self):
        lines = (line.strip() for line in self.cleaned_data["options"].splitlines())
        texts = [line for line in lines if line]
        if not 2 <= len(texts) <= 10:
            raise forms.ValidationError("Give 2 to 10 options.")
        if any(len(text) > 100 for text in texts):
            raise forms.ValidationError("Each option can have at most 100 characters.")
        if len({text.casefold() for text in texts}) != len(texts):
            raise forms.ValidationError("Two options are the same.")
        return texts

    def clean_closes_at(self):
        value = self.cleaned_data["closes_at"].replace(second=0, microsecond=0)
        # A locked (disabled) field keeps its stored value.
        if not self.fields["closes_at"].disabled:
            now = timezone.now()
            if not now < value <= now + timedelta(days=365):
                raise forms.ValidationError("Choose a time in the future, at most 1 year away.")
        return value

    def clean(self):
        data = super().clean()
        if data.get("type") != Poll.Type.MULTIPLE:
            data["max_picks"] = 1
        elif data.get("max_picks") and data.get("options"):
            if data["max_picks"] > len(data["options"]):
                self.add_error("max_picks", "This is more than the number of options.")
        return data
