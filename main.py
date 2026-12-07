import os
import re
import asyncio
import logging
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.exceptions import TelegramForbiddenError
from aiogram.types import FSInputFile, InlineKeyboardMarkup, InlineKeyboardButton
import yt_dlp
import imageio_ffmpeg

FFMPEG_PATH = imageio_ffmpeg.get_ffmpeg_exe()

TOKEN = os.getenv("BOT_TOKEN", "7622123900:AAFdOgczhmAZ8S5ZFDcqhalvBH2uD6FpKfg")
ADMIN_ID = 5482836209
USERS_FILE = "users.txt"

INSTA_REGEX = re.compile(
    r'https?://(?:www\.|m\.)?instagram\.com/(?:reel|reels|p|tv|share)/[A-Za-z0-9._-]+/?'
)

logging.basicConfig(level=logging.INFO)
bot = Bot(token=TOKEN)
dp = Dispatcher()

user_video_data = {}


def load_users() -> set[int]:
    if not os.path.exists(USERS_FILE):
        return set()
    with open(USERS_FILE, "r", encoding="utf-8") as f:
        return {int(line.strip()) for line in f if line.strip().isdigit()}


def save_user(user_id: int):
    users = load_users()
    if user_id not in users:
        with open(USERS_FILE, "a", encoding="utf-8") as f:
            f.write(f"{user_id}\n")


def clean_instagram_url(raw_url: str) -> str:
    match = INSTA_REGEX.search(raw_url)
    url = match.group(0) if match else raw_url.strip()
    return url.split("?")[0]


def get_ydl_base_opts() -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "nocheckcertificate": True,
        "geo_bypass": True,
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 "
                "Mobile/15E148 Safari/604.1"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        },
    }
    cookies_path = os.getenv("COOKIES_FILE", "cookies.txt")
    if os.path.exists(cookies_path):
        opts["cookiefile"] = cookies_path
    return opts


def download_video(url: str):
    os.makedirs("downloads", exist_ok=True)
    ydl_opts = get_ydl_base_opts()
    ydl_opts.update({
        "outtmpl": "downloads/%(id)s.%(ext)s",
        "format": "bv*+ba/b",
        "merge_output_format": "mp4",
        "ffmpeg_location": FFMPEG_PATH,
    })

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        if "entries" in info and info["entries"]:
            info = next((e for e in info["entries"] if e), info)

        filename = ydl.prepare_filename(info)
        if not os.path.exists(filename):
            base, _ = os.path.splitext(filename)
            if os.path.exists(base + ".mp4"):
                filename = base + ".mp4"

        artist = info.get("artist") or info.get("creator") or info.get("uploader") or "Ibojon"
        track = info.get("track") or info.get("alt_title")
        title = info.get("title", "")

        if not track:
            if " - " in title and not title.lower().startswith("video by"):
                parts = title.split(" - ", 1)
                artist, track = parts[0].strip(), parts[1].strip()
            else:
                track = "Musiqa"

        return filename, str(artist), str(track)


def extract_mp3_audio(url: str, user_id: int):
    os.makedirs("downloads", exist_ok=True)
    out_base = f"downloads/{user_id}_audio"

    ydl_opts = get_ydl_base_opts()
    ydl_opts.update({
        "outtmpl": f"{out_base}.%(ext)s",
        "format": "ba/b",
        "ffmpeg_location": FFMPEG_PATH,
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
    })

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])

    target_mp3 = f"{out_base}.mp3"
    if os.path.exists(target_mp3):
        return target_mp3

    for file in os.listdir("downloads"):
        if file.startswith(f"{user_id}_audio"):
            return os.path.join("downloads", file)
    return None


@dp.message(CommandStart())
async def start_handler(message: types.Message):
    save_user(message.from_user.id)
    start_text = (
        "👋 Assalomu alaykum! Ibojonni yuklovchi botiga xush kelibsiz!\n\n"
        "📥 Instagram video havolasini yuboring va uni osongina yuklab oling!\n\n"
        "⚡ Tezkor va qulay!\n"
        "✅ Majburiy obunasiz!"
    )
    await message.answer(start_text)


