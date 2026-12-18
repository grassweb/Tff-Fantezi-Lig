"""TFF + FMD verileriyle kurulabilecek formülleri geçmiş haftalarda karşılaştırır.

Ölçüt: her hafta formüle göre seçilen 15 kişilik kadronun ilk 11'inin gerçek puanı
(100M bütçe, takım başına en fazla 3 oyuncu, mevki kuralları, kaptan x2).
Test haftaları 6-15 (FMD maç öncesi tahminleri 5. haftadan itibaren tam).

Dürüstlük kontrolleri:
  - Her hafta yalnızca o hafta öncesinde bilinen veri kullanılır.
  - Öğrenen modeller yalnızca önceki haftalarla eğitilir (ileriye doğru yürüyen test).
  - "Şimdiye kadarki en iyi formül" stratejisi: yüzlerce formül arasından şansla iyi görüneni
    ayıklamak için her hafta yalnızca önceki haftalarda en iyi olanı seçer.
Kullanım: python3 formula_search.py .
"""
import json, math, sys, os, itertools, collections, time
import numpy as np
import pulp
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import features, sim_model

B = sys.argv[1] if len(sys.argv) > 1 else '.'
ALL_WEEKS = list(range(5, 16))
TEST = list(range(6, 16))
rows = features.build(B, ALL_WEEKS)
BYW = collections.defaultdict(list)
for r in rows: BYW[r['t']].append(r)
print('Oyuncu-hafta satırı:', len(rows), '| haftalık aday ort.:', round(len(rows) / len(ALL_WEEKS)), flush=True)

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

def rankcorr(v, y):
    def rk(a):
        o = np.argsort(a, kind='stable'); r = np.empty(len(a)); r[o] = np.arange(len(a)); return r
    a, b = rk(np.array(v)), rk(np.array(y))
    return float(np.corrcoef(a, b)[0, 1])

# ---------- 1) Elle tanımlanan formül aileleri ----------
BASES = {
    'form': lambda r: r['form'], 'ppm': lambda r: r['ppm'], 'son1': lambda r: r['last1'],
    'son3': lambda r: r['last3'], 'son5': lambda r: r['last5'],
    '(form+ppm)/2': lambda r: (r['form'] + r['ppm']) / 2, '(form+son3)/2': lambda r: (r['form'] + r['last3']) / 2,
    'form+bonus90': lambda r: r['form'] + r['b90'],
}
FIXT = {'yok': lambda r: 1.0}
for c, e in itertools.product((0, 0.5, 1.0), (0.5, 1, 1.5)):
    FIXT[f'({c}+kazanma)^{e}'] = (lambda c, e: lambda r: (c + r['win']) ** e)(c, e)
FIXT['1-kaybetme'] = lambda r: 1 - r['lose']
FIXT['takım xG/1.4'] = lambda r: r['xg_f'] / 1.4
FIXT['(takım xG/1.4)^0.5'] = lambda r: (r['xg_f'] / 1.4) ** 0.5
FIXT['mevkiye göre (xG / gol yememe)'] = lambda r: (r['xg_f'] / 1.4) if r['pos'] in ('MID', 'FWD') else (0.5 + r['cs']) / 0.8
FIXT['isabetli şut/4.5'] = lambda r: r['sot_f'] / 4.5
FIXT['xG farkı'] = lambda r: max(0.2, 1 + 0.4 * (r['xg_f'] - r['xg_a']))
MINS = {'yok': lambda r: 1.0, 'oynama5': lambda r: r['play5'], 'oynama3': lambda r: r['play3'],
        '60+ oranı5': lambda r: 0.3 + 0.7 * r['p60_5'], '60+ oranı3': lambda r: 0.3 + 0.7 * r['p60_3']}

FORMULAS = {}
for (bn, bf), (fn, ff), (mn, mf) in itertools.product(BASES.items(), FIXT.items(), MINS.items()):
    FORMULAS[f'{bn} × {fn} × süre:{mn}'] = (lambda bf, ff, mf: lambda r: bf(r) * ff(r) * mf(r))(bf, ff, mf)

