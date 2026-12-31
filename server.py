#!/usr/bin/env python3
"""Calendrier du club CLSO. Python 3.9+, aucune dépendance."""
import base64, binascii, hashlib, hmac, json, os, re, secrets, smtplib, sqlite3, ssl, sys, threading, time
from datetime import date
from email.message import EmailMessage
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
ENV = os.environ.get
DB = ENV('DB_PATH', str(HERE / 'clso.db'))
URL = ENV('SITE_URL', 'https://calendrier-clso.fr').rstrip('/')
PORT = int(ENV('PORT', '8127'))
ADMINS = {a.strip().lower() for a in ENV('ADMIN_EMAILS', '').split(',') if a.strip()}
SECURE = URL.startswith('https://')
SESSION_TTL = 365 * 86400
LOCK = threading.RLock()
MAIL = re.compile(r'^[^@\s<>,;"]{1,64}@[^@\s<>,;"]+\.[^@\s<>,;"]{2,}$')

db = sqlite3.connect(DB, check_same_thread=False, isolation_level=None)
db.row_factory = sqlite3.Row
db.executescript('''
PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA secure_delete=ON;
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, first TEXT NOT NULL, last TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'membre', ok INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL, pw TEXT);
DROP TABLE IF EXISTS codes;
CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY, user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, exp INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, t TEXT NOT NULL, d TEXT NOT NULL, f TEXT, n TEXT NOT NULL, l TEXT, z TEXT, o TEXT, i TEXT, u TEXT, p TEXT);
CREATE TABLE IF NOT EXISTS geo(q TEXT PRIMARY KEY, lat REAL, lon REAL, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS answers(user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  event TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE, s TEXT NOT NULL, g INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(user,event));
CREATE TABLE IF NOT EXISTS infos(id INTEGER PRIMARY KEY, event TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
  user INTEGER REFERENCES users(id) ON DELETE SET NULL, k TEXT NOT NULL, x TEXT NOT NULL, u TEXT, img BLOB, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS routes(id INTEGER PRIMARY KEY, event TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE, name TEXT, km TEXT, dp INTEGER, hour TEXT, u TEXT,
  user INTEGER REFERENCES users(id) ON DELETE SET NULL);
CREATE TABLE IF NOT EXISTS facts(event TEXT PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE, km TEXT, dp INTEGER, hour TEXT, u TEXT,
  user INTEGER REFERENCES users(id) ON DELETE SET NULL, place TEXT);
CREATE TABLE IF NOT EXISTS rides(id INTEGER PRIMARY KEY, event TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
  user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, place TEXT NOT NULL, hour TEXT, seats INTEGER NOT NULL, x TEXT, UNIQUE(event,user));
CREATE TABLE IF NOT EXISTS pax(ride INTEGER NOT NULL REFERENCES rides(id) ON DELETE CASCADE, user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, PRIMARY KEY(ride,user));
CREATE TABLE IF NOT EXISTS seeks(event TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE, user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, place TEXT NOT NULL, PRIMARY KEY(event,user));
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, x TEXT NOT NULL, event TEXT, at INTEGER NOT NULL, seen INTEGER NOT NULL DEFAULT 0);
''')
COLS = ('id', 't', 'd', 'f', 'n', 'l', 'z', 'o', 'i', 'u', 'p')
GEO_URL = ENV('GEO_URL', 'https://nominatim.openstreetmap.org/search')


def one(q, *a): return db.execute(q, a).fetchone()
def rows(q, *a): return [dict(r) for r in db.execute(q, a)]


if 'pw' not in [r['name'] for r in db.execute('PRAGMA table_info(users)')]: db.execute('ALTER TABLE users ADD COLUMN pw TEXT')
if 'route' not in [r['name'] for r in db.execute('PRAGMA table_info(answers)')]: db.execute('ALTER TABLE answers ADD COLUMN route INTEGER REFERENCES routes(id) ON DELETE SET NULL')
# base créée par une version sans carte : on ajoute les colonnes
if 'place' not in [r['name'] for r in db.execute('PRAGMA table_info(facts)')]: db.execute('ALTER TABLE facts ADD COLUMN place TEXT')
if 'p' not in [r['name'] for r in db.execute('PRAGMA table_info(events)')]:
    db.execute('ALTER TABLE events ADD COLUMN p TEXT')
    for e in json.loads((HERE / 'events.json').read_text('utf-8')): db.execute('UPDATE events SET p=? WHERE id=?', (e.get('p'), e['id']))
if not one("SELECT 1 FROM meta WHERE k='secret'"):
    db.execute("INSERT INTO meta VALUES('secret',?)", (secrets.token_hex(32),))
