import unittest,tempfile,threading,json,urllib.request,urllib.error,os
from pathlib import Path
from http.cookiejar import CookieJar
from unittest.mock import patch
from backend import server
class Owner(unittest.TestCase):
 def test_owner(self):
  with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{'GC_OWNER_EMAIL':'owner@example.com','GC_OWNER_TOKEN':'x'*48}):
   server.DB=Path(d)/'db';server.init();http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
   a,b=[urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar())) for _ in range(2)]
   def req(c,p,data=None):return json.load(c.open(urllib.request.Request('http://127.0.0.1:'+str(http.server_port)+p,data=None if data is None else json.dumps(data).encode())))
   def err(c,p,data,status):
    with self.assertRaises(urllib.error.HTTPError) as e:req(c,p,data)
    self.assertEqual(e.exception.code,status)
   try:
    for c,n in [(a,'owner'),(b,'other')]:req(c,'/api/register',dict(name=n,email=n+'@example.com',password='password123'))
    err(b,'/api/owner/claim',{'token':'x'*48},403);err(a,'/api/owner/claim',{'token':'wrong'},403)
    owner=req(a,'/api/owner/claim',{'token':'x'*48})['user'];self.assertEqual(owner['role'],'owner');err(a,'/api/owner/claim',{'token':'x'*48},403)
    uid=req(b,'/api/state')['user']['id'];req(a,'/api/admin',dict(op='coins',id=uid,delta=50,reason='bonus'));req(a,'/api/admin',dict(op='points',id=uid,delta=20,reason='test'));st=req(b,'/api/state');self.assertEqual((st['coins'],st['points']),(50,20));err(a,'/api/admin',dict(op='coins',id=uid,delta=-51,reason='test'),400)
    req(a,'/api/admin',dict(op='role',id=uid,role='moderator'));req(b,'/api/login',dict(email='other@example.com',password='password123'));err(b,'/api/admin',dict(op='coins',id=owner['id'],delta=1,reason='test'),403);err(b,'/api/admin',dict(op='block',id=owner['id'],blocked=True),403);err(b,'/api/admin',dict(op='role',id=uid,role='admin'),403)
   finally:http.shutdown();http.server_close();t.join()
