import subprocess,os,re,tempfile,time,json,urllib.request,urllib.error
from playwright.sync_api import sync_playwright as P
import threading,http.server
CALLS=[]
class G(http.server.BaseHTTPRequestHandler):
    def do_GET(s): CALLS.append(s.path);s.send_response(200);s.end_headers();s.wfile.write(b'[{"lat":"45.9049","lon":"6.4236"}]')
    def log_message(s,*a): pass
threading.Thread(target=http.server.HTTPServer(('127.0.0.1',8199),G).serve_forever,daemon=True).start()
d=tempfile.mkdtemp();log=open(d+'/log','w+');U='http://127.0.0.1:8127'
s=subprocess.Popen(['python3','server.py'],env={**os.environ,'DB_PATH':d+'/t.db','SITE_URL':U,'ADMIN_EMAILS':'chef@club.fr','GEO_URL':'http://127.0.0.1:8199/s'},stdout=log,stderr=log);time.sleep(1)
def club(): return subprocess.run(['python3','server.py','code'],env={**os.environ,'DB_PATH':d+'/t.db'},capture_output=True,text=True).stdout.strip()
def post(p,b,ck='',o=U):
    r=urllib.request.Request(U+'/api/'+p,json.dumps(b).encode(),{'Content-Type':'application/json','Origin':o,'Cookie':ck})
    try: return urllib.request.urlopen(r).status
    except urllib.error.HTTPError as e: return e.code
def join(b,e,f,l):
    c=b.new_context(viewport={'width':390,'height':844},permissions=[]);g=c.new_page();g.on('pageerror',lambda x:print('JSERR',x));g.on('console',lambda m:m.type=='error' and print('CONSOLE',m.text))
    g.goto(U);g.click('[data-k=up]');g.fill('#fi',f);g.fill('#la',l);g.fill('#em',e);g.fill('#pw','motdepasse1');g.fill('#cc','MAUVAIS');g.click('.p');g.wait_for_selector('text=pas le bon code club');g.fill('#cc',club().lower());g.click('.p');g.wait_for_selector('.ln');return g
