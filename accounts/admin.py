from django.contrib import admin

from accounts.models import User, LoginCode


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("id", "phone", "invite_code", "referred_by", "is_staff", "is_active")
    list_filter = ("referred_by", "is_active", "is_staff")
    search_fields = ("phone", "invite_code")
    ordering = ("id",)


@admin.register(LoginCode)
class LoginCodeAdmin(admin.ModelAdmin):
    list_display = (
        "id", "phone", "created_at", "expires_at",
        "attempt_count", "is_used"
    )
    list_filter = ("is_used", "created_at", "expires_at")
    search_fields = ("phone",)
    readonly_fields = ("created_at", "code_hash", "attempt_count", "is_used")
    ordering = ("-created_at",)
