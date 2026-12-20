#!/usr/bin/env python3
"""Genera hud/telemetria.svg con tus estadisticas reales de GitHub (estilo HUD).

Uso:
  GH_TOKEN=<token> python scripts/generate_stats.py [usuario]
  python scripts/generate_stats.py --demo      # solo para ver el diseno con datos de ejemplo

Sin token o con error de red escribe el panel en estado "SIN SINCRONIZAR" (sin numeros inventados).
Los repos privados solo aportan conteos y lenguajes; nunca se muestran nombres.
"""
import json, os, sys, urllib.request, datetime as dt, html

OUT = os.path.join(os.path.dirname(__file__), "..", "hud", "telemetria.svg")
USER = next((a for a in sys.argv[1:] if not a.startswith("--")), os.environ.get("GH_USER", "Alejandrootero-cpu"))
DEMO = "--demo" in sys.argv

QUERY = """
query($login:String!){
  user(login:$login){
    followers{totalCount}
    repositories(ownerAffiliations:[OWNER,ORGANIZATION_MEMBER],isFork:false,first:100,orderBy:{field:PUSHED_AT,direction:DESC}){
      totalCount
      nodes{name owner{login} stargazerCount languages(first:6,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}
    }
    contributionsCollection{
      totalCommitContributions totalPullRequestContributions totalIssueContributions
      restrictedContributionsCount
      contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}
    }
  }
}"""

def fetch(token, login):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json", "User-Agent": "profile-hud"})
    with urllib.request.urlopen(req, timeout=40) as r:
        d = json.load(r)
    if "errors" in d or not d.get("data", {}).get("user"):
        raise RuntimeError(d.get("errors") or "usuario no encontrado")
    u = d["data"]["user"]
    u["_stats"] = repo_stats(token, login, u["repositories"]["nodes"])
    return u