# ---------- 2) Bileşen modeli (puan parçalarının toplamı) ----------
GPTS = {'GK': 10, 'DEF': 6, 'MID': 5, 'FWD': 4}
def component(r):
    p60 = r['p60_5']; pl = max(r['play5'], p60); att = r['xg_f'] / max(r['tf_gf'] or 1.3, 0.6)
    e = 2 * p60 + (pl - p60) + pl * (r['g90'] * GPTS[r['pos']] + r['a90'] * 3) * att
    if r['pos'] in ('GK', 'DEF'): e += p60 * (4 * r['cs'] - 0.5 * r['xg_a'])
    if r['pos'] == 'MID': e += p60 * r['cs']
    if r['pos'] == 'GK': e += p60 * r['sv90'] / 3
    return e + pl * (r['b90'] - r['yc90'])
FORMULAS['Bileşen modeli'] = component
FORMULAS['Bileşen modeli × form/ppm'] = lambda r: component(r) * (1 + 0.25 * (min(max(r['form'] / r['ppm'], 0.6), 1.5) - 1) if r['ppm'] > 0.5 else 1)

FEATS = ['form', 'ppm', 'total', 'last1', 'last3', 'last5', 'play3', 'play5', 'p60_3', 'p60_5', 'min3', 'g90', 'a90', 'b90',
         'sv90', 'yc90', 'cs_rate', 'cost', 'own', 'is_gk', 'is_def', 'is_mid', 'is_fwd', 'home', 'win', 'draw', 'lose',
         'xg_f', 'xg_a', 'cs', 'sh_f', 'sh_a', 'sot_f', 'sot_a', 'co_f', 'co_a',
         'tf_xg_f', 'tf_xg_a', 'tf_sh_f', 'tf_sh_a', 'tf_sot_f', 'tf_poss', 'tf_gf', 'tf_ga']
def X(rs):
    base = np.array([[r[f] for f in FEATS] for r in rs], dtype=float)
    inter = np.array([[r['form'] * r['win'], r['form'] * r['xg_f'], r['form'] * r['cs'], r['ppm'] * r['win'],
                       r['g90'] * r['xg_f'], r['a90'] * r['xg_f'], (r['is_gk'] + r['is_def']) * r['cs'],
                       r['form'] * r['p60_5'], r['last3'] * r['win']] for r in rs], dtype=float)
    return np.hstack([base, inter])

results = collections.defaultdict(dict)   # yöntem -> hafta -> puan
corrs = collections.defaultdict(dict)
t0 = time.time()
for w in TEST:
    cands = BYW[w]; y = [r['y'] for r in cands]
    for name, f in FORMULAS.items():
        v = {r['id']: f(r) for r in cands}
        results[name][w] = pick(cands, v)
        corrs[name][w] = rankcorr([v[r['id']] for r in cands], y)
    print(f'hafta {w}: {len(FORMULAS)} formül bitti ({time.time() - t0:.0f} sn)', flush=True)

# ---------- 3) Simülasyon modeli ----------
H = json.load(open(f'{B}/data/tff_history.json'))
POS = {k: v['position'] for k, v in features.load(B)[1].items()}
CL = {k: v['clubId'] for k, v in features.load(B)[1].items()}
S = json.load(open(f'{B}/data/fmd_season.json'))
MATCHES = collections.defaultdict(list)
for m in S:
    if m.get('forecast_home_win') is None: continue
    MATCHES[int(m['round'])].append((features.cid(m['home_team']), features.cid(m['away_team']),
                                     m['forecast_home_win'], m['forecast_draw'], m['forecast_away_win']))
for w in TEST:
    cands = BYW[w]
    sim = sim_model.predict(H, POS, lambda pid, g: CL[pid], MATCHES[w], w)
    v = {r['id']: sim.get(r['id'], 0.0) for r in cands}
    results['Simülasyon modeli'][w] = pick(cands, v)
    corrs['Simülasyon modeli'][w] = rankcorr([v[r['id']] for r in cands], [r['y'] for r in cands])
print('simülasyon bitti', flush=True)

