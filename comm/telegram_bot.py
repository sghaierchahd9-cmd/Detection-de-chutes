"""Small Telegram Bot API client used by P6 notifications."""

import json
import os
import re
import urllib.error
import urllib.request


class TelegramAPIError(RuntimeError):
    """Safe API error that never includes the token-bearing request URL."""


class TelegramBot:
    def __init__(self):
        self.token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        configured = os.getenv("TELEGRAM_CHAT_IDS", "")
        self.chat_ids = sorted({
            item.strip() for item in configured.split(",")
            if re.fullmatch(r"-?[0-9]{1,20}", item.strip())
        })

    @property
    def enabled(self):
        return bool(self.token and self.chat_ids)

    def _call(self, method, payload, timeout=15):
        if not self.token:
            raise TelegramAPIError("Bot Telegram non configuré")
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{self.token}/{method}",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise TelegramAPIError(f"HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise TelegramAPIError("service Telegram momentanément inaccessible") from None
        except (ValueError, UnicodeError):
            raise TelegramAPIError("réponse Telegram illisible") from None
        if not isinstance(result, dict) or not result.get("ok"):
            code = result.get("error_code", "inconnu") if isinstance(result, dict) else "inconnu"
            raise TelegramAPIError(f"réponse API refusée ({code})")
        return result.get("result")

    def send_fall_alert(self, chat_id, room, detected_at, code):
        return self._call("sendMessage", {
            "chat_id": chat_id,
            "text": (
                f"⚠️ Chute confirmée — {room}\n"
                f"Détection : {detected_at}\n"
                "Si cette alerte est fausse, utilisez le bouton ci-dessous."
            ),
            "reply_markup": {
                "inline_keyboard": [[{
                    "text": "Fausse alerte",
                    "callback_data": f"FALSE:{code}",
                }]],
            },
        })

    def get_updates(self, offset=None, timeout_seconds=25):
        payload = {
            "timeout": timeout_seconds,
            "allowed_updates": ["callback_query"],
        }
        if offset is not None:
            payload["offset"] = offset
        result = self._call("getUpdates", payload, timeout=timeout_seconds + 10)
        return result if isinstance(result, list) else []

    def answer_callback(self, callback_id, text):
        return self._call("answerCallbackQuery", {
            "callback_query_id": callback_id,
            "text": text,
        })
