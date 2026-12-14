import datetime
import html
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

import requests

TELEGRAM_API_BASE = "https://api.telegram.org"
MAX_MESSAGE_LEN = 4096
MAX_CAPTION_LEN = 1024
FIELD_PACK_TARGET = 10

TR_MONTHS = {
    1: "Ocak",
    2: "Şubat",
    3: "Mart",
    4: "Nisan",
    5: "Mayıs",
    6: "Haziran",
    7: "Temmuz",
    8: "Ağustos",
    9: "Eylül",
    10: "Ekim",
    11: "Kasım",
    12: "Aralık",
}


def is_telegram_configured() -> bool:
    return bool(
        os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        and os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    )


def _is_ci() -> bool:
    return os.environ.get("GITHUB_ACTIONS", "").strip().lower() == "true"


def progress_bar(count: int, target: int = FIELD_PACK_TARGET) -> str:
    """Return a 10-block visual progress bar like `[███░░░░░░░]`."""
    width = max(1, int(target))
    filled = max(0, min(width, int(count)))
    return f"[{'█' * filled}{'░' * (width - filled)}]"


def format_tr_day_month(dt: Optional[datetime.datetime] = None) -> str:
    """Format date as Turkish `<GG Ay>`, e.g. `14 Aralık`."""
    if dt is None:
        dt = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=3)))
    return f"{dt.day} {TR_MONTHS[dt.month]}"


def format_candidate_alert(
    *,
    region: str,
    kind: str,
    size_label: str,
    confidence_pct: int,
    multi_pass_count: int,
    pack_count: int,
    pack_target: int = FIELD_PACK_TARGET,
    candidate_id: str = "",
    cell_code: str = "",
    html_mode: bool = True,
    # Kept as optional unused kwargs for backwards compatibility; never emitted to Telegram.
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    download_hint: Optional[str] = None,
    redact_coords: bool = True,
) -> str:
    """
    Format a natural, human Turkish instant Telegram alert for a strong subsurface candidate.

    Privacy rule (Law No. 2863): Telegram bot messages are not end-to-end encrypted, so raw
    coordinates, Google Maps URLs, and ±2 km download boxes are NEVER sent over Telegram.
    Only the opaque candidate ID, province/region, and score are sent; full details stay
    exclusively inside the private `subsurface-ghost-hunter-data` repository.
    """
    del lat, lon, download_hint, redact_coords
    bar = progress_bar(pack_count, pack_target)
    safe_region = html.escape(region) if html_mode else region
    safe_kind = html.escape(kind) if html_mode else kind
    safe_size = html.escape(size_label) if html_mode else size_label
    safe_id = html.escape(candidate_id) if html_mode else candidate_id
    safe_cell = html.escape(cell_code) if html_mode else cell_code

    id_parts = []
    if safe_id:
        id_parts.append(f"#{safe_id}")
    if safe_cell:
        id_parts.append(safe_cell)
    id_line = f"Kayıt: {' · '.join(id_parts)}\n" if id_parts else ""

    return (
        f"🏛️ {safe_region} tarafında dikkat çeken bir iz çıktı.\n"
        f"{id_line}\n"
        f"{safe_kind} gibi duruyor ({safe_size}, güven %{int(confidence_pct)}). "
        f"{int(multi_pass_count)} farklı yıl/geçişte aynı noktada tekrar etmiş.\n\n"
        f"🔒 Koordinatlar ve GÖKTÜRK-2 / 1968 CORONA indirme kutusu güvenlik gereği "
        f"yalnızca özel repoda (subsurface-ghost-hunter-data) bekliyor.\n\n"
        f"📦 İnceleme paketi: {int(pack_count)} / {int(pack_target)}  {bar}"
    )


def format_weekly_digest(
    *,
    date_label: str,
    new_candidates: Sequence[Dict[str, Any]],
    clear_passes_scanned: int,
    pending_count: int,
    pack_target: int = FIELD_PACK_TARGET,
    html_mode: bool = False,
) -> str:
    """
    Format the Sunday 12:00 TR weekly summary in natural, human Turkish.
    Does not include raw coordinates so it is safe even in summary previews.
    """
    bar = progress_bar(pending_count, pack_target)
    if new_candidates:
        lines = ["Bu hafta gözüme takılanlar:"]
        for item in new_candidates[:8]:
            region = str(item.get("region", "Orta Anadolu"))
            kind = str(item.get("kind", "Olası yeraltı izi"))
            score = int(item.get("confidence_pct", 0))
            if html_mode:
                region = html.escape(region)
                kind = html.escape(kind)
            lines.append(f"• {region} — {kind} (%{score})")
        if len(new_candidates) > 8:
            lines.append(f"• … ve {len(new_candidates) - 8} yeni aday daha")
        body = "\n".join(lines)
        closing = "Müsait olduğunda inceleme paketine göz atabilirsin, güzel bir Pazar olsun."
    else:
        body = "Bu hafta kayda değer yeni bir iz çıkmadı."
        closing = "Yeni geçişler düştükçe bakmaya devam ediyorum, güzel bir Pazar olsun."

    return (
        f"🏛️ Copernicus · Pazar Özeti ({date_label})\n\n"
        f"{body}\n"
        f"Arka planda {int(clear_passes_scanned)} bulutsuz uydu geçişi tarandı.\n\n"
        f"📦 İnceleme paketi: {int(pending_count)} / {int(pack_target)}  {bar}\n\n"
        f"{closing}"
    )


