import hmac, re, base64, binascii, sqlite3, time, secrets, datetime, os, json
from contextlib import closing
from pathlib import Path
DEVICES=[('GC-01','Главный корпус',20,35),('GC-02','Корпус А',70,25),('GC-03','Спортивный корпус',48,78)]
def install(s):
 if not __debug__: raise RuntimeError("Run without -O")
 oldinit,oldstate,oldget,oldpost,olduser=s.init,s.state,s.Handler.do_GET,s.Handler.do_POST,s.Handler.user
 def init():
  oldinit()
  with closing(s.connect()) as c,c:
   for col,typ in [('role',"TEXT DEFAULT 'student'"),('blocked','INTEGER DEFAULT 0'),('blocked_until','INTEGER DEFAULT 0'),('avatar',"TEXT DEFAULT '🌱'")]:
    if col not in [r['name'] for r in c.execute('PRAGMA table_info(users)')]: c.execute(f'ALTER TABLE users ADD COLUMN {col} {typ}')
   for col,typ in [('username',"TEXT COLLATE NOCASE"),('avatar_bg',"TEXT DEFAULT '#d1fae5'"),('avatar_photo','TEXT'),('banner',"TEXT DEFAULT ''")]:
    if col not in [r['name'] for r in c.execute('PRAGMA table_info(users)')]: c.execute(f'ALTER TABLE users ADD COLUMN {col} {typ}')
   c.execute('CREATE UNIQUE INDEX IF NOT EXISTS unique_username ON users(username COLLATE NOCASE)')
   email=os.environ.get('GC_OWNER_EMAIL','').strip().lower()
   if email and not c.execute("SELECT 1 FROM users WHERE role='owner'").fetchone():
    c.execute("UPDATE users SET role='owner' WHERE email=?",(email,))
   c.executescript('''CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY,name TEXT,x INTEGER,y INTEGER,online INTEGER DEFAULT 1,fill REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS notices(id INTEGER PRIMARY KEY,uid INTEGER,body TEXT,seen INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS dm(id INTEGER PRIMARY KEY,sender INTEGER,recipient INTEGER,body TEXT,date TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,title TEXT,date TEXT);
CREATE TABLE IF NOT EXISTS attendance(uid INTEGER,event INTEGER,PRIMARY KEY(uid,event));
CREATE TABLE IF NOT EXISTS claims(uid INTEGER,period TEXT,bonus INTEGER,PRIMARY KEY(uid,period));
CREATE TABLE IF NOT EXISTS tickets(token TEXT PRIMARY KEY,uid INTEGER,device TEXT,expires INTEGER);
CREATE TABLE IF NOT EXISTS adjustments(uid INTEGER,delta INTEGER,admin INTEGER,reason TEXT,date TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS coin_adjustments(uid INTEGER,delta INTEGER,admin INTEGER,reason TEXT,date TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS point_adjustments(uid INTEGER,delta INTEGER,admin INTEGER,reason TEXT,date TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS audit(admin INTEGER,operation TEXT,target INTEGER,date TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS guard(uid INTEGER PRIMARY KEY,last INTEGER);
''')
   c.executemany('INSERT OR IGNORE INTO devices(id,name,x,y) VALUES(?,?,?,?)',DEVICES)
   if not c.execute('SELECT 1 FROM events').fetchone(): c.execute('INSERT INTO events(title,date) VALUES(?,?)',('Демо: экологическая акция ЯГТУ',(datetime.date.today()+datetime.timedelta(days=7)).isoformat()))
   c.executemany('UPDATE devices SET name=? WHERE id=?',[(x[1],x[0]) for x in DEVICES])

 def user(h):
  uid=olduser(h)
  with closing(s.connect()) as c: r=c.execute("SELECT blocked OR blocked_until>CAST(strftime('%s','now') AS INTEGER) FROM users WHERE id=?",(uid,)).fetchone()
  return uid if r and not r[0] else None
 def periods():
  d=datetime.date.today(); return [(d.isoformat(),d.isoformat(),1,10,'День'),('week-'+str(d.isocalendar()[:2]),(d-datetime.timedelta(days=d.weekday())).isoformat(),3,50,'Неделя')]
 def state(uid):
  d=oldstate(uid)
  with closing(s.connect()) as c:
   d['user'].update(dict(c.execute('SELECT id,role,avatar,username,avatar_bg,banner,avatar_photo IS NOT NULL AS has_photo FROM users WHERE id=?',(uid,)).fetchone()))
   d['coins']+=c.execute('SELECT COALESCE(SUM(bonus),0) FROM claims WHERE uid=?',(uid,)).fetchone()[0]
   d['devices']=[dict(r) for r in c.execute('SELECT * FROM devices ORDER BY id')]; d['events']=[dict(r) for r in c.execute('SELECT *, EXISTS(SELECT 1 FROM attendance WHERE uid=? AND event=events.id) joined FROM events ORDER BY date',(uid,))]
   d['notices']=[dict(r) for r in c.execute('SELECT * FROM notices WHERE uid=? ORDER BY id DESC LIMIT 50',(uid,))]
   d['people']=[dict(r) for r in c.execute('SELECT id,name,avatar,username,avatar_bg,banner,avatar_photo IS NOT NULL AS has_photo FROM users WHERE id<>? AND blocked=0',(uid,))]
   d['tasks']=[dict(key=k,label=l,target=t,bonus=b,progress=c.execute('SELECT COALESCE(SUM(kg),0) FROM actions WHERE user_id=? AND date>=?',(uid,start)).fetchone()[0],claimed=bool(c.execute('SELECT 1 FROM claims WHERE uid=? AND period=?',(uid,k)).fetchone())) for k,start,t,b,l in periods()]
   for col in ['faculty','group_name']: d[col]=[list(r) for r in c.execute(f"SELECT {col},COALESCE(SUM(points),0) total FROM users LEFT JOIN actions ON users.id=actions.user_id WHERE {col}<>'' GROUP BY {col} ORDER BY total DESC")]
   d['stats']=[list(r) for r in c.execute('SELECT substr(date,1,10),SUM(kg) FROM actions WHERE user_id=? GROUP BY 1 ORDER BY 1 DESC LIMIT 366',(uid,))][::-1]
  with closing(s.connect()) as c:
   d['points']+=c.execute('SELECT COALESCE(SUM(delta),0) FROM point_adjustments WHERE uid=?',(uid,)).fetchone()[0]
   d['points']+=c.execute('SELECT COALESCE(SUM(delta),0) FROM adjustments WHERE uid=?',(uid,)).fetchone()[0]
   d['leaders']=[list(r) for r in c.execute('SELECT name, COALESCE((SELECT SUM(points) FROM actions WHERE user_id=users.id),0)+COALESCE((SELECT SUM(delta) FROM adjustments WHERE uid=users.id),0)+COALESCE((SELECT SUM(delta) FROM point_adjustments WHERE uid=users.id),0) AS total FROM users ORDER BY total DESC,id')]
   d['leader_profiles']=[dict(r) for r in c.execute('SELECT id,name,avatar,username,avatar_bg,banner,avatar_photo IS NOT NULL AS has_photo FROM users ORDER BY COALESCE((SELECT SUM(points) FROM actions WHERE user_id=users.id),0)+COALESCE((SELECT SUM(delta) FROM adjustments WHERE uid=users.id),0)+COALESCE((SELECT SUM(delta) FROM point_adjustments WHERE uid=users.id),0) DESC,id')]
  d['level']=sum(d['points']>=x for x in [0,100,300,750,1500,3000]); return d
 oldbalance=s.balance
 def balance(c,uid): return oldbalance(c,uid)+c.execute('SELECT COALESCE(SUM(delta),0) FROM coin_adjustments WHERE uid=?',(uid,)).fetchone()[0]+c.execute('SELECT COALESCE(SUM(delta),0) FROM adjustments WHERE uid=?',(uid,)).fetchone()[0]+c.execute('SELECT COALESCE(SUM(bonus),0) FROM claims WHERE uid=?',(uid,)).fetchone()[0]
 # oldstate already uses updated balance
 def finalstate(uid):
  d=state(uid)
  with closing(s.connect()) as c: d['coins']=balance(c,uid)
  return d
 def points(c,uid):
  return sum(c.execute(f'SELECT COALESCE(SUM({field}),0) FROM {table} WHERE {key}=?',(uid,)).fetchone()[0] for table,field,key in [('actions','points','user_id'),('adjustments','delta','uid'),('point_adjustments','delta','uid')])
 def get(h):
  from urllib.parse import urlsplit
  h.path=urlsplit(h.path).path
  if h.path.startswith('/avatar/'):
   if not h.user():return h.reply(401,{'error':'Войдите'})
   key=h.path[8:]
   if not key.isdecimal():return h.reply(404,{})
   with closing(s.connect()) as c:r=c.execute('SELECT avatar_photo FROM users WHERE id=?',(int(key),)).fetchone()
   if not r or not r[0]:return h.reply(404,{})
   b=base64.b64decode(r[0]);h.send_response(200);h.send_header('Content-Type','image/jpeg');h.send_header('X-Content-Type-Options','nosniff');h.send_header('Cache-Control','no-store');h.send_header('Content-Length',str(len(b)));h.end_headers();h.wfile.write(b);return
  if h.path.startswith('/qr/'):
   name=h.path[4:];
   if name not in [x[0]+'.svg' for x in DEVICES]: return h.reply(404,{})
   b=(s.ROOT/'frontend'/'qr'/name).read_bytes();h.send_response(200);h.send_header('Content-Type','image/svg+xml');h.send_header('Content-Length',str(len(b)));h.end_headers();h.wfile.write(b);return
  if h.path not in ['/api/dm','/api/admin']: return oldget(h)
  uid=h.user()
  if not uid:return h.reply(401,{'error':'Войдите'})
  with closing(s.connect()) as c:
   if h.path=='/api/admin':
    if c.execute('SELECT role FROM users WHERE id=?',(uid,)).fetchone()[0] not in ('owner','admin','moderator'):return h.reply(403,{'error':'Нет доступа'})
    return h.reply(200,{'users':[dict(r,coins=balance(c,r['id']),points=points(c,r['id'])) for r in c.execute('SELECT id,name,email,blocked,blocked_until,role FROM users')],'audit':[dict(r) for r in c.execute('SELECT * FROM audit ORDER BY rowid DESC LIMIT 50')],'chat':[dict(r) for r in c.execute('SELECT * FROM messages ORDER BY id DESC LIMIT 100')]})
   return h.reply(200,[dict(r) for r in c.execute('SELECT dm.*,users.name FROM dm JOIN users ON sender=users.id WHERE sender=? OR recipient=? ORDER BY dm.id DESC LIMIT 100',(uid,uid))][::-1])
 def post(h):
  path=h.path
  if path not in ['/api/actions','/api/ticket','/api/avatar','/api/identity','/api/claim','/api/join','/api/read','/api/dm','/api/admin','/api/owner/claim','/api/banner']:return oldpost(h)
  if h.headers.get('Origin') not in s.allowed_origins() or h.headers.get('Sec-Fetch-Site')=='cross-site':return h.reply(403,{'error':'Запрос отклонён'})
  uid=h.user()
  if not uid:return h.reply(401,{'error':'Войдите'})
  try:
   n=int(h.headers.get('Content-Length','0')); assert 0<n<=(300000 if path=='/api/identity' else 8192)
   d=json.loads(h.rfile.read(n)); now=int(time.time()); result=None
   with closing(s.connect()) as c,c:
    c.execute('BEGIN IMMEDIATE')
    def notice(body):c.execute('INSERT INTO notices(uid,body) VALUES(?,?)',(uid,body))
    if path=='/api/banner':
     key=d['banner']; assert isinstance(key,str)
     assert key=='' or (key in s.REWARDS and c.execute('SELECT 1 FROM purchases WHERE user_id=? AND reward=?',(uid,key)).fetchone())
     c.execute('UPDATE users SET banner=? WHERE id=?',(key,uid))
    elif path=='/api/ticket':
     dev=d['device'];
     if not c.execute('SELECT 1 FROM devices WHERE id=? AND online=1 AND fill<100',(dev,)).fetchone():return h.reply(400,{'error':'Контейнер недоступен или заполнен. Выберите другой корпус.'})
     token=secrets.token_urlsafe(24);c.execute('DELETE FROM tickets WHERE uid=? OR expires<?',(uid,now));c.execute('INSERT INTO tickets VALUES(?,?,?,?)',(token,uid,dev,now+120));result={'ticket':token}
    elif path=='/api/actions':
     m=d.get('material');kg=d.get('kg')
     if not isinstance(m,str) or m not in s.MATERIALS:return h.reply(400,{'error':'Выберите допустимый материал'})
     if type(kg) not in (int,float) or not s.math.isfinite(kg) or not .1<=kg<=10:return h.reply(400,{'error':'Вес должен быть от 0,1 до 10 кг'})
     ticket=c.execute('SELECT device FROM tickets WHERE token=? AND uid=? AND expires>?',(d.get('ticket'),uid,now)).fetchone()
     if not ticket:return h.reply(409,{'error':'Получите новый код операции'})
     dev=ticket[0];r=c.execute('SELECT online,fill FROM devices WHERE id=?',(dev,)).fetchone();last=c.execute('SELECT last FROM guard WHERE uid=?',(uid,)).fetchone()
     if not r[0] or r[1]+kg>100 or (last and now-last[0]<10) or c.execute('SELECT COALESCE(SUM(kg),0) FROM actions WHERE user_id=? AND date>=date(\'now\')',(uid,)).fetchone()[0]+kg>30:return h.reply(409,{'error':'Лимит, пауза 10 секунд или устройство недоступно'})
     if not s.confirm(d.get('simulate_failure') is True):return h.reply(409,{'error':'Устройство отклонило сдачу'})
     p=int((s.Decimal(str(kg))*s.MATERIALS[m][1]).quantize(s.Decimal('1'),rounding=s.ROUND_HALF_UP));c.execute('DELETE FROM tickets WHERE token=?',(d['ticket'],));c.execute('INSERT INTO actions(material,kg,points,user_id) VALUES(?,?,?,?)',(m,kg,p,uid));c.execute('UPDATE devices SET fill=fill+? WHERE id=?',(kg,dev));c.execute('INSERT OR REPLACE INTO guard VALUES(?,?)',(uid,now));notice(f'Начислено {p} EcoCoin');result={'awarded':p}
    elif path=='/api/identity':
     username=d.get('username','').strip().lower().removeprefix('@')
     if not re.fullmatch(r'[a-z0-9_]{5,32}',username):return h.reply(400,{'error':'Username: 5–32 латинских букв, цифр или _'})
     if c.execute('SELECT 1 FROM users WHERE username=? COLLATE NOCASE AND id<>?',(username,uid)).fetchone():return h.reply(409,{'error':'Username уже занят'})
     avatar=d.get('avatar');bg=d.get('bg');photo=d.get('photo')
     if avatar not in ['🌱','🌳','⚙️','♻️','🦊','🐻','🐱','🐶','🦁','🐼','🐸','🦉','🚀','😎','🤖','🍀','🌻','💚','⭐','🦋'] or bg not in ['#d1fae5','#dbeafe','#fce7f3','#fef3c7','#ede9fe','#e5e7eb']:return h.reply(400,{'error':'Выберите аватар и фон'})
     if photo is not None:
      if not isinstance(photo,str) or len(photo)>270000:return h.reply(400,{'error':'Фото слишком большое'})
      if photo:
       try:b=base64.b64decode(photo,validate=True)
       except (ValueError,binascii.Error):return h.reply(400,{'error':'Некорректное фото'})
       if len(b)>200000 or not b.startswith(b'\xff\xd8\xff') or not b.endswith(b'\xff\xd9'):return h.reply(400,{'error':'Требуется JPEG до 200 КБ'})
      c.execute('UPDATE users SET avatar_photo=? WHERE id=?',(photo or None,uid))
     c.execute('UPDATE users SET username=?,avatar=?,avatar_bg=? WHERE id=?',(username,avatar,bg,uid))
    elif path=='/api/avatar':
     assert d['avatar'] in ['🌱','🌳','⚙️','♻️','🦊','🐻'];c.execute('UPDATE users SET avatar=? WHERE id=?',(d['avatar'],uid))
    elif path=='/api/claim':
     k,start,t,b,l=next(x for x in periods() if x[0]==d['key']);assert c.execute('SELECT COALESCE(SUM(kg),0) FROM actions WHERE user_id=? AND date>=?',(uid,start)).fetchone()[0]>=t;c.execute('INSERT INTO claims VALUES(?,?,?)',(uid,k,b));notice(f'Задание выполнено: +{b} монет')
    elif path=='/api/join':
     assert c.execute('SELECT 1 FROM events WHERE id=?',(d['event'],)).fetchone();c.execute('INSERT OR IGNORE INTO attendance VALUES(?,?)',(uid,d['event']));notice('Запись на мероприятие подтверждена')
    elif path=='/api/read':c.execute('UPDATE notices SET seen=1 WHERE uid=?',(uid,))
    elif path=='/api/dm':
     body=d['body'].strip();recipient=int(d['recipient']);assert 1<=len(body)<=500 and recipient!=uid and c.execute('SELECT 1 FROM users WHERE id=? AND blocked=0',(recipient,)).fetchone();c.execute('INSERT INTO dm(sender,recipient,body) VALUES(?,?,?)',(uid,recipient,body));c.execute('INSERT INTO notices(uid,body) VALUES(?,?)',(recipient,'Новое личное сообщение'))
    elif path=='/api/owner/claim':
     token=os.environ.get('GC_OWNER_TOKEN',''); email=os.environ.get('GC_OWNER_EMAIL','').strip().lower()
     supplied=d.get('token',''); account=c.execute('SELECT email FROM users WHERE id=?',(uid,)).fetchone()
     if len(token)<32 or not email or account[0]!=email or not isinstance(supplied,str) or not hmac.compare_digest(token.encode(),supplied.encode()) or c.execute("SELECT 1 FROM users WHERE role='owner'").fetchone():return h.reply(403,{'error':'Активация недоступна'})
     c.execute("UPDATE users SET role='owner' WHERE id=?",(uid,));c.execute('INSERT INTO audit(admin,operation,target) VALUES(?,?,?)',(uid,'owner activation',uid))
    elif path=='/api/admin':
     role=c.execute('SELECT role FROM users WHERE id=?',(uid,)).fetchone()[0];op=d['op']
     if role not in ('owner','admin','moderator') or (role=='moderator' and op not in ('block','temporary','delete')) or (op=='role' and role!='owner'):return h.reply(403,{'error':'Нет доступа'})
     target=None; detail=op
     if op in ('adjust','coins','points','temporary','remove_account','block','role'):
      target=int(d['id']);r=c.execute('SELECT role FROM users WHERE id=?',(target,)).fetchone()
      if not r or (not (op in ('coins','points','adjust') and target==uid and role in ('owner','admin')) and (target==uid or r[0]=='owner' or (role!='owner' and r[0]!='student'))):return h.reply(403,{'error':'Недостаточно прав'})
      if op in ('adjust','coins','points'):
       delta=d['delta'];reason=d['reason'].strip();assert type(delta) is int and 0<abs(delta)<=100000 and 1<=len(reason)<=200
       assert (op=='points' or balance(c,target)+delta>=0) and (op=='coins' or points(c,target)+delta>=0)
       table={'adjust':'adjustments','coins':'coin_adjustments','points':'point_adjustments'}[op]
       c.execute(f'INSERT INTO {table}(uid,delta,admin,reason) VALUES(?,?,?,?)',(target,delta,uid,reason));detail=f'{op} {delta:+d}: {reason}'
       c.execute('INSERT INTO notices(uid,body) VALUES(?,?)',(target,detail))
      elif op=='role':
       new=d['role'];assert new in ('student','admin','moderator');c.execute('UPDATE users SET role=? WHERE id=?',(new,target));detail='role: '+new
      elif op=='temporary':
       hours=d['hours'];assert type(hours) is int and 0<=hours<=8760;c.execute('UPDATE users SET blocked=0,blocked_until=? WHERE id=?',(now+hours*3600 if hours else 0,target));detail=f'temporary: {hours} h'
      elif op=='block':
       assert type(d['blocked']) is bool;c.execute('UPDATE users SET blocked_until=0,blocked=? WHERE id=?',(int(d['blocked']),target));detail='block' if d['blocked'] else 'unblock'
      else:
       for table,col in [('actions','user_id'),('sessions','user_id'),('purchases','user_id'),('messages','user_id'),('resets','user_id'),('notices','uid'),('attendance','uid'),('claims','uid'),('tickets','uid'),('guard','uid'),('adjustments','uid'),('coin_adjustments','uid'),('point_adjustments','uid'),('city_tiles','uid'),('cities','uid')]:c.execute(f'DELETE FROM {table} WHERE {col}=?',(target,))
       c.execute('DELETE FROM dm WHERE sender=? OR recipient=?',(target,target));c.execute('DELETE FROM users WHERE id=?',(target,))
      if op in ('block','temporary','role'):c.execute('DELETE FROM sessions WHERE user_id=?',(target,))
     elif op=='delete':target=int(d['id']);c.execute('DELETE FROM messages WHERE id=?',(target,))
     elif op=='device':assert d['id'] in [x[0] for x in DEVICES];c.execute('UPDATE devices SET online=?,fill=CASE WHEN ? THEN 0 ELSE fill END WHERE id=?',(int(bool(d['online'])),int(bool(d.get('empty'))),d['id']));detail='device: '+d['id']
     elif op=='event':assert 1<=len(d['title'].strip())<=120;datetime.date.fromisoformat(d['date']);c.execute('INSERT INTO events(title,date) VALUES(?,?)',(d['title'],d['date']));detail='event: '+d['title']
     else:raise ValueError()
     c.execute('INSERT INTO audit(admin,operation,target) VALUES(?,?,?)',(uid,detail,target))
   if path=='/api/actions':result['state']=finalstate(uid);return h.reply(201,result)
   return h.reply(200,result if result is not None else finalstate(uid))
  except (ValueError,TypeError,KeyError,AttributeError,AssertionError,StopIteration,sqlite3.IntegrityError):return h.reply(400,{'error':'Некорректные данные или операция уже выполнена'})
 s.init=init;s.state=finalstate;s.balance=balance;s.Handler.user=user;s.Handler.do_GET=get;s.Handler.do_POST=post
