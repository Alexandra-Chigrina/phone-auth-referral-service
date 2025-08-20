from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.generics import GenericAPIView, RetrieveAPIView, UpdateAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken

from .models import LoginCode
from .serializers import ActivateInviteCodeSerializer, ProfileSerializer, RequestCodeSerializer, VerifyCodeSerializer
from .services import generate_otp, send_sms_simulated

User = get_user_model()


class RequestCodeView(GenericAPIView):
    """
    Валидирует телефон → генерирует 4-значный OTP → сохраняет LoginCode с TTL → имитирует отправку SMS.
    """

    serializer_class = RequestCodeSerializer
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)

        phone = ser.validated_data["phone"]
        code = generate_otp()

        LoginCode.create_for_phone(phone, code, ttl_seconds=300)

        send_sms_simulated(phone, code)

        payload = {"detail": "Code sent (simulated)"}
        if getattr(settings, "DEBUG", False):
            payload["debug_code"] = code

        return Response(payload, status=status.HTTP_201_CREATED)


class VerifyCodeView(GenericAPIView):
    """
    Проверяет OTP код. Если успешный:
    - создаёт пользователя при первом входе,
    - возвращает JWT-токены (refresh + access).
    """

    serializer_class = VerifyCodeSerializer
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        phone = serializer.validated_data["phone"]

        user, created = User.objects.get_or_create(phone=phone)

        refresh = RefreshToken.for_user(user)

        return Response(
            {
                "refresh": str(refresh),
                "access": str(refresh.access_token),
                "is_new": created,
            },
            status=status.HTTP_200_OK,
        )


class ProfileView(RetrieveAPIView):
    """
    Профиль текущего пользователя (по JWT). Если своего инвайт-кода ещё нет,
    будет сгенерирован и сохранён в БД.
    """

    permission_classes = [IsAuthenticated]
    serializer_class = ProfileSerializer

    def get_object(self):
        user: User = self.request.user
        user.ensure_invite_code(save=True)
        return user


class ActivateInviteCodeView(UpdateAPIView):
    """
    Привязывает к текущему пользователю пригласившего по введённому инвайт-коду.
    """

    serializer_class = ActivateInviteCodeSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user

    def patch(self, request, *args, **kwargs):
        cur_user = self.get_object()
        serializer = self.get_serializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)

        if cur_user.referred_by:
            return Response({"detail": "Invite already activated"}, status=400)

        cur_user.referred_by = serializer.validated_data["referred_by"]
        cur_user.save(update_fields=["referred_by"])

        return Response({"detail": "Invite activated"})

    def post(self, request, *args, **kwargs):
        return self.patch(request, *args, **kwargs)
