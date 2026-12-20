from connection import telegram_proxy
import os
import asyncio
from pathlib import Path
from getpass import getpass
from dotenv import load_dotenv, set_key
from telethon import TelegramClient, utils
from telethon.tl.types import Channel

async def main():
    os.umask(0o077)
    os.chdir(Path(__file__).resolve().parent)
    config=os.getenv('TELEGRAM_ENV','.env')
    load_dotenv(config, interpolate=False)
    directory = Path(os.getenv('DATA_DIR','data'))
    directory.mkdir(exist_ok=True, parents=True, mode=0o700)
    def ask(key, prompt):
        return os.getenv(key) or getpass(prompt).strip()
    app_id = int(ask('TELEGRAM_API_ID','API ID: '))
    secret = ask('TELEGRAM_API_HASH','API hash: ')
    client = TelegramClient(str(directory/'telegram'), app_id, secret, proxy=telegram_proxy())
    try:
        await client.start(phone=lambda: ask('TELEGRAM_PHONE','Phone (+country code): '),
                           code_callback=lambda: getpass('Telegram login code: '),
                           password=lambda: getpass('Two-step password: '))
        choices = {}
        async for dialog in client.iter_dialogs():
            c = dialog.entity
            if isinstance(c, Channel) and c.broadcast and not c.username and (c.creator or getattr(c.admin_rights,'post_messages',False)):
                choices[str(dialog.id)] = c.title
                print(dialog.id, c.title)
        choice = input('Private channel ID from list: ').strip()
        if choice not in choices:
            raise SystemExit('Choose a private channel with posting rights')
        for k,v in [('TELEGRAM_API_ID',str(app_id)),('TELEGRAM_API_HASH',secret),('TELEGRAM_CHANNEL_ID',choice)]:
            set_key(config,k,v)
        print('Configured:',choices[choice])
    finally:
        await client.disconnect()

if __name__ == '__main__':
    asyncio.run(main())