def format_heritage_alert(*, site_hash: str, province: str, score: float) -> str:
    """Coordinate-free (HTML) alert for a measurable change on a known mound."""
    return (
        "🏛️ Miras izleme: bilinen bir höyükte ölçülebilir bir değişim var.\n"
        f"Kayıt: #{html.escape(site_hash)} · {html.escape(province)} · skor |z| {score:.1f}\n\n"
        "Nedeni henüz bilinmiyor, insan incelemesi gerekiyor.\n"
        "🔒 Ayrıntılar özel repoda bekliyor."
    )


def send_telegram_summary(
    text: str,
    parse_mode: str = "Markdown",
    *,
    dry_run: Optional[bool] = None,
) -> bool:
    """
    Send a text message to Telegram. Silently skips if credentials aren't set.
    In dry-run mode, prints the message without making any network calls.
    """
    is_dry = (
        dry_run
        if dry_run is not None
        else os.environ.get("DRY_RUN", "").strip().lower() in {"1", "true", "yes"}
    )
    if is_dry:
        print("[DRY_RUN] Telegram mesaj önizlemesi:")
        print(text[:MAX_MESSAGE_LEN])
        return False

    if not is_telegram_configured():
        return False

    token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    chat_id = os.environ["TELEGRAM_CHAT_ID"].strip()
    url = f"{TELEGRAM_API_BASE}/bot{token}/sendMessage"
    payload: Dict[str, Any] = {
        "chat_id": chat_id,
        "text": text[:MAX_MESSAGE_LEN],
        "disable_web_page_preview": True,
    }
    if parse_mode:
        payload["parse_mode"] = parse_mode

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

    print(f"Warning: Telegram message failed (status={last_status}).")
    return False


def send_telegram_photo(
    caption: str,
    photo_bytes: Optional[bytes] = None,
    photo_path: Optional[str | Path] = None,
    *,
    parse_mode: str = "HTML",
    dry_run: Optional[bool] = None,
    preview_text: Optional[str] = None,
) -> bool:
    """
    Send a candidate PNG cutout with caption via Telegram `sendPhoto`.
    Falls back to `sendMessage` if no image is supplied.
    In dry-run mode, prints the preview (with coordinates redacted when running in CI)
    and never makes network requests.
    """
    is_dry = (
        dry_run
        if dry_run is not None
        else os.environ.get("DRY_RUN", "").strip().lower() in {"1", "true", "yes"}
    )
    if is_dry:
        text_to_show = preview_text if preview_text is not None else caption
        if _is_ci():
            print("[DRY_RUN] Telegram görsel bildirimi atlandı (CI loglarında koordinat gizlendi).")
        else:
            print("[DRY_RUN] Telegram görsel bildirimi önizlemesi:")
            print(text_to_show[:MAX_CAPTION_LEN])
        return False

    if not is_telegram_configured():
        return False

    if photo_bytes is None and photo_path is not None:
        path_obj = Path(photo_path)
        if path_obj.exists():
            photo_bytes = path_obj.read_bytes()

    if not photo_bytes:
        return send_telegram_summary(caption, parse_mode=parse_mode, dry_run=False)

    token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    chat_id = os.environ["TELEGRAM_CHAT_ID"].strip()
    url = f"{TELEGRAM_API_BASE}/bot{token}/sendPhoto"
    data: Dict[str, Any] = {
        "chat_id": chat_id,
        "caption": caption[:MAX_CAPTION_LEN],
    }
    if parse_mode:
        data["parse_mode"] = parse_mode

    last_status: Optional[int] = None
    for attempt in range(1, 4):
        try:
            resp = requests.post(
                url,
                data=data,
                files={"photo": ("candidate.png", photo_bytes, "image/png")},
                timeout=30,
            )
            if resp.ok:
                return True
            last_status = resp.status_code
        except requests.RequestException:
            pass
        if attempt < 3:
            time.sleep(2 * attempt)

    print(f"Warning: Telegram photo failed (status={last_status}).")
    return False
