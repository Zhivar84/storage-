"""Private Telegram archive. One process owns the session and file index."""
import asyncio
import json
import os
import re
import time
import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from telethon import TelegramClient, errors
from connection import telegram_proxy
from telethon.tl.types import Channel

client = peer = bot = None
bot_mode = os.getenv('TELEGRAM_MODE')=='bot'
lock = asyncio.Lock()
part_size = min(1900, max(1, int(os.getenv('PART_MB') or '1900'))) * 1024**2
if bot_mode:
    part_size = min(part_size,18*1024**2)
prefix = '#Storage_v1\n'
channel = os.getenv('TELEGRAM_CHANNEL_ID')


async def close():
    if bot:
        await bot.http.aclose()
    if client:
        await client.disconnect()


def valid_name(value):
    if (not isinstance(value,str) or not value.strip() or value in ('.','..')
        or re.search(r'[\\/\x00-\x1f]',value) or len(value.encode())>210):
        raise HTTPException(422,'نام نامعتبر است')
    return value.strip()


def folder(value):
    if not isinstance(value,str) or len(value)>240:
        raise HTTPException(422,'مسیر طولانی یا نامعتبر است')
    return '/'.join(valid_name(x) for x in value.strip('/').split('/') if x)


def annotations(values):
    def field(key):
        value=values.get(key,'')
        if not isinstance(value,str) or len(value)>1024 or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',value):
            raise HTTPException(422,'متن کپشن نامعتبر یا بیش از حد طولانی است')
        return value.replace('\r\n','\n').replace('\r','\n').strip()
    tags=[]
    for word in re.split(r'[\s,،#]+',field('tags')):
        if not word:
            continue
        word=word.replace('\u200c','_')
        if not re.fullmatch(r'\w+',word):
            raise HTTPException(422,'در هشتگ فقط از حروف، عدد و زیرخط استفاده کن')
        if '#'+word not in tags:
            tags.append('#'+word)
    return dict(title=field('title'),description=field('description'),tags=' '.join(tags))


def caption(f,n):
    title,description,tags=(f.get(k,'') for k in ('title','description','tags'))
    path='/'.join(filter(None,[f['path'],f['name']]))
    part=f" · بخش {n} از {f['count']}" if f['count']>1 else ''
    header=(title+'\n' if title else '')+path+part
    text='\n\n'.join(filter(None,[header,description,tags]))
    if f.get('mode')!='bot':
        meta={k:f[k] for k in ('id','name','path','size','created')}
        meta.update(part=n,count=f['count'],lengths=[len(title),len(description),len(tags)])
        text=prefix+text+'\n'+json.dumps(meta,ensure_ascii=False,separators=(',',':'))
    if len(text.encode('utf-16-le'))>2048:
        raise HTTPException(422,'کپشن تلگرام طولانی است، نام، مسیر یا توضیحات را کوتاه‌تر کن')
    return text


def recovered_annotations(text,meta):
    title,description,tags=meta.get('lengths',[0,0,0])
    if not all(type(n)==int and 0<=n<=1024 for n in (title,description,tags)):
        raise ValueError()
    body=text[len(prefix):].rsplit('\n',1)[0]
    content=body[:-tags-2] if tags else body
    return annotations(dict(title=body[:title],description=content[-description:] if description else '',
                            tags=body[-tags:] if tags else ''))


