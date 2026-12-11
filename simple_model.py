"""Basit model: beklenen puan = form puanı x maç zorluğu çarpanı.

Maç zorluğu çarpanı = 0.5 + takımın kazanma ihtimali
(ör. %77 kazanma -> 1.27, %8 kazanma -> 0.58). Başka hiçbir veri kullanılmaz.
Sakat, cezalı ve takımdan ayrılmış oyuncular alınmaz.
"""
import json, sys, pulp

B = sys.argv[1] if len(sys.argv) > 1 else '.'
ps = json.load(open(f'{B}/data/tff_ps.json'))['data']
NAME = {e['clubId']: e['clubName'] for e in json.load(open(f'{B}/data/tff_st.json'))['data']['entries']}

# Kazanma ihtimalleri (ev, deplasman, ev%, beraberlik%, deplasman%) - TFF kulüp id'leriyle
MATCHES = [(8, 5, 40, 26, 34),   # Çorum - Amed
           (2, 3, 36, 26, 38),   # Erzurumspor - Kasımpaşa
           (14, 15, 42, 26, 33), # Alanyaspor - Samsunspor
           (16, 17, 8, 15, 77),  # Eyüpspor - Galatasaray
           (4, 11, 56, 23, 22),  # Kocaelispor - Gençlerbirliği
           (10, 7, 57, 23, 21),  # Göztepe - Konyaspor
           (12, 13, 39, 26, 35), # Rizespor - Başakşehir
           (6, 1, 53, 24, 24),   # Fenerbahçe - Trabzonspor
           (18, 9, 15, 20, 65)]  # Gaziantep - Beşiktaş
WIN = {}
for h, a, hw, d, aw in MATCHES:
    WIN[h], WIN[a] = hw / 100, aw / 100

res = [dict(id=p['playerId'], n=p['matchName'], c=p['clubId'], club=NAME[p['clubId']], pos=p['position'],
            cost=p['cost'], form=p['form'], win=WIN[p['clubId']],
            xp=p['form'] * (0.5 + WIN[p['clubId']]))
       for p in ps if p['availabilityStatus'] == 'AVAILABLE' and p['clubId'] in WIN]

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
    print(f"{role:6} {r['pos']:3} {r['n']:16} {r['club'][:15]:15} {r['cost']:5} form {r['form']:4} kazanma %{r['win']*100:3.0f} -> {r['xp']:.1f}")
