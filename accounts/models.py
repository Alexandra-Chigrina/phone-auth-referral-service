import random
import string

from django.contrib.auth.hashers import check_password, make_password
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


class LoginCode(models.Model):
    """
    Модель для хранения одноразовых кодов (OTP) для авторизации по телефону.

    Хранит:
    - номер телефона,
    - хэш кода (чтобы не хранить код в открытом виде),
    - время создания и истечения,
    - количество попыток проверки,
    - статус (использован или нет).
    """

    phone = models.CharField(
        max_length=20, verbose_name="Телефон", help_text="Номер телефона, для которого создан код авторизации"
    )
    code_hash = models.CharField(
        max_length=128,
        verbose_name="Хэш кода",
        help_text="Хэшированное значение 4-значного кода (код хранится в зашифрованном виде)",
    )
    created_at = models.DateTimeField(
        auto_now_add=True, verbose_name="Дата создания", help_text="Время, когда код был создан"
    )
    expires_at = models.DateTimeField(
        verbose_name="Срок действия", help_text="Момент времени, после которого код считается просроченным"
    )
    attempt_count = models.PositiveIntegerField(
        default=0, verbose_name="Количество попыток", help_text="Сколько раз пользователь пытался ввести этот код"
    )
    is_used = models.BooleanField(
        default=False, verbose_name="Использован", help_text="Флаг: True, если код был успешно применён"
    )

    class Meta:
        verbose_name = "Код авторизации"
        verbose_name_plural = "Коды авторизации"

    @classmethod
    def create_for_phone(cls, phone, code, ttl_seconds=300):
        """
        Метод для создания нового кода авторизации.
        Принимает номер телефона, одноразовый 4-значный код, который будет захэширован, время жизни кода в секундах.
        Возвращает сохраненный объект кода
        """
        obj = cls(
            phone=phone,
            code_hash=make_password(code),
            expires_at=timezone.now() + timezone.timedelta(seconds=ttl_seconds),
        )
        obj.save()
        return obj

    def verify_code(self, code):
        """
        Проверяет корректность введённого кода.
        :param code: Введённый пользователем код (обычно 4 цифры).
        :return: True — если код совпадает и ещё действителен;
                 False — если код неверный, просрочен или уже использован.
        """
        if self.is_used or timezone.now() > self.expires_at:
            return False

        ok = check_password(code, self.code_hash)
        self.attempt_count += 1
        if ok:
            self.is_used = True
        self.save(update_fields=["attempt_count", "is_used"])
        return ok
