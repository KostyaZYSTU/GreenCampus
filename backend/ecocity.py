from contextlib import closing
import json,time
BUILDINGS={'house':('Дом',100,20,-5,0),'park':('Парк',80,0,0,12),'solar':('Солнечная станция',150,0,40,4),'recycle':('Переработка',250,0,-10,20),'road':('Дорога',15,0,0,0),'school':('Школа',300,0,-10,5)}
def install(s):
 oldinit,oldget,oldpost=s.init,s.Handler.do_GET,s.Handler.do_POST
 def init():
  oldinit()
  with closing(s.connect()) as c,c:
   c.executescript('CREATE TABLE IF NOT EXISTS cities(uid INTEGER PRIMARY KEY,cash INTEGER NOT NULL,last INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS city_tiles(uid INTEGER,x INTEGER,y INTEGER,kind TEXT,PRIMARY KEY(uid,x,y));')
 def snapshot(c,uid):
  r=c.execute('SELECT cash,last FROM cities WHERE uid=?',(uid,)).fetchone(); tiles=[dict(t) for t in c.execute('SELECT x,y,kind FROM city_tiles WHERE uid=?',(uid,))]; pop=sum(BUILDINGS[t['kind']][2] for t in tiles); energy=sum(BUILDINGS[t['kind']][3] for t in tiles); eco=min(100,max(0,50+sum(BUILDINGS[t['kind']][4] for t in tiles))); rate=pop//10 if energy>=0 else 0
  return dict(cash=r[0] if r else 500,tiles=tiles,population=pop,energy=energy,ecology=eco,rate=rate,level=1+len(tiles)//4,catalog=BUILDINGS)
 def handle(h,write):
  uid=h.user()
  if not uid:return h.reply(401,{'error':'Войдите'})
  try:
   d={}
   if write:
    if h.headers.get('Origin') not in s.allowed_origins() or h.headers.get('Sec-Fetch-Site')=='cross-site':return h.reply(403,{'error':'Нет доступа'})
    n=int(h.headers.get('Content-Length','0'))
    if not 0<n<=4096:raise ValueError()
    d=json.loads(h.rfile.read(n))
   with closing(s.connect()) as c,c:
    c.execute('BEGIN IMMEDIATE');now=int(time.time());c.execute('INSERT OR IGNORE INTO cities(uid,cash,last) VALUES(?,?,?)',(uid,500,now));st=snapshot(c,uid);last=c.execute('SELECT last FROM cities WHERE uid=?',(uid,)).fetchone()[0];minutes=min(1440,max(0,(now-last)//60))
    if minutes:c.execute('UPDATE cities SET cash=cash+?,last=? WHERE uid=?',(minutes*st['rate'],now,uid))
    if write:
     x,y=d['x'],d['y']
     if type(x) is not int or type(y) is not int or not 0<=x<8 or not 0<=y<8:raise ValueError()
     action=d.get('action','build')
     tile=c.execute('SELECT kind FROM city_tiles WHERE uid=? AND x=? AND y=?',(uid,x,y)).fetchone()
     if action=='demolish':
      if not tile:return h.reply(409,{'error':'Клетка уже свободна'})
      price=BUILDINGS[tile[0]][1]
      c.execute('DELETE FROM city_tiles WHERE uid=? AND x=? AND y=?',(uid,x,y))
      c.execute('UPDATE cities SET cash=cash+?,last=? WHERE uid=?',(price,now,uid))
     elif action=='build':
      kind=d['kind']
      if kind not in BUILDINGS:raise ValueError()
      price=BUILDINGS[kind][1]
      if tile:return h.reply(409,{'error':'Клетка занята'})
      if snapshot(c,uid)['cash']<price:return h.reply(409,{'error':'Недостаточно CityCash'})
      c.execute('UPDATE cities SET cash=cash-? WHERE uid=?',(price,uid));c.execute('INSERT INTO city_tiles VALUES(?,?,?,?)',(uid,x,y,kind));c.execute('UPDATE cities SET last=? WHERE uid=?',(now,uid))
     else:raise ValueError()
    result=snapshot(c,uid)
   return h.reply(200,result)
  except (ValueError,TypeError,KeyError):return h.reply(400,{'error':'Некорректное действие'})
 def get(h):return handle(h,False) if h.path=='/api/city' else oldget(h)
 def post(h):return handle(h,True) if h.path=='/api/city' else oldpost(h)
 s.init=init;s.Handler.do_GET=get;s.Handler.do_POST=post
