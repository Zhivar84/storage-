if(document.documentElement.hasAttribute('data-hub')){
 const homeLink=document.createElement('a')
 homeLink.href='/'
 homeLink.textContent='برگشت به خانه'
 homeLink.style.cssText='color:inherit;text-decoration:none;font-size:12px;padding:8px;white-space:nowrap'
 const attach=()=>{const el=document.querySelector('.brand');if(el&&!el.contains(homeLink))el.append(homeLink)}
 new MutationObserver(attach).observe(document.getElementById('head'),{childList:true})
}
const $=id=>document.getElementById(id), I=k=>icons[k], fa=s=>String(s).replace(/\d/g,d=>'۰۱۲۳۴۵۶۷۸۹'[d]),esc=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;')
const B=(fn,label='',icon='',cls='',hint=label)=>`<button type="button" class="${cls}" onclick="${fn}" aria-label="${hint}" title="${hint}">${icon?I(icon):''}${label}</button>`
const modal=$('modal'),row=(a,b='')=>`<div class="row">${a}${b}</div>`,flex=(...args)=>`<div class="flex">${args.join('')}</div>`
function pop(title,content){modal.className='';modal.removeAttribute('style');modal.innerHTML=row(`<h2>${title}</h2>`,B('modal.close()','','x','','بستن'))+content;if(!modal.open)modal.showModal()}

