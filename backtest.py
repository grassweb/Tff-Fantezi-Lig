"""Basit model formülünü geçmiş haftalarla test eder.

Formül ailesi: beklenen puan = form x (c + kazanma ihtimali)^e
Her hafta t için yalnızca t'den önce bilinen veriyi kullanır:
  - form: oyuncunun t-1. hafta sonundaki form değeri (TFF oyuncu geçmişi)
  - kazanma ihtimali: FMD'nin t. hafta maçı için maç öncesi tahmini
  - fiyat: t. haftadaki fiyat
  - uygunluk: t-1. haftada sahaya çıkmış olmak (geçmiş sakatlık listesi yok)
Seçilen ilk 11'in t. haftadaki gerçek puanı toplanır (kaptan x2, otomatik değişiklik yok).

Girdi: data/tff_history.json, data/fmd_season.json
"""
import json, math, sys, itertools, collections
import pulp

B = sys.argv[1] if len(sys.argv) > 1 else '.'
H = json.load(open(f'{B}/data/tff_history.json'))
PS = {str(p['playerId']): p for p in json.load(open(f'{B}/data/tff_ps.json'))['data']}
SEASON = json.load(open(f'{B}/data/fmd_season.json'))

FN = {'Çorum': 8, 'Amed': 5, 'Erzurum': 2, 'Kasımpaşa': 3, 'Alanya': 14, 'Samsun': 15, 'Eyüp': 16,
      'Galatasaray': 17, 'Kocaeli': 4, 'Gençlerbirliği': 11, 'Göztepe': 10, 'Konya': 7, 'Rize': 12,
      'Başakşehir': 13, 'Fenerbahçe': 6, 'Trabzon': 1, 'Gaziantep': 18, 'Beşiktaş': 9}
def cid(n):
    for k, v in FN.items():
        if k.lower() in n.lower(): return v
    raise SystemExit('eşlenemedi: ' + n)

# (hafta, takım) -> (kazanma ihtimali, rakip)
WIN = {}
for m in SEASON:
    if m.get('forecast_home_win') is None: continue  # FMD tahmini olmayan maçlar (ilk haftalar)
    r, h, a = int(m['round']), cid(m['home_team']), cid(m['away_team'])
    WIN[(r, h)] = (m['forecast_home_win'], a)
    WIN[(r, a)] = (m['forecast_away_win'], h)

def club_in_week(entry, gw):
    """Oyuncunun o haftaki takımı: rakibi opponentClubId olan takım."""
    opp = entry.get('opponentClubId')
    for (r, c), (w, o) in WIN.items():
        if r == gw and o == opp: return c
    return None

# Haftalık aday listesi
WEEKS = {}
for pid, hist in H.items():
    if not hist or pid not in PS: continue
    pos = PS[pid]['position']
    by = {e['gameweekOrder']: e for e in hist}
    for gw in range(2, max(by) + 1):
        prev, cur = by.get(gw - 1), by.get(gw)
        if not prev or not cur or not prev.get('played') or prev.get('minutesPlayed', 0) <= 0: continue
        c = club_in_week(cur, gw)
        if c is None: continue
        WEEKS.setdefault(gw, []).append(dict(id=pid, pos=pos, c=c, cost=cur.get('cost') or PS[pid]['cost'], form=prev.get('form') or 0,
                                              ppm=prev.get('pointsPerMatch') or 0, win=WIN[(gw, c)][0] or 0,
                                              pts=(cur.get('points') or 0) if cur.get('played') else 0))

def pick(cands, score):
    pr = pulp.LpProblem('b', pulp.LpMaximize)
    x = {r['id']: pulp.LpVariable('x' + r['id'], cat='Binary') for r in cands}
    s = {r['id']: pulp.LpVariable('s' + r['id'], cat='Binary') for r in cands}
    k = {r['id']: pulp.LpVariable('k' + r['id'], cat='Binary') for r in cands}
    pr += pulp.lpSum(score(r) * (s[r['id']] + k[r['id']] + 0.1 * (x[r['id']] - s[r['id']])) for r in cands)
    pr += pulp.lpSum(r['cost'] * x[r['id']] for r in cands) <= 100
    for pos, n, mn in [('GK', 2, 1), ('DEF', 5, 3), ('MID', 5, 0), ('FWD', 3, 1)]:
        pr += pulp.lpSum(x[r['id']] for r in cands if r['pos'] == pos) == n
        pr += pulp.lpSum(s[r['id']] for r in cands if r['pos'] == pos) >= mn
    pr += pulp.lpSum(s[r['id']] for r in cands if r['pos'] == 'GK') == 1
    pr += pulp.lpSum(s.values()) == 11
    pr += pulp.lpSum(k.values()) == 1
    for r in cands:
        pr += s[r['id']] <= x[r['id']]
        pr += k[r['id']] <= s[r['id']]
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

VARIANTS = {'sadece form': lambda r: r['form'], 'sadece kazanma': lambda r: r['win']}
for c in (0, 0.1, 0.2, 0.3, 0.5, 1.0):
    for e in (0.5, 1, 1.5, 2):
        VARIANTS[f'form x ({c}+kazanma)^{e}'] = (lambda c, e: lambda r: r['form'] * (c + r['win']) ** e)(c, e)

weeks = sorted(WEEKS)
print('Test haftaları:', weeks[0], '-', weeks[-1], '| haftalık ortalama aday:', round(sum(len(WEEKS[w]) for w in weeks) / len(weeks)))
rows = []
for name, fn in VARIANTS.items():
    per = [pick(WEEKS[w], fn) for w in weeks]
    cr = sum(corr([fn(r) for r in WEEKS[w]], [r['pts'] for r in WEEKS[w]]) for w in weeks) / len(weeks)
    rows.append((sum(per), name, cr, per))
rows.sort(reverse=True)
print(f"\n{'Formül':28} {'Toplam':>7} {'Hft.ort':>7} {'Uyum':>6}  haftalık puanlar")
for tot, name, cr, per in rows:
    print(f"{name:28} {tot:7} {tot/len(weeks):7.1f} {cr:6.3f}  {per}")
json.dump([dict(formul=n, toplam=t, uyum=c, haftalik=p) for t, n, c, p in rows], open(f'{B}/data/backtest_sonuc.json', 'w'), ensure_ascii=False)
