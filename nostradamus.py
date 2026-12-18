"""FMD Tahmin Yarışması (Prediction Challenge) için seçim stratejilerini test eder.

Kurallar: her maçta ev/beraberlik/deplasman seçilir; doğruysa puan = 100 - FMD ihtimali(%).
Beklenen puan = gerçek ihtimal x (100 - FMD ihtimali). FMD ihtimallerini geçmiş maçlarla
düzelten modeller kurulur; her hafta yalnızca o haftadan ÖNCE oynanmış maçlarla eğitilir.

Veri:
  data/fmd_challenge_recaps.json  yarışma haftaları (yayın anındaki ihtimaller, sonuç, katılımcılar)
  data/fmd_all_results.json       FMD'nin tüm liglerdeki geçmiş maçları (maç öncesi ihtimal + sonuç)
Kullanım: python3 nostradamus.py .
"""
import json, sys, math, collections, datetime
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier

B = sys.argv[1] if len(sys.argv) > 1 else '.'
OUT = ('home', 'draw', 'away')
R = json.load(open(f'{B}/data/fmd_challenge_recaps.json'))
ALL = json.load(open(f'{B}/data/fmd_all_results.json'))

def outcome(m):
    return 'home' if m['home_goals'] > m['away_goals'] else ('away' if m['home_goals'] < m['away_goals'] else 'draw')

REGIONS = sorted({m.get('region') or '?' for m in ALL})
def feats(q, kind, tier, region, intl):
    lq = [math.log(max(x, 1e-4)) for x in q]
    f = lq + [q[0] - q[2], q[1], max(q), 1.0 if kind == 'cup' else 0.0, float(tier or 0), 1.0 if tier in (None, 0) else 0.0, intl]
    f += [1.0 if region == r else 0.0 for r in REGIONS]
    return f

TRAIN = []
for m in ALL:
    q = [m['forecast_home_win'], m['forecast_draw'], m['forecast_away_win']]
    if None in q: continue
    s = sum(q); q = [x / s for x in q]
    intl = 1.0 if (m.get('country_code') in (None, '', 'INT', 'EU', 'WORLD') or m.get('kind') in ('international',)) else 0.0
    TRAIN.append(dict(id=m['fixture_id'], date=m['fixture_date'][:10], q=q, y=OUT.index(outcome(m)),
                      x=feats(q, m.get('kind'), m.get('tier'), m.get('region') or '?', intl)))
CH = []
INFO = {m['fixture_id']: m for m in ALL}
for w, v in R.items():
    for f in v.get('fixtures') or []:
        if not f.get('outcome') or f.get('postponed'): continue
        q = [f['home_win_prob'], f['draw_prob'], f['away_win_prob']]
        mi = INFO.get(f['fixture_id'], {})
        kind = mi.get('kind') or ('cup' if any(k in f['competition_name'] for k in ('UEFA', 'Cup', 'League -', 'Nations')) else 'league')
        intl = 1.0 if any(k in f['competition_name'] for k in ('World Cup', 'Nations', 'UEFA', 'Euro', 'Qualif')) else 0.0
        CH.append(dict(id=f['fixture_id'], week=int(w), date=f['date'][:10], q=q, out=f['outcome'],
                       x=feats(q, kind, mi.get('tier'), mi.get('region') or 'Europe', intl)))
WEEKS = sorted({c['week'] for c in CH})
print(f'Eğitim havuzu: {len(TRAIN)} maç | yarışma: {len(CH)} maç, {len(WEEKS)} hafta')

def pts(c, o): return round(100 - 100 * c['q'][OUT.index(o)]) if c['out'] == o else 0

# --- Olasılık modelleri (her hafta önceki maçlarla eğitilir) ---
def fit_power(tr):
    """p ∝ q^k (+ sonuç başına sabit): log-olabilirlik ile k ve sabitler."""
    Q = np.array([t['q'] for t in tr]); Y = np.array([t['y'] for t in tr])
    best = None
    for k in np.arange(0.8, 1.61, 0.05):
        for bd in np.arange(-0.2, 0.21, 0.05):
            for ba in np.arange(-0.2, 0.21, 0.05):
                L = k * np.log(np.clip(Q, 1e-4, 1)) + np.array([0, bd, ba])
                P = np.exp(L - L.max(1, keepdims=True)); P /= P.sum(1, keepdims=True)
                ll = np.log(P[np.arange(len(Y)), Y]).mean()
                if best is None or ll > best[0]: best = (ll, k, bd, ba)
    _, k, bd, ba = best
    def pred(c):
        L = k * np.log(np.clip(np.array(c['q']), 1e-4, 1)) + np.array([0, bd, ba])
        P = np.exp(L - L.max()); return P / P.sum()
    pred.desc = f'k={k:.2f}, beraberlik {bd:+.2f}, deplasman {ba:+.2f}'
    return pred

