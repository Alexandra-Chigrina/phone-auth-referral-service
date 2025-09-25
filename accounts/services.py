import random
import re
import time

from django.conf import settings


def generate_otp():
    """Генерирует 4-значный одноразовый пароль"""
    return f"{random.randint(0, 9999):04d}"


def send_sms_simulated(phone, code):
    """Имитирует отправку смс с кодом"""
    time.sleep(1.5)
    print(f"[SMS] to={phone} code={code}", flush=True)


def normalize_phone_for_smsaero(phone: str) -> int:
    digits = re.sub(r"\D", "", phone or "")
    if not digits:
        raise ValueError("Empty phone")
    return int(digits)


def send_sms_via_smsaero(phone, text):
    """
    Отправка через SMS Aero..
    """
    from smsaero import SmsAero

    number = normalize_phone_for_smsaero(phone)
    client = SmsAero(settings.SMSAERO_EMAIL, settings.SMSAERO_API_KEY)
    resp = client.send_sms(number, text, sign=getattr(settings, "SMSAERO_SENDER", "SMSAero"))
    return {"ok": True, "provider": "smsaero", "response": resp}


def send_sms(phone, text):
    """
    Единая точка отправки SMS. Выбирает провайдера по settings.SMS_PROVIDER.
    """
    provider = getattr(settings, "SMS_PROVIDER", "simulated").lower()

    if provider == "smsaero":
        try:
            return send_sms_via_smsaero(phone, text)
        except Exception as e:
            return {"ok": False, "provider": "smsaero", "error": str(e)}

    send_sms_simulated(phone, text)
    return {"ok": True, "provider": "simulated"}
