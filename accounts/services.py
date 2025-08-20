import random
import time


def generate_otp():
    """Генерирует 4-значный одноразовый пароль"""
    return f"{random.randint(0, 9999):04d}"


def send_sms_simulated(phone, code):
    """Имитирует отправку смс с кодом"""
    time.sleep(1.5)
    print(f"[SMS] to={phone} code={code}")