if not one("SELECT 1 FROM meta WHERE k='seed'"):
    db.execute('BEGIN')
    for e in json.loads((HERE / 'events.json').read_text('utf-8')):
        db.execute('INSERT INTO events(id,t,d,f,n,l,z,o,i,u,p) VALUES(?,?,?,?,?,?,?,?,?,?,?)', [e.get(c) for c in COLS])
    db.execute("INSERT INTO meta VALUES('seed','1')")
    db.execute('COMMIT')
if not one("SELECT 1 FROM meta WHERE k='routes'"):  # « Trail, 8, 10, 14 km » -> trois parcours
    db.execute('BEGIN')
    for e in rows("SELECT id,o FROM events WHERE t='p'"):
        d = (e['o'] or '').split(', ')[1:]
        if len(d) > 1 and all(re.match(r'^(KV|\d+(,\d+)?( km)?)$', x) for x in d):
            for x in d: db.execute('INSERT INTO routes(event,name,km) VALUES(?,?,?)', (e['id'], *(('KV', '') if x == 'KV' else ('', x.replace(' km', '') + ' km'))))
    db.execute("INSERT INTO meta VALUES('routes','1')")
    db.execute('COMMIT')
SECRET = one("SELECT v FROM meta WHERE k='secret'")['v'].encode()


def rnd(n): return ''.join(secrets.choice('ABCDEFGHJKMNPQRSTUVWXYZ23456789') for _ in range(n))
if not one("SELECT 1 FROM meta WHERE k='club'"): db.execute("INSERT INTO meta VALUES('club',?)", ('CLSO-' + rnd(6),))
def club(): return one("SELECT v FROM meta WHERE k='club'")['v']


def scrypt(p, salt): return hashlib.scrypt(p.encode(), salt=salt, n=2**14, r=8, p=1).hex()
def pw_hash(p): salt = secrets.token_bytes(16); return salt.hex() + ':' + scrypt(p, salt)
def pw_ok(p, h):
    salt, want = (h or '00' * 16 + ':').split(':')  # même durée si le compte n'existe pas
    return hmac.compare_digest(scrypt(p, bytes.fromhex(salt)), want)


def digest(s): return hmac.new(SECRET, s.encode(), hashlib.sha256).hexdigest()


class Err(Exception):
    def __init__(self, code, msg): self.code, self.msg = code, msg


HITS = {}
def limit(key, n, per):
    """n essais au plus par période (secondes)."""
    if too_many(key, n, per): raise Err(429, 'Trop d’essais. Attends un peu et recommence.')
    HITS.setdefault(key, []).append(time.time())


def too_many(key, n, per):
    now = time.time()
    if len(HITS) > 5000:
        for k in [k for k, v in HITS.items() if not v or v[-1] < now - 3600]: del HITS[k]
    HITS[key] = [t for t in HITS.get(key, []) if t > now - per]
    return len(HITS[key]) >= n


def guard(keys):
    """Bloque après trop d'échecs ; un essai réussi ne compte pas."""
    for k, n in keys:
        if too_many(k, n, 900): raise Err(429, 'Trop d’essais. Réessaie dans 15 minutes.')
def failed(keys, msg):
    for k, _ in keys: HITS.setdefault(k, []).append(time.time())
    raise Err(400, msg)


def send(to, subject, text):
    host = ENV('SMTP_HOST')
    if not host: return  # emails facultatifs : les alertes restent dans l'appli
    m = EmailMessage(); m['From'] = ENV('MAIL_FROM', 'CLSO <calendrier@calendrier-clso.fr>'); m['To'] = to; m['Subject'] = subject
    m.set_content(text)
    def go():
        try:
            port, ctx = int(ENV('SMTP_PORT', '587')), ssl.create_default_context()
            with (smtplib.SMTP_SSL(host, port, timeout=20, context=ctx) if port == 465 else smtplib.SMTP(host, port, timeout=20)) as s:
                if port != 465: s.starttls(context=ctx)
                if ENV('SMTP_USER'): s.login(ENV('SMTP_USER'), ENV('SMTP_PASS', ''))
                s.send_message(m)
        except Exception as e: print('Envoi email échoué :', type(e).__name__, e, file=sys.stderr, flush=True)
    threading.Thread(target=go, daemon=True).start()


def txt(b, k, n, req=False):
    v = b.get(k)
    v = ' '.join(v.split())[:n] if isinstance(v, str) else ''
    if req and not v: raise Err(400, 'Il manque une information.')
    return v


def day(v):
    try: return date.fromisoformat(v).isoformat()
    except (TypeError, ValueError): raise Err(400, 'Date invalide.')


def mail(b):
    e = txt(b, 'email', 200).lower()
    if not MAIL.match(e): raise Err(400, 'Cette adresse email n’est pas valide.')
    return e