def rest(url, token):
    req = urllib.request.Request(url, headers={"Authorization": f"bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "profile-hud"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.status, (json.load(r) if r.status == 200 else None)

def repo_stats(token, login, nodes):
    """Commits y lineas +/- del usuario en cada repo (estadisticas de GitHub). Solo numeros, nunca codigo."""
    import time
    tot = {"commits": 0, "add": 0, "del": 0, "repos_ok": 0, "repos_total": len(nodes), "codes": {}, "sin_autor": 0}
    for n in nodes:
        url = f"https://api.github.com/repos/{n['owner']['login']}/{n['name']}/stats/contributors"
        for intento in range(4):
            try: code, data = rest(url, token)
            except Exception: code, data = 0, None
            if code == 202: time.sleep(4); continue   # GitHub aun esta calculando
            break
        tot["codes"][str(code)] = tot["codes"].get(str(code), 0) + 1
        if code != 200 or not data: continue
        hit = False
        for c in data:
            if c.get("author") and c["author"]["login"].lower() == login.lower():
                hit = True
                tot["commits"] += c["total"]; tot["add"] += sum(w["a"] for w in c["weeks"]); tot["del"] += sum(w["d"] for w in c["weeks"]); tot["repos_ok"] += 1
        if not hit: tot["sin_autor"] += 1
    return tot

def demo_data():
    import random; random.seed(7)
    today = dt.date.today(); start = today - dt.timedelta(days=364)
    weeks, d = [], start - dt.timedelta(days=(start.weekday() + 1) % 7)
    for _ in range(53):
        days = []
        for _ in range(7):
            days.append({"date": d.isoformat(), "contributionCount": max(0, int(random.gauss(3, 4))) if d <= today else 0}); d += dt.timedelta(days=1)
        weeks.append({"contributionDays": days})
    langs = lambda *x: {"edges": [{"size": s, "node": {"name": n, "color": c}} for n, s, c in x]}
    return {"_stats": {"commits": 586, "add": 91979, "del": 22311, "repos_ok": 3}, "followers": {"totalCount": 0}, "repositories": {"totalCount": 12, "nodes": [
        {"stargazerCount": 0, "languages": langs(("TypeScript", 600, "#3178c6"), ("JavaScript", 200, "#f1e05a"), ("CSS", 90, "#563d7c"), ("Python", 70, "#3572A5"), ("PLpgSQL", 40, "#336790"))}]},
        "contributionsCollection": {"totalCommitContributions": 0, "totalPullRequestContributions": 0, "totalIssueContributions": 0, "restrictedContributionsCount": 0,
        "contributionCalendar": {"totalContributions": sum(x["contributionCount"] for w in weeks for x in w["contributionDays"]), "weeks": weeks}}}


def merge(users):
    """Suma varias cuentas (personal + empresa): calendario por fecha, repos, lenguajes y totales."""
    if len(users) == 1:
        users[0].setdefault("_stats", {})["diag"] = [{k: users[0].get("_stats", {}).get(k) for k in ("repos_total", "repos_ok", "sin_autor", "codes", "commits")}]
        return users[0]
    by_date = {}
    for u in users:
        for w in u["contributionsCollection"]["contributionCalendar"]["weeks"]:
            for d in w["contributionDays"]:
                by_date[d["date"]] = by_date.get(d["date"], 0) + d["contributionCount"]
    first = users[0]["contributionsCollection"]["contributionCalendar"]["weeks"]
    weeks = [{"contributionDays": [{"date": d["date"], "contributionCount": by_date.get(d["date"], 0)} for d in w["contributionDays"]]} for w in first]
    cc = {k: sum(u["contributionsCollection"][k] for u in users) for k in ("totalCommitContributions", "totalPullRequestContributions", "totalIssueContributions", "restrictedContributionsCount")}
    cc["contributionCalendar"] = {"totalContributions": sum(by_date.values()), "weeks": weeks}
    st = {k: sum(u.get("_stats", {}).get(k, 0) for u in users) for k in ("commits", "add", "del", "repos_ok", "repos_total", "sin_autor")}
    st["diag"] = [{k: u.get("_stats", {}).get(k) for k in ("repos_total", "repos_ok", "sin_autor", "codes", "commits")} for u in users]
    return {"_stats": st, "followers": {"totalCount": sum(u["followers"]["totalCount"] for u in users)},
            "repositories": {"totalCount": sum(u["repositories"]["totalCount"] for u in users), "nodes": [n for u in users for n in u["repositories"]["nodes"]]},
            "contributionsCollection": cc}

def streaks(days):
    today = dt.date.today(); counts = {dt.date.fromisoformat(x["date"]): x["contributionCount"] for x in days}
    best = cur = run = 0
    for day in sorted(counts):
        if day > today: continue
        run = run + 1 if counts[day] > 0 else 0
        best = max(best, run)
    d = today
    if counts.get(d, 0) == 0: d -= dt.timedelta(days=1)  # hoy aun no cuenta como racha rota
    while counts.get(d, 0) > 0: cur += 1; d -= dt.timedelta(days=1)
    return cur, best

STYLE = """<style>
.mono{font-family:Consolas,'SFMono-Regular','Liberation Mono',Menlo,monospace;font-weight:700}
.blink{animation:bl 1.1s steps(2,start) infinite}@keyframes bl{to{opacity:0}}
.corner{animation:cn 3s ease-in-out infinite}@keyframes cn{0%,100%{opacity:.4}50%{opacity:1}}
.scan{animation:sc 7s linear infinite}@keyframes sc{from{transform:translateY(-70px)}to{transform:translateY(var(--h))}}
.cell{opacity:0;animation:ce .5s ease forwards}@keyframes ce{to{opacity:1}}
.grow{transform-box:fill-box;transform-origin:left center;animation:gr 1.4s cubic-bezier(.3,.7,.2,1) both}@keyframes gr{from{transform:scaleX(0)}}
</style>"""
HEAD = """<defs>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#020617"/><stop offset="1" stop-color="#04121f"/></linearGradient>
<pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" fill="none" stroke="#22d3ee" stroke-opacity=".06"/></pattern>
<filter id="glow" x="-30%" y="-60%" width="160%" height="220%"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
</defs>"""
E = html.escape

def frame(w, h):
    return (f'<rect width="{w}" height="{h}" rx="12" fill="url(#bg)"/><rect width="{w}" height="{h}" rx="12" fill="url(#grid)"/>')
def deco(w, h):
    return (f'<g class="corner" fill="none" stroke="#22d3ee" stroke-width="2"><path d="M10 30V10H30"/><path d="M{w-30} 10H{w-10}V30"/><path d="M10 {h-30}V{h-10}H30"/><path d="M{w-30} {h-10}H{w-10}V{h-30}"/></g>'
            f'<g style="--h:{h+20}px"><rect class="scan" width="{w}" height="60" fill="#22d3ee" opacity=".045"/></g>'
            f'<rect x="1" y="1" width="{w-2}" height="{h-2}" rx="11" fill="none" stroke="#22d3ee" stroke-opacity=".3"/>')

def empty_svg(msg):
    w, h = 1000, 150
    b = frame(w, h) + (f'<circle class="blink" cx="40" cy="62" r="5" fill="#ef4444"/>'
        f'<text class="mono" x="60" y="68" font-size="20" fill="#f8fafc" letter-spacing="3">SIN SINCRONIZAR</text>'
        f'<text class="mono" x="40" y="104" font-size="15" fill="#a5f3fc">{E(msg)}</text>') + deco(w, h)
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">{HEAD}{STYLE}{b}</svg>'

def render(u, n_cuentas=1):
    cc = u["contributionsCollection"]; cal = cc["contributionCalendar"]
    days = [x for w in cal["weeks"] for x in w["contributionDays"]]
    cur, best = streaks(days)
    repos = u["repositories"]["nodes"]; stars = sum(r["stargazerCount"] for r in repos)
    langs = {}
    for r in repos:
        for e in r["languages"]["edges"]:
            n = e["node"]; langs.setdefault(n["name"], [0, n["color"] or "#22d3ee"])[0] += e["size"]
    tot = sum(v[0] for v in langs.values()) or 1
    top = sorted(langs.items(), key=lambda kv: -kv[1][0])[:6]
    st = u.get("_stats") or {}
    has = st.get("repos_ok", 0) > 0
    dy = 104 if has else 0
    fmt = lambda n: f"{n:,}".replace(",", ".")
    w = 1000; h = 400 + dy
    b = frame(w, h)
    tiles = [("CONTRIBUCIONES", cal["totalContributions"]), ("RACHA ACTUAL", f"{cur} d"), ("MEJOR RACHA", f"{best} d"), ("REPOSITORIOS", u["repositories"]["totalCount"])]
    for i, (k, v) in enumerate(tiles):
        x = 30 + i * 238
        b += (f'<rect x="{x}" y="28" width="220" height="84" rx="8" fill="#22d3ee" fill-opacity=".06" stroke="#22d3ee" stroke-opacity=".4"/>'
              f'<text class="mono" x="{x+16}" y="55" font-size="13" letter-spacing="2" fill="#a5f3fc">{k}</text>'
              f'<text class="mono" x="{x+16}" y="98" font-size="38" fill="#f8fafc" filter="url(#glow)">{E(str(v))}</text>')
    if has:
        t2 = [("COMMITS TOTALES", fmt(st["commits"]), "#f8fafc"), ("LÍNEAS AÑADIDAS", "+" + fmt(st["add"]), "#4ade80"), ("LÍNEAS ELIMINADAS", "-" + fmt(st["del"]), "#f87171")]
        for i, (k, v, col) in enumerate(t2):
            x = 30 + i * 318
            b += (f'<rect x="{x}" y="126" width="300" height="84" rx="8" fill="#22d3ee" fill-opacity=".06" stroke="#22d3ee" stroke-opacity=".4"/>'
                  f'<text class="mono" x="{x+16}" y="153" font-size="13" letter-spacing="2" fill="#a5f3fc">{k}</text>'
                  f'<text class="mono" x="{x+16}" y="196" font-size="36" fill="{col}" filter="url(#glow)">{v}</text>')
    # mapa de calor
    b += f'<text class="mono" x="30" y="{146+dy}" font-size="13" letter-spacing="3" fill="#a5f3fc">// ACTIVIDAD · INCLUYE REPOS PRIVADOS{' · '+str(n_cuentas)+' CUENTAS' if n_cuentas>1 else ''}</text>'
    mx = max((x["contributionCount"] for x in days), default=1) or 1
    cell, gap = 14, 3; x0, y0 = 30, 160 + dy
    cols = cal["weeks"][-52:]
    for wi, wk in enumerate(cols):
        for di, d in enumerate(wk["contributionDays"]):
            c = d["contributionCount"]; lvl = 0 if c == 0 else min(4, 1 + int(3 * (c - 1) / max(1, mx - 1)))
            fill = ["#0f2a3a", "#0e6a80", "#1596b0", "#22d3ee", "#a5f3fc"][lvl]
            b += f'<rect class="cell" x="{x0+wi*(cell+gap)}" y="{y0+di*(cell+gap)}" width="{cell}" height="{cell}" rx="3" fill="{fill}" style="animation-delay:{wi*0.03:.2f}s"/>'
    # lenguajes
    ly = 300 + dy
    b += f'<text class="mono" x="30" y="{ly}" font-size="13" letter-spacing="3" fill="#a5f3fc">// LENGUAJES MÁS USADOS</text>'
    bx, bw = 30, 940; cx = bx
    for n, (sz, col) in top:
        seg = bw * sz / tot
        b += f'<rect class="grow" x="{cx:.1f}" y="{ly+14}" width="{max(seg-2,1):.1f}" height="16" rx="3" fill="{E(col)}"/>'; cx += seg
    lx = 30
    for n, (sz, col) in top:
        label = f"{n} {100*sz/tot:.0f}%"
        b += (f'<circle cx="{lx+6}" cy="{ly+56}" r="6" fill="{E(col)}"/>'
              f'<text class="mono" x="{lx+18}" y="{ly+61}" font-size="14" fill="#f1f5f9">{E(label)}</text>'); lx += 18 + len(label) * 8.6 + 22
    foot = f'{(fmt(st["commits"]) if has else cc["totalCommitContributions"])} commits · {cc["totalPullRequestContributions"]} PRs · {cc["totalIssueContributions"]} issues · {stars} estrellas · actualizado {dt.date.today().isoformat()}'
    b += f'<text class="mono" x="30" y="{h-18}" font-size="13" fill="#67e8f9">{E(foot)}</text>' + deco(w, h)
    diag = json.dumps(st.get('diag', []))
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><!-- diag: {diag} -->{HEAD}{STYLE}{b}</svg>'

def main():
    # Cuenta 1 (personal): GH_TOKEN / GH_USER.  Cuenta 2 (empresa, opcional): GH_TOKEN_2 / GH_USER_2.
    accounts = [(USER, os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"))]
    if os.environ.get("GH_TOKEN_2") and os.environ.get("GH_USER_2"):
        accounts.append((os.environ["GH_USER_2"], os.environ["GH_TOKEN_2"]))
    try:
        if DEMO: data = merge([demo_data(), demo_data()]) if "--demo2" in sys.argv else demo_data()
        elif not accounts[0][1]: raise RuntimeError("falta el token GH_TOKEN")
        else: data = merge([fetch(t, l) for l, t in accounts])
        svg = render(data, len(accounts) if not DEMO else (2 if "--demo2" in sys.argv else 1))
    except Exception as e:
        print("ERROR:", e, file=sys.stderr)
        if os.path.exists(OUT) and not DEMO: sys.exit(1)   # conserva el ultimo panel bueno
        svg = empty_svg("Esperando la primera sincronización (configura el secreto STATS_TOKEN).")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w", encoding="utf-8").write(svg)
    print("escrito", os.path.normpath(OUT))
main()
