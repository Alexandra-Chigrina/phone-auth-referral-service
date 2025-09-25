from django.core.management import BaseCommand

from accounts.models import User


class Command(BaseCommand):
    def handle(self, *args, **options):
        user = User.objects.create(phone="+79118761026")
        user.is_staff = True
        user.is_active = True
        user.is_superuser = True
        user.set_password("Zxcv1234")
        user.save()
