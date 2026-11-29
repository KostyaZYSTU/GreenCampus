import json, sqlite3, math, os, sys, hashlib, secrets, hmac, re, time
from http.cookies import SimpleCookie
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from decimal import Decimal, ROUND_HALF_UP
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from hardware.simulator import confirm
DATA_DIR=Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.local'/'share')/'GreenCampus'/'data'
DB=Path(os.environ.get('GC_DB', DATA_DIR/'campus.sqlite3')).expanduser().resolve()
MATERIALS={'plastic':('Пластик',20),'paper':('Бумага',10),'metal':('Металл',30),'glass':('Стекло',15)}
def allowed_origins():
    return (None, os.environ.get("RENDER_EXTERNAL_URL")) if os.environ.get("RENDER") else (None,f"http://127.0.0.1:{os.environ.get('PORT','8001')}",f"http://localhost:{os.environ.get('PORT','8001')}")
def connect():
    if os.environ.get("DATABASE_URL"):
        from backend.postgres import Connection
        return Connection(os.environ["DATABASE_URL"])
    if os.environ.get("RENDER"): raise RuntimeError("DATABASE_URL required")
    DB.parent.mkdir(parents=True, exist_ok=True)
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
def init():
    with closing(connect()) as c, c:
        c.execute('CREATE TABLE IF NOT EXISTS actions(id INTEGER PRIMARY KEY, material TEXT NOT NULL, kg REAL NOT NULL CHECK(kg>=0.1 AND kg<=100), points INTEGER NOT NULL, date TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
        c.execute('CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, password TEXT NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires INTEGER NOT NULL)')
        if 'user_id' not in [r['name'] for r in c.execute('PRAGMA table_info(actions)')]:
            c.execute('ALTER TABLE actions ADD COLUMN user_id INTEGER REFERENCES users(id)')
        for col in ('group_name','faculty'):
            if col not in [r['name'] for r in c.execute('PRAGMA table_info(users)')]:
                c.execute(f"ALTER TABLE users ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
        c.execute('CREATE TABLE IF NOT EXISTS purchases(user_id INTEGER, reward TEXT, price INTEGER, PRIMARY KEY(user_id,reward))')
        c.execute('CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, user_id INTEGER, body TEXT, date TEXT DEFAULT CURRENT_TIMESTAMP)')
        c.execute('CREATE TABLE IF NOT EXISTS resets(user_id INTEGER PRIMARY KEY, code TEXT, expires INTEGER, attempts INTEGER)')
REWARDS={'seed':('🌱 Эко-студент ЯГТУ',50),'engineer':('⚙️ Зелёный инженер',100),'recycle':('♻️ Герой переработки',150),'campus':('🏛️ Хранитель кампуса',250),'ambassador':('🏅 Эко-амбассадор ЯГТУ',500),'legend':('👑 Легенда ЯГТУ',1000),'phoenix':('🔥 Эко-феникс',400),'nature':('🌿 Повелитель природы',2000)}
def balance(c,uid):
    return c.execute('SELECT COALESCE(SUM(points),0) FROM actions WHERE user_id=?',(uid,)).fetchone()[0]-c.execute('SELECT COALESCE(SUM(price),0) FROM purchases WHERE user_id=?',(uid,)).fetchone()[0]
def digest(password,salt):
    return hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),600000).hex()
