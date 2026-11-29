import unittest,tempfile,threading,json,urllib.request,urllib.error,sys
from http.cookiejar import CookieJar
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import server
class API(unittest.TestCase):
 def test_flow(self):
  with tempfile.TemporaryDirectory() as d:
   server.DB=Path(d)/'test.sqlite3';server.init()
   http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
   url='http://127.0.0.1:'+str(http.server_port)
   a,b=[urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar())) for _ in range(2)]
   def req(client,path,data=None):
    if path=='/api/actions' and data is not None:
     data=dict(data,ticket=req(client,'/api/ticket',{'device':'GC-01'})['ticket'])
     with __import__("contextlib").closing(server.connect()) as c, c:c.execute('DELETE FROM guard')
    return json.load(client.open(urllib.request.Request(url+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})))
   def err(client,path,data,status):
    with self.assertRaises(urllib.error.HTTPError) as e: req(client,path,data)
    self.assertEqual(e.exception.code,status)
   u=dict(name='Anna',email='a@example.com',password='password123')
   try:
    err(a,'/api/state',None,401);req(a,'/api/register',u);err(b,'/api/register',u,409)
    req(b,'/api/register',dict(u,email='b@example.com',name='Boris'))
    self.assertEqual(req(a,'/api/actions',dict(material='plastic',kg=1))['awarded'],20)
    self.assertEqual(req(b,'/api/state')['points'],0)
    for kg in [0,-1,'abc']:err(a,'/api/actions',dict(material='plastic',kg=kg),400)
    err(a,'/api/actions',dict(material='plastic',kg=1,simulate_failure=True),409)
    req(a,'/api/logout',{});err(a,'/api/state',None,401);err(a,'/api/login',dict(u,password='wrongpass'),401)
    server.init();self.assertEqual(req(a,'/api/login',u)['points'],20)
    self.assertEqual(req(a,'/api/state')['leaders'][0],['Anna',20])
    req(a,'/api/profile',dict(name='Anna',group_name='IT-1',faculty='IT'))
    self.assertEqual(req(a,'/api/state')['user']['group_name'],'IT-1')
    err(a,'/api/buy',dict(reward='seed'),409)
    req(a,'/api/actions',dict(material='plastic',kg=2))
    self.assertEqual(req(a,'/api/buy',dict(reward='seed'))['coins'],10)
    err(a,'/api/buy',dict(reward='seed'),409)
    req(a,'/api/chat',dict(body='Hello'))
    self.assertEqual(req(b,'/api/chat')[-1]['body'],'Hello')
    import io,contextlib
    out=io.StringIO()
    with contextlib.redirect_stdout(out): req(a,'/api/reset/request',dict(email=u['email']))
    code=out.getvalue().strip().split(': ')[-1]
    req(a,'/api/reset/confirm',dict(email=u['email'],code=code,password='newpassword123'))
    err(a,'/api/state',None,401)
    err(a,'/api/login',u,401)
    self.assertEqual(req(a,'/api/login',dict(u,password='newpassword123'))['coins'],10)
    err(a,'/api/reset/confirm',dict(email=u['email'],code=code,password='newpassword123'),400)
   finally:http.shutdown();http.server_close();t.join()
if __name__=='__main__':unittest.main()

