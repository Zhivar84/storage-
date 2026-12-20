from connection import telegram_proxy
import os
import re
import secrets
import tempfile
from fastapi import HTTPException
import asyncio
from pathlib import Path
from getpass import getpass
from dotenv import dotenv_values, load_dotenv, set_key
from telethon import TelegramClient, utils
from telethon.tl.types import Channel

async def setup_bot(config):
    from bot_api import Bot
    saved = dotenv_values(config, interpolate=False)
    token = saved.get('TELEGRAM_BOT_TOKEN')
    channel = saved.get('TELEGRAM_CHANNEL_ID')
    if token and channel and saved.get('TELEGRAM_MODE')=='bot':
        if input('Saved bot found. Verify and keep it? [Y/n] ').strip().lower() in ('','y','yes'):
            bot = Bot(token)
            try:
                me = await bot.call('getMe')
                await bot.private_channel(channel)
                print('Bot settings verified:', '@'+me['username'], channel)
                return
            finally:
                await bot.http.aclose()
    token = getpass('Bot token (hidden): ').strip()
    if not token:
        return
    bot = Bot(token)
    try:
        me = await bot.call('getMe')
        print('Bot: @'+me['username'])
        old = os.getenv('TELEGRAM_BOT_TOKEN')
        if old and old.split(':')[0] != str(bot.id):
            raise SystemExit('Use the original bot. File IDs are bot-specific.')
        code = 'Storage-'+secrets.token_hex(5)
        print('Post this exact text in your private channel after adding the bot as admin:',code)
        while True:
            link = input('After posting in Telegram press Enter here, paste a private post link, or q to cancel: ').strip()
            if link.lower()=='q':
                return
            if link.startswith('Storage-'):
                print('Send this code in your Telegram channel, then press Enter here without typing:',code)
                continue
            if link:
                match = re.fullmatch(r'https://t\.me/c/([0-9]+)/[0-9]+(?:\?[^\s]*)?',link)
                if not match:
                    print('Use Copy Post Link in Telegram (https://t.me/c/.../...).')
                    continue
                channel = '-100'+match[1]
                break
            updates = await bot.call('getUpdates',timeout=5,allowed_updates='["channel_post","my_chat_member"]')
            channels = {str(post['chat']['id']) for item in updates
                        if (post:=item.get('channel_post')) and post.get('text','').strip()==code}
            if len(channels)==1:
                channel = channels.pop()
                break
            print('No unique channel found. Copy the private post link from Telegram and paste it here.')
        if os.getenv('TELEGRAM_CHANNEL_ID') not in (None,'',channel):
            raise SystemExit('Use the original archive channel.')
        chat = await bot.private_channel(channel)
        title = ''.join(c for c in chat['title'] if c.isprintable())
        print('Channel:',title,channel)
        while True:
            answer = input('Save this channel? [y/n] ').strip().lower()
            if answer in ('y','yes','بله'):
                break
            if answer in ('n','no','خیر'):
                print('Cancelled. No changes saved.')
                return
            print('Type y to save or n to cancel.')
        path = Path(config)
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            draft = Path(temp)/'settings'
            draft.write_bytes(path.read_bytes() if path.exists() else b'')
            for k,v in [('TELEGRAM_BOT_TOKEN',token),('TELEGRAM_CHANNEL_ID',channel),('TELEGRAM_MODE','bot')]:
                set_key(str(draft),k,v)
            draft.chmod(0o600)
            draft.replace(path)
        stored = dotenv_values(path, interpolate=False)
        if (stored.get('TELEGRAM_BOT_TOKEN'),stored.get('TELEGRAM_CHANNEL_ID'),stored.get('TELEGRAM_MODE')) != (token,channel,'bot'):
            raise SystemExit('Could not verify the saved Telegram settings.')
        print('Bot settings saved and verified. You can delete the verification post.')
    finally:
        await bot.http.aclose()


async def main():
    os.umask(0o077)
    os.chdir(Path(__file__).resolve().parent)
    config=os.getenv('TELEGRAM_ENV','.env')
    load_dotenv(config, interpolate=False)
    directory = Path(os.getenv('DATA_DIR','data'))
    directory.mkdir(exist_ok=True, parents=True, mode=0o700)
    mode = input('Telegram [1 Bot / 2 Personal / Enter Skip]: ').strip()
    if mode == '1':
        try:
            await setup_bot(config)
        except HTTPException as error:
            raise SystemExit(error.detail) from None
        return
    if mode != '2':
        return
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
        if os.getenv('TELEGRAM_CHANNEL_ID') not in (None,'',choice):
            raise SystemExit('Use the original archive channel.')
        for k,v in [('TELEGRAM_MODE','personal'),('TELEGRAM_API_ID',str(app_id)),('TELEGRAM_API_HASH',secret),('TELEGRAM_CHANNEL_ID',choice)]:
            set_key(config,k,v)
        print('Configured:',choices[choice])
    finally:
        await client.disconnect()

if __name__ == '__main__':
    asyncio.run(main())
