"""Basit model formülünün katsayılarını tarar:
    maç başına puan x (c + kazanma)^e x (a + (1-a) x son n haftada 60+ dk oranı)
Ölçüt ve haftalar formula_search.py ile aynı (6-15. haftalar, kadro puanı).
Kullanım: python3 coef_search.py .
"""
import json, sys, os, itertools, collections, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import features
import pulp

def pick(cands, val):
    pr = pulp.LpProblem('b', pulp.LpMaximize)
    x = {r['id']: pulp.LpVariable('x' + r['id'], cat='Binary') for r in cands}
    s = {r['id']: pulp.LpVariable('s' + r['id'], cat='Binary') for r in cands}
    k = {r['id']: pulp.LpVariable('k' + r['id'], cat='Binary') for r in cands}
    pr += pulp.lpSum(float(val[r['id']]) * (s[r['id']] + k[r['id']] + 0.1 * (x[r['id']] - s[r['id']])) for r in cands)
    pr += pulp.lpSum(r['cost'] * x[r['id']] for r in cands) <= 100
    for pos, n, mn in [('GK', 2, 1), ('DEF', 5, 3), ('MID', 5, 0), ('FWD', 3, 1)]:
        pr += pulp.lpSum(x[r['id']] for r in cands if r['pos'] == pos) == n
        pr += pulp.lpSum(s[r['id']] for r in cands if r['pos'] == pos) >= mn
    pr += pulp.lpSum(s[r['id']] for r in cands if r['pos'] == 'GK') == 1
    pr += pulp.lpSum(s.values()) == 11
    pr += pulp.lpSum(k.values()) == 1
    for r in cands:
        pr += s[r['id']] <= x[r['id']]; pr += k[r['id']] <= s[r['id']]
    for c in set(r['club'] for r in cands):
        pr += pulp.lpSum(x[r['id']] for r in cands if r['club'] == c) <= 3
    pr.solve(pulp.PULP_CBC_CMD(msg=0))
    xi = [r for r in cands if s[r['id']].value() > 0.5]
    cap = [r for r in cands if k[r['id']].value() > 0.5][0]
    return sum(r['y'] for r in xi) + cap['y']


B = sys.argv[1] if len(sys.argv) > 1 else '.'
TEST = list(range(6, 16))
rows = features.build(B, range(5, 16))
H = json.load(open(f'{B}/data/tff_history.json'))
for r in rows:   # 2/3/4/5 haftalık 60+ oranı
    past = sorted([e for e in H[r['id']] if e['gameweekOrder'] < r['t']], key=lambda e: e['gameweekOrder'])
    for n in (2, 3, 4, 5):
        p = past[-n:]
        r[f's60_{n}'] = sum(1 for e in p if (e.get('minutesPlayed') or 0) >= 60) / len(p) if p else 0
BYW = collections.defaultdict(list)
for r in rows: BYW[r['t']].append(r)

C = (0.5, 1.0, 1.5, 2.0, 3.0)
E = (1.0, 1.5, 2.0, 2.5, 3.0)
A = (0.0, 0.15, 0.3, 0.5, 0.7, 1.0)   # 1.0 = süre çarpanı yok
N = (2, 3, 4, 5)
res = {}
for c, e, a, n in itertools.product(C, E, A, N):
    if a == 1.0 and n != 3: continue           # süre çarpanı yoksa pencere önemsiz
    per = []
    for w in TEST:
        v = {r['id']: r['ppm'] * (c + r['win']) ** e * (a + (1 - a) * r[f's60_{n}']) for r in BYW[w]}
        per.append(pick(BYW[w], v))
    res[(c, e, a, n)] = per
    print(f'c={c} e={e} a={a} n={n}: {sum(per)}', flush=True)

out = sorted(((sum(v), k, v) for k, v in res.items()), reverse=True)
json.dump([dict(c=k[0], e=k[1], a=k[2], n=k[3], toplam=t, haftalik=v) for t, k, v in out],
          open(f'{B}/data/katsayi_arama.json', 'w'))
print('\nEn iyi 15:')
for t, k, v in out[:15]: print(f'  c={k[0]:<4} e={k[1]:<4} a={k[2]:<5} n={k[3]}  {t}  {v}')
