import json,time,base64,uuid
from contextlib import closing
from urllib.parse import urlsplit,parse_qs

def install(s):
 oldinit,oldget,oldpost=s.init,s.Handler.do_GET,s.Handler.do_POST
 def init():
  oldinit()
  with closing(s.connect()) as c,c:
   c.executescript('''CREATE TABLE IF NOT EXISTS msg_rooms(room TEXT PRIMARY KEY,title TEXT,owner INTEGER);
CREATE TABLE IF NOT EXISTS msg_members(room TEXT,uid INTEGER,seen INTEGER DEFAULT 0,pinned INTEGER DEFAULT 0,archived INTEGER DEFAULT 0,PRIMARY KEY(room,uid));
CREATE TABLE IF NOT EXISTS msg_items(id INTEGER PRIMARY KEY,room TEXT,sender INTEGER,body TEXT,kind TEXT,filename TEXT,mime TEXT,payload TEXT,reply_id INTEGER,edited INTEGER DEFAULT 0,deleted INTEGER DEFAULT 0,date TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS msg_presence(uid INTEGER PRIMARY KEY,stamp INTEGER);
CREATE TABLE IF NOT EXISTS msg_reactions(mid INTEGER,uid INTEGER,emoji TEXT,PRIMARY KEY(mid,uid));''')
 def member(c,r,u):return c.execute('SELECT 1 FROM msg_members WHERE room=? AND uid=?',(r,u)).fetchone()
 def handle(h,write):
  u=h.user()
  if not u:return h.reply(401,{'error':'Войдите'})
  try:
   q=parse_qs(urlsplit(h.path).query);d={}
   if write:
    if h.headers.get('Origin') not in s.allowed_origins() or h.headers.get('Sec-Fetch-Site')=='cross-site':return h.reply(403,{'error':'Нет доступа'})
    n=int(h.headers.get('Content-Length','0'))
    if not 0<n<=42000000:raise ValueError()
    d=json.loads(h.rfile.read(n))
   op=d.get('op','');r=str(d.get('room',q.get('room',[''])[0]));now=int(time.time())
   with closing(s.connect()) as c,c:
    c.execute('BEGIN IMMEDIATE');c.execute('INSERT INTO msg_presence(uid,stamp) VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET stamp=excluded.stamp',(u,now))
    if op=='create':
     ids=sorted(set([u]+[int(x) for x in d['members']]))
     if not 2<=len(ids)<=30 or any(not c.execute('SELECT 1 FROM users WHERE id=?',(i,)).fetchone() for i in ids):raise ValueError()
     group=bool(d.get('group'));r=uuid.uuid4().hex if group else 'dm-'+ '-'.join(map(str,ids))
     if not group and len(ids)!=2:raise ValueError()
     title=str(d.get('title','')).strip()[:80] if group else ''
     if group and not title:raise ValueError()
     c.execute('INSERT OR IGNORE INTO msg_rooms VALUES(?,?,?)',(r,title,u))
     for i in ids:c.execute('INSERT OR IGNORE INTO msg_members(room,uid) VALUES(?,?)',(r,i))
     return h.reply(200,{'room':r})
    if not r:
     rooms=[]
     for row in c.execute('SELECT r.*,m.seen,m.pinned,m.archived FROM msg_rooms r JOIN msg_members m ON r.room=m.room WHERE m.uid=?',(u,)):
      a=dict(row);rid=a['room'];peers=[dict(x) for x in c.execute('SELECT users.id,users.name,users.username,users.avatar,users.avatar_bg,users.banner,CASE WHEN users.avatar_photo IS NULL THEN 0 ELSE 1 END AS has_photo,COALESCE(p.stamp,0) AS stamp FROM msg_members m JOIN users ON users.id=m.uid LEFT JOIN msg_presence p ON p.uid=users.id WHERE m.room=? AND m.uid<>?',(rid,u))];a['peers']=peers;a['title']=a['title'] or ', '.join(x['name'] for x in peers);last=c.execute('SELECT id,body,kind,date FROM msg_items WHERE room=? AND deleted=0 ORDER BY id DESC LIMIT 1',(rid,)).fetchone();a['last']=dict(last) if last else None;a['unread']=c.execute('SELECT COUNT(*) FROM msg_items WHERE room=? AND id>? AND sender<>? AND deleted=0',(rid,a['seen'],u)).fetchone()[0];rooms.append(a)
     return h.reply(200,{'rooms':rooms,'people':[dict(x) for x in c.execute('SELECT id,name,username,avatar FROM users WHERE id<>?',(u,))]})
    if not member(c,r,u):return h.reply(403,{'error':'Нет доступа к переписке'})
    if op=='send':
     body=str(d.get('body','')).strip();kind=d.get('kind','text');payload=d.get('payload','');filename=str(d.get('filename',''))[:180];mime=str(d.get('mime',''))[:100];reply=d.get('reply_id')
     if len(body)>4000 or kind not in ('text','image','video','audio','voice','file') or (not body and not payload):raise ValueError()
     if kind=='text' and payload:raise ValueError()
     if kind!='text':
      raw=base64.b64decode(payload,validate=True)
      if not raw or len(raw)> {'image':10000000,'video':30000000,'audio':20000000,'voice':10000000,'file':20000000}[kind]:raise ValueError()
      if kind in ('image','video','audio','voice') and mime.split(';')[0] not in {'image':['image/jpeg','image/png','image/webp','image/gif'],'video':['video/mp4','video/webm','video/quicktime'],'audio':['audio/mpeg','audio/wav','audio/ogg','audio/webm','audio/mp4'],'voice':['audio/webm','audio/ogg','audio/mp4']}[kind]:raise ValueError()
     if reply and not c.execute('SELECT 1 FROM msg_items WHERE room=? AND id=?',(r,reply)).fetchone():raise ValueError()
     c.execute('INSERT INTO msg_items(room,sender,body,kind,filename,mime,payload,reply_id) VALUES(?,?,?,?,?,?,?,?)',(r,u,body,kind,filename,mime,payload,reply))
    elif op in ('edit','delete','react'):
     mid=int(d['id']);m=c.execute('SELECT sender FROM msg_items WHERE room=? AND id=? AND deleted=0',(r,mid)).fetchone()
     if not m or (op!='react' and m[0]!=u):return h.reply(403,{'error':'Нет доступа'})
     if op=='edit':
      body=str(d['body']).strip()
      if not 1<=len(body)<=4000:raise ValueError()
      c.execute('UPDATE msg_items SET body=?,edited=1 WHERE id=?',(body,mid))
     elif op=='delete':c.execute("UPDATE msg_items SET deleted=1,payload='',body='' WHERE id=?",(mid,))
     else:
      emoji=d['emoji']
      if emoji not in ('👍','❤️','😂','🔥',''):raise ValueError()
      c.execute('DELETE FROM msg_reactions WHERE mid=? AND uid=?',(mid,u))
      if emoji:c.execute('INSERT INTO msg_reactions VALUES(?,?,?)',(mid,u,emoji))
    elif op in ('pinned','archived'):c.execute('UPDATE msg_members SET '+op+'=? WHERE room=? AND uid=?',(int(bool(d['value'])),r,u))
    if 'media' in q:
     m=c.execute('SELECT payload,mime,kind FROM msg_items WHERE room=? AND id=? AND deleted=0',(r,int(q['media'][0]))).fetchone()
     if not m or not m[0]:return h.reply(404,{'error':'Нет файла'})
     raw=base64.b64decode(m[0]);h.send_response(200);h.send_header('Content-Type',m[1].split(';')[0] if m[2]!='file' else 'application/octet-stream');h.send_header('Content-Disposition','attachment' if m[2]=='file' else 'inline');h.send_header('X-Content-Type-Options','nosniff');h.send_header('Cache-Control','private, no-store');h.send_header('Content-Length',str(len(raw)));h.end_headers();h.wfile.write(raw);return
    rows=[dict(x) for x in c.execute('SELECT m.id,m.sender,m.body,m.kind,m.filename,m.mime,m.reply_id,m.edited,m.deleted,m.date,users.name,users.banner,users.username,users.avatar,users.avatar_bg,CASE WHEN users.avatar_photo IS NULL THEN 0 ELSE 1 END AS has_photo FROM msg_items m LEFT JOIN users ON users.id=m.sender WHERE m.room=? ORDER BY m.id DESC LIMIT 100',(r,))];rows.reverse()
    for x in rows:x['reactions']=[y[0] for y in c.execute('SELECT emoji FROM msg_reactions WHERE mid=?',(x['id'],))];x['read']=bool(c.execute('SELECT 1 FROM msg_members WHERE room=? AND uid<>? AND seen>=?',(r,u,x['id'])).fetchone())
    if rows:c.execute('UPDATE msg_members SET seen=CASE WHEN seen<? THEN ? ELSE seen END WHERE room=? AND uid=?',(rows[-1]['id'],rows[-1]['id'],r,u))
    return h.reply(200,{'messages':rows})
  except (ValueError,TypeError,KeyError,AttributeError):return h.reply(400,{'error':'Некорректные данные или размер вложения'})
 def get(h):return handle(h,False) if urlsplit(h.path).path=='/api/messenger' else oldget(h)
 def post(h):return handle(h,True) if h.path=='/api/messenger' else oldpost(h)
 s.init=init;s.Handler.do_GET=get;s.Handler.do_POST=post