# ---------- 4) Veriden öğrenen modeller (yalnızca önceki haftalarla eğitim) ----------
from sklearn.linear_model import Ridge, PoissonRegressor
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
LEARNERS = {
    'Öğrenen: doğrusal (Ridge)': lambda: make_pipeline(StandardScaler(), Ridge(alpha=10.0)),
    'Öğrenen: Poisson regresyon': lambda: make_pipeline(StandardScaler(), PoissonRegressor(alpha=1.0, max_iter=500)),
    'Öğrenen: gradient boosting': lambda: HistGradientBoostingRegressor(max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=40),
    'Öğrenen: rastgele orman': lambda: RandomForestRegressor(n_estimators=300, min_samples_leaf=30, n_jobs=-1, random_state=0),
}
for name, mk in LEARNERS.items():
    for w in TEST:
        train = [r for r in rows if r['t'] < w]; cands = BYW[w]
        ytr = np.array([max(r['y'], 0) if 'Poisson' in name else r['y'] for r in train], dtype=float)
        m = mk().fit(X(train), ytr)
        p = m.predict(X(cands))
        v = {r['id']: p[i] for i, r in enumerate(cands)}
        results[name][w] = pick(cands, v)
        corrs[name][w] = rankcorr(list(p), [r['y'] for r in cands])
    print(name, 'bitti', flush=True)

# ---------- 5) Dürüst seçim: her hafta, o haftaya kadar en iyi formülü kullan ----------
hand = [n for n in FORMULAS]
simple_name = 'form × (0.5+kazanma)^1 × süre:yok'
for w in TEST:
    prev = [x for x in TEST if x < w]
    best = max(hand, key=lambda n: sum(results[n][x] for x in prev)) if prev else simple_name
    results['Strateji: şimdiye kadarki en iyi formül'][w] = results[best][w]
    corrs['Strateji: şimdiye kadarki en iyi formül'][w] = corrs[best][w]

# ---------- Rapor ----------
H1, H2 = [w for w in TEST if w <= 10], [w for w in TEST if w > 10]
def tot(n, ws): return sum(results[n][w] for w in ws)
summary = sorted(((tot(n, TEST), n) for n in results), reverse=True)
out = []
for i, (t, n) in enumerate(summary, 1):
    out.append(dict(sira=i, yontem=n, toplam=t, ilk_yari=tot(n, H1), ikinci_yari=tot(n, H2),
                    uyum=float(np.mean([corrs[n][w] for w in TEST])), haftalik=[results[n][w] for w in TEST]))
json.dump(out, open(f'{B}/data/formul_arama.json', 'w'), ensure_ascii=False)

print(f'\nToplam {len(results)} yöntem, test haftaları {TEST[0]}-{TEST[-1]}')
print(f"{'Sıra':>4} {'Yöntem':58} {'Toplam':>6} {'6-10':>5} {'11-15':>6} {'Uyum':>6}")
for o in out[:25]:
    print(f"{o['sira']:4} {o['yontem'][:58]:58} {o['toplam']:6} {o['ilk_yari']:5} {o['ikinci_yari']:6} {o['uyum']:6.3f}")
print('...')
special = [o for o in out if not o['yontem'].count('×') or o['yontem'] == simple_name or 'süre:yok' in o['yontem'] and o['yontem'].startswith(('form × yok', 'son3 × yok', 'ppm × yok'))]
print('\nÖne çıkan karşılaştırmalar:')
for o in special:
    print(f"{o['sira']:4} {o['yontem'][:58]:58} {o['toplam']:6} {o['ilk_yari']:5} {o['ikinci_yari']:6} {o['uyum']:6.3f}")
# İlk yarıda en iyi 10 formül ikinci yarıda ne yaptı?
top_h1 = sorted(hand, key=lambda n: -tot(n, H1))[:10]
print('\nİlk yarıda (6-10) en iyi 10 formülün ikinci yarı (11-15) puanı:')
for n in top_h1:
    print(f"  {n[:60]:60} ilk yarı {tot(n, H1):4}  ikinci yarı {tot(n, H2):4}")
print(f"  (şimdiki basit model ikinci yarı: {tot(simple_name, H2)}; tüm formüllerin ikinci yarı ortalaması: {np.mean([tot(n, H2) for n in hand]):.0f})")
