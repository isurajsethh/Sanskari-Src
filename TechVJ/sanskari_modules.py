# Mr. Sanskari Personal Telegram Bot — Modular Extensions
# Locked Owner ID: 8283878643 | Contact: @isurajsethh
import asyncio
import json
import os
import shutil
import tempfile
import time
from datetime import datetime

from pyrogram import Client, filters, types
from config import OWNER_ID, CONTACT_USERNAME
from TechVJ.db import db

owner_only = filters.user(OWNER_ID) & filters.private

STATUS_MODES = ("both", "download_only", "upload_only", "disabled")
STATUS_LABELS = {
    "both": "Both (Download + Upload)",
    "download_only": "Download Only",
    "upload_only": "Upload Only",
    "disabled": "Disabled",
}

LIVE_STATE = {
    "active": False,
    "paused": False,
    "source": "-",
    "destination": "Direct Chat / Saved Messages",
    "current_item": "None (Idle)",
    "done": 0,
    "total": 0,
    "data_moved": "0 B",
    "data_moved_bytes": 0,
    "dl_pct": 0.0,
    "dl_done": "0 B",
    "dl_total": "0 B",
    "dl_speed": "0.00 MB/s",
    "ul_pct": 0.0,
    "ul_done": "0 B",
    "ul_total": "0 B",
    "ul_speed": "0.00 MB/s",
    "transferred": 0,
    "eta": "~ 0s",
    "log": "Idle",
    "updated_at": 0.0,
}

REMOVE_ADMIN_STATE = {}
_STAGE_TRACK = {}


def _fmt_size(size):
    size = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.2f} {unit}"
        size /= 1024


def _fmt_ts(ts):
    if not ts:
        return "-"
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def _block_bar(pct):
    filled = max(0, min(10, int(round(pct / 10.0))))
    return "■" * filled + "□" * (10 - filled)


def sync_job_start(job, dest_label):
    LIVE_STATE["active"] = True
    LIVE_STATE["paused"] = False
    LIVE_STATE["source"] = str(job.source.get("chat", "-"))
    LIVE_STATE["destination"] = dest_label
    LIVE_STATE["current_item"] = f"Msg #{job.source.get('first', 0)}"
    LIVE_STATE["done"] = 0
    LIVE_STATE["total"] = int(job.total or 0)
    LIVE_STATE["data_moved_bytes"] = 0
    LIVE_STATE["data_moved"] = "0 B"
    LIVE_STATE["transferred"] = 0
    LIVE_STATE["log"] = "Transfer started"
    LIVE_STATE["updated_at"] = time.time()


def sync_job_item(job, msg_id, label="Processing"):
    LIVE_STATE["current_item"] = f"{label} (#{msg_id})"
    LIVE_STATE["done"] = int(job.done or 0)
    LIVE_STATE["total"] = int(job.total or 0)
    LIVE_STATE["transferred"] = int(job.sent or 0)
    elapsed = max(0.001, time.monotonic() - job.started)
    if job.done:
        rem = (elapsed / job.done) * max(0, job.total - job.done)
        LIVE_STATE["eta"] = f"~ {int(rem // 60)}m {int(rem % 60)}s"
    LIVE_STATE["updated_at"] = time.time()


def sync_transfer_progress(user_id, label, current, total):
    now = time.monotonic()
    key = (user_id, label)
    prev = _STAGE_TRACK.get(key)
    speed_str = "0.00 MB/s"
    if prev:
        dt = max(0.05, now - prev["t"])
        db_bytes = max(0, current - prev["c"])
        speed_str = f"{(db_bytes / (1024 * 1024)) / dt:.2f} MB/s"
    _STAGE_TRACK[key] = {"t": now, "c": current}

    pct = (current / total * 100.0) if total else 0.0
    is_dl = "download" in (label or "").lower()
    if is_dl:
        LIVE_STATE["dl_pct"] = pct
        LIVE_STATE["dl_done"] = _fmt_size(current)
        LIVE_STATE["dl_total"] = _fmt_size(total)
        LIVE_STATE["dl_speed"] = speed_str
        LIVE_STATE["log"] = f"Downloading {pct:.1f}%"
    else:
        LIVE_STATE["ul_pct"] = pct
        LIVE_STATE["ul_done"] = _fmt_size(current)
        LIVE_STATE["ul_total"] = _fmt_size(total)
        LIVE_STATE["ul_speed"] = speed_str
        LIVE_STATE["log"] = f"Uploading {pct:.1f}%"
    LIVE_STATE["updated_at"] = time.time()


