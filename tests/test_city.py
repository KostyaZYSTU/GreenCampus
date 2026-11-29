import unittest,tempfile,threading,json,urllib.request,urllib.error
from pathlib import Path
from http.cookiejar import CookieJar
from backend import server
class City(unittest.TestCase):
 def test_city(self):
  with tempfile.TemporaryDirectory() as d:
   server.DB=Path(d)/'db';server.init();http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
   a,b=[urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar())) for _ in range(2)]
   def req(c,p,data=None):return json.load(c.open(urllib.request.Request('http://127.0.0.1:'+str(http.server_port)+p,data=None if data is None else json.dumps(data).encode())))
   try:
    for c,n in [(a,'alice'),(b,'bobby')]:req(c,'/api/register',dict(name=n,email=n+'@example.com',password='password123'))
    self.assertEqual(req(a,'/api/city')['cash'],500)
    self.assertEqual(req(a,'/api/city',dict(x=0,y=0,kind='house'))['cash'],400)
    st=req(a,'/api/city',dict(x=1,y=0,kind='solar'));self.assertEqual((st['cash'],st['population'],st['rate']),(250,20,2))
    with self.assertRaises(urllib.error.HTTPError) as e:req(a,'/api/city',dict(x=0,y=0,kind='house'))
    self.assertEqual(e.exception.code,409);self.assertEqual(req(b,'/api/city')['tiles'],[]);self.assertEqual(req(a,'/api/city')['cash'],250)
   finally:http.shutdown();http.server_close();t.join()
