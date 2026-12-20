import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

TOKEN='123456:'+'x'*35


class BotTests(unittest.TestCase):
    def test_isolated_bot(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'telegram.env'
            path.write_text(f"TELEGRAM_MODE='bot'\nTELEGRAM_CHANNEL_ID='-100123'\nTELEGRAM_BOT_TOKEN='{TOKEN}'\n")
            env=dict(os.environ,DATA_DIR=folder,TELEGRAM_ENV=str(path),HUB_KEY='x'*40,PUBLIC_ORIGIN='https://example.test',
                     DATABASE_URL='',PART_MB='1')
            subprocess.run([sys.executable,__file__],env=env,check=True)

    def test_post_link_retry(self):
        import asyncio
        import telegram_setup
        from dotenv import dotenv_values
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'telegram.env'
            answers=['Storage-abc','invalid','','https://t.me/c/123/9','y']
            with patch('telegram_setup.getpass',return_value=TOKEN) as secret, patch('telegram_setup.secrets.token_hex',return_value='abc'), patch('builtins.input',side_effect=answers), patch('bot_api.Bot.call',side_effect=[
                {'username':'example_bot'},[],{'type':'channel','title':'Example'},{'can_post_messages':True}]):
                asyncio.run(telegram_setup.setup_bot(path))
            secret.assert_called_once()
            self.assertEqual(dotenv_values(path)['TELEGRAM_CHANNEL_ID'],'-100123')

    def test_setup(self):
        import asyncio
        import telegram_setup
        from dotenv import dotenv_values
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'telegram.env'
            with patch('telegram_setup.getpass',return_value=TOKEN),patch('telegram_setup.secrets.token_hex',return_value='abc'),patch('builtins.input',side_effect=['','','yes']),patch('bot_api.Bot.call',side_effect=[
                {'username':'example_bot'},[{'channel_post':{'text':'Storage-abc','chat':{'id':-100123}}}],
                {'type':'channel','title':'Example'},{'can_post_messages':True}]):
                asyncio.run(telegram_setup.setup_bot(path))
            assert dotenv_values(path)['TELEGRAM_MODE']=='bot'
            assert path.stat().st_mode & 0o777==0o600
            with patch('telegram_setup.getpass') as secret,patch('builtins.input',return_value=''),patch('bot_api.Bot.call',side_effect=[
                {'username':'example_bot'},{'type':'channel','title':'Example'},{'can_post_messages':True}]):
                asyncio.run(telegram_setup.setup_bot(path))
                secret.assert_not_called()


if __name__=='__main__':
    import server, vault
    from bot_api import Bot
    pieces=[]
    def telegram(req):
        method=req.url.path.split('/')[-1]
        if method=='getChat':
            result={'type':'channel'}
        elif method=='getChatMember':
            result={'can_post_messages':True}
        elif method=='sendDocument':
            assert 'عنوان\ntest.bin · بخش'.encode() in req.content
            assert 'توضیح\n\n#سفر #تابستان'.encode() in req.content
            assert b'#Storage_v1' not in req.content
            data=req.content.split(b'application/octet-stream\r\n\r\n')[1].split(b'\r\n--')[0]
            pieces.append(data)
            result={'message_id':len(pieces),'document':{'file_size':len(data),'file_id':str(len(pieces))}}
        elif method=='getFile':
            index=int(req.content.split(b'=')[1])
            result={'file_size':len(pieces[index-1]),'file_path':str(index)}
        elif method.isdigit():
            return httpx.Response(200,content=pieces[int(method)-1])
        elif method=='editMessageCaption':
            from urllib.parse import parse_qs
            assert parse_qs(req.content.decode())['caption'][0].endswith('تازه\n\n#گزارش')
            result=True
        else:
            raise AssertionError(method)
        return httpx.Response(200,json={'ok':True,'result':result})

    with TestClient(server.app,headers={'X-App':'Storage','X-Hub-Key':'x'*40}) as c:
        status=c.get('/api/files').json()
        assert status['configured'] and status['bot'] and status['channel']=='-100123'
        assert TOKEN not in str(status)
        with patch('bot_api.httpx.AsyncClient',return_value=httpx.AsyncClient(transport=httpx.MockTransport(telegram))):
            vault.bot=Bot(TOKEN)
        raw=b'a'*1048576+b'end'
        body=dict(name='test.bin',size=len(raw),title='عنوان',description='توضیح',tags='سفر، #تابستان سفر')
        assert c.post('/api/upload',json=dict(body,description='😃'*550)).status_code==422
        uid=c.post('/api/upload',json=body).json()['id']
        url='/api/upload/'+uid
        c.put(url+'?start=0',content=raw[:-3]).raise_for_status()
        assert c.put(url+'?start=1048576',content=raw[-3:]).json()['ready']
        assert 'file_id' not in c.get('/api/files').text
        c.patch('/api/files/'+uid,json={'name':'new.bin','description':'تازه','tags':'گزارش'}).raise_for_status()
        assert c.get('/api/download/'+uid).content==raw
        assert c.get('/api/download/'+uid,headers={'Range':'bytes=1048575-1048577'}).content==b'aen'
        assert c.post('/api/recover').status_code==409