def sync_job_finish(job, reason):
    LIVE_STATE["active"] = False
    LIVE_STATE["paused"] = False
    LIVE_STATE["done"] = int(job.done or 0)
    LIVE_STATE["total"] = int(job.total or 0)
    LIVE_STATE["transferred"] = int(job.sent or 0)
    LIVE_STATE["current_item"] = "None (Idle)"
    LIVE_STATE["eta"] = "~ 0s"
    LIVE_STATE["log"] = f"Finished: {reason}"
    LIVE_STATE["updated_at"] = time.time()


async def wait_if_paused(job):
    while getattr(job, "paused", False) or LIVE_STATE.get("paused", False):
        if getattr(job, "stop", False):
            break
        LIVE_STATE["log"] = "Paused — waiting for /resume"
        LIVE_STATE["updated_at"] = time.time()
        await asyncio.sleep(1)


def main_menu_kb():
    return types.InlineKeyboardMarkup([
        [
            types.InlineKeyboardButton("1. SAVE CONTENT", callback_data="ms:save"),
            types.InlineKeyboardButton("2. SINGLE LINK TRANSFER", callback_data="ms:single"),
        ],
        [
            types.InlineKeyboardButton("3. BATCH TRANSFER", callback_data="ms:batch"),
            types.InlineKeyboardButton("4. GROUP TOPIC TRANSFER", callback_data="ms:topic"),
        ],
        [
            types.InlineKeyboardButton("5. TRANSFER QUEUE", callback_data="ms:queue"),
            types.InlineKeyboardButton("6. TRANSFER HISTORY", callback_data="ms:history"),
        ],
        [
            types.InlineKeyboardButton("7. SETTINGS", callback_data="cfg:settings"),
            types.InlineKeyboardButton("8. OWNER PANEL", callback_data="ms:owner"),
        ],
        [
            types.InlineKeyboardButton("9. HELP", callback_data="ms:help"),
        ],
    ])


def owner_panel_kb(status_mode="both"):
    return types.InlineKeyboardMarkup([
        [
            types.InlineKeyboardButton("📊 Live Status", callback_data="ms:status"),
            types.InlineKeyboardButton("🩺 DB Health", callback_data="ms:dbhealth"),
        ],
        [
            types.InlineKeyboardButton("💾 Backup DB", callback_data="ms:backup"),
            types.InlineKeyboardButton("♻️ Restore Info", callback_data="ms:restore_info"),
        ],
        [
            types.InlineKeyboardButton("📜 Activity Logs", callback_data="ms:logs"),
            types.InlineKeyboardButton("⚠️ Error Reports", callback_data="ms:errors"),
        ],
        [
            types.InlineKeyboardButton(f"📈 Mode: {STATUS_LABELS.get(status_mode, status_mode)}", callback_data="ms:cycle_status"),
        ],
        [
            types.InlineKeyboardButton("🧹 Auto Cleanup", callback_data="ms:cleanup"),
            types.InlineKeyboardButton("🔐 Session Info", callback_data="ms:session"),
        ],
        [
            types.InlineKeyboardButton("⬅️ Main Menu", callback_data="ms:home"),
        ],
    ])


async def get_status_mode():
    u = await db.get_user(OWNER_ID)
    mode = u.get("status_mode", "both")
    return mode if mode in STATUS_MODES else "both"


