"""TFF Fantezi Lig - haftalık beklenen puan modeli (TFF + FMD verisi).

Girdi: site/ps.json (TFF oyuncu istatistikleri), site/st.json (TFF puan durumu),
       site/dt_*.json (TFF haftanın takımları), fmd/go.json (FMD maç tahminleri),
       fmd/tr.json (FMD takım güç puanları)
"""
import json, math, glob, sys, collections
import pulp

B = sys.argv[1]
ps = json.load(open(f'{B}/data/tff_ps.json'))['data']
st = json.load(open(f'{B}/data/tff_st.json'))['data']['entries']
go = json.load(open(f'{B}/data/fmd_go.json')); go = next(v for v in go.values() if isinstance(v, list))
tr = [t for t in json.load(open(f'{B}/data/fmd_tr.json'))['teams'] if t['competition_id'] == 12]

FN = {'Çorum': 8, 'Amed': 5, 'Erzurum': 2, 'Kasımpaşa': 3, 'Alanya': 14, 'Samsun': 15, 'Eyüp': 16,
      'Galatasaray': 17, 'Kocaeli': 4, 'Gençlerbirliği': 11, 'Göztepe': 10, 'Konya': 7, 'Rize': 12,
      'Başakşehir': 13, 'Fenerbahçe': 6, 'Trabzon': 1, 'Gaziantep': 18, 'Beşiktaş': 9}
def cid(n):
    for k, v in FN.items():
        if k.lower() in n.lower(): return v
    raise SystemExit('eşlenemedi: ' + n)

NAME = {e['clubId']: e['clubName'] for e in st}
GP = {e['clubId']: e['gamesPlayed'] for e in st}
GF = {e['clubId']: e['goalsScored'] for e in st}
GA = {e['clubId']: e['goalsScored'] - e['goalDiff'] for e in st}
FMD = {cid(t['team']): t for t in tr}

# --- 1) Maç düzeyi: FMD beklenen golleri ---
LAM, OPP, HOME, KICK = {}, {}, {}, {}
for m in go:
    if m['competition_id'] != 12: continue
    h, a = cid(m['home_team']), cid(m['away_team'])
    LAM[h], LAM[a] = m['home_goals'], m['away_goals']
    OPP[h], OPP[a] = a, h
    HOME[h], HOME[a] = True, False
    KICK[h] = KICK[a] = m['kickoff_at']