def fit_sk(tr, model):
    X = np.array([t['x'] for t in tr]); Y = np.array([t['y'] for t in tr])
    m = model().fit(X, Y)
    def pred(c): return m.predict_proba(np.array([c['x']]))[0]
    return pred

MODELS = {
    'FMD olduğu gibi': None,
    'Keskinleştirme (q^k + sabitler)': fit_power,
    'Lojistik regresyon (tüm özellikler)': lambda tr: fit_sk(tr, lambda: LogisticRegression(max_iter=2000, C=1.0)),
    'Gradient boosting (tüm özellikler)': lambda tr: fit_sk(tr, lambda: HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=200)),
}

results = collections.defaultdict(lambda: collections.defaultdict(int))
TRAINED_WEEKS = set()
hits = collections.defaultdict(int); ll = collections.defaultdict(float); descs = {}
for w in WEEKS:
    games = [c for c in CH if c['week'] == w]
    start = min(c['date'] for c in games)
    tr = [t for t in TRAIN if t['date'] < start and t['id'] not in {c['id'] for c in CH}]
    for name, fit in MODELS.items():
        trained = fit is not None and len(tr) >= 1000
        pred = fit(tr) if trained else (lambda c: np.array(c['q']))
        if trained: TRAINED_WEEKS.add(w)
        if hasattr(pred, 'desc'): descs[name] = pred.desc
        for c in games:
            p = pred(c)
            ll[name] += math.log(max(p[OUT.index(c['out'])], 1e-6))
            ev = [p[i] * (100 - round(100 * c['q'][i])) for i in range(3)]
            o = OUT[int(np.argmax(ev))]
            results[name][w] += pts(c, o); hits[name] += c['out'] == o
    fav = sum(pts(c, OUT[int(np.argmax(c['q']))]) for c in games)
    results['Favori (karşılaştırma)'][w] = fav
    print(f'hafta {w}: eğitim {len(tr)} maç | ' + ' | '.join(f'{n.split(" (")[0]} {results[n][w]}' for n in results), flush=True)
for c in CH: hits['Favori (karşılaştırma)'] += c['out'] == OUT[int(np.argmax(c['q']))]

# katılımcılarla karşılaştırma
users = collections.Counter()
for w, v in R.items():
    for u in v.get('users') or []: users[u['display_name']] += sum(p.get('points_earned') or 0 for p in u['picks'])
print(f"\n{'Yöntem':40} {'Toplam':>7} {'İsabet':>8} {'Log-olab./maç':>14}")
for n in sorted(results, key=lambda n: -sum(results[n].values())):
    print(f"{n:40} {sum(results[n].values()):7} {hits[n]:4}/{len(CH)} {ll[n] / len(CH) if n in ll else float('nan'):14.4f}")
TW = sorted(TRAINED_WEEKS)
if TW:
    print(f"\nSadece eğitim verisi olan haftalar ({TW[0]}-{TW[-1]}, {len(TW)} hafta, {sum(1 for c in CH if c['week'] in TW)} maç):")
    for n in sorted(results, key=lambda n: -sum(results[n][w] for w in TW)):
        print(f"  {n:40} {sum(results[n][w] for w in TW):6}")
    uw = collections.Counter()
    for w, v in R.items():
        if int(w) in TW:
            for u in v.get('users') or []: uw[u['display_name']] += sum(p.get('points_earned') or 0 for p in u['picks'])
    print('  Bu haftalarda en iyi katılımcılar:', uw.most_common(5))
print('Son haftadaki keskinleştirme ayarı:', descs.get('Keskinleştirme (q^k + sabitler)'))
print('En iyi katılımcılar:', users.most_common(5))
json.dump({n: dict(v) for n, v in results.items()}, open(f'{B}/data/nostradamus_sonuc.json', 'w'))