async def cleanup_temp_dirs():
    removed = 0
    for base in ("downloads", "temp", "tmp_downloads"):
        if os.path.isdir(base):
            try:
                shutil.rmtree(base)
                os.makedirs(base, exist_ok=True)
                removed += 1
            except Exception:
                pass
    return removed


async def render_pipeline_text():
    mode = await get_status_mode()
    s = LIVE_STATE
    left = max(0, int(s["total"]) - int(s["done"]))
    batch_pct = (s["done"] / s["total"] * 100.0) if s["total"] else 0.0
    dl_block = (
        f"📥 Downloading: {s['dl_pct']:.1f}% ({s['dl_done']}/{s['dl_total']})\n"
        f"   {_block_bar(s['dl_pct'])} ⚡ {s['dl_speed']}\n"
    ) if mode in ("both", "download_only") else ""
    ul_block = (
        f"📤 Uploading: {s['ul_pct']:.1f}% ({s['ul_done']}/{s['ul_total']})\n"
        f"   {_block_bar(s['ul_pct'])} ⚡ {s['ul_speed']}\n"
    ) if mode in ("both", "upload_only") else ""

    return (
        f"✅ Transferred: {s['transferred']}\n"
        f"⏱ Time Remaining: {s['eta']}\n"
        f"ℹ️ Status Log: {s['log']}\n\n"
        f"👑 MR. SANSKARI TRANSFER PIPELINE 👑\n"
        f"════════════════════════════\n"
        f"📌 Source: {s['source']}\n"
        f"🎯 Destination: {s['destination']}\n"
        f"📄 Active Item: {s['current_item']}\n"
        f"📊 Batch: {_block_bar(batch_pct)} {batch_pct:.0f}% ({s['done']}/{s['total']})\n"
        f"💾 Data Moved: {s['data_moved']} | 📦 Left: {left}\n\n"
        f"{dl_block}{ul_block}"
    )


def pipeline_kb():
    return types.InlineKeyboardMarkup([
        [types.InlineKeyboardButton("✏️ Edit Last Link", callback_data="ms:batch")],
        [types.InlineKeyboardButton("⏹ Instant Stop & Clear", callback_data="ms:stop_clear")],
    ])


def _active_jobs():
    try:
        from TechVJ.plugins import ACTIVE
        return ACTIVE
    except Exception:
        return {}


@Client.on_message(filters.command("id") & owner_only)
async def cmd_id(bot, message):
    await message.reply_text(
        f"<b>🆔 Mr. Sanskari — ID Info</b>\n"
        f"• User ID: <code>{message.from_user.id}</code>\n"
        f"• Owner Locked: <code>{OWNER_ID}</code>\n"
        f"• Contact: {CONTACT_USERNAME}"
    )


@Client.on_message(filters.command("owner") & owner_only)
async def cmd_owner(bot, message):
    mode = await get_status_mode()
    await message.reply_text(
        f"<b>👑 Mr. Sanskari — Owner Panel</b>\n"
        f"• Owner ID: <code>{OWNER_ID}</code> (Locked)\n"
        f"• Contact: {CONTACT_USERNAME}\n"
        f"• Storage Policy: Zero-Storage (Auto-Delete After Upload)",
        reply_markup=owner_panel_kb(mode)
    )


@Client.on_message(filters.command("status") & owner_only)
async def cmd_status(bot, message):
    await message.reply_text(await render_pipeline_text(), reply_markup=pipeline_kb())


@Client.on_message(filters.command("history") & owner_only)
async def cmd_history(bot, message):
    parts = message.text.split(maxsplit=1)
    q = parts[1].strip() if len(parts) > 1 else None
    rows = await db.get_history(limit=15, query=q)
    if not rows:
        return await message.reply_text("<b>📜 Transfer History</b>\nKoi record nahi mila.")
    lines = ["<b>📜 Transfer History</b>"]
    for i, r in enumerate(rows, 1):
        lines.append(f"{i}. <b>{r.get('status', 'done')}</b> | <code>{r.get('source', '-')}</code> | {_fmt_ts(r.get('created_at'))}")
    await message.reply_text("\n".join(lines))


