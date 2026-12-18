"""Oyuncu-hafta özellik tablosu: yalnızca o hafta öncesinde bilinebilen veriler.

TFF (oyuncu geçmişi, t'den önceki haftalar):
  form, ppm, toplam puan, son 1/3/5 maç puan ortalaması, son 3/5 haftada oynama ve 60+ dk oranı,
  ortalama dakika, 90 dk başına gol/asist/bonus/kurtarış/kart, gol yememe oranı, fiyat,
  sahiplik (t-1), mevki, iç saha/deplasman
FMD (t haftasındaki maç için maç öncesi tahmin):
  kazanma/beraberlik/kaybetme, takımın ve rakibin beklenen golü, gol yememe olasılığı (exp(-rakip xG)),
  beklenen şut, isabetli şut, korner (takım ve rakip)
FMD (t'den önceki maçların istatistikleri, takım bazında ortalama):
  xG atılan/yenilen, şut, isabetli şut, topa sahip olma
Hedef: t haftasındaki gerçek puan.
"""
import json, math, collections

FN = {'Çorum': 8, 'Amed': 5, 'Erzurum': 2, 'Kasımpaşa': 3, 'Alanya': 14, 'Samsun': 15, 'Eyüp': 16,
      'Galatasaray': 17, 'Kocaeli': 4, 'Gençlerbirliği': 11, 'Göztepe': 10, 'Konya': 7, 'Rize': 12,
      'Başakşehir': 13, 'Fenerbahçe': 6, 'Trabzon': 1, 'Gaziantep': 18, 'Beşiktaş': 9}
def cid(n):
    for k, v in FN.items():
        if k.lower() in n.lower(): return v
    raise SystemExit('eşlenemedi: ' + n)

def num(x):
    try: return float(str(x).rstrip('%'))
    except Exception: return None

def load(B):
    H = json.load(open(f'{B}/data/tff_history.json'))
    PS = {str(p['playerId']): p for p in json.load(open(f'{B}/data/tff_ps.json'))['data']}
    S = json.load(open(f'{B}/data/fmd_season.json'))
    A = json.load(open(f'{B}/data/fmd_accuracy.json'))
    return H, PS, S, A

def fixture_table(S, A):
    """(hafta, takım) -> maç öncesi FMD özellikleri; takım istatistik geçmişi."""
    FX, TEAMSTATS = {}, collections.defaultdict(list)
    for m in S:
        r, h, a = int(m['round']), cid(m['home_team']), cid(m['away_team'])
        acc = A.get(str(m['fixture_id'])) or {}
        g = acc.get('goals') or {}; sh = acc.get('shots') or {}; so = acc.get('shots_on_target') or {}; co = acc.get('corners') or {}
        if m.get('forecast_home_win') is not None and g.get('projected_home') is not None:
            for me, op, side, oside, win, lose in ((h, a, 'home', 'away', m['forecast_home_win'], m['forecast_away_win']),
                                                    (a, h, 'away', 'home', m['forecast_away_win'], m['forecast_home_win'])):
                FX[(r, me)] = dict(opp=op, home=1.0 if side == 'home' else 0.0, win=win, draw=m['forecast_draw'], lose=lose,
                                   xg_f=g[f'projected_{side}'], xg_a=g[f'projected_{oside}'],
                                   cs=math.exp(-g[f'projected_{oside}']),
                                   sh_f=sh.get(f'projected_{side}') or 0, sh_a=sh.get(f'projected_{oside}') or 0,
                                   sot_f=so.get(f'projected_{side}') or 0, sot_a=so.get(f'projected_{oside}') or 0,
                                   co_f=co.get(f'projected_{side}') or 0, co_a=co.get(f'projected_{oside}') or 0)
        # oynanmış maç istatistikleri (sonraki haftalar için takım formu)
        for me, side, oside in ((h, 'home', 'away'), (a, 'away', 'home')):
            TEAMSTATS[me].append(dict(r=r, xg_f=m.get(f'{side}_xg'), xg_a=m.get(f'{oside}_xg'),
                                      sh_f=m.get(f'{side}_shots'), sh_a=m.get(f'{oside}_shots'),
                                      sot_f=m.get(f'{side}_shots_on_target'), poss=m.get(f'{side}_possession'),
                                      gf=m.get(f'{side}_goals'), ga=m.get(f'{oside}_goals')))
    return FX, TEAMSTATS

def team_form(TS, club, t, n=5):
    rows = [x for x in TS[club] if x['r'] < t][-n:]
    def avg(k):
        v = [num(x[k]) for x in rows if num(x[k]) is not None]
        return sum(v) / len(v) if v else None
    return {f'tf_{k}': avg(k) for k in ('xg_f', 'xg_a', 'sh_f', 'sh_a', 'sot_f', 'poss', 'gf', 'ga')}

def build(B, weeks):
    H, PS, S, A = load(B)
    FX, TS = fixture_table(S, A)
    rows = []
    for pid, hist in H.items():
        if not hist or pid not in PS: continue
        pos = PS[pid]['position']; club = PS[pid]['clubId']
        by = {e['gameweekOrder']: e for e in hist}
        for t in weeks:
            prev, cur = by.get(t - 1), by.get(t)
            if not prev or not cur or (t, club) not in FX: continue
            # uygunluk vekili: bir önceki hafta oynamış olmak
            if not prev.get('played') or (prev.get('minutesPlayed') or 0) <= 0: continue
            past = [by[k] for k in sorted(by) if k < t]
            pts = [(e.get('points') or 0) if e.get('played') else 0 for e in past]
            mins = [e.get('minutesPlayed') or 0 for e in past]
            def lastavg(v, n): v = v[-n:]; return sum(v) / len(v) if v else 0
            m_tot = sum(mins); n90 = max(m_tot / 90, 0.5)
            def per90(k): return sum((e.get(k) or 0) for e in past) / n90
            f = dict(id=pid, t=t, pos=pos, club=club, cost=cur.get('cost') or PS[pid]['cost'],
                     y=(cur.get('points') or 0) if cur.get('played') else 0,
                     form=prev.get('form') or 0, ppm=prev.get('pointsPerMatch') or 0, total=prev.get('totalPoints') or 0,
                     last1=pts[-1], last3=lastavg(pts, 3), last5=lastavg(pts, 5),
                     play3=lastavg([1 if m > 0 else 0 for m in mins], 3), play5=lastavg([1 if m > 0 else 0 for m in mins], 5),
                     p60_3=lastavg([1 if m >= 60 else 0 for m in mins], 3), p60_5=lastavg([1 if m >= 60 else 0 for m in mins], 5),
                     min3=lastavg(mins, 3), g90=per90('goals'), a90=per90('assists'), b90=per90('bonus'),
                     sv90=per90('saves'), yc90=per90('yellowCards'),
                     cs_rate=sum((e.get('cleanSheets') or 0) for e in past) / max(1, sum(1 for m in mins if m >= 60)),
                     own=prev.get('selectedByPct') or 0,
                     is_gk=1.0 if pos == 'GK' else 0.0, is_def=1.0 if pos == 'DEF' else 0.0,
                     is_mid=1.0 if pos == 'MID' else 0.0, is_fwd=1.0 if pos == 'FWD' else 0.0)
            f.update(FX[(t, club)])
            f.update({k: (v if v is not None else 0.0) for k, v in team_form(TS, club, t).items()})
            rows.append(f)
    return rows
