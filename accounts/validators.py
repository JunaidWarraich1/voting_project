from django.core.exceptions import ValidationError


class MaximumLengthValidator:
    max_length = 128

    def validate(self, password, user=None):
        if len(password) > self.max_length:
            raise ValidationError(f"Use at most {self.max_length} characters.")

    def get_help_text(self):
        return f"At most {self.max_length} characters."
