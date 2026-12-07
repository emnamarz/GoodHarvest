import smtplib, ssl, statistics
from email.message import EmailMessage
import sqlite3, os, secrets, hashlib, hmac, time, threading, json
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import FastAPI, Request, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager, contextmanager
ROOT=Path(__file__).resolve().parent.parent
DB=Path(os.getenv('GOODHARVEST_DB',str(ROOT/'goodharvest.db')))
TZ=ZoneInfo('Africa/Tunis')
def now(): return int(time.time())
def stamp(s):
 try: return int(datetime.fromisoformat(s).replace(tzinfo=TZ).timestamp())
 except Exception: fail('Invalid date')
def fail(msg,code=400): raise HTTPException(code,msg)
@contextmanager
def tx():
 c=sqlite3.connect(DB,timeout=15); c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.execute('BEGIN IMMEDIATE')
 try: yield c;c.commit()
 except: c.rollback();raise
 finally:c.close()
def one(c,q,p=()): return c.execute(q,p).fetchone()
def rows(c,q,p=()): return [dict(r) for r in c.execute(q,p)]
def pw(s,salt=None):
 salt=salt or secrets.token_hex(16);return salt+':'+hashlib.pbkdf2_hmac('sha256',s.encode(),bytes.fromhex(salt),310000).hex()
def notify(c,u,msg):c.execute('INSERT INTO notifications(user_id,message,created) VALUES(?,?,?)',(u,msg,now()))
def audit(c,u,action,ref):c.execute('INSERT INTO audit(user_id,action,ref,created) VALUES(?,?,?,?)',(u,action,ref,now()))
def init():
 with tx() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,password TEXT,role TEXT,status TEXT,name TEXT,phone TEXT,area TEXT,address TEXT,type TEXT,hours TEXT,reason TEXT DEFAULT '',warnings INTEGER DEFAULT 0,suspended_until INTEGER DEFAULT 0,failed INTEGER DEFAULT 0,locked_until INTEGER DEFAULT 0,created INTEGER,validated INTEGER);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER REFERENCES users(id),seen INTEGER);
