"""Parol xeshlash va kirish urinishlarini cheklash (faqat standart kutubxona)."""
import hashlib
import hmac
import os
import threading
import time

_SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)
_PBKDF2_ROUNDS = 240_000


def hash_password(password):
    salt = os.urandom(16)
    try:
        dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, **_SCRYPT)
        return "scrypt$%s$%s" % (salt.hex(), dk.hex())
    except (AttributeError, ValueError):
        # OpenSSL scrypt'siz Python tuzilmalari uchun zaxira
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ROUNDS, 32)
        return "pbkdf2$%s$%s" % (salt.hex(), dk.hex())


def verify_password(password, stored):
    try:
        scheme, salt_hex, dk_hex = stored.split("$")
        salt = bytes.fromhex(salt_hex)
        if scheme == "scrypt":
            dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, **_SCRYPT)
        elif scheme == "pbkdf2":
            dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ROUNDS, 32)
        else:
            return False
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False


# Foydalanuvchi topilmaganda ham bir xil vaqt sarflash uchun
DUMMY_HASH = hash_password("dummy-password-1")


class LoginLimiter:
    """Bir kalit (IP + telefon) uchun 10 daqiqada 8 ta xato urinishga ruxsat."""

    def __init__(self, max_fails=8, window=600):
        self.max_fails = max_fails
        self.window = window
        self._fails = {}
        self._lock = threading.Lock()

    def _prune(self, key, now):
        self._fails[key] = [t for t in self._fails.get(key, []) if now - t < self.window]

    def allowed(self, key):
        now = time.time()
        with self._lock:
            self._prune(key, now)
            return len(self._fails[key]) < self.max_fails

    def fail(self, key):
        now = time.time()
        with self._lock:
            self._prune(key, now)
            self._fails[key].append(now)

    def reset(self, key):
        with self._lock:
            self._fails.pop(key, None)
