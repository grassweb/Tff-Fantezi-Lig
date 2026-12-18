"""TFF Fantezi Lig ve Football Meets Data verilerini data/ klasörüne indirir.

Kullanım:
  export TFF_EMAIL=... TFF_PASSWORD=... FMD_EMAIL=... FMD_PASSWORD=...
  python3 fetch.py 2026-12-11 2026-12-14     # haftanın ilk ve son maç günü
  python3 simple_model.py .                  # haftanın kadrosu
  python3 backtest.py .                      # formülü geçmiş haftalarla test et
"""
import json, os, sys, urllib.request, urllib.parse, http.cookiejar

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
os.makedirs(OUT, exist_ok=True)

def save(name, obj):
    with open(os.path.join(OUT, name), 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False)

# --- TFF Fantezi Lig (çerez oturumu) ---
jar = http.cookiejar.CookieJar()
tff = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
T = 'https://tfffantezilig.com'
body = json.dumps({'email': os.environ['TFF_EMAIL'], 'password': os.environ['TFF_PASSWORD']}).encode()
tff.open(urllib.request.Request(T + '/api/auth/login', body, {'Content-Type': 'application/json'}))
def tget(path): return json.load(tff.open(T + '/api/backend/' + path))
save('tff_ps.json', tget('projection/stats/player-stats?league-id=1'))
save('tff_st.json', tget('projection/stats/standings?league-id=1'))
fx = tget('projection/stats/fixtures?league-id=1'); save('tff_fixtures.json', fx)
for gw in range(1, fx['data']['latestCompletedGameweekOrder'] + 1):
    save(f'tff_dt_{gw}.json', tget(f'projection/stats/dream-team?leagueId=1&gameweekId={gw}'))
# Her oyuncunun hafta hafta geçmişi (geriye dönük test için)
hist = {}
for p in json.load(open(os.path.join(OUT, 'tff_ps.json')))['data']:
    try: hist[str(p['playerId'])] = tget(f"projection/stats/players/{p['playerId']}/history?league-id=1")['data']
    except Exception: hist[str(p['playerId'])] = None
save('tff_history.json', hist)

# --- Football Meets Data (Bearer token) ---
F = 'https://api.football-md.com'
form = urllib.parse.urlencode({'username': os.environ['FMD_EMAIL'], 'password': os.environ['FMD_PASSWORD']}).encode()
tok = json.load(urllib.request.urlopen(urllib.request.Request(F + '/api/v1/auth/login', form,
      {'Content-Type': 'application/x-www-form-urlencoded'})))['access_token']
def fget(path):
    return json.load(urllib.request.urlopen(urllib.request.Request(F + path, headers={'Authorization': 'Bearer ' + tok})))
d0, d1 = sys.argv[1], sys.argv[2]
save('fmd_go.json', fget(f'/api/v1/goals-outlook?date_from={d0}&date_to={d1}'))
save('fmd_tr.json', fget('/api/v1/team-ratings/all'))
# Sezonun oynanmış Süper Lig maçları ve maç öncesi FMD ihtimalleri (geriye dönük test için)
import datetime
season, d = {}, datetime.date(2026, 8, 7)
while d < datetime.date.fromisoformat(d0):
    e = d + datetime.timedelta(days=6)
    j = fget(f'/api/v1/match-results?date_from={d}&date_to={e}')
    items = j if isinstance(j, list) else next((v for v in j.values() if isinstance(v, list)), [])
    for m in items:
        if m.get('competition_id') == 12: season[m['fixture_id']] = m
    d = e + datetime.timedelta(days=1)
save('fmd_season.json', list(season.values()))
print('Veriler indirildi:', OUT)
