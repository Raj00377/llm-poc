
from django.contrib.auth import SESSION_KEY
from django.utils.functional import SimpleLazyObject

from .models import User


def get_primary_user(request):
    user_id = request.session.get("primary_user_id")

    if not user_id:
        from django.contrib.auth.models import AnonymousUser
        return AnonymousUser()

    try:
        return User.objects.get(user_id=user_id, is_active=True)
    except User.DoesNotExist:
        from django.contrib.auth.models import AnonymousUser
        return AnonymousUser()


class PrimaryUserMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.user = SimpleLazyObject(lambda: get_primary_user(request))
        return self.get_response(request)