const labels=['خانه','فایل‌ها','آپلودها','دانلودها','منتخب‌ها','زباله‌دان','تنظیمات'],nav=['layout-dashboard','folders','cloud-upload','cloud-download','star','trash-2','settings-2']
let page=0,path='',query='',store={files:[],folders:[]},queue=[],running=false,downloads=[],timer
const size=n=>{let i=Math.min(4,Math.floor(Math.log(Math.max(1,n))/Math.log(1024)));return `<bdi>${(n/1024**i).toLocaleString('fa-IR',{maximumFractionDigits:2})} ${['B','KB','MB','GB','TB'][i]}</bdi>`}
function notify(text){let el=modal.open?$('dialogError'):$('toast');if(!el)el=$('toast');el.hidden=false;el.textContent=text;clearTimeout(timer);timer=setTimeout(()=>el.hidden=true,5500)}
async function api(url,method='GET',body){
 const res=await fetch('./api/'+url,{method,headers:{'X-App':'Storage'},body:body instanceof Blob?body:JSON.stringify(body)})
 if(res.status===401){location.reload();throw Error('دوباره وارد شو')}
 if(!res.ok){const obj=await res.json().catch(()=>({}));throw Error(typeof obj.detail==='string'&&obj.detail!=='Internal Server Error'?obj.detail:'ارتباط با تلگرام یا سرور برقرار نشد')}
 return res.status===204?null:res.json()
}
window.onunhandledrejection=e=>{e.preventDefault();notify(e.reason.message)}
async function refresh(){store=await api('files');store.files.sort((a,b)=>b.created-a.created);render()}
function go(i,p=''){page=i;path=p;query='';modal.close();render();scrollTo(0,0)}
function menu(){pop('Storage',`<div class="launcher">${labels.map((n,i)=>B('go('+i+')',n,nav[i])).join('')}${B('choose()','آپلود','plus')}${B('logout()','خروج','log-out')}</div>`)}
async function logout(){if(running&&!confirm('آپلود قطع شود؟'))return;await api('logout','POST');location.replace('/')}
function choose(){modal.close();if(!store.configured){go(6);notify('اتصال تلگرام هنوز تنظیم نشده');return}$('pick').click()}
function icon(name){
 const ext=name.split('.').pop().toLowerCase()
 return ['jpg','png','gif','webp','jpeg'].includes(ext)?'image':['mp4','mkv','mov'].includes(ext)?'film':['mp3','wav','ogg'].includes(ext)?'music':['zip','rar','7z'].includes(ext)?'archive':'file-text'
}
const active=()=>store.files.filter(f=>f.ready&&!f.trash),empty=x=>`<div class="empty">${x}</div>`
function folders(){
 let prefix=path?path+'/':''
 return '<div class="shelf">'+store.folders.map((p,i)=>p.startsWith(prefix)&&!p.slice(prefix.length).includes('/')?B('go(1,store.folders['+i+'])',esc(p.slice(prefix.length)),'folder','glass',esc(p)):'').join('')+'</div>'
}
function fileRow(f){
 let i=store.files.indexOf(f)
 return `<div class="line"><i class="symbol" style="--c:#95caff">${I(icon(f.name))}</i><span dir="auto">${esc(f.title||f.name)}<small dir="rtl">${f.title?esc(f.name)+" · ":""}${size(f.size)} · ${esc(f.path||'خانه')} · ${new Date(f.created*1000).toLocaleDateString('fa-IR')}</small></span>${f.trash?B('patch('+i+',{trash:false})','بازیابی','undo-2'):flex(B('patch('+i+',{favorite:'+!f.favorite+'})','','star',f.favorite?'fav':'','منتخب'),B('getFile('+i+')','','download','','دانلود'),B('details('+i+')','','ellipsis','','جزئیات'))}</div>`
}
function overview(){
 let files=active()
 return `<div class="hero"><small>حجم فایل‌های من</small><div>${size(files.reduce((s,f)=>s+f.size,0))}</div>${flex(B('choose()','آپلود فایل','cloud-upload','primary'),B('newFolder()','پوشه جدید','folder-plus','glass'))}</div><div class="summary">${[files.length,store.folders.length,files.filter(f=>f.favorite).length].map((n,i)=>`<button onclick="go(${i===2?4:1})"><span>${I(['file','folder','star'][i])}${['فایل‌ها','پوشه‌ها','منتخب‌ها'][i]}</span><strong>${fa(n)}</strong></button>`).join('')}</div>
<div class="split"><section>${row('<h2>فایل‌های اخیر</h2>',B('go(1)','همه فایل‌ها','arrow-left','link'))}${files.slice(0,6).map(fileRow).join('')||dropZone()}</section><section class="insights">${row('<h2>پوشه‌ها</h2>',B('newFolder()','','plus','glass','پوشه جدید'))}${folders()}${store.folders.length?'':empty('هنوز پوشه‌ای نساختی')}<hr>${B('go(6)',store.configured?'تنظیمات تلگرام':'راه‌اندازی تلگرام','send','outline')}</section></div>`
}
const dropZone=()=>B('choose()','برای انتخاب فایل کلیک کن یا فایل رو اینجا رها کن','cloud-upload','drop')
function listing(){
 let list=active().filter(f=>query?[f.name,f.path,f.title,f.description,f.tags].join(' ').toLowerCase().includes(query.toLowerCase()):f.path===path)
 return (query?'':folders())+(list.map(fileRow).join('')||(query?empty('چیزی پیدا نشد'):dropZone()))
}
function render(){
 document.body.dataset.page=page
 $('side').innerHTML=labels.map((x,i)=>B('go('+i+')',`<span>${x}</span>`,nav[i],page===i?'current':'',x)).join('')
 $('head').innerHTML=row(flex(B('menu()','','grip','glass','فهرست'),'<div class="brand">'+I('cloud')+'Storage</div>'),flex(B("go(1);$('q').focus()",'','search','glass','جستجو'),B('go(2)',running?fa(queue.length):'','cloud-upload','glass','صف آپلود'),B('go(6)','','settings-2','glass','تنظیمات')))
 let title=row('<h1>'+labels[page]+'</h1>',page===1?flex(B('choose()','آپلود','plus','primary'),B('newFolder()','','folder-plus','glass','پوشه جدید')):B('refresh()','','refresh-cw','glass','تازه‌سازی'))
 let body
 if(page===0)body=overview()
 if(page===1)body=`<div class="tools">${B("go(1)",'همه فایل‌ها','folders','outline')}${path?B('parentFolder()',esc(path),'chevron-right','glass'):''}</div><input id="q" value="${esc(query)}" placeholder="جستجو در نام، پوشه، توضیحات و هشتگ‌ها" oninput="query=this.value;$('items').innerHTML=listing()"><div id="items">${listing()}</div>`
 if(page===2)body=dropZone()+'<div id="progress"></div>'+store.files.filter(f=>!f.ready&&!queue.some(x=>x.uid===f.id)).map(f=>`<div class="line"><span>${esc(f.name)}<small>${size(f.offset)} از ${size(f.size)}</small></span>${B('resume('+store.files.indexOf(f)+')','ادامه','play')}${B('cancelUpload('+store.files.indexOf(f)+')','','trash-2','','لغو آپلود')}</div>`).join('')
 if(page===3)body='<p>درخواست‌های این نشست · وضعیت نهایی را در دانلودهای مرورگر ببین.</p>'+downloads.map(id=>active().find(f=>f.id===id)).filter(Boolean).map(fileRow).join('')
 if(page===4)body=active().filter(f=>f.favorite).map(fileRow).join('')||empty('با ستاره کنار فایل، آن را به منتخب‌ها اضافه کن')
 if(page===5)body='<p>فایل‌های این بخش در کانال تلگرام باقی می‌مانند.</p>'+store.files.filter(f=>f.trash).map(fileRow).join('')
 if(page===6)body=`<section class="card"><h2>کانال تلگرام</h2><p>${store.configured?(store.bot?'ربات · ':'حساب شخصی · ')+esc(store.channel):'متصل نیست · روی سرور دستور زیر را اجرا کن و سپس سرویس را دوباره راه‌اندازی کن.'}</p>${store.configured?store.bot?'<p>فایل‌های بزرگ در بخش‌های حداکثر ۱۸ مگابایتی ذخیره و هنگام دانلود از سایت یکپارچه می‌شوند. برای بازیابی فهرست، نسخهٔ پشتیبان سرور را نگه دار.</p>':B('recover()','بازیابی فهرست از کانال','refresh-cw','outline'):`<pre dir="ltr">${document.documentElement.hasAttribute('data-hub')?'sudo zhivar telegram':'python telegram_setup.py'}</pre>`}<hr><p>نام و مسیر پوشه در توضیح هر پیام ثبت می‌شود. کلیدها و نشست فقط روی سرور نگهداری می‌شوند.</p>${B('logout()','خروج از حساب','log-out','outline')}</section>`
 $('view').innerHTML=(page?title:'')+body
 progress()
}
function parentFolder(){go(1,path.split('/').slice(0,-1).join('/'))}
async function recover(){notify('در حال بررسی کانال…');let x=await api('recover','POST');await refresh();notify(fa(x.added)+' فایل بازیابی شد')}
function getFile(i){let f=store.files[i];downloads.unshift(f.id);let a=document.createElement('a');a.href='./api/download/'+f.id;a.download=f.name;a.click()}
async function patch(i,x){await api('files/'+store.files[i].id,'PATCH',x);modal.close();await refresh()}
function form(title,html,fn){pop(title,'<form id="edit">'+html+'<p class="danger" id="dialogError"></p><button class="primary">ذخیره</button></form>');$('edit').onsubmit=async e=>{e.preventDefault();await fn(Object.fromEntries(new FormData(e.target)));modal.close()}}
function newFolder(){form('پوشه جدید',`<label>مسیر پوشه<input required autofocus name="path" value="${esc(path?path+'/':'')}" placeholder="اسناد/شخصی"></label>`,async x=>{await api('folder','POST',x);await refresh();go(1,x.path.split('/').map(y=>y.trim()).filter(Boolean).join('/'))})}
function details(i){
 let f=store.files[i]
 let links=!store.channel?'':f.parts.map((x,j)=>`<a href="https://t.me/c/${store.channel.slice(4)}/${x.message}" target="_blank" rel="noopener noreferrer">تلگرام ${f.parts.length>1?fa(j+1):''}</a>`).join(' ')
 form('جزئیات فایل',`<label>نام فایل<input required name="name" value="${esc(f.name)}"></label><label>مسیر پوشه<input name="path" list="paths" value="${esc(f.path)}"></label><datalist id="paths">${store.folders.map(p=>`<option value="${esc(p)}"></option>`).join('')}</datalist>${captionFields(f)}${row('<div>'+links+'</div>',B('patch('+i+',{trash:true})','زباله‌دان','trash-2','danger'))}`,x=>patch(i,x))
}
function captionFields(f={},key=''){
 return `<div class="captionFields">
 <label>عنوان پست<input name="${key}title" dir="auto" maxlength="160" placeholder="مثلاً گزارش سفر شمال" value="${esc(f.title||'')}"></label>
 <label>توضیحات<textarea name="${key}description" dir="auto" rows="3" maxlength="1024" placeholder="چیزی دربارهٔ این فایل بنویس…">${esc(f.description||'')}</textarea></label>
 <label>هشتگ‌ها<input name="${key}tags" dir="auto" maxlength="1024" placeholder="#سفر #تابستان" value="${esc(f.tags||'')}"></label>
 <small>این سه فیلد اختیاری‌اند. هشتگ‌ها را با فاصله یا ویرگول جدا کن.</small></div>`
}
function add(files){
 if(!store.configured)return choose()
 const chosen=Array.from(files)
 if(!chosen.length)return
 const dest=page===1?path:''
 const entries=chosen.map((file,i)=>{
   const key=i+'-'
   const fields=`<label>نام فایل<input required dir="auto" name="${key}name" value="${esc(file.name)}"></label>`+captionFields({},key)
   return chosen.length===1?fields:`<details class="fileCaption" ${i?'':'open'}><summary>${esc(file.name)}</summary>${fields}</details>`
 }).join('')
 form('آپلود به تلگرام',`<label>پوشه مقصد<input name="path" value="${esc(dest)}" list="folders" placeholder="خانه"></label>
 <datalist id="folders">${store.folders.map(p=>`<option value="${esc(p)}"></option>`).join('')}</datalist>${entries}`,async x=>{
   const pending=chosen.map((file,i)=>({file,path:x.path,name:x[i+'-name'],title:x[i+'-title'],description:x[i+'-description'],tags:x[i+'-tags']}))
   queue.push(...pending)
   go(2);run()
 })
 $('edit').querySelector('.primary').textContent='شروع آپلود'
}
function progress(){if($('progress'))$('progress').innerHTML=queue.map(q=>`<p>${esc(q.name)} · ${fa(Math.floor(100*(q.offset||0)/(q.file.size||1)))}٪</p><progress value="${q.offset||0}" max="${q.file.size}"></progress>`).join('')}
async function run(){
 if(running)return
 running=true;render()
 while(queue.length){
  let q=queue[0]
  try{
   if(!q.uid){let f=await api('upload','POST',{name:q.name,path:q.path,title:q.title,description:q.description,tags:q.tags,size:q.file.size,original:q.file.name,modified:q.file.lastModified});q.uid=f.id;q.offset=0;q.partSize=f.partSize}
   let done=false
   while(!done){
    let end=Math.min(q.file.size,q.offset+4194304,q.offset+q.partSize-q.offset%q.partSize)
    let result=await api('upload/'+q.uid+'?start='+q.offset,'PUT',q.file.slice(q.offset,end))
    q.offset=result.offset;done=result.ready;progress()
   }
   notify('در تلگرام ذخیره شد')
  }catch(e){notify(q.name+' · '+e.message)}
  queue.shift()
 }
 running=false;await refresh()
}
function resume(i){
 let f=store.files[i],input=document.createElement('input');input.type='file'
 input.onchange=()=>{let file=input.files[0];if(file.size!==f.size||file.name!==(f.original||f.name)||(f.modified&&file.lastModified!==f.modified))return notify('همان فایل اولیه را انتخاب کن');queue.push({file,name:f.name,uid:f.id,offset:f.offset,partSize:f.partSize});run()}
 input.click()
}
async function cancelUpload(i){if(confirm('آپلود ناقص و بخش‌های ارسال‌شده حذف شوند؟')){await api('upload/'+store.files[i].id,'DELETE');await refresh()}}
document.body.insertAdjacentHTML('beforeend','<input hidden type="file" id="pick" multiple>')
$('pick').onchange=e=>{add(e.target.files);e.target.value=''}
document.ondragover=e=>e.preventDefault()
document.ondrop=e=>{e.preventDefault();if(!modal.open&&e.dataTransfer.files.length)add(e.dataTransfer.files)}
window.addEventListener('pageshow',e=>{if(!document.documentElement.hasAttribute('data-hub')&&e.persisted&&!running)location.reload()})
window.onbeforeunload=e=>{if(running){e.preventDefault();e.returnValue=''}}
if(location.protocol==='file:')$('view').textContent='Storage به اجرای سرور نیاز دارد.'
else refresh()

if(document.documentElement.hasAttribute('data-hub')){
 window.hubBusy=()=>running||modal.open
 window.hubSync=async revision=>{
   if(window.hubBusy()||(revision===store.revision&&store.configured&&page!==6)||document.activeElement?.matches('input'))return
   const next=await api('files')
   if(window.hubBusy()||document.activeElement?.matches('input')||next.revision<store.revision||(next.revision===store.revision&&next.configured===store.configured&&next.bot===store.bot&&next.channel===store.channel))return
   store=next
   store.files.sort((a,b)=>b.created-a.created)
   render()
 }
}
