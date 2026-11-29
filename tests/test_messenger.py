import unittest,tempfile,threading,json,urllib.request,urllib.error,base64
from pathlib import Path
from http.cookiejar import CookieJar
from backend import server
class Messenger(unittest.TestCase):
 def test_messages(self):
  with tempfile.TemporaryDirectory() as d:
   server.DB=Path(d)/'db';server.init();http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
   a,b,z=[urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar())) for _ in range(3)]
   def req(c,p,data=None,raw=False):
    with c.open(urllib.request.Request('http://127.0.0.1:'+str(http.server_port)+p,data=None if data is None else json.dumps(data).encode())) as res:return res.read() if raw else json.load(res)
   try:
    ids=[req(c,'/api/register',dict(name=n,email=n+'@example.com',password='password123'))['user']['id'] for c,n in [(a,'alice'),(b,'bobby'),(z,'charlie')]]
    p='/api/messenger';r=req(a,p,dict(op='create',members=[ids[1]]))['room'];url=p+'?room='+r
    m=req(a,p,dict(op='send',room=r,body='hello'))['messages'][-1];self.assertEqual(req(b,p)['rooms'][0]['unread'],1);self.assertEqual(req(b,url)['messages'][0]['body'],'hello');self.assertTrue(req(a,url)['messages'][0]['read'])
    v=req(a,p,dict(op='send',room=r,kind='voice',mime='audio/webm',filename='voice.webm',payload=base64.b64encode(b'test audio bytes').decode()))['messages'][-1];media=url+'&media='+str(v['id']);self.assertEqual(req(b,media,raw=True),b'test audio bytes')
    for path in (url,media):
     with self.assertRaises(urllib.error.HTTPError) as e:req(z,path)
     self.assertEqual(e.exception.code,403)
    with self.assertRaises(urllib.error.HTTPError) as e:req(b,p,dict(op='delete',room=r,id=m['id']))
    self.assertEqual(e.exception.code,403)
    req(a,p,dict(op='edit',room=r,id=m['id'],body='updated'));self.assertEqual(req(b,url)['messages'][0]['body'],'updated')
    req(b,p,dict(op='archived',room=r,value=True));self.assertEqual(req(b,p)['rooms'][0]['archived'],1)
    g=req(a,p,dict(op='create',members=ids[1:],group=True,title='Group'))['room'];self.assertEqual(req(z,p)['rooms'][0]['room'],g)
   finally:http.shutdown();http.server_close();t.join()
