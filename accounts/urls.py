from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from accounts.apps import AccountsConfig
from accounts.views import (
    ActivateInviteCodeView,
    ProfileView,
    RequestCodeView,
    VerifyCodeView,
    auth_request_view,
    auth_verify_view,
    home_view,
    profile_page,
)

app_name = AccountsConfig.name

urlpatterns = [
    path("auth/request-code/", RequestCodeView.as_view(), name="api_request_code"),
    path("auth/verify-code/", VerifyCodeView.as_view(), name="api_verify_code"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("profile/", ProfileView.as_view(), name="profile"),
    path("profile/activate-invite-code/", ActivateInviteCodeView.as_view(), name="activate_invite_code"),
    path("", home_view, name="home"),
    path("auth/request/", auth_request_view, name="auth_request"),
    path("auth/verify/", auth_verify_view, name="auth_verify"),
    path("user_profile/", profile_page, name="profile_page"),
]