def state(u):
    me = {k: u[k] for k in ('id', 'first', 'last', 'email', 'role', 'ok')}
    if not u['ok']: return {'me': me}
    boss = u['role'] == 'bureau'
    r = {'me': me, 'events': rows('SELECT * FROM events ORDER BY d,n'),
         'answers': rows('SELECT a.* FROM answers a JOIN users u ON u.id=a.user WHERE u.ok=1'),
         'members': rows('SELECT id,first,last,role' + (',email' if boss else '') + ' FROM users WHERE ok=1 ORDER BY first,last')}
    r['infos'] = rows('SELECT id,event,user,k,x,u,img IS NOT NULL AS img,at FROM infos ORDER BY id')
    r['routes'] = rows('SELECT * FROM routes')
    r['facts'] = rows('SELECT * FROM facts')
    r['rides'] = rows('SELECT * FROM rides ORDER BY hour,id'); r['pax'] = rows('SELECT * FROM pax'); r['seeks'] = rows('SELECT * FROM seeks')
    r['alerts'] = rows('SELECT id,x,event,at,seen FROM alerts WHERE user=? ORDER BY id DESC LIMIT 40', u['id'])
    if boss: r['club'] = club()
    return r


def alert(uid, text, event=None, email=False):
    """Alerte dans l'appli, doublée d'un email si c'est important."""
    db.execute('INSERT INTO alerts(user,x,event,at) VALUES(?,?,?,?)', (uid, text, event, int(time.time())))
    db.execute('DELETE FROM alerts WHERE user=? AND id NOT IN (SELECT id FROM alerts WHERE user=? ORDER BY id DESC LIMIT 40)', (uid, uid))
    if email: send(one('SELECT email FROM users WHERE id=?', uid)['email'], text[:120], f'{text}\n\n{URL}')


def full(u): return f"{u['first']} {u['last']}"
def event(b):
    e = one('SELECT * FROM events WHERE id=?', txt(b, 'event', 120, True))
    if not e: raise Err(404, 'Cet événement n’existe plus.')
    return e
def coming(e, uid): return [r['user'] for r in rows('SELECT user FROM answers WHERE event=? AND user<>?', e, uid)]
def fr(d): return f'{d[8:]}/{d[5:7]}'


def leave_rides(u, e=None):
    """Retire quelqu'un des covoiturages (d'un événement, ou de tous) et prévient les autres."""
    w, a = (' AND r.event=?', (u['id'], e)) if e else ('', (u['id'],))
    for r in rows('SELECT r.*,e.n FROM rides r JOIN events e ON e.id=r.event WHERE r.user=?' + w, *a):
        for p in rows('SELECT user FROM pax WHERE ride=?', r['id']): alert(p['user'], f"{full(u)} ne propose plus de voiture pour {r['n']}", r['event'], True)
        db.execute('DELETE FROM rides WHERE id=?', (r['id'],))
    for r in rows('SELECT r.*,e.n FROM pax p JOIN rides r ON r.id=p.ride JOIN events e ON e.id=r.event WHERE p.user=?' + w, *a):
        db.execute('DELETE FROM pax WHERE ride=? AND user=?', (r['id'], u['id']))
        alert(r['user'], f"{full(u)} ne prend plus ta voiture pour {r['n']}", r['event'], True)
    db.execute('DELETE FROM seeks WHERE user=?' + (' AND event=?' if e else ''), a)


def yes(u, e): db.execute("INSERT INTO answers(user,event,s,g) VALUES(?,?,'oui',0) ON CONFLICT(user,event) DO UPDATE SET s='oui'", (u['id'], e))


# ---------- actions ----------
def a_ride(b, u, h):
    e = event(b); place, hour, x, n = txt(b, 'place', 80, True), txt(b, 'hour', 5), txt(b, 'x', 200), b.get('seats')
    if hour and not re.match(r'^([01]\d|2[0-3]):[0-5]\d$', hour): raise Err(400, 'Heure invalide.')
    if type(n) is not int or not 1 <= n <= 8: raise Err(400, 'Indique entre 1 et 8 places.')
    r = one('SELECT * FROM rides WHERE event=? AND user=?', e['id'], u['id'])
    if r:
        px = rows('SELECT user FROM pax WHERE ride=?', r['id'])
        if n < len(px): raise Err(400, f'Tu as déjà {len(px)} passager(s).')
        db.execute('UPDATE rides SET place=?,hour=?,seats=?,x=? WHERE id=?', (place, hour, n, x, r['id']))
        if (place, hour) != (r['place'], r['hour']):
            for p in px: alert(p['user'], f"{full(u)} a changé le départ pour {e['n']} : {place} {hour}".strip(), e['id'], True)
    else:
        leave_rides(u, e['id']); yes(u, e['id'])
        db.execute('INSERT INTO rides(event,user,place,hour,seats,x) VALUES(?,?,?,?,?,?)', (e['id'], u['id'], place, hour, n, x))
        for s in rows('SELECT user FROM seeks WHERE event=?', e['id']): alert(s['user'], f"{full(u)} propose une voiture pour {e['n']}, départ {place}", e['id'], True)
    return state(u)


