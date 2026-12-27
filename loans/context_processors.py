from django.conf import settings


def lender(request):
    return {'LENDER_NAME': settings.LENDER_NAME}
