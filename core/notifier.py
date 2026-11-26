import os
import time
from typing import Optional

import requests

TELEGRAM_API_BASE = "https://api.telegram.org"
MAX_MESSAGE_LEN = 4096


def is_telegram_configured() -> bool:
    return bool(
        os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        and os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    )


def send_telegram_summary(text: str, parse_mode: str = "Markdown") -> bool:
    """
    Send an optional Telegram ping after a nightly run.
    Silently skips if Telegram credentials aren't set.
    """
    if not is_telegram_configured():
        return False

    if os.environ.get("DRY_RUN", "").strip().lower() in {"1", "true", "yes"}:
        print(f"[DRY_RUN] Skipped Telegram summary ({len(text)} chars).")
        return False

    token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    chat_id = os.environ["TELEGRAM_CHAT_ID"].strip()
    url = f"{TELEGRAM_API_BASE}/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text[:MAX_MESSAGE_LEN],
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }

    last_status: Optional[int] = None
    for attempt in range(1, 4):
        try:
            resp = requests.post(url, data=payload, timeout=25)
            if resp.ok:
                return True
            last_status = resp.status_code
        except requests.RequestException:
            pass
        if attempt < 3:
            time.sleep(2 * attempt)

    print(f"Warning: Telegram summary failed (status={last_status}).")
    return False
