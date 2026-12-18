"""FMD tarzı maç simülasyonu modeli (TFF Fantezi Lig kurallarıyla).

Her maç binlerce kez simüle edilir:
  1. Skor: FMD'nin maç öncesi kazanma/beraberlik/kaybetme ihtimallerinden türetilen
     beklenen gollerle (Poisson).
  2. Süre: oyuncunun son maçlarından (yarılanma ~8 hafta) oynama ve 60+ dakika olasılığı.
  3. Goller/asistler: takım golleri sahadaki oyunculara, 90 dk başına gol/asist oranları
     x süre ağırlığıyla dağıtılır (oranlar mevki ortalamasına doğru çekilir).
  4. Gol yememe, yenilen gol, kurtarış (kalecinin oranı x rakibin gücü), kartlar.
  5. TFF puan tablosu uygulanır; bonus: maçta en çok puan alan 3 oyuncuya 3/2/1.
Beklenen puan = simülasyonların ortalaması.

predict(H, WIN_DRAW, gw, positions) -> {oyuncu_id: beklenen puan}
  H: oyuncu geçmişleri (tff_history.json), yalnızca gw'den önceki haftalar kullanılır.
"""
import math
import numpy as np

GPTS = {'GK': 10, 'DEF': 6, 'MID': 5, 'FWD': 4}
HALF_LIFE = 8.0   # hafta, süre tahmini için
K_MIN = 540.0     # oran önseli: 6 maçlık sanal veri

def pois(k, l): return math.exp(-l) * l ** k / math.factorial(k)

def lambdas_from_probs(hw, d, aw):
    """1X2 ihtimallerine en iyi uyan iki Poisson ortalaması (ızgara araması)."""
    s = hw + d + aw; hw, aw = hw / s, aw / s
    best = None
    for i in range(10, 330, 4):
        for j in range(10, 330, 4):
            l1, l2 = i / 100, j / 100
            h = a = 0.0
            p1 = [pois(k, l1) for k in range(11)]; p2 = [pois(k, l2) for k in range(11)]
            for x in range(11):
                for y in range(11):
                    if x > y: h += p1[x] * p2[y]
                    elif y > x: a += p1[x] * p2[y]
            v = (h - hw) ** 2 + (a - aw) ** 2
            if best is None or v < best[0]: best = (v, l1, l2)
    return best[1], best[2]

def player_profile(hist, gw, pos, prior):
    """gw'den önceki geçmişten süre ve oran tahmini."""
    past = [e for e in hist if e['gameweekOrder'] < gw]
    if not past: return None
    w_sum = w_play = w_60 = 0.0
    mins = goals = assists = saves = yel = red = 0.0
    for e in past:
        w = 0.5 ** ((gw - e['gameweekOrder']) / HALF_LIFE)
        m = e.get('minutesPlayed') or 0
        w_sum += w
        if e.get('played') and m > 0:
            w_play += w
            if m >= 60: w_60 += w
        mins += m; goals += e.get('goals') or 0; assists += e.get('assists') or 0
        saves += e.get('saves') or 0; yel += e.get('yellowCards') or 0; red += e.get('redCards') or 0
    p_play = w_play / w_sum
    p60_given_play = (w_60 / w_play) if w_play else 0.0
    n = mins + K_MIN
    return dict(
        p_play=p_play, p60=p60_given_play,
        g90=(goals + prior['g'] * K_MIN / 90) / n * 90,
        a90=(assists + prior['a'] * K_MIN / 90) / n * 90,
        sv90=(saves + prior['sv'] * K_MIN / 90) / n * 90 if pos == 'GK' else 0.0,
        y90=(yel + prior['y'] * K_MIN / 90) / n * 90,
        r90=(red + prior['r'] * K_MIN / 90) / n * 90,
    )

def priors(H, POS, gw):
    acc = {}
    for pid, hist in H.items():
        if not hist or pid not in POS: continue
        a = acc.setdefault(POS[pid], [0, 0, 0, 0, 0, 0])
        for e in hist:
            if e['gameweekOrder'] >= gw: continue
            a[0] += e.get('minutesPlayed') or 0; a[1] += e.get('goals') or 0; a[2] += e.get('assists') or 0
            a[3] += e.get('saves') or 0; a[4] += e.get('yellowCards') or 0; a[5] += e.get('redCards') or 0
    return {p: dict(g=v[1] / v[0] * 90, a=v[2] / v[0] * 90, sv=v[3] / v[0] * 90, y=v[4] / v[0] * 90,
                    r=v[5] / v[0] * 90) for p, v in acc.items() if v[0] > 0}

