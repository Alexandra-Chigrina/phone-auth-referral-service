import re

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.shortcuts import redirect, render
from rest_framework import status
from rest_framework.generics import GenericAPIView, RetrieveAPIView, UpdateAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken

from .models import LoginCode
from .serializers import ActivateInviteCodeSerializer, ProfileSerializer, RequestCodeSerializer, VerifyCodeSerializer
from .services import generate_otp, send_sms
from .throttles import PhoneRateThrottle

User = get_user_model()

PHONE_SAMPLE = re.compile(r"^\+\d{10,15}$")


class RequestCodeView(GenericAPIView):
    """
    Валидирует телефон → генерирует 4-значный OTP → сохраняет LoginCode с TTL → имитирует отправку SMS.
    """

    serializer_class = RequestCodeSerializer
    permission_classes = [AllowAny]
    throttle_classes = [PhoneRateThrottle]

    def post(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)

        phone = ser.validated_data["phone"]
        code = generate_otp()

        LoginCode.create_for_phone(phone, code, ttl_seconds=300)

        text = f"Ваш код: {code}. Никому его не сообщайте."
        result = send_sms(phone, text)

        payload = {"detail": "Code sent"}
        if getattr(settings, "DEBUG", False):
            payload["debug_code"] = code
            payload["provider"] = result.get("provider")

        if not result.get("ok", True):
            payload["provider_error"] = result.get("error")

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

        user.ensure_invite_code(save=True)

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

        return Response({"detail": "Invite activated"}, status=status.HTTP_200_OK)

    def post(self, request, *args, **kwargs):
        return self.patch(request, *args, **kwargs)


def home_view(request):
    """
    Домашняя страница демо-интерфейса.
    Просто перенаправляет на форму запроса кода (auth_request).
    """
    return redirect("accounts:auth_request")


def auth_request_view(request):
    """
    Страница: запрос OTP по телефону.
    POST: создаёт LoginCode и «отправляет» SMS.
    """
    if request.method == "POST":
        phone = (request.POST.get("phone") or "").strip().replace(" ", "")

        if not PHONE_SAMPLE.match(phone):
            messages.error(request, "Укажите телефон в формате +79991234567")
            return redirect("accounts:auth_request")

        code = generate_otp()
        LoginCode.create_for_phone(phone, code, ttl_seconds=300)

        text = f"Ваш код: {code}. Никому его не сообщайте."
        result = send_sms(phone, text)

        request.session["pending_phone"] = phone
        if result.get("ok", True):
            messages.success(request, "Код отправлен. Проверьте SMS (или консоль в режиме симуляции).")
        else:
            messages.warning(request, f"Код создан, но SMS не отправлено: {result.get('error')}")
        return redirect("accounts:auth_verify")

    ctx = {
        "phone": request.session.get("pending_phone", ""),
        "debug": settings.DEBUG,
    }
    return render(request, "accounts/auth_request.html", ctx)


def auth_verify_view(request):
    """
    Страница: авторизация по телефону и ОТР.
    POST: создаёт пользователя при первом входе, генерирует invite_code и ведёт в профиль.
    """
    phone_initial = request.session.get("pending_phone", "")

    if request.method == "POST":
        phone = (request.POST.get("phone") or "").strip().replace(" ", "")
        code = (request.POST.get("code") or "").strip()

        login_code = LoginCode.objects.filter(phone=phone, is_used=False).order_by("-created_at").first()

        if not login_code or not login_code.verify_code(code):
            messages.error(request, "Неверный или просроченный код.")
            return redirect("accounts:auth_verify")

        user, created = User.objects.get_or_create(phone=phone)
        user.ensure_invite_code(save=True)

        request.session["authed_phone"] = phone
        messages.success(request, "Успешный вход.")
        return redirect("accounts:profile_page")

    return render(request, "accounts/auth_verify.html", {"phone": phone_initial})


def profile_page(request):
    """
    Страница профиля (для демо).
    Достаёт текущего пользователя из сессии (authed_phone).
    Позволяет активировать чужой инвайт-код простой POST-формой.
    """
    phone = request.session.get("authed_phone")
    if not phone:
        messages.info(request, "Сначала авторизуйтесь по телефону.")
        return redirect("accounts:auth_request")

    user = User.objects.get(phone=phone)
    user.ensure_invite_code(save=True)

    if request.method == "POST":
        code = (request.POST.get("code") or "").strip().upper()
        if user.referred_by:
            messages.error(request, "Инвайт-код уже активирован.")
            return redirect("accounts:profile_page")
        if user.invite_code == code:
            messages.error(request, "Нельзя активировать свой код.")
            return redirect("accounts:profile_page")
        try:
            inviter = User.objects.get(invite_code=code)
        except User.DoesNotExist:
            messages.error(request, "Инвайт-код не найден.")
            return redirect("accounts:profile_page")
        user.referred_by = inviter
        user.save(update_fields=["referred_by"])
        messages.success(request, "Инвайт активирован.")
        return redirect("accounts:profile_page")

    referrals = list(user.users.values_list("phone", flat=True))
    ctx = {
        "me": user,
        "activated_invite": user.referred_by.invite_code if user.referred_by else None,
        "referrals": referrals,
    }
    return render(request, "accounts/user_profile.html", ctx)