def pois(k, l): return math.exp(-l) * l ** k / math.factorial(k)
def e_conc_pen(l):  # E[floor(G/2)] yenilen her 2 gol için -1
    return sum(pois(k, l) * (k // 2) for k in range(15))

# --- 2) Haftanın takımı sayısı (sezon boyunca sıçrama potansiyeli göstergesi) ---
dt_count = collections.Counter()
for f in glob.glob(f'{B}/data/tff_dt_*.json'):
    d = json.load(open(f)).get('data') or {}
    for p in d.get('players', []): dt_count[p['playerId']] += 1

# --- 3) Mevki önsel değerleri (lig ortalaması, 90 dk başına; küçük örneklemi dengelemek için) ---
pos_rates = collections.defaultdict(lambda: [0, 0, 0, 0, 0])  # goals, assists, mins, bonus, yellow
for p in ps:
    r = pos_rates[p['position']]
    r[0] += p['goals']; r[1] += p['assists']; r[2] += p['minutes']; r[3] += p['bonus']; r[4] += p['yellowCards']
PRIOR = {k: dict(g=v[0] / v[2] * 90, a=v[1] / v[2] * 90, b=v[3] / v[2] * 90, y=v[4] / v[2] * 90) for k, v in pos_rates.items()}
K90 = 6.0  # önsel ağırlığı: 6 maçlık (540 dk) sanal veri

GPTS = {'GK': 10, 'DEF': 6, 'MID': 5, 'FWD': 4}
res = []
for p in ps:
    c = p['clubId']
    if c not in LAM or p['availabilityStatus'] != 'AVAILABLE' or not p['pickable']: continue
    mins, g = p['minutes'], GP[c]
    if mins < 90: continue
    pos = p['position']
    n90 = mins / 90

    # Süre beklentisi: sezon dakika payı + son hafta sinyali
    share = min(mins / (g * 90), 1.0)
    rp = p['roundPoints']
    last = 1.0 if rp >= 2 else (0.5 if rp == 1 else 0.15)   # son hafta 60+ / kısa / oynamadı
    p60 = min(0.95, max(0.0, 0.7 * min(1, (share - 0.2) / 0.7) + 0.3 * last * min(1, share / 0.6)))
    pplay = min(0.97, max(p60, 0.7 * min(1, share * 1.2) + 0.3 * (1.0 if rp != 0 else 0.3)))
    emin = p60 * 85 + (pplay - p60) * 25

    # Hücum: takım golündeki payı (önselle dengelenmiş) x bu haftaki takım beklenen golü
    team_g_on = GF[c] * share                     # oyuncu sahadayken takımın attığı gol (yaklaşık)
    pr = PRIOR[pos]
    g90 = (p['goals'] + pr['g'] * K90) / (n90 + K90)
    a90 = (p['assists'] + pr['a'] * K90) / (n90 + K90)
    team_g90 = max(GF[c] / g, 0.6)
    att = LAM[c] / team_g90                       # bu hafta takım normalden ne kadar fazla gol bekliyor
    eg = g90 * att * emin / 90
    ea = a90 * att * emin / 90

    # Savunma
    lo = LAM[OPP[c]]
    cs = math.exp(-lo)
    pts = 2 * p60 + 1 * (pplay - p60) + eg * GPTS[pos] + ea * 3
    if pos in ('GK', 'DEF'):
        pts += p60 * (4 * cs - e_conc_pen(lo))
    elif pos == 'MID':
        pts += p60 * cs
    if pos == 'GK':
        sv90 = p['saves'] / n90
        opp_att = FMD[OPP[c]]['xg_for'] / 1.45      # rakibin xG üretimi, lig ortalamasına göre
        pts += p60 * (sv90 * (lo / max(GA[c] / g, 0.6)) ** 0.5 * opp_att ** 0.5) / 3

    # Bonus: oyuncunun bonus oranı x bu haftaki beklenen katkısının sezon ortalamasına oranı
    b90 = (p['bonus'] + pr['b'] * K90) / (n90 + K90)
    base_season = (g90 * GPTS[pos] + a90 * 3) + (4 * math.exp(-GA[c] / g) if pos in ('GK', 'DEF') else 0)
    base_week = (g90 * att * GPTS[pos] + a90 * att * 3) + (4 * cs if pos in ('GK', 'DEF') else 0)
    boost = (base_week / base_season) if base_season > 0.3 else 1.0
    pts += b90 * emin / 90 * min(max(boost, 0.5), 1.8)

    # Kartlar
    y90 = (p['yellowCards'] + pr['y'] * K90) / (n90 + K90)
    pts -= y90 * emin / 90 + 3 * (p['redCards'] / n90) * emin / 90

    # Form düzeltmesi: son haftalar sezon ortalamasından ne kadar iyi/kötü (sıcak/soğuk dönem)
    ppm = p['pointsPerMatch'] or 0
    if ppm > 0.5:
        hot = min(max(p['form'] / ppm, 0.6), 1.5)
        pts *= 1 + 0.25 * (hot - 1)

    res.append(dict(id=p['playerId'], n=p['matchName'], club=NAME[c], c=c, pos=pos, cost=p['cost'],
                    form=p['form'], ppm=ppm, tot=p['totalPoints'], sel=p['selectedByPct'], xp=pts,
                    p60=p60, eg=eg, ea=ea, cs=cs, dt=dt_count[p['playerId']], kick=KICK[c]))

json.dump(res, open(f'{B}/data/xp.json', 'w'), ensure_ascii=False)

# --- 4) Optimizasyon ---
def solve(res, budget=100, captain_mult=2, exclude=()):
    pr = pulp.LpProblem('t', pulp.LpMaximize)
    R = [r for r in res if r['id'] not in exclude]
    x = {r['id']: pulp.LpVariable(f"x{r['id']}", cat='Binary') for r in R}
    s = {r['id']: pulp.LpVariable(f"s{r['id']}", cat='Binary') for r in R}
    k = {r['id']: pulp.LpVariable(f"k{r['id']}", cat='Binary') for r in R}
    # yedek değeri: ilk 11'den biri oynamazsa girer -> oynamama riskine göre ~%12 ağırlık
    pr += pulp.lpSum(r['xp'] * (s[r['id']] + (captain_mult - 1) * k[r['id']] + 0.12 * (x[r['id']] - s[r['id']])) for r in R)
    pr += pulp.lpSum(r['cost'] * x[r['id']] for r in R) <= budget
    for pos, n, mn, mx in [('GK', 2, 1, 1), ('DEF', 5, 3, 5), ('MID', 5, 0, 5), ('FWD', 3, 1, 3)]:
        pr += pulp.lpSum(x[r['id']] for r in R if r['pos'] == pos) == n
        pr += pulp.lpSum(s[r['id']] for r in R if r['pos'] == pos) >= mn
        pr += pulp.lpSum(s[r['id']] for r in R if r['pos'] == pos) <= mx
    pr += pulp.lpSum(s.values()) == 11
    pr += pulp.lpSum(k.values()) == 1
    for r in R:
        pr += s[r['id']] <= x[r['id']]
        pr += k[r['id']] <= s[r['id']]
    for c in set(r['c'] for r in R):
        pr += pulp.lpSum(x[r['id']] for r in R if r['c'] == c) <= 3
    pr.solve(pulp.PULP_CBC_CMD(msg=0))
    out = []
    for r in R:
        if x[r['id']].value() > 0.5:
            out.append(dict(r, role='K' if k[r['id']].value() > 0.5 else ('11' if s[r['id']].value() > 0.5 else 'Y')))
    return out, pulp.value(pr.objective)

order = {'GK': 0, 'DEF': 1, 'MID': 2, 'FWD': 3}
def show(team, obj, title):
    print(f'\n### {title}  (maliyet {sum(r["cost"] for r in team)}, amaç {obj:.1f})')
    for r in sorted(team, key=lambda r: (r['role'] == 'Y', order[r['pos']], -r['xp'])):
        print(f"{ {'K':'KAPTAN','11':'11','Y':'yedek'}[r['role']]:6} {r['pos']:3} {r['n']:16} {r['club'][:14]:14} {r['cost']:5} xp {r['xp']:4.1f} | 60+%{r['p60']*100:3.0f} gol {r['eg']:.2f} as {r['ea']:.2f} GY%{r['cs']*100:3.0f} form {r['form']} ppm {r['ppm']} HT {r['dt']} sahip%{r['sel']}")

t, o = solve(res); show(t, o, 'EN İYİ KADRO (kaptan x2)')
t4, o4 = solve(res, captain_mult=4); show(t4, o4, 'Dört Dörtlük Kaptan kartı ile')
print('\nKaptan adayları:', ', '.join(f"{r['n']}({r['club'][:8]}) {r['xp']:.1f}" for r in sorted(res, key=lambda r: -r['xp'])[:8]))
for pos in order:
    print(pos, ', '.join(f"{r['n']}({r['club'][:7]},{r['cost']},{r['xp']:.1f})" for r in sorted([r for r in res if r['pos'] == pos], key=lambda r: -r['xp'])[:10]))
