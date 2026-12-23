from django import forms

from .models import Booking


class ConsultationDetailsForm(forms.ModelForm):
    meeting_link = forms.URLField(required=False, max_length=200)
    location = forms.CharField(required=False, max_length=200)
    notes = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    class Meta:
        model = Booking
        fields = ("meeting_link", "location", "notes")

    def __init__(self, *args, **kwargs):
        self.booking = kwargs["instance"]
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()

        if self.booking.consultation_type == "Online":
            if not cleaned_data.get("meeting_link"):
                self.add_error("meeting_link", "Please enter the meeting link.")
            cleaned_data["location"] = ""
        elif self.booking.consultation_type == "Face-to-face":
            if not cleaned_data.get("location"):
                self.add_error(
                    "location",
                    "Please enter the consultation location.",
                )
            cleaned_data["meeting_link"] = ""

        return cleaned_data
