"""Print chat IDs from pending /start messages without displaying the bot token."""

import json
import urllib.error
import urllib.request
from pathlib import Path


def read_bot_token():
    env_path = Path(__file__).resolve().parents[1] / "config" / "telegram.env"
    for line in env_path.read_text(encoding="utf-8").splitlines():
        key, separator, value = line.partition("=")
        if separator and key.strip() == "TELEGRAM_BOT_TOKEN":
            return value.strip().strip("\"'")
    return ""


def main():
    token = read_bot_token()
    if not token:
        print("TELEGRAM_BOT_TOKEN est vide dans config/telegram.env")
        return 1
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/getUpdates",
        data=json.dumps({"allowed_updates": ["message"], "limit": 100}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError):
        print("Impossible de lire les messages du bot. Vérifie sa configuration localement.")
        return 1
    if not payload.get("ok"):
        print("Telegram a refusé la requête. Vérifie la configuration locale du bot.")
        return 1
    chats = {}
    for update in payload.get("result", []):
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if chat_id is not None:
            chats[str(chat_id)] = chat.get("type", "conversation")
    if not chats:
        print("Aucun message reçu : envoie /start au bot puis relance ce script.")
        return 0
    print("Identifiants de conversation détectés (copie ceux autorisés dans TELEGRAM_CHAT_IDS) :")
    for chat_id, chat_type in sorted(chats.items()):
        print(f"{chat_id} ({chat_type})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