@Client.on_message(filters.command("queue") & owner_only)
async def cmd_queue(bot, message):
    rows = await db.get_queue(limit=20)
    if not rows:
        return await message.reply_text("<b>📥 Transfer Queue</b>\nQueue empty hai.")
    lines = ["<b>📥 Transfer Queue</b>"]
    for i, r in enumerate(rows, 1):
        lines.append(f"{i}. [<b>{r.get('status')}</b>] <code>{r.get('source')}</code>")
    await message.reply_text("\n".join(lines))


@Client.on_message(filters.command("backup") & owner_only)
async def cmd_backup(bot, message):
    data = await db.export_backup()
    fd, path = tempfile.mkstemp(prefix="mr_sanskari_backup_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)
        await bot.send_document(message.chat.id, path, caption=f"<b>💾 Mr. Sanskari Backup</b> | Owner: <code>{OWNER_ID}</code>")
        await db.log_activity("INFO", "backup_export", "Backup exported")
    finally:
        if os.path.exists(path):
            os.remove(path)


@Client.on_message(filters.command("pause") & owner_only)
async def cmd_pause(bot, message):
    LIVE_STATE["paused"] = True
    LIVE_STATE["active"] = True
    LIVE_STATE["log"] = "Paused by owner (/pause)"
    LIVE_STATE["updated_at"] = time.time()
    for job in _active_jobs().values():
        setattr(job, "paused", True)
    await message.reply_text("⏸ <b>Transfer paused.</b>")


@Client.on_message(filters.command("resume") & owner_only)
async def cmd_resume(bot, message):
    LIVE_STATE["paused"] = False
    LIVE_STATE["log"] = "Resumed by owner (/resume)"
    LIVE_STATE["updated_at"] = time.time()
    for job in _active_jobs().values():
        setattr(job, "paused", False)
    await message.reply_text("▶️ <b>Transfer resumed.</b>")


@Client.on_message(filters.command("stop") & owner_only)
async def cmd_stop(bot, message):
    stopped = 0
    try:
        from TechVJ.plugins import cancel_task
        for uid in list(_active_jobs().keys()):
            if cancel_task(uid):
                stopped += 1
    except Exception:
        pass
    await cleanup_temp_dirs()
    LIVE_STATE["active"] = False
    LIVE_STATE["paused"] = False
    LIVE_STATE["log"] = "Stopped & temp cleaned (/stop)"
    LIVE_STATE["updated_at"] = time.time()
    await message.reply_text(f"🛑 <b>Stopped:</b> <b>{stopped}</b> task(s) & temp cleaned.")


@Client.on_message(filters.command("addadmin") & owner_only)
async def cmd_addadmin(bot, message):
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip().isdigit():
        return await message.reply_text("<b>Usage:</b> <code>/addadmin 123456789</code>")
    target_id = int(parts[1].strip())
    if target_id == OWNER_ID:
        return await message.reply_text("Owner ID locked hai.")
    await db.add_admin(target_id)
    await db.log_activity("INFO", "add_admin", f"Added admin {target_id}")
    await message.reply_text(f"✅ Admin add ho gaya: <code>{target_id}</code>")


@Client.on_message(filters.command("removeadmin") & owner_only)
async def cmd_removeadmin(bot, message):
    admins = await db.get_admins()
    if not admins:
        REMOVE_ADMIN_STATE.pop(OWNER_ID, None)
        return await message.reply_text("Koi admin list mein nahi hai.")
    REMOVE_ADMIN_STATE[OWNER_ID] = admins
    lines = ["<b>Admins List (Remove karne ke liye serial number bhejo):</b>"]
    for idx, aid in enumerate(admins, 1):
        lines.append(f"{idx}. <code>{aid}</code>")
    lines.append("\nCancel ke liye <code>/cancel</code> bhejo.")
    await message.reply_text("\n".join(lines))


@Client.on_message(owner_only & filters.text & ~filters.command([]), group=-2)
async def handle_remove_admin_serial(bot, message):
    admins = REMOVE_ADMIN_STATE.get(OWNER_ID)
    if not admins:
        return
    txt = (message.text or "").strip()
    if not txt.isdigit():
        return
    serial = int(txt)
    REMOVE_ADMIN_STATE.pop(OWNER_ID, None)
    if not (1 <= serial <= len(admins)):
        return await message.reply_text("Galat serial number. Dobara <code>/removeadmin</code> bhejo.")
    target_id = admins[serial - 1]
    removed = await db.remove_admin(target_id)
    if removed:
        await db.log_activity("INFO", "remove_admin", f"Removed admin {target_id}")
        await message.reply_text(f"✅ Serial #{serial} (<code>{target_id}</code>) remove ho gaya.")
    else:
        await message.reply_text("Remove nahi ho paya.")


@Client.on_callback_query(filters.regex(r"^ms:") & filters.user(OWNER_ID))
async def ms_callbacks(bot, query):
    action = query.data.split(":", 1)[1]
    if action == "home":
        await query.message.edit_text(
            f"<b>🤖 Mr. Sanskari Personal Bot</b>\nOwner: <code>{OWNER_ID}</code> | {CONTACT_USERNAME}",
            reply_markup=main_menu_kb()
        )
    elif action == "status":
        await query.message.edit_text(await render_pipeline_text(), reply_markup=pipeline_kb())
    elif action == "stop_clear":
        await cleanup_temp_dirs()
        LIVE_STATE["active"] = False
        LIVE_STATE["paused"] = False
        LIVE_STATE["log"] = "Instant Stop & Clear executed"
        await query.answer("Stopped & cleaned!", show_alert=True)
        await query.message.edit_text(await render_pipeline_text(), reply_markup=pipeline_kb())
    elif action == "owner":
        mode = await get_status_mode()
        await query.message.edit_text(
            f"<b>👑 Mr. Sanskari — Owner Panel</b>\nOwner ID: <code>{OWNER_ID}</code>",
            reply_markup=owner_panel_kb(mode)
        )
    elif action == "dbhealth":
        st = await db.health_check()
        await query.message.edit_text(
            f"<b>🩺 DB Health</b>\nLatency: {st['latency_ms']} ms | Users: {st['users']} | History: {st['history']}",
            reply_markup=types.InlineKeyboardMarkup([[types.InlineKeyboardButton("⬅️ Owner Panel", callback_data="ms:owner")]])
        )
    elif action == "cycle_status":
        cur = await get_status_mode()
        nxt = STATUS_MODES[(STATUS_MODES.index(cur) + 1) % len(STATUS_MODES)]
        await db.set_field(OWNER_ID, "status_mode", nxt)
        await query.answer(f"Mode: {STATUS_LABELS[nxt]}")
        await query.message.edit_reply_markup(reply_markup=owner_panel_kb(nxt))
    elif action == "cleanup":
        n = await cleanup_temp_dirs()
        await query.answer(f"Cleaned {n} temp dir(s)", show_alert=True)
    elif action == "session":
        sess = await db.get_session(OWNER_ID)
        await query.message.edit_text(
            f"<b>🔐 Session</b>\nLogged In: <b>{'Yes' if sess else 'No'}</b>",
            reply_markup=types.InlineKeyboardMarkup([[types.InlineKeyboardButton("⬅️ Owner Panel", callback_data="ms:owner")]])
        )
    elif action in ("save", "single", "batch", "topic", "queue", "history", "help", "backup", "restore_info", "logs", "errors"):
        await query.answer("Command ya direct link bhejo.", show_alert=False)
    await query.answer()
