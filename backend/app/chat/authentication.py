from django.contrib.auth.backends import BaseBackend
from django.contrib.auth.hashers import check_password

from .models import User

class PrimaryUserBackend(BaseBackend):

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password:
            return None

        user = User.objects.filter(username=username).first()

        if user and user.is_active and check_password(password, user.password):
            return user

        return None

    def get_user(self, user_id):
        try:
            return User.objects.get(user_id=user_id)
        except User.DoesNotExist:
            return None
