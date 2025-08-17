from django.contrib import admin

from accounts.models import User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("id", "phone", "invite_code", "referred_by", "is_staff", "is_active")
    list_filter = ("id", "phone")
    search_fields = ("phone", "invite_code")
    ordering = ("id",)
