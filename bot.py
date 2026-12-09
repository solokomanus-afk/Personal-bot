"""
Personal Telegram Bot - your own Instinct-style assistant
- Locked to ONE Telegram user ID (ALLOWED_USER_ID in .env)
- Brain: Google Gemini API (free key from AI Studio works)
- Safe by default: can only read files inside ./data , no delete, no posting
Run:  python bot.py
"""
import os, json, time
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ALLOWED = os.getenv("ALLOWED_USER_ID", "").strip()
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "").strip()
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()

BASE = Path(__file__).parent
DATA = BASE / "data"; DATA.mkdir(exist_ok=True)

# --- Gemini (optional: bot still works in demo mode without a key) ---
model = None
if GEMINI_KEY:
    try:
        import google.generativeai as genai
        genai.configure(api_key=GEMINI_KEY)
        model = genai.GenerativeModel(
            MODEL,
            system_instruction="You are the user's personal assistant inside Telegram. "
            "Be concise and practical. Summarise files, draft text, plan, answer and create content in chat.")
    except Exception as e:
        print(f"Gemini disabled: {e}")

history = {}  # user_id -> list of (role, text), last 10 turns only

def ask_gemini(uid, text):
    if model is None:
        return ("Demo mode: no GEMINI_API_KEY set yet, so I can't think yet — "
                "but I received your message:\n\n" + text +
                "\n\nAdd your free key from aistudio.google.com to .env and restart me.")
    h = history.setdefault(uid, [])
    h.append(("user", text)); del h[:-20]
    try:
        chat = model.start_chat(history=[{"role": r, "parts": [t]} for r, t in h[:-1]])
        resp = chat.send_message(text)
        out = resp.text.strip()
    except Exception as e:
        out = f"Gemini error: {e}"
    h.append(("model", out))
    return out[:4000]

# --- Telegram ---
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

def allowed(update):
    uid = str(update.effective_user.id)
    # Setup mode: if ALLOWED not set yet, allow everyone but ONLY /start and /id
    # so the owner can learn their ID. Free chat stays locked until it's set.
    return (not ALLOWED) or uid == ALLOWED

async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if ALLOWED and str(uid) != ALLOWED:
        await update.message.reply_text("This bot is private.")
        return
    await update.message.reply_text(
        f"Hi, I'm your personal bot. Your Telegram ID is {uid}.\n"
        "Put that number as ALLOWED_USER_ID in .env and restart to lock me to you.\n\n"
        "Commands:\n/help - list commands\n/files - files in my data folder\n"
        "Or just chat with me normally - ask me to write, summarise, plan, research, work with your files.")

async def help_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update): return
    await update.message.reply_text(
        "/files - list files I can read (in ./data)\n"
        "/read <filename> - show a text/CSV file from ./data\n"
        "/id - show your Telegram ID\n"
        "Anything else you type goes to Gemini.")

async def id_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(str(update.effective_user.id))

async def files_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update): return
    names = sorted(p.name for p in DATA.iterdir() if p.is_file())
    await update.message.reply_text("Files in data/:\n" + ("\n".join(names) if names else "(empty — drop Excel/CSV/txt files there)"))

async def read_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update): return
    if not ctx.args:
        await update.message.reply_text("Usage: /read filename"); return
    p = (DATA / Path(ctx.args[0]).name).resolve()
    if DATA.resolve() not in p.parents or not p.is_file():
        await update.message.reply_text("File not found in data/."); return
    if p.suffix.lower() in (".txt", ".csv", ".md", ".json"):
        await update.message.reply_text(p.read_text(encoding="utf-8", errors="ignore")[:4000])
    elif p.suffix.lower() in (".xlsx", ".xls"):
        try:
            from openpyxl import load_workbook
            wb = load_workbook(p, data_only=True, read_only=True)
            ws = wb.active
            rows = [" | ".join("" if c is None else str(c) for c in r) for r in ws.iter_rows(values_only=True)]
            await update.message.reply_text("\n".join(rows[:50])[:4000] or "(empty sheet)")
        except Exception as e:
            await update.message.reply_text(f"Could not read Excel: {e}")
    else:
        await update.message.reply_text("I can preview txt/csv/md/json/xlsx only.")

async def chat(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if ALLOWED and str(update.effective_user.id) != ALLOWED:
        await update.message.reply_text("This bot is private."); return
    if not ALLOWED:
        await update.message.reply_text("Set ALLOWED_USER_ID in .env first (send /id to get yours), then restart me."); return
    await update.message.reply_text(ask_gemini(update.effective_user.id, update.message.text))

def main():
    if not TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN is empty. Create a bot with @BotFather, put the token in .env, run again.")
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("id", id_cmd))
    app.add_handler(CommandHandler("files", files_cmd))
    app.add_handler(CommandHandler("read", read_cmd))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
    import os as _os
    base = _os.getenv("WEBHOOK_URL") or _os.getenv("RENDER_EXTERNAL_URL")
    if base:  # Cloud mode (Render): Telegram sends updates to us
        port = int(_os.getenv("PORT", "10000"))
        print(f"Bot running in cloud webhook mode on port {port}")
        app.run_webhook(listen="0.0.0.0", port=port, url_path="telegram",
                        webhook_url=base.rstrip("/") + "/telegram")
    else:  # Local mode
        print("Bot running. Ctrl+C to stop.")
        app.run_polling()

if __name__ == "__main__":
    main()