def simulate_match(home, away, lh, la, n_sims, rng, gk_conc_avg):
    """home/away: [(pid, pos, profile)] listeleri. Dönüş: {pid: ortalama puan}."""
    sides = [(home, lh, la), (away, la, lh)]
    gh = rng.poisson(lh, n_sims); ga = rng.poisson(la, n_sims)
    goals_for = [gh, ga]; goals_ag = [ga, gh]
    allpts, ids = [], []
    for si, (players, lf, lagainst) in enumerate(sides):
        if not players: continue
        P = len(players)
        prof = [p[2] for p in players]
        play = rng.random((n_sims, P)) < np.array([q['p_play'] for q in prof])
        over60 = play & (rng.random((n_sims, P)) < np.array([q['p60'] for q in prof]))
        mins = np.where(over60, 88.0, np.where(play, 25.0, 0.0))
        pts = np.where(over60, 2.0, np.where(play, 1.0, 0.0))
        # Gol ve asist dağıtımı
        gw_ = np.array([q['g90'] for q in prof]) * mins / 90
        aw_ = np.array([q['a90'] for q in prof]) * mins / 90
        team_g = goals_for[si]
        gpos = np.array([GPTS[p[1]] for p in players], dtype=float)
        g_cnt = np.zeros((n_sims, P)); a_cnt = np.zeros((n_sims, P))
        gsum = gw_.sum(1, keepdims=True); asum = aw_.sum(1, keepdims=True)
        gprob = np.divide(gw_, gsum, out=np.zeros_like(gw_), where=gsum > 0)
        aprob = np.divide(aw_, asum, out=np.zeros_like(aw_), where=asum > 0)
        maxg = int(team_g.max()) if team_g.size else 0
        for k in range(maxg):
            has = team_g > k
            u = rng.random(n_sims)[:, None]
            scorer = (np.cumsum(gprob, 1) > u).argmax(1)
            g_cnt[np.arange(n_sims)[has], scorer[has]] += 1
            ast = has & (rng.random(n_sims) < 0.75)
            u2 = rng.random(n_sims)[:, None]
            assister = (np.cumsum(aprob, 1) > u2).argmax(1)
            ast &= assister != scorer
            a_cnt[np.arange(n_sims)[ast], assister[ast]] += 1
        pts += g_cnt * gpos + a_cnt * 3
        # Savunma
        conc = goals_ag[si][:, None]
        isdef = np.array([p[1] in ('GK', 'DEF') for p in players])
        ismid = np.array([p[1] == 'MID' for p in players])
        cs = over60 & (conc == 0)
        pts += np.where(isdef, cs * 4.0 - over60 * (conc // 2), 0) + np.where(ismid, cs * 1.0, 0)
        # Kurtarış: kalecinin oranı x rakibin beklenen golü / ortalama
        sv = np.array([q['sv90'] for q in prof]) * (lagainst / gk_conc_avg)
        saves = rng.poisson(np.maximum(sv, 0) * mins / 90)
        pts += saves // 3
        # Kartlar
        y = rng.random((n_sims, P)) < np.array([q['y90'] for q in prof]) * mins / 90
        r = rng.random((n_sims, P)) < np.array([q['r90'] for q in prof]) * mins / 90
        pts -= y * 1.0 + r * 3.0
        allpts.append(np.where(play, pts, 0.0)); ids += [p[0] for p in players]
        if si == 0: home_play = play
        else: away_play = play
    if not allpts: return {}
    M = np.concatenate(allpts, 1)
    played = np.concatenate([x for x in ([home_play] if home else []) + ([away_play] if away else [])], 1)
    # Bonus: maçta en yüksek puanı alan 3 oyuncu 3/2/1 (eşitlikte aynı bonus)
    Mb = np.where(played, M, -99)
    s = -np.sort(-Mb, 1)
    t1, t2, t3 = s[:, 0:1], s[:, 1:2], s[:, 2:3]
    bonus = np.where(Mb == t1, 3, np.where(Mb == t2, 2, np.where(Mb == t3, 1, 0))) * played
    M = M + bonus
    return dict(zip(ids, M.mean(0)))

def predict(H, POS, CLUB_OF, MATCHES, gw, n_sims=2000, seed=0):
    """MATCHES: [(ev_kulüp, dep_kulüp, ev%, beraberlik%, dep%)] (0-1 arası)."""
    rng = np.random.default_rng(seed)
    pri = priors(H, POS, gw)
    prof = {}
    for pid, hist in H.items():
        if not hist or pid not in POS or POS[pid] not in pri: continue
        q = player_profile(hist, gw, POS[pid], pri[POS[pid]])
        if q and q['p_play'] > 0.02: prof[pid] = q
    lam = [lambdas_from_probs(h, d, a) for _, _, h, d, a in MATCHES]
    gk_avg = sum(l for pair in lam for l in pair) / (2 * len(lam))
    out = {}
    for (hc, ac, *_), (lh, la) in zip(MATCHES, lam):
        home = [(pid, POS[pid], prof[pid]) for pid in prof if CLUB_OF(pid, gw) == hc]
        away = [(pid, POS[pid], prof[pid]) for pid in prof if CLUB_OF(pid, gw) == ac]
        out.update(simulate_match(home, away, lh, la, n_sims, rng, gk_avg))
    return out
