from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import LoginCode
from accounts.services import generate_otp, send_sms

User = get_user_model()


class UserModelTest(TestCase):
    """
    Тесты кастомного пользователя проверяют:
    - генерацию и сохранение invite_code;
    - формат инвайт-кода (6 символов из [A-Z0-9]);
    - уникальность инвайт-кода у разных пользователей.
    """

    def test_ensure_invite_code_generation(self):
        user: User = User.objects.create(phone="+79000000000")
        code: str = user.ensure_invite_code(save=True)

        self.assertEqual(user.invite_code, code)
        self.assertRegex(code, r"^[A-Z0-9]{6}$")

        again: str = user.ensure_invite_code(save=True)
        self.assertEqual(code, again)

    def test_ensure_invite_code_unique(self):
        a: User = User.objects.create(phone="+79000000001")
        b: User = User.objects.create(phone="+79000000002")

        a_code: str = a.ensure_invite_code(save=True)
        b_code: str = b.ensure_invite_code(save=True)

        self.assertNotEqual(a_code, b_code)
        self.assertRegex(a_code, r"^[A-Z0-9]{6}$")
        self.assertRegex(b_code, r"^[A-Z0-9]{6}$")


class LoginCodeModelTest(TestCase):
    """
    Тесты модели одноразового кода (OTP) проверяют:
    - успешную верификацию;
    - невозможность повторного использования;
    - отказ при истечении срока действия.
    """

    def test_verify_code_success(self):
        l_code: LoginCode = LoginCode.create_for_phone("+79990000003", "1234", ttl_seconds=60)
        self.assertTrue(l_code.verify_code("1234"))
        self.assertFalse(l_code.verify_code("1234"))

    def test_verify_code_expired(self):
        l_code: LoginCode = LoginCode.create_for_phone("+7999000004", "2345", ttl_seconds=0)
        l_code.expires_at = timezone.now() - timezone.timedelta(seconds=1)
        l_code.save(update_fields=["expires_at"])

        self.assertFalse(l_code.verify_code("2345"))


class SmsServiceTest(TestCase):
    """
    Тестируем сервисные функции:
    - generate_otp;
    - send_sms в режиме симуляции;
    - send_sms в режиме smsaero.
    """

    def test_generate_otp_format(self):
        code = generate_otp()
        assert len(code) == 4 and code.isdigit()

    @override_settings(SMS_PROVIDER="simulated")
    @patch("accounts.services.send_sms_simulated")
    def test_send_sms_simulated(self, mock_sim: Mock):
        mock_sim.return_value = None

        result = send_sms("+79000000005", "hello")

        self.assertTrue(result["ok"])
        self.assertEqual(result["provider"], "simulated")
        mock_sim.assert_called_once()

    @override_settings(SMS_PROVIDER="smsaero", SMSAERO_EMAIL="x@y.z", SMSAERO_API_KEY="key", SMSAERO_SENDER="SMSAero")
    @patch("smsaero.SmsAero")
    def test_send_sms_via_smsaero(self, mock_cls: Mock):
        mock_client = Mock()
        mock_client.send_sms.return_value = {"success": True}

        mock_cls.return_value = mock_client

        result = send_sms("+7 999 000-00-00", "hello")

        self.assertTrue(result["ok"])
        self.assertEqual(result["provider"], "smsaero")
        mock_client.send_sms.assert_called_once_with(79990000000, "hello", sign="SMSAero")