CREATE TABLE IF NOT EXISTS lots(id INTEGER PRIMARY KEY,donor_id INTEGER REFERENCES users(id),description TEXT,food_type TEXT,portions INTEGER,allergens TEXT,cutoff INTEGER,status TEXT,created INTEGER);
CREATE TABLE IF NOT EXISTS slots(id INTEGER PRIMARY KEY,lot_id INTEGER REFERENCES lots(id),start INTEGER,end INTEGER);
CREATE TABLE IF NOT EXISTS reservations(id INTEGER PRIMARY KEY,lot_id INTEGER REFERENCES lots(id),slot_id INTEGER REFERENCES slots(id),beneficiary_id INTEGER REFERENCES users(id),code TEXT UNIQUE,status TEXT,created INTEGER,rating INTEGER,reminded INTEGER DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS active_lot ON reservations(lot_id) WHERE status='Reserved';
CREATE TABLE IF NOT EXISTS warnings(id INTEGER PRIMARY KEY,reservation_id INTEGER UNIQUE,user_id INTEGER,created INTEGER);
CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY,reporter INTEGER,lot_id INTEGER,reason TEXT,status TEXT DEFAULT 'Open',decision TEXT DEFAULT '',created INTEGER);
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY,user_id INTEGER,message TEXT,created INTEGER,read INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,user_id INTEGER,action TEXT,ref INTEGER,created INTEGER);
CREATE TABLE IF NOT EXISTS resets(token TEXT PRIMARY KEY,user_id INTEGER,expires INTEGER);''')
  if 'code_attempts' not in [r['name'] for r in rows(c,'PRAGMA table_info(reservations)')]:c.execute('ALTER TABLE reservations ADD COLUMN code_attempts INTEGER DEFAULT 0')
  c.execute('CREATE INDEX IF NOT EXISTS lot_search ON lots(status,cutoff)')
  c.execute('CREATE INDEX IF NOT EXISTS slot_search ON slots(lot_id,start)')
  if os.getenv('DEMO','1')=='1' and not one(c,'SELECT id FROM users LIMIT 1'):
   for email,role,status,name in [('admin@demo.tn','Administrator','Active','Administrator'),('donor@demo.tn','Donor','Validated','Boulangerie Salma'),('beneficiary@demo.tn','Beneficiary','Active','Association Amal')]:
    c.execute('INSERT INTO users(email,password,role,status,name,phone,area,address,type,hours,created,validated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(email,pw(os.environ['DEMO_PASSWORD'] if os.getenv('RENDER') else os.getenv('DEMO_PASSWORD', 'DemoPass123!')),role,status,name,'+216 70 000 000','Tunis','Rue du Lac, Tunis','Bakery' if role=='Donor' else 'Association','07:00–20:00',now(),now()))
   for desc,typ,n,allergens in [('Fresh baguettes and pastries','Bread',20,'Gluten, milk'),('Seasonal vegetable basket','Vegetables',12,'None declared'),('Fresh prepared meals','Meals',8,'Eggs')]:
    i=c.execute('INSERT INTO lots(donor_id,description,food_type,portions,allergens,cutoff,status,created) VALUES(2,?,?,?,?,?,?,?)',(desc,typ,n,allergens,now()+21600,'Available',now())).lastrowid;c.execute('INSERT INTO slots(lot_id,start,end) VALUES(?,?,?)',(i,now()+3600,now()+21600))
  if os.getenv('DEMO','1')=='1': seed_showcase(c)
def pickup_code(c):
 for _ in range(1000):
  code=f'{secrets.randbelow(10000):04d}'
  if not one(c,'SELECT id FROM reservations WHERE code=?',(code,)):return code
 fail('No unused pick-up code available; contact administrator',503)
def seed_showcase(c):
 c.execute('CREATE TABLE IF NOT EXISTS demo_versions(version TEXT PRIMARY KEY)')
 if one(c,"SELECT version FROM demo_versions WHERE version='showcase-v2'"): return
 t=now(); ids={}
 people=[('salma','Donor','Validated','Boulangerie Salma','Tunis - Lac','Bakery'),('nour','Donor','Validated','Restaurant Nour','La Marsa','Restaurant'),('karim','Donor','Validated','Marché Karim','Ariana','Supermarket'),('zaytouna','Donor','Validated','Maison Zaytouna','Sfax','Restaurant'),('yasmin','Donor','Pending','Café Yasmin','Ariana','Bakery'),('hana','Donor','Pending','Épicerie Hana','La Marsa','Supermarket'),('jasmin','Donor','Rejected','Le Jasmin','Tunis','Restaurant'),('amal','Beneficiary','Active','Association Amal','Tunis - Lac','Association'),('sara','Beneficiary','Active','Sara Mansour','Ariana','Individual'),('youssef','Beneficiary','Active','Youssef Ben Ali','La Marsa','Individual'),('solidarity','Beneficiary','Active','Solidarité Sfax','Sfax','Association'),('rim','Beneficiary','Suspended','Rim Trabelsi','Tunis','Individual')]
 for j,(key,role,status,name,area,typ) in enumerate(people):
  email=key+'@demo.tn'; existing=one(c,'SELECT id FROM users WHERE email=?',(email,))
  if existing: ids[key]=existing[0];continue
  ids[key]=c.execute('INSERT INTO users(email,password,role,status,name,phone,area,address,type,hours,reason,suspended_until,created,validated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(email,pw(os.environ['DEMO_PASSWORD'] if os.getenv('RENDER') else os.getenv('DEMO_PASSWORD', 'DemoPass123!')),role,status,name,'+216 00 000 000',area,'Demo collection point, '+area if role=='Donor' else '',typ,'07:00–20:00' if role=='Donor' else '', 'Please confirm establishment address' if status=='Rejected' else '',t+4*86400 if status=='Suspended' else 0,t-86400,t-43200 if status=='Validated' else None)).lastrowid
 def add(key,desc,typ,n,allergens,status='Available',offset=0,benef=None,rating=None):
  historical=status=='Collected'; start=t-7200 if historical else t+7200+offset; end=start+7200; cutoff=end
  lid=c.execute('INSERT INTO lots(donor_id,description,food_type,portions,allergens,cutoff,status,created) VALUES(?,?,?,?,?,?,?,?)',(ids[key],desc,typ,n,allergens,cutoff,status,t-86400 if historical else t)).lastrowid
  sid=c.execute('INSERT INTO slots(lot_id,start,end) VALUES(?,?,?)',(lid,start,end)).lastrowid
  if status=='Available':c.execute('INSERT INTO slots(lot_id,start,end) VALUES(?,?,?)',(lid,start+3600,end+3600));c.execute('UPDATE lots SET cutoff=? WHERE id=?',(end+3600,lid))
  if benef:
   rid=c.execute('INSERT INTO reservations(lot_id,slot_id,beneficiary_id,code,status,created,rating,reminded) VALUES(?,?,?,?,?,?,?,?)',(lid,sid,ids[benef],pickup_code(c),status,t-8000 if historical else t,rating,1 if historical else 0)).lastrowid
   audit(c,ids[benef],'Reserved',rid)
   if historical:audit(c,ids[key],'Collected',rid)
   else:notify(c,ids[benef],'Your demo reservation is confirmed');notify(c,ids[key],'New reservation received')
  return lid
 items=[('salma','Artisan baguettes and sesame bread','Bread',24,'Gluten, sesame'),('salma','Butter croissants and pain au chocolat','Bread',16,'Gluten, milk, eggs'),('salma','Mini fruit tarts','Desserts',12,'Gluten, milk, eggs'),('nour','Traditional vegetable couscous','Meals',18,'Gluten'),('nour','Chicken and rice lunch boxes','Meals',10,'None declared'),('nour','Fresh seasonal salad bowls','Vegetables',14,'None declared'),('karim','Fresh tomatoes and peppers','Vegetables',30,'None declared'),('karim','Apples, oranges and bananas','Fruit',22,'None declared'),('karim','Plain yogurt and fresh cheese','Dairy',15,'Milk'),('karim','Pantry rice and pasta packs','Other',20,'Gluten'),('zaytouna','Chickpea lablabi bowls','Meals',18,'Gluten'),('zaytouna','Olive bread and savory pastries','Bread',15,'Gluten, eggs'),('zaytouna','Date and orange fruit boxes','Fruit',12,'None declared')]
 for j,item in enumerate(items):add(*item,offset=(j%3)*3600)
 add('salma','Reserved breakfast pastries','Bread',8,'Gluten, milk','Reserved',benef='amal')
 add('nour','Reserved family meal boxes','Meals',6,'None declared','Reserved',benef='youssef')
 for j in range(8):
  key=['salma','nour','karim','zaytouna'][j%4];add(key,['Bread assortment','Prepared lunch','Vegetable basket','Family dinner'][j%4],['Bread','Meals','Vegetables','Meals'][j%4],10+j*3,'Gluten' if j%4==0 else 'None declared','Collected',benef=['amal','sara','youssef','solidarity'][j%4],rating=4+j%2)
 issue=add('karim','Demo lot awaiting moderation','Other',5,'Not yet confirmed')
 c.execute('INSERT INTO reports(reporter,lot_id,reason,created) VALUES(?,?,?,?)',(ids['sara'],issue,'Allergen information needs clarification (demo)',t))
 issue=add('nour','Surplus sandwich box','Meals',9,'Gluten')
 c.execute('INSERT INTO reports(reporter,lot_id,reason,created) VALUES(?,?,?,?)',(ids['youssef'],issue,'Pick-up address needs clarification (demo)',t))
 c.execute("INSERT INTO demo_versions VALUES('showcase-v2')")
def release(c,lid):c.execute("UPDATE lots SET status=CASE WHEN cutoff>? THEN 'Available' ELSE 'Expired' END WHERE id=? AND status='Reserved'",(now(),lid))
def finish(c,r,status,actor):
 c.execute('UPDATE reservations SET status=? WHERE id=?',(status,r['id']));release(c,r['lot_id']);audit(c,actor,status,r['id']);notify(c,r['beneficiary_id'],f'Reservation #{r["id"]}: {status}');notify(c,r['donor_id'],f'Reservation #{r["id"]}: {status}')
def jobs():
 with tx() as c:
  t=now();c.execute("UPDATE lots SET status='Expired' WHERE status='Available' AND cutoff<=?",(t,))
  for u in rows(c,"SELECT id FROM users WHERE status='Suspended' AND suspended_until<=?",(t,)):
   c.execute("UPDATE users SET status='Active',suspended_until=0 WHERE id=?",(u['id'],));notify(c,u['id'],'Suspension ended')
  for r in rows(c,"SELECT r.*,l.donor_id,s.start,s.end FROM reservations r JOIN lots l ON l.id=r.lot_id JOIN slots s ON s.id=r.slot_id WHERE r.status='Reserved'"):
   if r['end']<=t:
    finish(c,r,'Not collected',r['beneficiary_id']);u=r['beneficiary_id'];c.execute('INSERT INTO warnings(reservation_id,user_id,created) VALUES(?,?,?)',(r['id'],u,t));c.execute('UPDATE users SET warnings=warnings+1 WHERE id=?',(u,));notify(c,u,'No-show warning')
    if one(c,'SELECT warnings FROM users WHERE id=?',(u,))[0]>=3:
     c.execute("UPDATE users SET status='Suspended',warnings=0,suspended_until=? WHERE id=? AND status!='Deleted'",(t+604800,u));notify(c,u,'Account suspended for seven days')
   elif not r['reminded'] and r['start']-7200<=t:
    c.execute('UPDATE reservations SET reminded=1 WHERE id=?',(r['id'],));notify(c,r['beneficiary_id'],'Pick-up reminder')
@asynccontextmanager
async def lifespan(app):
 init();stop=threading.Event()
 def loop():
  while not stop.is_set():
   try:jobs()
   except Exception as e:print('Scheduler:',e)
   stop.wait(30)
 threading.Thread(target=loop,daemon=True).start();yield;stop.set()
app=FastAPI(lifespan=lifespan)
def user(c,req,role=None):
 token=req.cookies.get('session','');r=one(c,'SELECT u.*,s.seen FROM sessions s JOIN users u ON u.id=s.user_id WHERE token=?',(token,))
 if not r or r['seen']<now()-1800 or r['status']=='Deleted':fail('Please sign in',401)
 if role and r['role']!=role:fail('Access denied',403)
 c.execute('UPDATE sessions SET seen=? WHERE token=?',(now(),token));return r
def public(u):return {k:u[k] for k in ['id','email','role','status','name','phone','area','address','type','hours','reason','warnings','suspended_until']}
@app.post('/api/register')
def register(d:dict):
 role=d.get('role');email=str(d.get('email','')).strip().lower();password=d.get('password','')
 if role not in ['Donor','Beneficiary'] or '@' not in email or len(password)<10:fail('Valid email, role and password (10 characters) required')
 required=['name','phone','area','type']+(['address','hours'] if role=='Donor' else [])
 if any(not str(d.get(k,'')).strip() for k in required):fail('Complete all required profile fields')
 with tx() as c:
  if one(c,'SELECT id FROM users WHERE email=?',(email,)):fail('Email already registered')
  c.execute('INSERT INTO users(email,password,role,status,name,phone,area,address,type,hours,created) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(email,pw(password),role,'Pending' if role=='Donor' else 'Active',*[d.get(k,'') for k in ['name','phone','area','address','type','hours']],now()))
 return {'ok':True}
@app.post('/api/login')
def login(d:dict):
 error=None;token=None
 with tx() as c:
  u=one(c,'SELECT * FROM users WHERE email=?',(str(d.get('email','')).lower().strip(),))
  if not u or u['status']=='Deleted':error='Invalid credentials'
  elif u['locked_until']>now():error='Account temporarily locked'
  elif not hmac.compare_digest(pw(str(d.get('password','')),u['password'].split(':')[0]),u['password']):
   c.execute('UPDATE users SET failed=failed+1,locked_until=CASE WHEN failed>=4 THEN ? ELSE locked_until END WHERE id=?',(now()+900,u['id']));error='Invalid credentials'
  else:
   token=secrets.token_urlsafe(32);c.execute('UPDATE users SET failed=0,locked_until=0 WHERE id=?',(u['id'],));c.execute('INSERT INTO sessions VALUES(?,?,?)',(token,u['id'],now()))
 if error:fail(error,401)
 resp=JSONResponse({'ok':True});resp.set_cookie('session',token,httponly=True,samesite='strict',secure=os.getenv('HTTPS')=='1');return resp
@app.post('/api/logout')
def logout(req:Request):
 with tx() as c:c.execute('DELETE FROM sessions WHERE token=?',(req.cookies.get('session',''),))
 resp=JSONResponse({'ok':True});resp.delete_cookie('session');return resp
@app.get('/api/me')
def me(req:Request):
 with tx() as c:return public(user(c,req))
@app.post('/api/profile')
def profile(d:dict,req:Request):
 with tx() as c:
  u=user(c,req);keys=['name','phone','area','address','type','hours'];vals=[str(d.get(k,u[k] or '')).strip() for k in keys];status=u['status']
  if u['role']=='Donor' and (status=='Rejected' or vals[3]!=u['address'] or vals[4]!=u['type']):status='Pending'
  c.execute('UPDATE users SET name=?,phone=?,area=?,address=?,type=?,hours=?,status=? WHERE id=?',(*vals,status,u['id']))
 return {'ok':True}
@app.get('/api/lots')
def lots(area:str='',food:str='',req:Request=None):
 with tx() as c:
  result=rows(c,"SELECT l.*,u.name donor,u.area,u.address,(SELECT AVG(r.rating) FROM reservations r JOIN lots ll ON ll.id=r.lot_id WHERE ll.donor_id=u.id) rating FROM lots l JOIN users u ON u.id=l.donor_id WHERE l.status='Available' AND l.cutoff>? AND u.status='Validated' AND u.area LIKE ? AND l.food_type LIKE ?",(now(),'%'+area+'%','%'+food+'%'))
  for l in result:l['slots']=rows(c,'SELECT * FROM slots WHERE lot_id=? AND start>?',(l['id'],now()))
  return [l for l in result if l['slots']]
@app.post('/api/lot')
def save_lot(d:dict,req:Request):
 with tx() as c:
  u=user(c,req,'Donor');status='Draft' if d.get('draft') else 'Available'
  if status=='Available' and u['status']!='Validated':fail('Donor must be validated')
  try: portions=int(d['portions']);cutoff=stamp(d['cutoff']);slots=[(stamp(x['start']),stamp(x['end'])) for x in d['slots']]
  except (KeyError,ValueError,TypeError):fail('Invalid lot fields')
  if portions<=0 or not d.get('description') or not d.get('food_type') or not d.get('allergens') or not slots or cutoff<=now() or any(a<now() or a>=b or a>=cutoff for a,b in slots) or cutoff>max(b for a,b in slots):fail('Invalid portions, allergens, cutoff or slots')
  vals=(d['description'],d['food_type'],portions,d['allergens'],cutoff,status)
  if d.get('id'):
   lid=int(d['id']);l=one(c,'SELECT * FROM lots WHERE id=? AND donor_id=?',(lid,u['id']))
   if not l or l['status'] not in ['Draft','Available']:fail('Lot cannot be edited')
   c.execute('UPDATE lots SET description=?,food_type=?,portions=?,allergens=?,cutoff=?,status=? WHERE id=?',(*vals,lid));c.execute('DELETE FROM slots WHERE lot_id=? AND id NOT IN (SELECT slot_id FROM reservations)',(lid,))
   # Historical slots remain immutable; new slots are used for future search.
  else:lid=c.execute('INSERT INTO lots(description,food_type,portions,allergens,cutoff,status,donor_id,created) VALUES(?,?,?,?,?,?,?,?)',(*vals,u['id'],now())).lastrowid
  for a,b in slots:c.execute('INSERT INTO slots(lot_id,start,end) VALUES(?,?,?)',(lid,a,b))
 return {'id':lid}
@app.post('/api/reserve')
def reserve(d:dict,req:Request):
 with tx() as c:
  u=user(c,req,'Beneficiary');l=one(c,'SELECT l.*,u.status donor_status FROM lots l JOIN users u ON u.id=l.donor_id WHERE l.id=?',(d.get('lot_id'),));s=one(c,'SELECT * FROM slots WHERE id=? AND lot_id=?',(d.get('slot_id'),d.get('lot_id')))
  if u['status']!='Active':fail('Account cannot reserve')
  if not l or l['status']!='Available' or l['cutoff']<=now() or l['donor_status']!='Validated':fail('Lot unavailable',409)
  if not s or s['start']<=now():fail('Invalid slot')
  if one(c,"SELECT COUNT(*) FROM reservations WHERE beneficiary_id=? AND status='Reserved'",(u['id'],))[0]>=3:fail('Three active reservations maximum')
  code=pickup_code(c);rid=c.execute("INSERT INTO reservations(lot_id,slot_id,beneficiary_id,code,status,created) VALUES(?,?,?,?,'Reserved',?)",(l['id'],s['id'],u['id'],code,now())).lastrowid;c.execute("UPDATE lots SET status='Reserved' WHERE id=?",(l['id'],));audit(c,u['id'],'Reserved',rid)
  for uid in [u['id'],l['donor_id']]:notify(c,uid,f'Reservation #{rid} confirmed')
 return {'id':rid,'code':code}
def indicators(c):
 def count(q):return one(c,q)[0]
 published=count("SELECT COUNT(*) FROM lots WHERE status!='Draft'")
 closed=count("SELECT COUNT(*) FROM reservations WHERE status!='Reserved'")
 missed=count("SELECT COUNT(*) FROM reservations WHERE status='Not collected'")
 delays=[r[0] for r in c.execute('SELECT MIN(r.created)-l.created FROM lots l JOIN reservations r ON r.lot_id=l.id GROUP BY l.id')]
 checked=count("SELECT COUNT(*) FROM users WHERE role='Donor' AND validated IS NOT NULL")
 timely=count("SELECT COUNT(*) FROM users WHERE role='Donor' AND validated IS NOT NULL AND validated-created<=172800")
 collected=count("SELECT COUNT(*) FROM lots WHERE status='Collected'")
 return {'collection_rate':f'{100*collected/published:.1f}%' if published else '—','no_show_rate':f'{100*missed/closed:.1f}%' if closed else '—','double_reservations':count("SELECT COUNT(*) FROM (SELECT lot_id FROM reservations WHERE status='Reserved' GROUP BY lot_id HAVING COUNT(*)>1)"),'median_minutes':round(statistics.median(delays)/60,1) if delays else '—','validation_48h':f'{timely}/{checked}' if checked else '—'}
@app.get('/api/workspace')
def workspace(req:Request):
 with tx() as c:
  u=user(c,req);uid=u['id'];role=u['role'];data={'user':public(u),'notifications':rows(c,'SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC',(uid,))}
  q='SELECT r.*,l.description,l.portions,l.donor_id,l.allergens,s.start,s.end,d.name donor,d.address,b.name beneficiary,b.phone FROM reservations r JOIN lots l ON l.id=r.lot_id JOIN slots s ON s.id=r.slot_id JOIN users d ON d.id=l.donor_id JOIN users b ON b.id=r.beneficiary_id '
  if role=='Donor':
   data['lots']=rows(c,'SELECT * FROM lots WHERE donor_id=? ORDER BY id DESC',(uid,));
   for l in data['lots']:l['slots']=rows(c,'SELECT * FROM slots WHERE lot_id=?',(l['id'],))
   data['reservations']=rows(c,q+'WHERE l.donor_id=? ORDER BY r.id DESC',(uid,));data['reports']=rows(c,'SELECT p.id,p.reason,p.status,p.decision FROM reports p JOIN lots l ON l.id=p.lot_id WHERE l.donor_id=?',(uid,));data['rating']=one(c,'SELECT AVG(r.rating) FROM reservations r JOIN lots l ON l.id=r.lot_id WHERE l.donor_id=?',(uid,))[0]
   for r in data['reservations']:r.pop('code');r.pop('phone') if r['status']!='Reserved' else None;r.pop('beneficiary') if r['status']!='Reserved' else None
  elif role=='Beneficiary':
   data['reservations']=rows(c,q+'WHERE r.beneficiary_id=? ORDER BY r.id DESC',(uid,))
  else:
   data['users']=rows(c,'SELECT id,role,status,name,area,address,type,hours,reason,warnings FROM users WHERE role!=\'Administrator\'');data['reports']=rows(c,'SELECT p.*,l.donor_id,l.description,l.status lot_status FROM reports p JOIN lots l ON l.id=p.lot_id');data['audit']=rows(c,'SELECT * FROM audit ORDER BY id DESC LIMIT 100');data['stats']={'portions':one(c,"SELECT COALESCE(SUM(portions),0) FROM lots WHERE status='Collected'")[0],'donations':one(c,"SELECT COUNT(*) FROM lots WHERE status='Collected'")[0],'available':one(c,"SELECT COUNT(*) FROM lots WHERE status='Available'")[0],'pending':one(c,"SELECT COUNT(*) FROM users WHERE status='Pending' AND role='Donor'")[0], 'reports':one(c,"SELECT COUNT(*) FROM reports WHERE status='Open'")[0], 'suspended':one(c,"SELECT COUNT(*) FROM users WHERE status='Suspended'")[0]};data['stats'].update(indicators(c));data['inventory']=rows(c,"SELECT l.id,l.description,l.status,l.portions,u.name donor FROM lots l JOIN users u ON u.id=l.donor_id ORDER BY l.id DESC");data['active_reservations']=rows(c,"SELECT r.id,l.description,d.name donor,s.start,s.end FROM reservations r JOIN lots l ON l.id=r.lot_id JOIN users d ON d.id=l.donor_id JOIN slots s ON s.id=r.slot_id WHERE r.status='Reserved'")
  return data
@app.post('/api/action')
def action(d:dict,req:Request):
 error=None
 with tx() as c:
  u=user(c,req);uid=u['id'];a=d.get('action');i=d.get('id');role=u['role']
  if a=='read':c.execute('UPDATE notifications SET read=1 WHERE user_id=?',(uid,))
  elif a=='delete_request':
   for admin in rows(c,"SELECT id FROM users WHERE role='Administrator'"):notify(c,admin['id'],f'Account deletion requested: user #{uid}')
  elif a in ['cancel','collect','rate','admin_cancel']:
   r=one(c,'SELECT r.*,l.donor_id,s.start,s.end FROM reservations r JOIN lots l ON l.id=r.lot_id JOIN slots s ON s.id=r.slot_id WHERE r.id=?',(i,))
   if not r:fail('Reservation not found',404)
   if a=='cancel' and role=='Beneficiary' and r['beneficiary_id']==uid and r['status']=='Reserved' and now()<=r['start']-3600:finish(c,r,'Cancelled',uid)
   elif a=='admin_cancel' and role=='Administrator' and r['status']=='Reserved':finish(c,r,'Cancelled',uid)
   elif a=='collect' and role=='Donor' and r['donor_id']==uid and r['status']=='Reserved' and r['start']<=now()<r['end']:
    if r['code_attempts']>=5:error='Code locked after five attempts; contact administrator'
    elif not hmac.compare_digest(r['code'],str(d.get('code','')).strip().upper()):
     c.execute('UPDATE reservations SET code_attempts=code_attempts+1 WHERE id=?',(i,));error=f"Incorrect code. {4-r['code_attempts']} attempts remaining."
    else:
     finish(c,r,'Collected',uid);c.execute("UPDATE lots SET status='Collected' WHERE id=?",(r['lot_id'],))
   elif a=='rate' and role=='Beneficiary' and r['beneficiary_id']==uid and r['status']=='Collected' and r['rating'] is None and d.get('rating') in [1,2,3,4,5]:c.execute('UPDATE reservations SET rating=? WHERE id=?',(d['rating'],i))
   else:fail('Action not permitted, wrong code or outside allowed time')
  elif a=='report' and role=='Beneficiary':
   if not one(c,'SELECT id FROM lots WHERE id=?',(i,)) or not str(d.get('reason','')).strip():fail('Lot and reason required')
   c.execute('INSERT INTO reports(reporter,lot_id,reason,created) VALUES(?,?,?,?)',(uid,i,d['reason'],now()))
  elif a=='remove' and role=='Donor':
   if not c.execute("UPDATE lots SET status='Removed' WHERE id=? AND donor_id=? AND status IN ('Draft','Available')",(i,uid)).rowcount:fail('Cannot remove lot')
  elif role=='Administrator' and a in ['validate','reject','review','reactivate','delete_donor']:
   target=one(c,'SELECT * FROM users WHERE id=?',(i,));
   if not target:fail('Account not found')
   if a=='reactivate' and target['role']=='Beneficiary' and target['status']=='Suspended':c.execute("UPDATE users SET status='Active',suspended_until=0 WHERE id=?",(i,))
   elif target['role']=='Donor' and target['status']!='Deleted':
    if a=='reject' and not str(d.get('reason','')).strip():fail('Reason required')
    status={'validate':'Validated','reject':'Rejected','review':'Under review','delete_donor':'Deleted'}.get(a)
    if not status:fail('Invalid action')
    if a=='delete_donor':
     for r in rows(c,"SELECT r.*,l.donor_id FROM reservations r JOIN lots l ON l.id=r.lot_id WHERE l.donor_id=? AND r.status='Reserved'",(i,)):finish(c,r,'Cancelled',uid)
     c.execute("UPDATE lots SET status='Removed' WHERE donor_id=? AND status IN ('Available','Draft','Reserved')",(i,));c.execute("UPDATE users SET email=?,name='Deleted donor',phone='',address='',area='',hours='',password='' WHERE id=?",(f'deleted-{i}@invalid.local',i));c.execute('DELETE FROM sessions WHERE user_id=?',(i,))
    c.execute('UPDATE users SET status=?,reason=?,validated=CASE WHEN ?=\'Validated\' THEN ? ELSE validated END WHERE id=?',(status,d.get('reason',''),status,now(),i))
   else:fail('Invalid account action')
   notify(c,i,a+' '+str(d.get('reason','')));audit(c,uid,a,i)
  elif role=='Administrator' and a in ['dismiss','remove_report','review_report']:
   p=one(c,'SELECT p.*,l.donor_id,l.status lot_status FROM reports p JOIN lots l ON l.id=p.lot_id WHERE p.id=?',(i,));
   if not p or p['status']!='Open':fail('Report unavailable')
   if a=='remove_report':
    if p['lot_status'] not in ['Draft','Available']:fail('Lot cannot be removed')
    c.execute("UPDATE lots SET status='Removed' WHERE id=?",(p['lot_id'],))
   if a=='review_report':c.execute("UPDATE users SET status='Under review' WHERE id=? AND status='Validated'",(p['donor_id'],))
   c.execute("UPDATE reports SET status='Resolved',decision=? WHERE id=?",(a,i));audit(c,uid,a,i)
  else:fail('Action not permitted',403)
 if error:fail(error)
 return {'ok':True}
@app.post('/api/forgot')
def forgot(d:dict):
 host=os.getenv('SMTP_HOST');sender=os.getenv('SMTP_FROM');base=os.getenv('PUBLIC_URL')
 if not (host and sender and base):fail('Email delivery is not configured. Ask the administrator.')
 with tx() as c:
  u=one(c,"SELECT id,email FROM users WHERE email=? AND status!='Deleted'",(str(d.get('email','')).strip().lower(),))
  if not u:return {'ok':True}
  token=secrets.token_urlsafe(32);digest=hashlib.sha256(token.encode()).hexdigest()
  c.execute('DELETE FROM resets WHERE user_id=?',(u['id'],));c.execute('INSERT INTO resets VALUES(?,?,?)',(digest,u['id'],now()+3600))
  recipient=u['email']
 msg=EmailMessage();msg['Subject']='GoodHarvest password reset';msg['From']=sender;msg['To']=recipient;msg.set_content('Reset within one hour: '+base.rstrip('/')+'/#reset/'+token)
 try:
  with smtplib.SMTP(host,int(os.getenv('SMTP_PORT','587')),timeout=10) as mail:
   mail.starttls(context=ssl.create_default_context())
   if os.getenv('SMTP_USER'):mail.login(os.environ['SMTP_USER'],os.environ['SMTP_PASSWORD'])
   mail.send_message(msg)
 except Exception:fail('Email delivery unavailable',503)
 return {'ok':True}
@app.post('/api/reset')
def reset(d:dict):
 password=str(d.get('password',''));digest=hashlib.sha256(str(d.get('token','')).encode()).hexdigest()
 if len(password)<10:fail('Password must contain at least 10 characters')
 with tx() as c:
  r=one(c,'SELECT * FROM resets WHERE token=? AND expires>?',(digest,now()))
  if not r:fail('Invalid or expired reset link')
  c.execute('UPDATE users SET password=?,failed=0,locked_until=0 WHERE id=?',(pw(password),r['user_id']));c.execute('DELETE FROM resets WHERE user_id=?',(r['user_id'],));c.execute('DELETE FROM sessions WHERE user_id=?',(r['user_id'],))
 return {'ok':True}
app.mount('/',StaticFiles(directory=ROOT/'frontend',html=True),name='frontend')



