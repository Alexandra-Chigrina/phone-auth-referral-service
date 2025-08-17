import random
import string

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from .managers import UserManager

INVITE_ALPHABET = string.ascii_uppercase + string.digits


class User(AbstractUser):
    """
    Кастомная модель пользователя, в которой вместо стандартного поля `username`
    используется поле `phone` как уникальный идентификатор для аутентификации.

    Поддержка реферальной системы:
        * `invite_code` — уникальный 6-символьный код (цифры+буквы).
        * `referred_by` — кто меня пригласил; `related_name="users"` — мои рефералы.
    """

    username = None
    phone = models.CharField(
        max_length=20, unique=True, verbose_name="Телефон", help_text="Укажите номер телефона в международном формате"
    )
    invite_code = models.CharField(max_length=6, unique=True, blank=True, null=True)
    referred_by = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="users",
        verbose_name="Пользователь, предоставивший инвайт-код",
    )
    avatar = models.ImageField(
        upload_to="accounts/avatars", blank=True, null=True, verbose_name="Аватар", help_text="Загрузите аватар"
    )
    date_joined = models.DateTimeField(default=timezone.now)

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        verbose_name = "Пользователь"
        verbose_name_plural = "Пользователи"

    def __str__(self):
        return self.phone

    def ensure_invite_code(self, save=True):
        """
        Гарантирует, что у пользователя есть `invite_code`.
        Если кода нет — генерирует уникальный (6 символов из [A-Z0-9]).
        Возвращает существующий или только что сгенерированный инвайт-код.
        """
        if self.invite_code:
            return self.invite_code
        while True:
            code = "".join(random.choices(INVITE_ALPHABET, k=6))
            if not User.objects.filter(invite_code=code).exists():
                self.invite_code = code
                if save:
                    self.save(update_fields=["invite_code"])
                return code
