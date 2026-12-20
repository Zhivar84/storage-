"""Private channel transport. Never propagate Telegram URLs containing the bot token."""
import logging
import re
import httpx
from fastapi import HTTPException
from connection import telegram_proxy

logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('httpcore').setLevel(logging.WARNING)


class Bot:
    def __init__(self, token):
        if not re.fullmatch(r'[0-9]+:[a-zA-Z0-9_-]{20,}', token):
            raise HTTPException(422,'فرمت توکن ربات اشتباه است')
        self.token = token
        self.id = int(token.split(':')[0])
        socks = telegram_proxy()
        proxy = f'socks5://{socks[1]}:{socks[2]}' if socks else None
        self.http = httpx.AsyncClient(proxy=proxy,trust_env=False,timeout=180)

    async def call(self, method, files=None, **data):
        try:
            response = await self.http.post('https://api.telegram.org/bot'+self.token+'/'+method,
                                            data=data,files=files)
            result = response.json()
            if result.get('ok'):
                return result['result']
            reason = result.get('description','').lower()
            if method == 'editMessageCaption' and 'message is not modified' in reason:
                return
            if method == 'deleteMessage' and 'message to delete not found' in reason:
                return
            if response.status_code == 429:
                wait = int(result['parameters']['retry_after'])
                raise HTTPException(429,f'محدودیت تلگرام، {wait} ثانیه صبر کن')
            if response.status_code in (401,404):
                raise HTTPException(502,'توکن ربات را بررسی کن')
            if response.status_code == 409:
                raise HTTPException(409,'ربات به سرویس دیگری متصل است')
            raise HTTPException(502,'درخواست رد شد، دسترسی ربات به کانال را بررسی کن')
        except (httpx.HTTPError,ValueError,KeyError,AttributeError):
            raise HTTPException(502,'اتصال به تلگرام برقرار نشد، شبکه و پروکسی را بررسی کن') from None

    async def private_channel(self, channel):
        chat = await self.call('getChat',chat_id=channel)
        if chat['type']!='channel' or chat.get('username') or chat.get('active_usernames'):
            raise HTTPException(403,'کانال باید خصوصی باشد')
        member = await self.call('getChatMember',chat_id=channel,user_id=self.id)
        if not member.get('can_post_messages'):
            raise HTTPException(403,'مجوز ارسال پیام به ربات بده')
        return chat

    async def send(self, channel, path, name, text, size):
        with path.open('rb') as src:
            msg = await self.call('sendDocument',chat_id=channel,caption=text,
                                  disable_content_type_detection='true',
                                  files={'document':(name,src,'application/octet-stream')})
        doc = msg.get('document',{})
        if doc.get('file_size')!=size or not doc.get('file_id'):
            raise HTTPException(502,'تلگرام اندازه فایل را تأیید نکرد')
        return dict(message=msg['message_id'],bytes=size,file_id=doc['file_id'])

    async def read(self, part, start, count):
        meta = await self.call('getFile',file_id=part['file_id'])
        if meta.get('file_size')!=part['bytes'] or not meta.get('file_path'):
            raise HTTPException(502,'فایل تلگرام ناقص است')
        try:
            url = 'https://api.telegram.org/file/bot'+self.token+'/'+meta['file_path']
            async with self.http.stream('GET',url) as response:
                response.raise_for_status()
                async for block in response.aiter_bytes(131072):
                    skip = min(start,len(block))
                    start -= skip
                    piece = block[skip:skip+count]
                    if piece:
                        yield piece
                        count -= len(piece)
                    if not count:
                        return
        except httpx.HTTPError:
            pass
        raise HTTPException(502,'دانلود از تلگرام ناقص ماند')