def a_join(b, u, h):
    r = one('SELECT r.*,e.n FROM rides r JOIN events e ON e.id=r.event WHERE r.id=?', b.get('ride') if type(b.get('ride')) is int else 0)
    if not r: raise Err(404, 'Cette voiture n’est plus proposée.')
    if r['user'] == u['id']: raise Err(400, 'C’est ta voiture.')
    if one('SELECT 1 FROM pax WHERE ride=? AND user=?', r['id'], u['id']): return state(u)
    if one('SELECT COUNT(*) c FROM pax WHERE ride=?', r['id'])['c'] >= r['seats']: raise Err(409, 'Cette voiture est complète.')
    leave_rides(u, r['event']); yes(u, r['event'])
    db.execute('INSERT INTO pax VALUES(?,?)', (r['id'], u['id']))
    alert(r['user'], f"{full(u)} prend une place dans ta voiture pour {r['n']}", r['event'], True)
    return state(u)


def a_seek(b, u, h):
    e = event(b); place = txt(b, 'place', 80, True); leave_rides(u, e['id']); yes(u, e['id'])
    db.execute('INSERT INTO seeks VALUES(?,?,?)', (e['id'], u['id'], place))
    for r in rows('SELECT user FROM rides r WHERE event=? AND seats>(SELECT COUNT(*) FROM pax WHERE ride=r.id)', e['id']):
        alert(r['user'], f"{full(u)} cherche une place pour {e['n']}, depuis {place}", e['id'])
    return state(u)


def a_ride_leave(b, u, h): leave_rides(u, event(b)['id']); return state(u)


def a_info(b, u, h):
    e = event(b); limit(f"i{u['id']}", 40, 3600)
    k, x, link, img = b.get('k'), txt(b, 'x', 600), txt(b, 'u', 300), None
    if k not in ('parcours', 'distance', 'horaires', 'conseil'): raise Err(400, 'Choisis un type d’info.')
    if link and not re.match(r'^https?://\S+$', link): raise Err(400, 'Le lien doit commencer par https://')
    if b.get('img'):
        try: img = base64.b64decode(b['img'], validate=True)
        except (binascii.Error, TypeError, ValueError): raise Err(400, 'Image illisible.')
        if not img.startswith(b'\xff\xd8\xff') or len(img) > 900000: raise Err(400, 'Image trop lourde ou illisible.')
    if not (x or link or img): raise Err(400, 'Écris une info, ou ajoute un lien ou une image.')
    db.execute('INSERT INTO infos(event,user,k,x,u,img,at) VALUES(?,?,?,?,?,?,?)', (e['id'], u['id'], k, x, link, img, int(time.time())))
    for p in coming(e['id'], u['id']): alert(p, f"{full(u)} a ajouté une info sur {e['n']}", e['id'])
    return state(u)


def a_fact(b, u, h):
    e = event(b); limit(f"f{u['id']}", 40, 3600); km, hour, link, dp = txt(b, 'km', 24), txt(b, 'hour', 5), txt(b, 'u', 300), b.get('dp')
    if dp is not None and (type(dp) is not int or not 0 <= dp <= 20000): raise Err(400, 'Dénivelé invalide.')
    if hour and not re.match(r'^([01]\d|2[0-3]):[0-5]\d$', hour): raise Err(400, 'Heure invalide.')
    if link and not re.match(r'^https?://\S+$', link): raise Err(400, 'Le lien doit commencer par https://')
    db.execute('INSERT OR REPLACE INTO facts(event,km,dp,hour,u,user,place) VALUES(?,?,?,?,?,?,?)', (e['id'], km, dp, hour, link, u['id'], txt(b, 'place', 160)))
    return state(u)


