from rest_framework.throttling import SimpleRateThrottle


class PhoneRateThrottle(SimpleRateThrottle):
    """
    Лимитируем частоту по значению телефонного номера из тела запроса.
    Если телефона нет — по IP.
    """

    scope = "otp"

    def get_cache_key(self, request, view):
        # Use the client's phone or IP address as the unique identifier
        phone = getattr(request, "data", {}).get("phone")
        ident = phone or self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}
