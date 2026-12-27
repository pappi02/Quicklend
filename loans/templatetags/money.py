from django import template
from django.contrib.humanize.templatetags.humanize import intcomma

register = template.Library()


@register.filter
def ksh(value):
    """1234.50 becomes 'KSh 1,234.50'; whole amounts drop the cents."""
    value = value or 0
    return f'KSh {intcomma(int(value) if value == int(value) else f"{value:.2f}")}'
