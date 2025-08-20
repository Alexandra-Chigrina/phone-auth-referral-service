import re

from django.contrib.auth import get_user_model
from rest_framework import serializers

from accounts.models import LoginCode

PHONE_SAMPLE = re.compile(r"^\+\d{10,15}$")

User = get_user_model()


class RequestCodeSerializer(serializers.Serializer):
    """
    Сериалайзер запроса одноразового кода.
    Принимает телефон в международном формате: +79991234567
    """

    phone = serializers.CharField(
        max_length=20,
        help_text="Номер телефона в международном формате, например: +79991234567",
    )

    def validate_phone(self, value):
        phone = value.strip().replace(" ", "")
        if not PHONE_SAMPLE.match(phone):
            raise serializers.ValidationError("Укажите телефон в формате +79991234567")
        return phone


class VerifyCodeSerializer(serializers.Serializer):
    """
    Сериалайзер проверки одноразового кода (OTP).
    Принимает телефон и код, валидирует их.
    """

    phone = serializers.CharField(
        max_length=20,
        help_text="Телефон в международном формате, например: +79991234567",
    )
    code = serializers.CharField(
        max_length=4,
        help_text="4–значный одноразовый код, полученный по SMS",
    )

    def validate(self, attrs):
        phone = attrs["phone"].strip().replace(" ", "")
        code = attrs["code"].strip()

        login_code = LoginCode.objects.filter(phone=phone).order_by("-created_at").first()
        if not login_code:
            raise serializers.ValidationError("Код для этого телефона не запрашивался")

        if not login_code.verify_code(code):
            raise serializers.ValidationError("Неверный или просроченный код")

        attrs["phone"] = phone
        return attrs


class ProfileSerializer(serializers.ModelSerializer):
    """
    Профиль текущего пользователя.
    Возвращает:
      - phone: телефон (логин)
      - invite_code: собственный инвайт-код (генерируется при первом запросе)
      - activated_invite: код пригласившего (если пользователь уже активировал чей-то код)
      - referrals: список телефонов пользователей, которые ввели мой инвайт-код
    """

    activated_invite = serializers.SerializerMethodField()
    referrals = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["phone", "invite_code", "activated_invite", "referrals"]

    def get_activated_invite(self, obj):
        return obj.referred_by.invite_code if obj.referred_by else None

    def get_referrals(self, obj):
        return list(obj.users.values_list("phone", flat=True))


class ActivateInviteCodeSerializer(serializers.Serializer):
    """
    Активирует чужой инвайт-код для текущего пользователя.
    Ограничения:
     - код нельзя вводить повторно (у пользователя уже есть referred_by);
     - нельзя ввести свой собственный код;
     - код должен существовать у другого пользователя.
    """

    code = serializers.CharField(
        max_length=6,
        help_text="6-символьный инвайт-код владельца, которого вы хотите указать как пригласившего",
    )

    def validate_code(self, value):
        return value.strip().upper()

    def validate(self, attrs):
        request = self.context["request"]
        cur_user: User = request.user
        code = attrs["code"]

        if cur_user.referred_by:
            raise serializers.ValidationError("Инвайт-код уже активирован")

        if cur_user.invite_code and cur_user.invite_code == code:
            raise serializers.ValidationError("Нельзя активировать свой собственный инвайт-код")

        try:
            inviter = User.objects.get(invite_code=code)
        except User.DoesNotExist:
            raise serializers.ValidationError("Инвайт-код не найден")

        attrs["referred_by"] = inviter
        return attrs
