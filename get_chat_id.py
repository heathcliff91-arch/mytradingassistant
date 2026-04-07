import os
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

load_dotenv()
TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    await context.bot.send_message(chat_id=chat_id, text=f"你好！連線成功 🎉\n您的 Chat ID 是： `{chat_id}`\n我已經把這個 ID 紀錄下來了，未來的新聞只會專屬發送給您！")
    print(f"\n>>> SUCCESS! User joined with Chat ID: {chat_id} <<<")
    print(">>> 您可以告訴我連線成功了，我將關閉這個腳本並著手編寫主程式 <<<")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    print("\n--- 機器人啟動連線中 ---")
    print("請到您的 Telegram 點擊進入您剛申請的機器人對話框，按下底部的 '/start' ")
    app.run_polling()