try:
  with P() as p:
    b=p.chromium.launch();a=join(b,'chef@club.fr','Alex','Admin');a.wait_for_selector('.ln');print('events',a.evaluate('S.events.length'),'mois affiché',a.locator('#mm').input_value(),a.locator('.ln').count())
    m=join(b,'julie@x.fr','Julie','Martin');
    ck='s='+m.context.cookies()[0]['value']
    print('anon',post('member',{},''),'origin',post('logout',{},ck,'https://mal.fr'))
    m.screenshot(path=d+'/1.png')
    a.reload();a.click('[data-v=adm]');a.screenshot(path=d+'/adm.png');print('code affiché',a.locator('.cc b').inner_text()==club())
    m.click('.ln >> nth=0');m.click('#pg [data-s=oui]');m.wait_for_selector('text=Quel parcours ?');m.click('#dlg [data-rp] >> nth=1');m.wait_for_selector('.rt.on');print('parcours choisi',m.evaluate('S.answers[0].route'));m.click('[data-bk]');m.wait_for_selector('.ln .toi')
    print('membre→admin',post('event',{'n':'x'},ck),post('member',{'id':1,'do':'remove'},ck),'onglet admin',m.locator('[data-v=adm]').count())
    m.click('.ln >> nth=0');m.click('[data-tb=p]');m.check('[data-g]');m.wait_for_selector('.pp >> text=inscription faite');m.click('[data-bk]')
    a.reload();a.wait_for_selector('.li2:not(:empty)');print('admin voit',a.locator('.li2:not(:empty)').first.inner_text().replace(chr(10),' '))
    a.click('[data-v=adm]');a.click('[data-k=new]');a.fill('#en','Sortie du dimanche');a.fill('#ed','2027-02-14');a.click('#fe .p');a.wait_for_selector('text=Événement enregistré')
    a.click('[data-v=cal]');a.select_option('#mm','2027-02');a.click('.ln:has-text("Sortie du dimanche")');a.click('[data-ed]');a.fill('#el','Thonon');a.click('#fe .p');a.wait_for_selector('#pg >> text=Thonon');a.click('[data-ed]');a.click('[data-del]');a.click('#yes');a.wait_for_selector('text=Événement supprimé');a.wait_for_selector('.ln');print('après suppr.',a.evaluate('S.events.length'));a.select_option('#mm','2027-01')
    # covoiturage, infos, alertes
    from PIL import Image;Image.new('RGB',(2400,900),'#3a7').save('/tmp/p.png')
    
    a.click('[data-v=cal]');T='.ln >> nth=0';a.click(T);a.click('[data-tb=c]');a.click('[data-ar]');a.fill('#rp','Thonon');a.fill('#rh','07:30');a.fill('#rs','1');a.click('#fr .p');a.wait_for_selector('text=Quel parcours ?');a.click('#dlg [data-rp] >> nth=0');a.click('[data-tb=c]');a.wait_for_selector('text=Ta voiture')
    a.click('[data-tb=i]');a.wait_for_selector('#map iframe');print('carte',a.locator('#map iframe').get_attribute('src'));print('recherches',CALLS);a.click('[data-fa] >> nth=0');a.fill('#fp2','46.3712, 6.4795');a.fill('#fd','850');a.fill('#fh','09:15');a.click('#ff .p');a.wait_for_selector('#pg >> text=850 m');a.wait_for_selector('#pg >> text=09h15');a.wait_for_selector('#map iframe[src*="46.3712"]');print('GPS ok, recherches',len(CALLS));a.click('[data-ai]');a.fill('#ix','<i>5 tours</i>');a.set_input_files('#ig','/tmp/p.png');a.click('#fo .p');a.wait_for_selector('#pg img');a.wait_for_function("document.querySelector('#pg img').naturalWidth>0");print('image',a.evaluate("document.querySelector('#pg img').naturalWidth"));a.click('[data-bk]')
    try: urllib.request.urlopen(U+'/api/img/1');print('IMG PUBLIQUE!')
    except urllib.error.HTTPError as e: print('image sans compte',e.code)
    print('geo sans compte',urllib.request.urlopen(U+'/api/geo?event=p0115-belier-blanc').read())
    m.reload();m.click(T);m.click('[data-tb=c]');m.click('[data-j]');m.wait_for_selector('text=Libérer ma place');print('complet',m.locator('#pg >> text=Complet').count());m.locator('#pg h1').scroll_into_view_if_needed();m.screenshot(path=d+'/car.png')
    print('suppr info autrui',post('info-delete',{'id':1},ck));m.click('[data-bk]')
    a.reload();a.click('#al');print('alertes admin :',[x.replace(chr(10),' ') for x in a.locator('#dlg .bx').all_inner_texts()]);a.click('[data-x]')
    a.click(T);a.click('[data-tb=c]');a.click('[data-lv]');a.wait_for_selector('text=Je cherche une place');a.click('[data-bk]')
    m.reload();m.click(T);m.click('[data-tb=c]');m.click('[data-sk]');m.fill('#sp','Évian');m.click('#fs .p');m.wait_for_selector('text=Cherchent une place : Julie (Évian)');m.click('[data-bk]')
    a.screenshot(path=d+'/cal.png')
    a.click('[data-v=cal]');a.fill('#q','portes du soleil');print('recherche',a.locator('.ln').count());a.click(".ln:has-text('Les Portes du Soleil')")
    for k,n,dpl in(('107 km','','2300'),('64 km','Petit parcours','')):
        a.click('[data-ra]');a.fill('#zk',k);a.fill('#zn',n);a.fill('#zd',dpl);a.click('#fz .p');a.wait_for_selector('.rt >> text='+(n or k))
    a.click('#pg [data-s=oui]');a.wait_for_selector('text=Quel parcours ?');a.click('#dlg [data-rp] >> nth=1');a.wait_for_selector('.rt.on');print('cyclo :',[x.replace(chr(10),' ') for x in a.locator('.rt').all_inner_texts()]);a.click('[data-tb=p]');a.check('[data-g]');a.wait_for_selector('.pp >> text=inscription faite');print('parcours gardé',a.locator('.pp .s').first.inner_text())
    print('parcours: autrui',post('route-delete',{'id':1},ck),'sans parcours',post('answer',{'event':'c0613-les-portes-du-soleil','s':'oui'},ck),'mauvais événement',post('answer',{'event':'r0307-chavanoz-souvenir-montoya','s':'oui','route':1},ck));a.click('[data-bk]');a.wait_for_selector('.ln')
    a.click('[data-v=adm]');a.click('[data-k=new]');a.fill('#en','Gravel test');a.fill('#ed','2027-08-20');a.select_option('#et','c');a.fill('#ek','53, 94');a.click('#fe .p');a.wait_for_selector('text=Événement enregistré');a.click('[data-v=cal]');a.fill('#q','gravel test');a.click('.ln');a.click('[data-ra]');a.fill('#zk','120,5 / 150 et 200');a.click('#fz .p');a.wait_for_selector('.rt >> nth=4');print('distances',[x.replace(chr(10),' ')[:9] for x in a.locator('.rt .rh b').all_inner_texts()]);a.click('[data-ed]');a.click('[data-del]');a.click('#yes');a.wait_for_selector('text=Événement supprimé')
    a.fill('#q','semnoz');a.click('.ln');a.click('[data-ra]');a.fill('#zk','20');a.click('#fz .p');a.wait_for_selector('.rt >> nth=1');print('distance connue gardée',a.locator('.rt .rh b').all_inner_texts());a.click('[data-bk]')
    a.click('[data-v=cal]');a.fill('#q','bonneville');a.click('.ln:has-text("Prix de Bonneville")');lien=a.url;a.wait_for_selector('#pg h1');a.go_back();a.wait_for_selector('.ln');a.goto(lien);a.reload();a.wait_for_selector('#pg h1');print('lien direct',a.locator('#pg h1').inner_text());a.click('[data-bk]');a.wait_for_selector('.ln')
    n12=0;a.fill('#q','');a.select_option('#mm','2027-01');n12=a.locator('.ln').count()
    while a.locator('.nm').count(): a.click('.nm');n12+=a.locator('.ln').count()
    print('12 mois parcourus :',n12);a.click('#mf');a.select_option('#ca','Access 3');print('Access 3 :',a.evaluate('list().length'),'courses');a.click('#mf')
    a.select_option('#mm','2027-01');a.click('[data-pd="3"]');n3=a.locator('.ln').count()
    if n3: a.click('[data-share]');msg=a.locator('#sm').input_value();print('MESSAGE\n'+msg);a.fill('#sm','test & é');print('lien',a.locator('#sw').get_attribute('href'));a.click('[data-x]')
    m2=m.context.new_page();m2.goto(U);m2.wait_for_selector('.ln');m2.click('[data-pd="3"]');m2.wait_for_selector('.up');print('bouton partage pour un membre :',m2.locator('[data-share]').count());m2.close()
    a.select_option('#pdw','1');n1=a.locator('.ln').count();a.select_option('#pdw','12');print('3 sem / 1 sem / 12 sem',n3,n1,a.locator('.ln').count(),a.evaluate('document.documentElement.scrollWidth'));a.click('.av')
    a.click('[data-v=mem]');print('équipes :',[x.replace(chr(10),' ') for x in a.locator('.tm').all_inner_texts()]);a.click('[data-tm=m]');print(a.locator('summary').all_inner_texts());print('largeur',a.evaluate('document.documentElement.scrollWidth'))
    m.click('#me');m.click('[data-k=kill]');m.click('#yes');m.wait_for_selector('#em');print('compte supprimé, session',post('answer',{'event':'x','s':'oui'},ck))
    m.screenshot(path=d+'/log.png')
    m.fill('#em','julie@x.fr');m.fill('#pw','motdepasse1');m.click('.p');m.wait_for_selector('text=incorrect')
    n=join(b,'nadia@x.fr','Nadia','Roux');nk='s='+n.context.cookies()[0]['value']
    print('double compte',post('signup',{'email':'nadia@x.fr','pw':'autrechose','first':'a','last':'b','club':club()}),'mdp court',post('signup',{'email':'z@x.fr','pw':'court','first':'a','last':'b','club':club()}))
    print('membre: club',post('club',{'club':'PIRATE1'},nk),'reset',post('member',{'id':1,'do':'reset'},nk))
    n.click('#me');n.click('[data-k=pass]');n.fill('#po','motdepasse1');n.fill('#pn','nouveaumdp2');n.click('#fw .p');n.wait_for_selector('text=Mot de passe changé')
    print('login ancien/nouveau',post('login',{'email':'nadia@x.fr','pw':'motdepasse1'}),post('login',{'email':'NADIA@x.fr','pw':'nouveaumdp2'}))
    a.reload();a.click('[data-v=adm]');a.click('summary:has-text("Nadia")');a.click('[data-do=reset]');a.click('#yes');a.wait_for_selector('text=Mot de passe provisoire');tmp=a.locator('#dlg .cc b').inner_text();a.click('[data-x]')
    print('provisoire',post('login',{'email':'nadia@x.fr','pw':tmp}),'ancienne session',post('seen',{},nk))
    a.click('[data-wk="3"]');a.wait_for_selector('#sm');print('depuis Admin :',a.locator('#sm').input_value().split(chr(10))[0]);a.click('[data-sf=v]');a.wait_for_selector('text=Aucune course vélo');a.click('[data-sf=p]');x=a.locator('#sm').input_value();print(x);a.select_option('#sp2','12');y=a.locator('#sm').input_value();print('12 semaines :',y.split(chr(10))[0],len(y),a.locator('#sw').get_attribute('href').__len__());assert len(y)>len(x);a.click('[data-sf=v]');print(a.locator('#sm').input_value()[:260]);assert 'encore' not in x and 'Aucun' not in x and 'à pied' in x;a.wait_for_timeout(200);a.screenshot(path='/tmp/adm3.png');a.click('[data-x]')
    a.click('[data-k=adda]');a.click('#dlg .pp:has-text("Nadia") [data-do=bureau]');a.click('#yes');a.wait_for_selector('.pp:has-text("Nadia") [data-do=membre]');nk2=n.request.post(U+'/api/login',data={'email':'nadia@x.fr','pw':tmp},headers={'Origin':U}).json()['me']['role'];a.click('.pp:has-text("Nadia") [data-do=membre]');a.click('#yes');a.wait_for_selector('.pp:has-text("Nadia")',state='detached');print('admin ajouté:',nk2,'puis retiré')
    a.click('[data-k=club]');a.fill('#nc','velo2027');a.click('#fk2 .p');a.wait_for_selector('text=Code enregistré');print('nouveau code',club());a.wait_for_timeout(200);a.screenshot(path=d+'/adm2.png')
    print('force brute',[post('login',{'email':'chef@club.fr','pw':'x'*9}) for _ in range(12)])
    print('CLI',subprocess.run(['python3','server.py','mdp','chef@club.fr'],env={**os.environ,'DB_PATH':d+'/t.db'},capture_output=True,text=True).stdout.strip()[:26])
    import shutil;shutil.copy(d+'/adm2.png','/tmp/adm2.png')
    print('traversée',end=' ')
    try: urllib.request.urlopen(U+'/../server.py')
    except urllib.error.HTTPError as e: print(e.code)
    m.goto(U+'/confidentialite');print('conf',m.locator('h2').inner_text())
finally: s.terminate();print([x for x in open(d+'/log') if 'Err' in x])