class AuthApiTestCase(APITestCase):
    """
    Проверяем:
    1) /auth/request-code/ — запрашиваем OTP (мокаем отправку SMS);
    2) /auth/verify-code/ — подтверждаем и получаем JWT;
    3) /profile/ — получаем профиль с инвайт-кодом;
    4) /profile/activate-invite-code/ — активируем чужой инвайт.
    """

    def setUp(self):
        self.phone = "+79990000000"
        self.url_request = reverse("accounts:api_request_code")
        self.url_verify = reverse("accounts:api_verify_code")
        self.url_profile = reverse("accounts:profile")
        self.url_activate = reverse("accounts:activate_invite_code")

    @patch("accounts.views.send_sms")
    @patch("accounts.views.generate_otp")
    def test_request_and_verify_flow(self, mock_gen: Mock, mock_send: Mock):
        mock_gen.return_value = "1234"
        mock_send.return_value = {"ok": True, "provider": "simulated"}

        response = self.client.post(self.url_request, {"phone": self.phone}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(LoginCode.objects.filter(phone=self.phone).exists())

        response = self.client.post(self.url_verify, {"phone": self.phone, "code": "1234"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

        access = response.data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.get(self.url_profile)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("invite_code", response.data)

        inviter = User.objects.create(phone="+79990000001")
        inviter.ensure_invite_code()

        response = self.client.patch(self.url_activate, {"code": inviter.invite_code}, format="json")
        self.assertIn(response.status_code, (status.HTTP_200_OK, status.HTTP_400_BAD_REQUEST))


class ActivateInviteCasesTest(APITestCase):
    """
    Проверяем, что:
    - нельзя активировать свой собственный код;
    - нельзя активировать повторно (если уже есть referred_by);
    - нельзя активировать несуществующий код.
    """

    def setUp(self):
        self.url_profile = reverse("accounts:profile")
        self.url_activate = reverse("accounts:activate_invite_code")

        self.me = User.objects.create(phone="+79990000002")
        self.me.ensure_invite_code()
        self.other = User.objects.create(phone="+79990000003")
        self.other.ensure_invite_code()

        access = RefreshToken.for_user(self.me).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

    def test_cannot_activate_own_code(self):
        response = self.client.patch(self.url_activate, {"code": self.me.invite_code}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_activate_twice(self):
        response1 = self.client.patch(self.url_activate, {"code": self.other.invite_code}, format="json")
        self.assertEqual(response1.status_code, status.HTTP_200_OK)

        response2 = self.client.patch(self.url_activate, {"code": self.other.invite_code}, format="json")
        self.assertEqual(response2.status_code, status.HTTP_400_BAD_REQUEST)

    def test_invite_not_found(self):
        response = self.client.patch(self.url_activate, {"code": "ZZZZZZ"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class TokenRefreshTest(APITestCase):
    """
    Отдельно проверяем /token/refresh/.
    """

    def test_refresh_token(self):
        user = User.objects.create(phone="+79998887766")
        user.ensure_invite_code()
        refresh = RefreshToken.for_user(user)

        url_refresh = reverse("accounts:token_refresh")
        response = self.client.post(url_refresh, {"refresh": str(refresh)}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)


class UserManagerTests(TestCase):
    def test_create_user(self):
        user = User.objects.create_user(phone="+79990000001", password="pass")
        self.assertIsNotNone(user.pk)
        self.assertTrue(user.check_password("pass"))

    def test_create_superuser(self):
        su = User.objects.create_superuser(phone="+79990000002", password="adm1n")
        self.assertTrue(su.is_staff)
        self.assertTrue(su.is_superuser)
        self.assertTrue(su.check_password("adm1n"))

    def test_requires_phone(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(phone="", password="x")


PHONE_OK = "+79991234567"


class TemplateViewsTests(TestCase):
    """
    Тестируем HTML-контроллеры, которые рендерят шаблоны или редиректы:
      - /auth/request/,
      - /auth/verify/,
      - /user_profile/.
    """

    @patch("accounts.views.send_sms", return_value={"ok": True, "provider": "simulated"})
    def test_auth_request_get_and_post(self, _):
        response = self.client.get(reverse("accounts:auth_request"))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(reverse("accounts:auth_request"), {"phone": "bad"})
        self.assertEqual(response.status_code, 302)

        response = self.client.post(reverse("accounts:auth_request"), {"phone": PHONE_OK})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(LoginCode.objects.filter(phone=PHONE_OK).exists())

    def test_auth_verify_error_and_success(self):
        LoginCode.create_for_phone(PHONE_OK, "1234", ttl_seconds=60)

        r_bad = self.client.post(reverse("accounts:auth_verify"), {"phone": PHONE_OK, "code": "0000"})
        self.assertEqual(r_bad.status_code, 302)

        r_ok = self.client.post(reverse("accounts:auth_verify"), {"phone": PHONE_OK, "code": "1234"})
        self.assertEqual(r_ok.status_code, 302)
        self.assertIn(reverse("accounts:profile_page"), r_ok["Location"])

    def test_profile_page_flow(self):
        me = User.objects.create(phone="+70030000000")
        me.ensure_invite_code()
        other = User.objects.create(phone="+70040000000")
        other.ensure_invite_code()

        response = self.client.get(reverse("accounts:profile_page"))
        self.assertEqual(response.status_code, 302)

        s = self.client.session
        s["authed_phone"] = me.phone
        s.save()

        response = self.client.get(reverse("accounts:profile_page"))
        self.assertEqual(response.status_code, 200)

        response1 = self.client.post(reverse("accounts:profile_page"), {"code": me.invite_code})
        self.assertEqual(response1.status_code, 302)

        response2 = self.client.post(reverse("accounts:profile_page"), {"code": "ZZZZZZ"})
        self.assertEqual(response2.status_code, 302)

        response3 = self.client.post(reverse("accounts:profile_page"), {"code": other.invite_code})
        self.assertEqual(response3.status_code, 302)