def a_route(b, u, h):
    e = event(b); limit(f"f{u['id']}", 40, 3600); i = b.get('id')
    name, km, hour, link, dp = txt(b, 'name', 40), txt(b, 'km', 24), txt(b, 'hour', 5), txt(b, 'u', 300), b.get('dp')
    if not (name or km): raise Err(400, 'Donne un nom ou une distance.')
    if dp is not None and (type(dp) is not int or not 0 <= dp <= 20000): raise Err(400, 'Dénivelé invalide.')
    if hour and not re.match(r'^([01]\d|2[0-3]):[0-5]\d$', hour): raise Err(400, 'Heure invalide.')
    if link and not re.match(r'^https?://\S+$', link): raise Err(400, 'Le lien doit commencer par https://')
    if i is not None:
        if type(i) is not int or not one('SELECT 1 FROM routes WHERE id=? AND event=?', i, e['id']): raise Err(404, 'Ce parcours n’existe plus.')
        db.execute('UPDATE routes SET name=?,km=?,dp=?,hour=?,u=? WHERE id=?', (name, km, dp, hour, link, i))
    else:
        n = one('SELECT COUNT(*) c FROM routes WHERE event=?', e['id'])['c']
        if n >= 15: raise Err(400, 'Il y a déjà 15 parcours.')
        if not n:  # la distance déjà connue devient la première de la liste
            f = one('SELECT km FROM facts WHERE event=?', e['id']); d = (f and f['km']) or (', '.join((e['o'] or '').split(', ')[1:]) if e['t'] == 'p' else '')
            if d and d != 'Non précisé' and d != km: db.execute('INSERT INTO routes(event,name,km) VALUES(?,?,?)', (e['id'], '', d))
            db.execute("UPDATE facts SET km='' WHERE event=?", (e['id'],))
        db.execute('INSERT INTO routes(event,name,km,dp,hour,u,user) VALUES(?,?,?,?,?,?,?)', (e['id'], name, km, dp, hour, link, u['id']))
        for p in coming(e['id'], u['id']): alert(p, f"Nouveau parcours pour {e['n']} : {' · '.join(x for x in (name, km) if x)}", e['id'])
    return state(u)


def a_route_del(b, u, h):
    i = one('SELECT * FROM routes WHERE id=?', b.get('id') if type(b.get('id')) is int else 0)
    if i and i['user'] != u['id'] and u['role'] != 'bureau': raise Err(403, 'Seul l’auteur ou un admin peut supprimer ce parcours.')
    if i: db.execute('DELETE FROM routes WHERE id=?', (i['id'],))
    return state(u)


def a_info_del(b, u, h):
    i = one('SELECT user FROM infos WHERE id=?', b.get('id') if type(b.get('id')) is int else 0)
    if i and i['user'] != u['id'] and u['role'] != 'bureau': raise Err(403, 'Seul l’auteur ou un admin peut supprimer cette info.')
    db.execute('DELETE FROM infos WHERE id=?', (b.get('id') if i else 0,)); return state(u)


def a_seen(b, u, h): db.execute('UPDATE alerts SET seen=1 WHERE user=?', (u['id'],)); return state(u)



def password(b, k='pw'):
    p = b.get(k)
    if not isinstance(p, str) or not 8 <= len(p) <= 200: raise Err(400, 'Le mot de passe doit faire au moins 8 caractères.')
    return p


def connect(v, h):
    db.execute('DELETE FROM sessions WHERE exp<?', (time.time(),))
    t = secrets.token_urlsafe(32)
    db.execute('INSERT INTO sessions VALUES(?,?,?)', (digest(t), v['id'], int(time.time()) + SESSION_TTL))
    h.cookie = (t, SESSION_TTL)
    return state(v)


def a_login(b, u, h):
    e = mail(b); keys = [('l' + h.ip(), 40), ('p' + e, 10)]; guard(keys)
    v = one('SELECT * FROM users WHERE email=?', e); p = b.get('pw') if isinstance(b.get('pw'), str) else ''
    if not pw_ok(p[:200], v['pw'] if v else None): failed(keys, 'Email ou mot de passe incorrect.')
    return connect(v, h)


def a_signup(b, u, h):
    e = mail(b); keys = [('c' + h.ip(), 15)]; guard(keys)
    f, l, p = txt(b, 'first', 40, True), txt(b, 'last', 40, True), password(b)
    if not hmac.compare_digest(txt(b, 'club', 60).upper().encode(), club().upper().encode()): failed(keys, 'Ce n’est pas le bon code club.')
    v = one('SELECT * FROM users WHERE email=?', e)
    if v and v['pw']: raise Err(409, 'Un compte existe déjà avec cet email. Connecte-toi.')
    if v: db.execute('UPDATE users SET pw=?,first=?,last=?,ok=1 WHERE id=?', (pw_hash(p), f, l, v['id']))
    else:
        db.execute('INSERT INTO users(email,first,last,role,ok,created,pw) VALUES(?,?,?,?,1,?,?)', (e, f, l, 'bureau' if e in ADMINS else 'membre', int(time.time()), pw_hash(p)))
        for a in rows("SELECT id FROM users WHERE role='bureau' AND email<>?", e): alert(a['id'], f'{f} {l} vient de s’inscrire', None, True)
    return connect(one('SELECT * FROM users WHERE email=?', e), h)


