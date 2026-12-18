"""Basit model: beklenen puan = maç başına puan x (1 + kazanma ihtimali)^1.5 x süre çarpanı.

- maç başına puan: TFF'deki sezon ortalaması (pointsPerMatch)
- kazanma ihtimali: FMD maç öncesi tahmini
- süre çarpanı: 0.3 + 0.7 x (son 3 haftada 60+ dakika oynadığı maç oranı), TFF oyuncu geçmişinden
Seçim: 18 Aralık 2026 formül araması (formula_search.py), 648 yöntem içinde 1. (6-15. haftalar).
Sakat, cezalı ve takımdan ayrılmış oyuncular alınmaz.
"""
import json, os, sys, pulp

B = sys.argv[1] if len(sys.argv) > 1 else '.'
ps = json.load(open(f'{B}/data/tff_ps.json'))['data']
NAME = {e['clubId']: e['clubName'] for e in json.load(open(f'{B}/data/tff_st.json'))['data']['entries']}

# Kazanma ihtimalleri FMD maç tahminlerinden (data/fmd_go.json)
FN = {'Çorum': 8, 'Amed': 5, 'Erzurum': 2, 'Kasımpaşa': 3, 'Alanya': 14, 'Samsun': 15, 'Eyüp': 16,
      'Galatasaray': 17, 'Kocaeli': 4, 'Gençlerbirliği': 11, 'Göztepe': 10, 'Konya': 7, 'Rize': 12,
      'Başakşehir': 13, 'Fenerbahçe': 6, 'Trabzon': 1, 'Gaziantep': 18, 'Beşiktaş': 9}
def cid(n):
    for k, v in FN.items():
        if k.lower() in n.lower(): return v
    raise SystemExit('eşlenemedi: ' + n)
go = json.load(open(f'{B}/data/fmd_go.json')); go = next(v for v in go.values() if isinstance(v, list))
WIN = {}
for m in go:
    if m['competition_id'] == 12:
        WIN[cid(m['home_team'])], WIN[cid(m['away_team'])] = m['home_win'], m['away_win']

HIST = json.load(open(f'{B}/data/tff_history.json'))
def p60_last3(pid):
    h = sorted(HIST.get(str(pid)) or [], key=lambda e: e['gameweekOrder'])[-3:]
    return sum(1 for e in h if (e.get('minutesPlayed') or 0) >= 60) / 3 if h else 0.0

res = []
for p in ps:
    if p['availabilityStatus'] != 'AVAILABLE' or p['clubId'] not in WIN: continue
    ppm, w, s60 = p['pointsPerMatch'] or 0, WIN[p['clubId']], p60_last3(p['playerId'])
    res.append(dict(id=p['playerId'], n=p['matchName'], c=p['clubId'], club=NAME[p['clubId']], pos=p['position'],
                    cost=p['cost'], ppm=ppm, form=p['form'], win=w, s60=s60,
                    xp=ppm * (1 + w) ** 1.5 * (0.3 + 0.7 * s60)))

pr = pulp.LpProblem('basit', pulp.LpMaximize)
x = {r['id']: pulp.LpVariable(f"x{r['id']}", cat='Binary') for r in res}
s = {r['id']: pulp.LpVariable(f"s{r['id']}", cat='Binary') for r in res}
k = {r['id']: pulp.LpVariable(f"k{r['id']}", cat='Binary') for r in res}
pr += pulp.lpSum(r['xp'] * (s[r['id']] + k[r['id']] + 0.1 * (x[r['id']] - s[r['id']])) for r in res)
pr += pulp.lpSum(r['cost'] * x[r['id']] for r in res) <= 100
for pos, n, mn in [('GK', 2, 1), ('DEF', 5, 3), ('MID', 5, 0), ('FWD', 3, 1)]:
    pr += pulp.lpSum(x[r['id']] for r in res if r['pos'] == pos) == n
    pr += pulp.lpSum(s[r['id']] for r in res if r['pos'] == pos) >= mn
pr += pulp.lpSum(s[r['id']] for r in res if r['pos'] == 'GK') == 1
pr += pulp.lpSum(s.values()) == 11
pr += pulp.lpSum(k.values()) == 1
for r in res:
    pr += s[r['id']] <= x[r['id']]
    pr += k[r['id']] <= s[r['id']]
for c in WIN:
    pr += pulp.lpSum(x[r['id']] for r in res if r['c'] == c) <= 3
pr.solve(pulp.PULP_CBC_CMD(msg=0))

order = {'GK': 0, 'DEF': 1, 'MID': 2, 'FWD': 3}
team = [r for r in res if x[r['id']].value() > 0.5]
print('Maliyet', sum(r['cost'] for r in team))
for r in sorted(team, key=lambda r: (s[r['id']].value() < 0.5, order[r['pos']], -r['xp'])):
    role = 'KAPTAN' if k[r['id']].value() > 0.5 else ('11' if s[r['id']].value() > 0.5 else 'yedek')
    print(f"{role:6} {r['pos']:3} {r['n']:16} {r['club'][:15]:15} {r['cost']:5} ppm {r['ppm']:4} form {r['form']:4} kazanma %{r['win']*100:3.0f} 60+(son3) {r['s60']:.2f} -> {r['xp']:.1f}")

# Siteye kaydetmek için: data/kadro.json
json.dump([dict(playerId=r['id'], pos=r['pos'], name=r['n'], start=s[r['id']].value() > 0.5, captain=k[r['id']].value() > 0.5, xp=r['xp'])
           for r in team], open(os.path.join(B, 'data', 'kadro.json'), 'w'), ensure_ascii=False, indent=1)
