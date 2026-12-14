import html
import os
import tempfile

import requests

from tiktok_media import render_video

UA = "SIPAC-Coahuila/2.2"


def build(item):
    """Build a formatted message tuple (header, body) for an Item."""
    head = f"[{item.source}]"
    lines = [f"<b>{html.escape(item.title)}</b>", ""]
    if item.summary:
        lines += [html.escape(item.summary[:400]), ""]
    meta = []
    if item.cve:
        meta.append(item.cve)
    if item.cvss:
        meta.append(f"CVSS {item.cvss}")
    if item.ransomware:
        meta.append("RANSOMWARE CONOCIDO")
    if meta:
        lines += [" | ".join(meta), ""]
    lines.append(item.url)
    return head, "\n".join(lines)


def _plain_text(item) -> str:
    _, msg = build(item)
    return msg.replace("<b>", "").replace("</b>", "")


def telegram(item, cfg, env):
    _, msg = build(item)
    r = requests.post(
        f"https://api.telegram.org/bot{env['TELEGRAM_BOT_TOKEN']}/sendMessage",
        data={
            "chat_id": env["TELEGRAM_CHAT_ID"],
            "text": msg[:3900],
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        },
        timeout=20,
    )
    r.raise_for_status()


def discord(item, cfg, env):
    _, msg = build(item)
    plain = msg.replace("<b>", "**").replace("</b>", "**")
    r = requests.post(
        env["DISCORD_WEBHOOK_URL"],
        json={"content": plain[:1900]},
        timeout=20,
    )
    r.raise_for_status()


def mastodon(item, cfg, env):
    plain = _plain_text(item)
    base_url = env["MASTODON_BASE_URL"].rstrip("/")
    r = requests.post(
        f"{base_url}/api/v1/statuses",
        headers={"Authorization": f"Bearer {env['MASTODON_TOKEN']}"},
        data={"status": plain[:480]},
        timeout=20,
    )
    r.raise_for_status()


def facebook(item, cfg, env):
    plain = _plain_text(item)
    r = requests.post(
        f"https://graph.facebook.com/v21.0/{env['FB_PAGE_ID']}/feed",
        data={"message": plain, "access_token": env["FB_PAGE_TOKEN"]},
        timeout=20,
    )
    r.raise_for_status()


def tiktok(item, cfg, env):
    """Render an MP4 card with ffmpeg and upload it via TikTok Content Posting API v2."""
    token = env["TIKTOK_ACCESS_TOKEN"]
    duration = int(cfg.get("duration_seconds", 8))
    privacy = cfg.get("privacy_level", "SELF_ONLY")
    caption = _plain_text(item)[:2200]

    fd, video_path = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    try:
        render_video(item, video_path, duration=duration)
        size = os.path.getsize(video_path)

        init_r = requests.post(
            "https://open.tiktokapis.com/v2/post/publish/video/init/",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json; charset=UTF-8",
            },
            json={
                "post_info": {
                    "title": caption,
                    "privacy_level": privacy,
                    "disable_duet": False,
                    "disable_comment": False,
                    "disable_stitch": False,
                },
                "source_info": {
                    "source": "FILE_UPLOAD",
                    "video_size": size,
                    "chunk_size": size,
                    "total_chunk_count": 1,
                },
            },
            timeout=30,
        )
        init_r.raise_for_status()
        payload = init_r.json()
        err = payload.get("error", {})
        if err.get("code") and err.get("code") != "ok":
            raise RuntimeError(f"TikTok init error: {err}")

        upload_url = payload["data"]["upload_url"]
        publish_id = payload["data"].get("publish_id", "")

        with open(video_path, "rb") as vf:
            put_r = requests.put(
                upload_url,
                data=vf,
                headers={
                    "Content-Type": "video/mp4",
                    "Content-Range": f"bytes 0-{size - 1}/{size}",
                },
                timeout=120,
            )
        put_r.raise_for_status()
        return publish_id
    finally:
        if os.path.exists(video_path):
            os.remove(video_path)


CHANNELS = {
    "telegram": telegram,
    "discord": discord,
    "mastodon": mastodon,
    "facebook": facebook,
    "tiktok": tiktok,
}
