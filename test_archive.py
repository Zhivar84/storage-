"""Offline integration test. Telegram traffic is replaced by in-memory documents."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from argon2 import PasswordHasher
from fastapi.testclient import TestClient


class FakeTelegram:
    def __init__(self):
        self.items = {}

    def is_connected(self):
        return True

    async def is_user_authorized(self):
        return True

    async def upload_file(self, path, file_name):
        return Path(path).read_bytes()

    async def send_file(self, peer, uploaded, caption, **kwargs):
        msg = SimpleNamespace(id=len(self.items)+1, raw_text=caption,
                              document=SimpleNamespace(size=len(uploaded), data=uploaded))
        self.items[msg.id] = msg
        return msg

    async def get_messages(self, peer, ids):
        return self.items[ids]

    async def iter_download(self, doc, offset, **kwargs):
        yield doc.data[offset:]

    async def iter_messages(self, peer):
        for msg in self.items.values():
            yield msg

    async def edit_message(self, peer, msg, caption, **kwargs):
        self.items[msg].raw_text = caption

    async def disconnect(self):
        pass


class Archive(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {
            'DATA_DIR':temp, 'DATABASE_URL':'', 'PART_MB':'1',
            'PUBLIC_ORIGIN':'','TELEGRAM_CHANNEL_ID':'-100123',
            'PASSWORD_HASH':PasswordHasher().hash('offline test only')
        }):
            Path(temp,'telegram.session').touch()
            os.environ.update(TELEGRAM_API_ID='1',TELEGRAM_API_HASH='test')
            import server, vault
            with TestClient(server.app) as c:
                c.headers.update({'X-App':'Storage'})
                self.assertEqual(c.get('/api/files').status_code,401)
                self.assertEqual(c.post('/api/login',content='offline test only').status_code,204)
                with patch.object(vault,'client',FakeTelegram()), patch.object(vault,'peer',object()):
                    raw = b'a' * 1048576 + b'xyz'
                    body = dict(name='report.pdf',path='اسناد/سال',title='نسخه ۲',description='خط اول\nخط دوم',tags='تهران, #سفر',size=len(raw))
                    result = c.post('/api/upload',json=body)
                    self.assertEqual(result.status_code,200,result.text)
                    uid=result.json()['id']
                    url='/api/upload/'+uid
                    self.assertEqual(c.put(url+'?start=0',content=raw[:12]).json()['offset'],12)
                    self.assertEqual(c.put(url+'?start=0',content=b'duplicate').status_code,409)
                    self.assertEqual(c.get('/api/files').json()['files'][0]['offset'],12)
                    c.put(url+'?start=12',content=raw[12:-3]).raise_for_status()
                    self.assertTrue(c.put(url+'?start=1048576',content=raw[-3:]).json()['ready'])
                    self.assertFalse(list((Path(temp)/'parts').iterdir()))
                    file='/api/files/'+uid
                    c.patch(file,json={'name':'new.pdf','path':'docs','trash':True}).raise_for_status()
                    c.patch(file,json={'trash':False}).raise_for_status()
                    download='/api/download/'+uid
                    self.assertEqual(c.get(download).content,raw)
                    self.assertEqual(c.get(download,headers={'Range':'bytes=1048575-1048577'}).content,b'axy')
                    server.write_state(server.read_state()['version'],None)
                    self.assertEqual(c.post('/api/recover').json()['added'],1)
                    restored=c.get('/api/files').json()['files'][0]
                    self.assertEqual(restored['name'],'new.pdf')
                    self.assertEqual(restored['title'],'نسخه ۲')
                    self.assertEqual(restored['description'],'خط اول\nخط دوم')
                    self.assertEqual(restored['tags'],'#تهران #سفر')
                    self.assertEqual(c.get(download).content,raw)


if __name__=='__main__':
    unittest.main()