def install(app, require, data, read, write, limited):
    router = APIRouter(prefix='/api',dependencies=[Depends(require)])
    tmp = data/'parts'
    tmp.mkdir(exist_ok=True,mode=0o700)
    configured = bool(channel and os.getenv('TELEGRAM_API_ID') and os.getenv('TELEGRAM_API_HASH') and (data/'telegram.session').exists())
    if bot_mode:
        configured = bool(channel and os.getenv('TELEGRAM_BOT_TOKEN'))
    def state():
        snapshot = read()
        info = snapshot['data'] or {'files':{},'folders':[],'channel':channel}
        if info.get('channel') and channel and info['channel']!=channel:
            raise HTTPException(409,'کانال با آرشیو قبلی یکی نیست')
        info['channel'] = info.get('channel') or channel
        return snapshot['version'],info

    async def connect():
        global client,peer,bot
        if not configured:
            raise HTTPException(503,'ابتدا تلگرام را روی سرور تنظیم کن')
        if bot_mode:
            if bot is None:
                from bot_api import Bot
                bot = Bot(os.environ['TELEGRAM_BOT_TOKEN'])
            return
        if not client:
            client = TelegramClient(str(data/'telegram'),int(os.environ['TELEGRAM_API_ID']),
                                    os.environ['TELEGRAM_API_HASH'], proxy=telegram_proxy(), flood_sleep_threshold=0)
        if not client.is_connected():
            await client.connect()
        if not await client.is_user_authorized():
            raise HTTPException(503,'ورود به تلگرام را تجدید کن')
        if peer is None:
            dest = await client.get_entity(int(channel))
            if not isinstance(dest,Channel) or not dest.broadcast or dest.username:
                raise HTTPException(403,'کانال خصوصی لازم است')
            peer = dest

    def check_mode(f):
        if (f.get('mode')=='bot') != bot_mode:
            raise HTTPException(409,'برای این فایل روش اتصال قبلی را انتخاب کن')

    def get(info,uid):
        f = info['files'].get(uid)
        if not f:
            raise HTTPException(404,'فایل پیدا نشد')
        return f

    def include(info,path):
        segments = path.split('/')
        for i in range(len(segments)):
            p = '/'.join(segments[:i+1])
            if p and p not in info['folders']:
                info['folders'].append(p)

    def offset(f):
        path = tmp/(f['id']+'-'+str(len(f['parts'])))
        return sum(x['bytes'] for x in f['parts']) + (path.stat().st_size if path.exists() else 0)

    @router.get('/files')
    def listing():
        revision,info=state()
        return {'bot':bot_mode,'revision':revision,'configured':configured,'folders':info['folders'],'files':[
            dict(f,parts=[{'message':p['message'],'bytes':p['bytes']} for p in f['parts']],offset=f['size'] if f['ready'] else offset(f)) for f in info['files'].values()
        ],'channel':channel if configured else None}

    @router.post('/folder')
    async def mkdir(req:Request):
        path=folder((await req.json()).get('path'))
        async with lock:
            v,info=state()
            include(info,path)
            write(v,info)

    @router.post('/upload')
    async def start(req:Request):
        x=await req.json()
        async with lock:
            await connect()
            v,info=state()
            if type(x.get('size'))!=int or not 0<x['size']<=part_size*1000:
                raise HTTPException(422,'اندازه فایل نامعتبر است')
            if bot_mode:
                await bot.private_channel(channel)
            uid=uuid.uuid4().hex
            f=dict(id=uid,mode='bot' if bot_mode else 'personal',path=folder(x.get('path','')),name=valid_name(x.get('name')),
                   size=x['size'],created=int(time.time()),parts=[],ready=False,
                   original=valid_name(x.get('original',x.get('name'))),modified=x.get('modified'),
                   favorite=False,trash=False,partSize=part_size,count=(x['size']+part_size-1)//part_size)
            f.update(annotations(x))
            caption(f,f['count'])
            include(info,f['path'])
            info['files'][uid]=f
            write(v,info)
            return f

    @router.put('/upload/{uid}')
    async def chunk(uid:str, req:Request, start:int):
        raw=await limited(req,4*1024**2)
        async with lock:
            v,info=state()
            f=get(info,uid)
            check_mode(f)
            if f['ready'] or offset(f)!=start:
                raise HTTPException(409,'وضعیت آپلود را تازه کن')
            await connect()
            path=tmp/(f['id']+'-'+str(len(f['parts'])))
            done=sum(x['bytes'] for x in f['parts'])
            size=min(f['partSize'],f['size']-done)
            if start==done+size:
                raw=b''
            if start+len(raw)>done+size:
                raise HTTPException(422,'اندازه بخش نادرست است')
            with path.open('ab') as out:
                out.write(raw)
            if path.stat().st_size==size:
                n=len(f['parts'])+1
                name=f['name'] if f['count']==1 else f['name']+f'.part{n:04d}'
                if bot_mode:
                    f['parts'].append(await bot.send(channel,path,name,caption(f,n),size))
                else:
                    uploaded=await client.upload_file(str(path),file_name=name)
                    msg=await client.send_file(peer,uploaded,force_document=True,
                        caption=caption(f,n),parse_mode=None)
                    if not msg.document or msg.document.size!=size:
                        raise HTTPException(502,'تلگرام اندازه فایل را تأیید نکرد')
                    f['parts'].append({'message':msg.id,'bytes':size})
                f['ready']=done+size==f['size']
                write(v,info)
                path.unlink(missing_ok=True)
            return dict(offset=start+len(raw),ready=f['ready'])

    @router.patch('/files/{uid}')
    async def change(uid:str,req:Request):
        x=await req.json()
        async with lock:
            v,info=state()
            f=get(info,uid)
            for k in ('favorite','trash'):
                if k in x:
                    f[k]=bool(x[k])
            if any(k in x for k in ('name','path','title','description','tags')):
                check_mode(f)
                f['name']=valid_name(x.get('name',f['name']))
                f['path']=folder(x.get('path',f['path']))
                f.update(annotations(f | x))
                caption(f,f['count'])
                include(info,f['path'])
                await connect()
                for n,p in enumerate(f['parts'],1):
                    if bot_mode:
                        await bot.call('editMessageCaption',chat_id=channel,message_id=p['message'],caption=caption(f,n))
                        continue
                    try:
                        await client.edit_message(peer,p['message'],caption(f,n),parse_mode=None)
                    except errors.MessageNotModifiedError:
                        pass
            write(v,info)

    @router.delete('/upload/{uid}')
    async def cancel(uid:str):
        async with lock:
            v,info=state()
            f=get(info,uid)
            if f['ready']:
                raise HTTPException(409)
            if f['parts']:
                await connect()
                check_mode(f)
                if bot_mode:
                    for part in f['parts']:
                        await bot.call('deleteMessage',chat_id=channel,message_id=part['message'])
                else:
                    await client.delete_messages(peer,[p['message'] for p in f['parts']])
            for path in tmp.glob(uid+'-*'):
                path.unlink(missing_ok=True)
            del info['files'][uid]
            write(v,info)

    @router.get('/download/{uid}')
    async def download(uid:str,req:Request):
        _,info=state()
        f=get(info,uid)
        check_mode(f)
        if not f['ready']:
            raise HTTPException(409)
        async with lock:
            await connect()
        size=f['size']
        first,last=0,size-1
        headers={'Accept-Ranges':'bytes','Content-Disposition':"attachment; filename*=UTF-8''"+quote(f['name'],safe='')}
        requested=req.headers.get('range')
        if requested:
            match=re.fullmatch(r'bytes=(\d+)-(\d*)',requested)
            if not match:
                raise HTTPException(416)
            first=int(match[1])
            last=min(last,int(match[2] or last))
            if first>last:
                raise HTTPException(416)
            headers['Content-Range']=f'bytes {first}-{last}/{size}'
        headers['Content-Length']=str(last-first+1)
        async def stream():
            base=0
            for part in f['parts']:
                end=base+part['bytes']
                if end>first and last>=base:
                    if bot_mode:
                        async for piece in bot.read(part,max(first-base,0),min(last+1,end)-max(first,base)):
                            yield piece
                        base=end
                        continue
                    msg=await client.get_messages(peer,ids=part['message'])
                    if not msg or not msg.document or msg.document.size!=part['bytes']:
                        raise RuntimeError('Missing Telegram file')
                    pos=max(first-base,0)
                    remaining=min(last+1,end)-base-pos
                    async for piece in client.iter_download(msg.document,offset=pos,request_size=524288):
                        packet=bytes(piece[:remaining])
                        yield packet
                        remaining-=len(packet)
                        if not remaining:
                            break
                    if remaining:
                        raise RuntimeError('Incomplete Telegram file')
                base=end
        return StreamingResponse(stream(),status_code=206 if requested else 200,
                                 headers=headers,media_type='application/octet-stream')

    @router.post('/recover')
    async def recover():
        if bot_mode:
            raise HTTPException(409,'ربات به تاریخچه کانال دسترسی ندارد، از نسخه پشتیبان استفاده کن')
        async with lock:
            await connect()
            v,info=state()
            found={}
            async for msg in client.iter_messages(peer):
                text=msg.raw_text or ''
                if not msg.document or not text.startswith(prefix):
                    continue
                try:
                    meta=json.loads(text.rsplit('\n',1)[-1])
                    uid=meta['id']
                    if not re.fullmatch('[a-f0-9]{32}',uid) or uid in info['files']:
                        continue
                    if not all(type(meta[k])==int for k in ('size','count','part','created')):
                        continue
                    if not 1<=meta['part']<=meta['count']<=1000:
                        continue
                    item=found.setdefault(uid,dict(id=uid,name=valid_name(meta['name']),path=folder(meta['path']),
                         created=meta['created'],size=meta['size'],count=meta['count'],parts={},ready=True,trash=False,favorite=False,**recovered_annotations(text,meta)))
                    item['parts'].setdefault(meta['part'],{'message':msg.id,'bytes':msg.document.size})
                except (KeyError,ValueError,TypeError,HTTPException):
                    continue
            before=len(info['files'])
            for uid,f in found.items():
                if sorted(f['parts'])!=list(range(1,f['count']+1)):
                    continue
                f['parts']=[f['parts'][n] for n in sorted(f['parts'])]
                if sum(p['bytes'] for p in f['parts'])==f['size']:
                    include(info,f['path'])
                    info['files'][uid]=f
            write(v,info)
            return {'added':len(info['files'])-before}

    app.include_router(router)
