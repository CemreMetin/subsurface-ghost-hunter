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

    loc_suffix = f" ({safe_cell})" if safe_cell else ""
    if html_mode:
        header = f"🛰️ <b>YENİ RADAR İZİ · {safe_region}{loc_suffix}</b>"
        morph = f"📐 <b>Morfoloji:</b> {safe_kind} · {safe_size}"
        pers = f"🧪 <b>Süreklilik:</b> {int(multi_pass_count)} farklı yıl/geçiş · Güven <b>%{int(confidence_pct)}</b>"
        id_line = f"🆔 <b>Kayıt:</b> <code>#{safe_id}</code>\n" if safe_id else ""
        pack_line = f"📦 <b>Pazar Paketi:</b> {int(pack_count)} / {int(pack_target)}  <code>{bar}</code>"
        lock_line = (
            "🔒 <i>Koordinatlar ve 2.5 m GÖKTÜRK-2 / 1968 CORONA kutusu "
            "güvenlik gereği yalnızca özel repoda (subsurface-ghost-hunter-data).</i>"
        )
    else:
        header = f"🛰️ YENİ RADAR İZİ · {safe_region}{loc_suffix}"
        morph = f"📐 Morfoloji: {safe_kind} · {safe_size}"
        pers = f"🧪 Süreklilik: {int(multi_pass_count)} farklı yıl/geçiş · Güven %{int(confidence_pct)}"
        id_line = f"🆔 Kayıt: #{safe_id}\n" if safe_id else ""
        pack_line = f"📦 Pazar Paketi: {int(pack_count)} / {int(pack_target)}  {bar}"
        lock_line = (
            "🔒 Koordinatlar ve 2.5 m GÖKTÜRK-2 / 1968 CORONA kutusu "
            "güvenlik gereği yalnızca özel repoda (subsurface-ghost-hunter-data)."
        )

    return f"{header}\n\n{morph}\n{pers}\n{id_line}{pack_line}\n\n{lock_line}"


def format_weekly_digest(
    *,
    date_label: str,
    new_candidates: Sequence[Dict[str, Any]],
    clear_passes_scanned: int,
    pending_count: int,
    pack_target: int = FIELD_PACK_TARGET,
    html_mode: bool = False,
    cells_scanned_week: int = 0,
    province_progress: Optional[str] = None,
    heritage_summary: Optional[str] = None,
    flagged_count: int = 0,
) -> str:
    """
    Format the Sunday 12:00 TR weekly briefing in crisp, shareable Turkish.
    Never includes raw coordinates so screenshots are safe to share publicly.
    """
    active_pack = pending_count + flagged_count if flagged_count else pending_count
    bar = progress_bar(active_pack, pack_target)
    b_open, b_close = ("<b>", "</b>") if html_mode else ("", "")
    i_open, i_close = ("<i>", "</i>") if html_mode else ("", "")
    c_open, c_close = ("<code>", "</code>") if html_mode else ("", "")

    safe_date = html.escape(date_label) if html_mode else date_label
    header = f"🛰️ {b_open}COPERNICUS · PAZAR BRİFİNGİ ({safe_date}){b_close}"

    status_labels = {"flagged": "bayraklı", "rejected": "elendi", "pending": "bekliyor"}

    sections = []
    if province_progress:
        safe_prog = html.escape(province_progress) if html_mode else province_progress
        week_detail = (
            f" {i_open}(bu hafta +{int(cells_scanned_week)} hücre · {int(clear_passes_scanned)} bulutsuz geçiş){i_close}"
            if cells_scanned_week > 0
            else f" {i_open}({int(clear_passes_scanned)} bulutsuz geçiş){i_close}"
        )
        sections.append(f"🗺️ {b_open}Saha İlerlemesi:{b_close} {safe_prog}{week_detail}")
    else:
        sections.append(
            f"🗺️ {b_open}Uydu Taraması:{b_close} Bu hafta {int(clear_passes_scanned)} bulutsuz geçiş tarandı."
        )

    if new_candidates:
        cand_lines = [f"🏛️ {b_open}Haftanın İzleri:{b_close}"]
        for item in new_candidates[:8]:
            region = str(item.get("region", "Orta Anadolu"))
            cell = str(item.get("cell", "")).strip()
            size_label = str(item.get("size_label", "")).strip()
            kind = str(item.get("kind", "Olası yeraltı izi"))
            score = int(item.get("confidence_pct", 0))
            status = status_labels.get(str(item.get("status", "")).strip().lower(), "")
            if html_mode:
                region = html.escape(region)
                cell = html.escape(cell)
                size_label = html.escape(size_label)
                kind = html.escape(kind)
            tag = f"{c_open}{cell}{c_close}" if cell else region
            detail = size_label if size_label else kind
            st_part = f" {i_open}({status}){i_close}" if status else ""
            cand_lines.append(f"• {tag} — {detail} · {b_open}%{score}{b_close}{st_part}")
        if len(new_candidates) > 8:
            cand_lines.append(f"• … ve {len(new_candidates) - 8} yeni aday daha")
        sections.append("\n".join(cand_lines))
        closing = f"☕ {i_open}Kahveni al, Pazar triage hazır — güzel bir Pazar olsun.{i_close}"
    else:
        sections.append(f"🏛️ {b_open}Haftanın İzleri:{b_close} Yeni aday çıkmadı, tarama sessizce sürüyor.")
        closing = f"☕ {i_open}Yeni geçişler düştükçe izlemeye devam ediyorum, güzel bir Pazar olsun.{i_close}"

    if heritage_summary:
        safe_her = html.escape(heritage_summary) if html_mode else heritage_summary
        sections.append(f"🛡️ {b_open}Miras İzleme (Class C):{b_close} {safe_her}")

    if flagged_count > 0:
        pack_detail = f"{int(pending_count)} bekleyen · {int(flagged_count)} bayraklı"
    else:
        pack_detail = f"{int(pending_count)} / {int(pack_target)}"
    sections.append(f"📦 {b_open}İnceleme Paketi:{b_close} {pack_detail}  {c_open}{bar}{c_close}")

    return f"{header}\n\n" + "\n\n".join(sections) + f"\n\n{closing}"


def format_heritage_alert(
    *,
    site_hash: str,
    province: str,
    score: float,
    z_bsi: Optional[float] = None,
    z_ndvi: Optional[float] = None,
) -> str:
    """Coordinate-free (HTML) alert for a measurable surface disturbance on a known mound."""
    safe_prov = html.escape(province)
    safe_hash = html.escape(site_hash)
    if z_bsi is not None and z_ndvi is not None:
        score_line = f"📊 <b>Skor:</b> <code>BSI z {z_bsi:+.1f}</code> · <code>NDVI z {z_ndvi:+.1f}</code> <i>(eşik ≥ 3.0)</i>"
    else:
        score_line = f"📊 <b>Skor:</b> <code>|z| {score:.1f}</code> <i>(eşik ≥ 3.0)</i>"

    return (
        f"🚨 <b>MİRAS İZLEME ALARMI · {safe_prov}</b>\n\n"
        "📉 <b>Sinyal:</b> Toprak açılması / yüzey değişimi\n"
        f"{score_line}\n"
        f"🆔 <b>Kayıt:</b> <code>#{safe_hash}</code> · <i>İnsan gözü doğrulaması gerekli</i>\n\n"
        "🔒 <i>Konum ve EAMENA taslağı güvenlik gereği yalnızca özel repoda.</i>"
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
