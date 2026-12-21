"""Windows per-user encryption. No plaintext fallback, even in development."""

import json
import os

from .transport import Access


class Vault:
    def __init__(self, path):
        self.path = path

    def read(self):
        if not self.path.exists():
            return {}
        try:
            import win32crypt

            return json.loads(
                win32crypt.CryptUnprotectData(self.path.read_bytes(), None, None, None, 1)[1]
            )
        except Exception:
            raise Access(
                "Не удалось открыть ключи Windows DPAPI. Проверьте пользователя Windows"
            ) from None

    def write(self, data):
        try:
            import win32crypt

            blob = win32crypt.CryptProtectData(
                json.dumps(data).encode(), "HH Hunter", None, None, None, 1
            )
            tmp = self.path.with_suffix(".tmp")
            tmp.write_bytes(blob)
            os.replace(tmp, self.path)
        except Exception:
            raise Access("Windows DPAPI недоступен. Авторизация не сохранена") from None

    def clear(self):
        self.path.unlink(missing_ok=True)
        self.path.with_suffix(".tmp").unlink(missing_ok=True)