def a_password(b, u, h):
    keys = [('p' + u['email'], 10)]; guard(keys); p = password(b)
    if not pw_ok(b['old'][:200] if isinstance(b.get('old'), str) else '', u['pw']): failed(keys, 'L’ancien mot de passe est incorrect.')
    db.execute('UPDATE users SET pw=? WHERE id=?', (pw_hash(p), u['id']))
    db.execute('DELETE FROM sessions WHERE user=? AND hash<>?', (u['id'], digest(h.token())))
    return state(u)


def a_club(b, u, h):
    c = txt(b, 'club', 60, True).upper()
    if len(c) < 6: raise Err(400, 'Le code doit faire au moins 6 caractères.')
    db.execute("UPDATE meta SET v=? WHERE k='club'", (c,)); return state(u)


def reset(m):
    t = rnd(10); db.execute('UPDATE users SET pw=? WHERE id=?', (pw_hash(t), m['id'])); db.execute('DELETE FROM sessions WHERE user=?', (m['id'],)); return t


def a_logout(b, u, h):
    db.execute('DELETE FROM sessions WHERE hash=?', (digest(h.token()),)); h.cookie = ('', 0); return {}


def a_answer(b, u, h):
    e = txt(b, 'event', 120, True)
    if not one('SELECT 1 FROM events WHERE id=?', e): raise Err(404, 'Cet événement n’existe plus.')
    s = b.get('s')
    if s is None: leave_rides(u, e); db.execute('DELETE FROM answers WHERE user=? AND event=?', (u['id'], e))
    elif s in ('oui', 'peut'):
        old = one('SELECT * FROM answers WHERE user=? AND event=?', u['id'], e)
        g = b['g'] if 'g' in b else old and old['g']
        rt = b['route'] if 'route' in b else old and old['route']
        if rt is not None and (type(rt) is not int or not one('SELECT 1 FROM routes WHERE id=? AND event=?', rt, e)): raise Err(400, 'Ce parcours n’existe plus.')
        if s == 'oui' and rt is None and not (old and old['s'] == 'oui') and one('SELECT COUNT(*) c FROM routes WHERE event=?', e)['c'] > 1: raise Err(400, 'Précise ton parcours.')
        db.execute('INSERT OR REPLACE INTO answers(user,event,s,g,route) VALUES(?,?,?,?,?)', (u['id'], e, s, int(s == 'oui' and bool(g)), rt))
    else: raise Err(400, 'Réponse invalide.')
    return state(u)


def a_event(b, u, h):
    i = txt(b, 'id', 120)
    if i and not one('SELECT 1 FROM events WHERE id=?', i): raise Err(404, 'Cet événement n’existe plus.')
    t = b.get('t')
    if t not in ('r', 'c', 'p', 's'): raise Err(400, 'Discipline invalide.')
    d, f, link = day(b.get('d')), b.get('f') or None, txt(b, 'u', 300)
    if f: f = day(f)
    if f and f < d: raise Err(400, 'La fin est avant le début.')
    if link and not re.match(r'^https?://\S+$', link): raise Err(400, 'Le lien doit commencer par https://')
    v = [t, d, f, txt(b, 'n', 100, True), txt(b, 'l', 80), txt(b, 'z', 40), txt(b, 'o', 100), txt(b, 'i', 400), link]
    old = one('SELECT * FROM events WHERE id=?', i)
    if old and (old['d'], old['f'] or None) != (d, f):
        for p in coming(i, u['id']): alert(p, f"Nouvelle date pour {v[3]} : le {fr(d)}", i, True)
    if old and v[4] != (old['l'] or ''): db.execute('UPDATE events SET p=NULL WHERE id=?', (i,))
    if i: db.execute('UPDATE events SET t=?,d=?,f=?,n=?,l=?,z=?,o=?,i=?,u=? WHERE id=?', v + [i])
    else:
        i = 'e' + secrets.token_hex(6)
        db.execute('INSERT INTO events(id,t,d,f,n,l,z,o,i,u) VALUES(?,?,?,?,?,?,?,?,?,?)', [i] + v)
        kms = b.get('kms') if isinstance(b.get('kms'), list) else []
        for k in kms[:15]:
            if isinstance(k, str) and k.strip(): db.execute('INSERT INTO routes(event,name,km,user) VALUES(?,?,?,?)', (i, '', ' '.join(k.split())[:24], u['id']))
    return state(u)


def a_event_del(b, u, h):
    i = txt(b, 'id', 120, True); e = one('SELECT * FROM events WHERE id=?', i)
    if e:
        if e['d'] >= date.today().isoformat():
            for p in coming(i, u['id']): alert(p, f"{e['n']} du {fr(e['d'])} est retiré du calendrier", None, True)
        db.execute('DELETE FROM events WHERE id=?', (i,))
    return state(u)