@dp.message(F.text.startswith("/broadcast"))
async def broadcast_handler(message: types.Message):
    save_user(message.from_user.id)
    if message.from_user.id != ADMIN_ID:
        return

    text = message.text.replace("/broadcast", "", 1).strip()
    if not text:
        await message.answer("Yuboriladigan matnni yozing: /broadcast Matn")
        return

    users = load_users()
    sent = 0
    failed = 0

    status = await message.answer(f"Yuborilmoqda... ({len(users)} ta foydalanuvchi)")
    for uid in users:
        try:
            await bot.send_message(chat_id=uid, text=text)
            sent += 1
            await asyncio.sleep(0.05)
        except TelegramForbiddenError:
            failed += 1
        except Exception:
            failed += 1

    await status.edit_text(f"Yakunlandi!\nYuborildi: {sent}\nYetib bormadi: {failed}")


@dp.message(F.text.regexp(INSTA_REGEX))
async def handle_instagram_link(message: types.Message):
    save_user(message.from_user.id)
    url = clean_instagram_url(message.text.strip())
    status_msg = await message.answer("Video yuklanmoqda, kuting...")
    video_path = None

    try:
        loop = asyncio.get_running_loop()
        video_path, artist, track = await loop.run_in_executor(None, download_video, url)

        user_video_data[message.from_user.id] = {
            "url": url,
            "artist": artist,
            "track": track,
        }

        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🎵 Videodagi audioni yuklab olish", callback_data="get_music")],
            [InlineKeyboardButton(text="Guruhga qo'shish", url="https://t.me/Instavideodowland_bot?startgroup=true")],
        ])

        caption = "Videongiz tayyor! Ibojonga raxmat ayting! @Instavideodowland_bot"
        video_file = FSInputFile(video_path)
        await message.answer_video(video=video_file, caption=caption, reply_markup=keyboard)
        await status_msg.delete()

    except Exception as e:
        logging.exception(f"Video xatosi ({url}): {e}")
        await status_msg.edit_text("Yuklab bo'lmadi. Havola noto'g'ri yoki profil yopiq bo'lishi mumkin.")
    finally:
        if video_path and os.path.exists(video_path):
            try:
                os.remove(video_path)
            except OSError:
                pass


@dp.callback_query(F.data == "get_music")
async def send_music_callback(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    data = user_video_data.get(user_id)

    if not data:
        await callback.answer("Havola topilmadi. Videoni qaytadan yuboring.", show_alert=True)
        return

    await callback.answer("Audio ajratib olinmoqda...")
    status_music = await callback.message.reply("⏳ Videodan audio ajratilmoqda...")
    audio_file_path = None

    try:
        loop = asyncio.get_running_loop()
        audio_file_path = await loop.run_in_executor(None, extract_mp3_audio, data["url"], user_id)

        if audio_file_path and os.path.exists(audio_file_path):
            audio_file = FSInputFile(audio_file_path)
            track_name = data["track"]
            artist_name = data["artist"]

            clean_track = re.sub(r"[_*`\[\]]", "", track_name)
            clean_artist = re.sub(r"[_*`\[\]]", "", artist_name)

            caption = (
                f"🎧 {clean_artist} - {clean_track}\n\n"
                f"ℹ️ Ushbu audio to'g'ridan-to'g'ri videoning o'zidan ajratib olindi.\n\n"
                f"Ibojonga raxmat ayting! @Instavideodowland_bot"
            )

            await callback.message.reply_audio(
                audio=audio_file,
                caption=caption,
                title=clean_track[:40],
                performer=clean_artist[:30],
            )
            await status_music.delete()
        else:
            await status_music.edit_text("Audioni ajratib bo'lmadi.")

    except Exception as e:
        logging.exception(f"Audio xatosi: {e}")
        await status_music.edit_text("Audioni ajratishda xatolik yuz berdi.")
    finally:
        if audio_file_path and os.path.exists(audio_file_path):
            try:
                os.remove(audio_file_path)
            except OSError:
                pass


async def health_check(request):
    return web.Response(text="Bot is running!")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()


async def main():
    await start_web_server()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
