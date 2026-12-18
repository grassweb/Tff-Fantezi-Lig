"""Basit model ile simülasyon modelini geçmiş haftalarda karşılaştırır.

Her hafta aynı aday listesi (bir önceki hafta oynamış oyuncular), aynı kadro kuralları,
aynı optimizasyon; ölçüt seçilen ilk 11'in gerçek puanı (kaptan x2).
Kullanım: python3 compare_models.py .
"""
import json, math, sys, collections
import pulp
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import sim_model

B = sys.argv[1] if len(sys.argv) > 1 else '.'
H = json.load(open(f'{B}/data/tff_history.json'))
PSL = json.load(open(f'{B}/data/tff_ps.json'))['data']
POS = {str(p['playerId']): p['position'] for p in PSL}
CLUB = {str(p['playerId']): p['clubId'] for p in PSL}
SEASON = json.load(open(f'{B}/data/fmd_season.json'))

FN = {'Çorum': 8, 'Amed': 5, 'Erzurum': 2, 'Kasımpaşa': 3, 'Alanya': 14, 'Samsun': 15, 'Eyüp': 16,
      'Galatasaray': 17, 'Kocaeli': 4, 'Gençlerbirliği': 11, 'Göztepe': 10, 'Konya': 7, 'Rize': 12,
      'Başakşehir': 13, 'Fenerbahçe': 6, 'Trabzon': 1, 'Gaziantep': 18, 'Beşiktaş': 9}
def cid(n):
    for k, v in FN.items():
        if k.lower() in n.lower(): return v
    raise SystemExit('eşlenemedi: ' + n)

MATCHES = collections.defaultdict(list); WIN = {}
for m in SEASON:
    if m.get('forecast_home_win') is None: continue
    r, h, a = int(m['round']), cid(m['home_team']), cid(m['away_team'])
    MATCHES[r].append((h, a, m['forecast_home_win'], m['forecast_draw'], m['forecast_away_win']))
    WIN[(r, h)] = m['forecast_home_win']; WIN[(r, a)] = m['forecast_away_win']

def candidates(gw):
    out = []
    for pid, hist in H.items():
        if not hist or pid not in POS: continue
        by = {e['gameweekOrder']: e for e in hist}
        prev, cur = by.get(gw - 1), by.get(gw)
        if not prev or not cur or not prev.get('played') or (prev.get('minutesPlayed') or 0) <= 0: continue
        c = CLUB[pid]
        if (gw, c) not in WIN: continue
        out.append(dict(id=pid, pos=POS[pid], c=c, cost=cur.get('cost') or 5, form=prev.get('form') or 0,
                        win=WIN[(gw, c)], pts=(cur.get('points') or 0) if cur.get('played') else 0))
    return out

def pick(cands, val):
    pr = pulp.LpProblem('b', pulp.LpMaximize)
    x = {r['id']: pulp.LpVariable('x' + r['id'], cat='Binary') for r in cands}
    s = {r['id']: pulp.LpVariable('s' + r['id'], cat='Binary') for r in cands}
    k = {r['id']: pulp.LpVariable('k' + r['id'], cat='Binary') for r in cands}
    pr += pulp.lpSum(val[r['id']] * (s[r['id']] + k[r['id']] + 0.1 * (x[r['id']] - s[r['id']])) for r in cands)
    pr += pulp.lpSum(r['cost'] * x[r['id']] for r in cands) <= 100
    for pos, n, mn in [('GK', 2, 1), ('DEF', 5, 3), ('MID', 5, 0), ('FWD', 3, 1)]:
        pr += pulp.lpSum(x[r['id']] for r in cands if r['pos'] == pos) == n
        pr += pulp.lpSum(s[r['id']] for r in cands if r['pos'] == pos) >= mn
    pr += pulp.lpSum(s[r['id']] for r in cands if r['pos'] == 'GK') == 1
    pr += pulp.lpSum(s.values()) == 11
    pr += pulp.lpSum(k.values()) == 1
    for r in cands:
        pr += s[r['id']] <= x[r['id']]; pr += k[r['id']] <= s[r['id']]
    for c in set(r['c'] for r in cands):
        pr += pulp.lpSum(x[r['id']] for r in cands if r['c'] == c) <= 3
    pr.solve(pulp.PULP_CBC_CMD(msg=0))
    xi = [r for r in cands if s[r['id']].value() > 0.5]
    cap = [r for r in cands if k[r['id']].value() > 0.5][0]
    return sum(r['pts'] for r in xi) + cap['pts']

def corr(x, y):
    mx, my = sum(x) / len(x), sum(y) / len(y)
    sx = math.sqrt(sum((a - mx) ** 2 for a in x)); sy = math.sqrt(sum((b - my) ** 2 for b in y))
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy) if sx and sy else 0

def rank(v):
    o = sorted(range(len(v)), key=lambda i: v[i]); r = [0] * len(v)
    for k, i in enumerate(o): r[i] = k
    return r

res = {'Basit': [], 'Simülasyon': [], 'Karışım (yarı yarıya)': []}
cr = {k: [] for k in res}
weeks = [w for w in range(2, max(MATCHES) + 1) if w in MATCHES]
for gw in weeks:
    cands = candidates(gw)
    simple = {r['id']: r['form'] * (0.5 + r['win']) for r in cands}
    sim = sim_model.predict(H, POS, lambda pid, g: CLUB[pid], MATCHES[gw], gw)
    simv = {r['id']: sim.get(r['id'], 0.0) for r in cands}
    ms = sum(simple.values()) / len(simple); mm = sum(simv.values()) / len(simv)
    mix = {i: 0.5 * simple[i] / ms + 0.5 * simv[i] / mm for i in simple}
    y = [r['pts'] for r in cands]
    for name, v in (('Basit', simple), ('Simülasyon', simv), ('Karışım (yarı yarıya)', mix)):
        res[name].append(pick(cands, v))
        cr[name].append(corr(rank([v[r['id']] for r in cands]), rank(y)))
    print(f"Hafta {gw:2}: " + '  '.join(f"{k} {v[-1]}" for k, v in res.items()), flush=True)

print(f"\n{'Model':24} {'Toplam':>7} {'Hft.ort':>8} {'Sıra-uyum':>10}  kazandığı hafta (basite karşı)")
for k, v in res.items():
    beat = sum(1 for a, b in zip(v, res['Basit']) if a > b)
    print(f"{k:24} {sum(v):7} {sum(v)/len(v):8.1f} {sum(cr[k])/len(cr[k]):10.3f}  {beat}/{len(v)}")
json.dump(dict(haftalar=weeks, puanlar=res, uyum=cr), open(f'{B}/data/karsilastirma.json', 'w'), ensure_ascii=False)