def a_member(b, u, h):
    m, do = one('SELECT * FROM users WHERE id=?', b.get('id') if isinstance(b.get('id'), int) else 0), b.get('do')
    if not m: raise Err(404, 'Ce membre n’existe plus.')
    if (m['id'] == u['id'] or m['email'] in ADMINS): raise Err(403, 'Ce compte ne peut pas être modifié ici.')
    if do == 'reset': return {**state(u), 'temp': reset(m)}
    if do == 'remove': leave_rides(m); db.execute('DELETE FROM users WHERE id=?', (m['id'],))
    elif do in ('bureau', 'membre'): db.execute('UPDATE users SET role=? WHERE id=? AND ok=1', (do, m['id']))
    else: raise Err(400, 'Action inconnue.')
    return state(u)


def a_name(b, u, h):
    db.execute('UPDATE users SET first=?,last=? WHERE id=?', (txt(b, 'first', 40, True), txt(b, 'last', 40, True), u['id']))
    return state(one('SELECT * FROM users WHERE id=?', u['id']))


def a_delete(b, u, h):
    leave_rides(u); db.execute('DELETE FROM users WHERE id=?', (u['id'],)); h.cookie = ('', 0); return {}


GEO = threading.Lock()
def locate(q):
    """Lieu écrit -> (lat, lon) ou None. Une seule recherche par lieu, gardée en base."""
    m = re.match(r'^(-?\d{1,2}[.]\d+)\s*[,; ]\s*(-?\d{1,3}[.]\d+)$', q)
    if m: return float(m[1]), float(m[2])
    with GEO:
        with LOCK: r = one('SELECT * FROM geo WHERE q=?', q)
        if r and (r['lat'] is not None or r['at'] > time.time() - 86400): return (r['lat'], r['lon']) if r['lat'] is not None else None
        req = Request(GEO_URL + '?' + urlencode({'q': q, 'format': 'json', 'limit': 1, 'countrycodes': 'fr,ch,it'}), headers={'User-Agent': f'CalendrierCLSO/1.0 ({URL})', 'Accept-Language': 'fr'})
        try:
            with urlopen(req, timeout=8) as f: j = json.loads(f.read(200000))
            g = (float(j[0]['lat']), float(j[0]['lon'])) if j else None
        except Exception as e:
            print('Carte : recherche impossible', type(e).__name__, file=sys.stderr, flush=True); return None
        finally: time.sleep(1)  # règle d'usage d'OpenStreetMap : une recherche par seconde
        with LOCK: db.execute('INSERT OR REPLACE INTO geo VALUES(?,?,?,?)', (q, *(g or (None, None)), int(time.time())))
        return g


# chemin : (fonction, niveau) ; 0 public, 1 connecté, 2 validé, 3 bureau
POST = {'login': (a_login, 0), 'signup': (a_signup, 0), 'password': (a_password, 1), 'club': (a_club, 3), 'logout': (a_logout, 1), 'name': (a_name, 1), 'delete': (a_delete, 1),
        'answer': (a_answer, 2), 'ride': (a_ride, 2), 'join': (a_join, 2), 'seek': (a_seek, 2), 'ride-leave': (a_ride_leave, 2),
        'info': (a_info, 2), 'info-delete': (a_info_del, 2), 'fact': (a_fact, 2), 'route': (a_route, 2), 'route-delete': (a_route_del, 2), 'seen': (a_seen, 2), 'event': (a_event, 3), 'event-delete': (a_event_del, 3), 'member': (a_member, 3)}
FILES = {'/': 'index.html', '/confidentialite': 'confidentialite.html', '/app.js': 'app.js', '/style.css': 'style.css', '/icon.png': 'icon.png',
         '/font.woff': 'font.woff', '/titres.woff': 'titres.woff', '/manifest.webmanifest': 'manifest.webmanifest'}
MIME = {'html': 'text/html; charset=utf-8', 'js': 'text/javascript; charset=utf-8', 'css': 'text/css; charset=utf-8', 'png': 'image/png',
        'woff': 'font/woff', 'webmanifest': 'application/manifest+json'}


