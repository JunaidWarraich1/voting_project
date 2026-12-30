from django import template
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def percent_bar(percent):
    value = max(0, min(100, int(percent)))
    return format_html('<progress max="100" value="{}">{}%</progress> {}%', value, value, value)