def state(uid):
    with closing(connect()) as c, c:
        rows=[dict(r) for r in c.execute('SELECT * FROM actions WHERE user_id=? ORDER BY id DESC',(uid,))]
        leaders=[list(r) for r in c.execute('SELECT users.name, COALESCE(SUM(actions.points),0) AS total FROM users LEFT JOIN actions ON actions.user_id=users.id GROUP BY users.id ORDER BY total DESC, users.id')]
        user=dict(c.execute('SELECT name,email,group_name,faculty FROM users WHERE id=?',(uid,)).fetchone())
        coins=balance(c,uid)
        owned=[r[0] for r in c.execute('SELECT reward FROM purchases WHERE user_id=?',(uid,))]
    for r in rows: r['name']=MATERIALS[r['material']][0]
    return dict(user=user,coins=coins,owned=owned,rewards=REWARDS,points=sum(r['points'] for r in rows),weight=sum(r['kg'] for r in rows),count=len(rows),history=rows,leaders=leaders)
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw): super().__init__(*a,directory=str(ROOT/'frontend'),**kw)
    def reply(self,status,data,cookie=None):
        b=json.dumps(data,ensure_ascii=False).encode(); self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Content-Length',str(len(b))); self.send_header('Cache-Control','no-store')
        if cookie: self.send_header('Set-Cookie',cookie+('; Secure' if os.environ.get('RENDER') else ''))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','same-origin')
        self.end_headers(); self.wfile.write(b)
    def token(self):
        try:
            cookie=SimpleCookie(self.headers.get('Cookie',''))
            return cookie['gc_session'].value if 'gc_session' in cookie else ''
        except Exception: return ''
    def user(self):
        with closing(connect()) as c:
            r=c.execute('SELECT user_id FROM sessions WHERE token=? AND expires>?',(self.token(),int(time.time()))).fetchone()
        return r[0] if r else None
    def do_GET(self):
        if self.path=='/health': return self.reply(200,{'ok':True})
        if self.path=='/api/map-config': return self.reply(200,{'key':os.environ.get('GC_YANDEX_KEY','')})
        if self.path=='/api/chat':
            if not self.user(): return self.reply(401,{'error':'Войдите в аккаунт'})
            with closing(connect()) as c:
                rows=[dict(r) for r in c.execute('SELECT users.name,messages.body,messages.date FROM messages JOIN users ON users.id=messages.user_id ORDER BY messages.id DESC LIMIT 100')]
            return self.reply(200,list(reversed(rows)))
        if self.path=='/api/state':
            uid=self.user()
            return self.reply(200,state(uid)) if uid else self.reply(401,{'error':'Войдите в аккаунт'})
        self.path=self.path.split('?',1)[0]
        if self.path not in ('/','/index.html','/style.css','/script.js'): return self.reply(404,{'error':'Не найдено'})
        super().do_GET()
    def auth(self):
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=4096: raise ValueError()
            d=json.loads(self.rfile.read(n)); email=d['email'].strip().lower(); password=d['password']
            if not isinstance(password,str) or not 8<=len(password)<=128 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or len(email)>254: raise ValueError()
            with closing(connect()) as c, c:
                if self.path=='/api/register':
                    name=d['name'].strip()
                    if not 2<=len(name)<=80: raise ValueError()
                    salt=secrets.token_hex(16)
                    uid=c.execute('INSERT INTO users(name,email,salt,password) VALUES(?,?,?,?)',(name,email,salt,digest(password,salt))).lastrowid
                else:
                    r=c.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
                    if not r or (r['blocked'] or r['blocked_until']>int(time.time())) or not hmac.compare_digest(digest(password,r['salt']),r['password']): return self.reply(401,{'error':'Неверная почта или пароль'})
                    uid=r['id']
                token=secrets.token_urlsafe(32)
                c.execute('DELETE FROM sessions WHERE expires<=? OR token=?',(int(time.time()),self.token()))
                c.execute('INSERT INTO sessions VALUES(?,?,?)',(token,uid,int(time.time())+86400))
            return self.reply(200,state(uid),'gc_session='+token+'; Path=/; HttpOnly; SameSite=Strict; Max-Age=86400')
        except sqlite3.IntegrityError: return self.reply(409,{'error':'Почта уже зарегистрирована'})
        except (ValueError,TypeError,KeyError,AttributeError): return self.reply(400,{'error':'Проверьте имя, почту и пароль (8–128 символов)'})
    def do_POST(self):
        if self.headers.get('Origin') not in allowed_origins() or self.headers.get('Sec-Fetch-Site')=='cross-site': return self.reply(403,{'error':'Запрос отклонён'})
        if self.path in ('/api/register','/api/login'): return self.auth()
        if self.path=='/api/logout':
            with closing(connect()) as c,c: c.execute('DELETE FROM sessions WHERE token=?',(self.token(),))
            return self.reply(200,{'ok':True},'gc_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0')
        if self.path in ('/api/reset/request','/api/reset/confirm','/api/profile','/api/password','/api/buy','/api/chat'):
            return self.extra()
        if self.path!='/api/actions': return self.reply(404,{'error':'Не найдено'})
        uid=self.user()
        if not uid: return self.reply(401,{'error':'Войдите в аккаунт'})
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=4096: raise ValueError()
            d=json.loads(self.rfile.read(n)); m=d['material']; kg=d['kg']
            if m not in MATERIALS or isinstance(kg,bool) or not isinstance(kg,(int,float)) or not math.isfinite(kg) or not .1<=kg<=100: raise ValueError()
        except (ValueError,TypeError,KeyError,OverflowError): return self.reply(400,{'error':'Выберите материал и вес от 0,1 до 100 кг.'})
        if not confirm(d.get('simulate_failure') is True): return self.reply(409,{'error':'Устройство отклонило сдачу. Баллы не начислены.'})
        p=int((Decimal(str(kg))*MATERIALS[m][1]).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
        with closing(connect()) as c, c: c.execute('INSERT INTO actions(material,kg,points,user_id) VALUES(?,?,?,?)',(m,kg,p,uid))
        self.reply(201,{'awarded':p,'state':state(uid)})
    def extra(self):
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=8192: raise ValueError()
            d=json.loads(self.rfile.read(n)); path=self.path; now=int(time.time())
            if not isinstance(d,dict): raise ValueError()
            with closing(connect()) as c,c:
                c.execute('BEGIN IMMEDIATE')
                if path.startswith('/api/reset/'):
                    if os.environ.get('RENDER'): return self.reply(503,{'error':'Восстановление по почте пока не настроено'})
                    email=d['email'].strip().lower()
                    r=c.execute('SELECT id FROM users WHERE email=?',(email,)).fetchone()
                    if path.endswith('/request'):
                        if r:
                            old=c.execute('SELECT expires FROM resets WHERE user_id=?',(r[0],)).fetchone()
                            if not old or old[0]<now+540:
                                code=secrets.token_urlsafe(18)
                                c.execute('INSERT OR REPLACE INTO resets VALUES(?,?,?,0)',(r[0],hashlib.sha256(code.encode()).hexdigest(),now+600))
                                print('DEMO reset code for '+email+': '+code,flush=True)
                        return self.reply(200,{'ok':True})
                    password=d['password']; code=d['code']
                    if not isinstance(password,str) or not 8<=len(password)<=128: raise ValueError()
                    reset=c.execute('SELECT * FROM resets WHERE user_id=?',(r[0],)).fetchone() if r else None
                    if not reset or reset['expires']<=now or reset['attempts']>=5: return self.reply(400,{'error':'Код недействителен'})
                    if not hmac.compare_digest(reset['code'],hashlib.sha256(code.encode()).hexdigest()):
                        c.execute('UPDATE resets SET attempts=attempts+1 WHERE user_id=?',(r[0],)); return self.reply(400,{'error':'Код недействителен'})
                    uid=r[0]; salt=secrets.token_hex(16)
                    c.execute('UPDATE users SET salt=?,password=? WHERE id=?',(salt,digest(password,salt),uid)); c.execute('DELETE FROM resets WHERE user_id=?',(uid,)); c.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
                    return self.reply(200,{'ok':True})
                uid=self.user()
                if not uid: return self.reply(401,{'error':'Войдите в аккаунт'})
                if path=='/api/profile':
                    name=d['name'].strip(); group=d['group_name'].strip(); faculty=d['faculty'].strip()
                    if not 2<=len(name)<=80 or len(group)>40 or len(faculty)>100: raise ValueError()
                    c.execute('UPDATE users SET name=?,group_name=?,faculty=? WHERE id=?',(name,group,faculty,uid))
                elif path=='/api/password':
                    password=d['password']; old=d['old']; r=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
                    if not 8<=len(password)<=128 or not hmac.compare_digest(digest(old,r['salt']),r['password']): raise ValueError()
                    salt=secrets.token_hex(16); c.execute('UPDATE users SET salt=?,password=? WHERE id=?',(salt,digest(password,salt),uid)); c.execute('DELETE FROM sessions WHERE user_id=? AND token<>?',(uid,self.token())); c.execute('DELETE FROM resets WHERE user_id=?',(uid,))
                elif path=='/api/buy':
                    key=d['reward']; price=REWARDS[key][1]
                    if c.execute('SELECT 1 FROM purchases WHERE user_id=? AND reward=?',(uid,key)).fetchone(): return self.reply(409,{'error':'Награда уже куплена'})
                    if balance(c,uid)<price: return self.reply(409,{'error':'Недостаточно монет'})
                    c.execute('INSERT INTO purchases VALUES(?,?,?)',(uid,key,price))
                elif path=='/api/chat':
                    body=d['body'].strip()
                    if not 1<=len(body)<=500: raise ValueError()
                    c.execute('INSERT INTO messages(user_id,body) VALUES(?,?)',(uid,body))
            return self.reply(200,state(uid))
        except (ValueError,TypeError,KeyError,AttributeError): return self.reply(400,{'error':'Проверьте введённые данные'})
from backend.extension import install
install(sys.modules[__name__])
from backend.ecocity import install as install_city
install_city(sys.modules[__name__])
from backend.messenger import install as install_messenger
install_messenger(sys.modules[__name__])
if __name__=='__main__':
    init(); print(f'База данных: {DB}',flush=True); print('GreenCampus: http://127.0.0.1:'+os.environ.get('PORT','8001'),flush=True); ThreadingHTTPServer(('0.0.0.0' if os.environ.get('RENDER') else '127.0.0.1',int(os.environ.get('PORT','8001'))),Handler).serve_forever()