class H(BaseHTTPRequestHandler):
    protocol_version, timeout, server_version, sys_version = 'HTTP/1.1', 30, 'clso', ''
    cookie = None

    def ip(self): return self.headers.get('X-Real-IP') or self.client_address[0]
    def log_message(self, *a): pass

    def token(self):
        try: return SimpleCookie(self.headers.get('Cookie', ''))['s'].value
        except Exception: return ''

    def user(self):
        t = self.token()
        return one('SELECT u.* FROM sessions s JOIN users u ON u.id=s.user WHERE s.hash=? AND s.exp>?', digest(t), time.time()) if t else None

    def out(self, code, body, mime='application/json; charset=utf-8', cache='no-store'):
        if not isinstance(body, bytes): body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in (('Content-Type', mime), ('Content-Length', str(len(body))), ('Cache-Control', cache), ('X-Content-Type-Options', 'nosniff'),
                     ('Referrer-Policy', 'no-referrer'), ('X-Robots-Tag', 'noindex'),
                     ('Content-Security-Policy', "default-src 'self'; img-src 'self' blob:; frame-src https://www.openstreetmap.org; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")):
            self.send_header(k, v)
        if self.cookie:
            t, ttl = self.cookie; self.cookie = None
            self.send_header('Set-Cookie', f's={t}; Path=/; Max-Age={ttl}; HttpOnly; SameSite=Lax' + ('; Secure' if SECURE else ''))
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(body)

    def do_GET(self):
        p = self.path.split('?')[0]
        if p == '/api/state':
            with LOCK:
                u = self.user(); r = state(u) if u else {'me': None}
            return self.out(200, r)
        if p == '/api/geo':
            i = parse_qs(urlsplit(self.path).query).get('event', [''])[0]
            with LOCK:
                u = self.user(); e = one('SELECT e.p,e.l,f.place FROM events e LEFT JOIN facts f ON f.event=e.id WHERE e.id=?', i) if u and u['ok'] else None
            g = locate(e['place'] or e['p'] or e['l']) if e and (e['place'] or e['p'] or e['l']) else None
            return self.out(200, {'lat': g[0], 'lon': g[1]} if g else {})
        if re.match(r'^/api/img/\d{1,12}$', p):
            with LOCK:
                u = self.user(); r = one('SELECT img FROM infos WHERE id=?', int(p[9:])) if u and u['ok'] else None
            return self.out(200, r['img'], 'image/jpeg', 'private, max-age=86400') if r and r['img'] else self.out(404, {'error': 'Introuvable.'})
        if p not in FILES: return self.out(404, 'Page introuvable'.encode(), 'text/plain; charset=utf-8')
        f = FILES[p]
        self.out(200, (HERE / 'public' / f).read_bytes(), MIME[f.rsplit('.', 1)[1]], 'max-age=604800' if f.endswith(('woff', 'png')) else 'no-cache')
    do_HEAD = do_GET

    def do_POST(self):
        try:
            try: n = int(self.headers.get('Content-Length', ''))
            except ValueError: n = -1
            if not 0 <= n <= (1300000 if self.path == '/api/info' else 20000): self.close_connection = True; raise Err(413, 'Requête trop grande.')
            raw = self.rfile.read(n)
            if self.headers.get('Origin', URL) != URL or not self.headers.get('Content-Type', '').startswith('application/json'): raise Err(403, 'Requête refusée.')
            try: b = json.loads(raw)
            except ValueError: b = None
            if not isinstance(b, dict): raise Err(400, 'Requête invalide.')
            fn, lvl = POST.get(self.path[5:] if self.path.startswith('/api/') else '', (None, 0))
            if not fn: raise Err(404, 'Introuvable.')
            with LOCK:
                u = self.user()
                if lvl and not u: raise Err(401, 'Reconnecte-toi.')
                if lvl >= 2 and not u['ok'] or lvl == 3 and u['role'] != 'bureau': raise Err(403, 'Tu n’as pas accès à cette action.')
                db.execute('BEGIN')
                try: r = fn(b, u, self); db.execute('COMMIT')
                except Err: db.execute('COMMIT'); raise
                except BaseException: db.execute('ROLLBACK'); raise
            self.out(200, r)
        except Err as e: self.out(e.code, {'error': e.msg})
        except (BrokenPipeError, ConnectionError, TimeoutError): pass
        except Exception as e:
            print('Erreur', self.path, repr(e), file=sys.stderr, flush=True); self.out(500, {'error': 'Erreur du serveur. Réessaie.'})


if __name__ == '__main__':
    if sys.argv[1:] == ['code']: print(club()); sys.exit()
    if len(sys.argv) == 3 and sys.argv[1] == 'mdp':  # mot de passe provisoire, depuis le serveur
        m = one('SELECT * FROM users WHERE email=?', sys.argv[2].strip().lower())
        print(f'Mot de passe provisoire : {reset(m)}' if m else 'Aucun compte avec cet email.'); sys.exit()
    if not ADMINS: print('Attention : ADMIN_EMAILS est vide, personne ne sera admin.', flush=True)
    print(f'Calendrier CLSO sur 127.0.0.1:{PORT}', flush=True)
    ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()
