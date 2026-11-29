import unittest,tempfile,threading,json,urllib.request,urllib.error,os
from pathlib import Path
from http.cookiejar import CookieJar
from backend import server
class V4(unittest.TestCase):
 def test_features(self):
  with tempfile.TemporaryDirectory() as d:
   server.DB=Path(d)/'db';server.init();http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
   a,b=[urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar())) for _ in range(2)]
   def req(c,p,data=None):return json.load(c.open(urllib.request.Request('http://127.0.0.1:'+str(http.server_port)+p,data=None if data is None else json.dumps(data).encode())))
   def err(c,p,data,status):
    with self.assertRaises(urllib.error.HTTPError) as e:req(c,p,data)
    self.assertEqual(e.exception.code,status)
   try:
    for c,n in [(a,'Anna'),(b,'Boris')]:req(c,'/api/register',dict(name=n,email=n+'@example.com',password='password123'))
    identity=dict(username='@lada27',avatar='🐱',bg='#dbeafe',photo=None)
    self.assertEqual(req(a,'/api/identity',identity)['user']['username'],'lada27')
    err(b,'/api/identity',dict(identity,username='LADA27'),409)
    err(b,'/api/identity',dict(identity,username='bad!'),400)
    self.assertEqual(req(b,'/api/state')['people'][0]['username'],'lada27')
    err(b,'/api/admin',None,403)
    with __import__("contextlib").closing(server.connect()) as c, c:c.execute("UPDATE users SET role='admin' WHERE name='Anna'")
    self.assertEqual(len(req(a,'/api/admin')['users']),2)
    ticket=req(a,'/api/ticket',{'device':'GC-01'})['ticket'];data=dict(ticket=ticket,material='plastic',kg=3)
    self.assertEqual(req(a,'/api/actions',data)['awarded'],60);err(a,'/api/actions',data,409)
    data['ticket']=req(a,'/api/ticket',{'device':'GC-01'})['ticket'];err(a,'/api/actions',data,409)
    st=req(a,'/api/state');self.assertEqual(st['devices'][0]['fill'],3);self.assertEqual(st['stats'][0][1],3)
    for task in st['tasks']:req(a,'/api/claim',{'key':task['key']});err(a,'/api/claim',{'key':task['key']},400)
    self.assertEqual(req(a,'/api/state')['coins'],120)
    req(a,'/api/avatar',{'avatar':'🌳'});self.assertEqual(req(a,'/api/state')['user']['avatar'],'🌳')
    req(a,'/api/join',{'event':st['events'][0]['id']});self.assertTrue(req(a,'/api/state')['events'][0]['joined'])
    uid=req(b,'/api/state')['user']['id'];req(a,'/api/dm',{'recipient':uid,'body':'Привет'});self.assertEqual(req(b,'/api/dm')[0]['body'],'Привет');self.assertTrue(req(b,'/api/state')['notices']);req(b,'/api/read',{});self.assertTrue(req(b,'/api/state')['notices'][0]['seen'])
    req(a,'/api/admin',{'op':'device','id':'GC-01','online':False});err(b,'/api/ticket',{'device':'GC-01'},400)
    req(a,'/api/admin',{'op':'adjust','id':uid,'delta':100,'reason':'test'});self.assertEqual(req(b,'/api/state')['coins'],100)
    req(a,'/api/admin',{'op':'adjust','id':uid,'delta':-20,'reason':'test'});self.assertEqual(req(b,'/api/state')['points'],80)
    err(b,'/api/admin',{'op':'remove_account','id':uid},403)
    req(a,'/api/admin',{'op':'temporary','id':uid,'hours':1});err(b,'/api/state',None,401)
    req(a,'/api/admin',{'op':'temporary','id':uid,'hours':0});req(b,'/api/login',{'email':'Boris@example.com','password':'password123'})
    req(a,'/api/admin',{'op':'block','id':uid,'blocked':True});err(b,'/api/state',None,401)
    req(a,'/api/admin',{'op':'remove_account','id':uid});self.assertEqual(len(req(a,'/api/admin')['users']),1)
   finally:http.shutdown();http.server_close();t.join()

