#!/usr/bin/env python3
"""Gera tv.json para o app 1001 (Roku): guia de todos os canais e agenda de esportes ao vivo.

Fontes (públicas, sem login):
  - Programação da Claro (programacao.claro.com.br): um pedido traz a grade de todos os canais.
  - ESPN (site.api.espn.com): só para dar o nome do campeonato aos jogos de futebol.

Saída (tv.json):
  {
    "v": 1, "gerado": <epoch>, "base": <epoch>,
    "canais": [ { "n": "SporTV 2", "g": [[min, "título"], ...] }, ... ],   # min = minutos desde "base"
    "chaves": { "sportv 2": 0, "sportv2": 0, ... },                        # nome normalizado -> índice em canais
    "eventos": [ { "i": epoch, "f": epoch, "t": "Benfica x Braga", "c": "Liga Portugal", "ch": [3, 7] }, ... ]
  }

Os nomes são normalizados do mesmo jeito que Live_Norm (components/lib/Live.brs) do app,
para a TV achar o canal do addon pelo nome.

Só usa a biblioteca padrão do Python (3.9+).
"""
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))  # o Brasil não tem mais horário de verão
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Safari/537.36"
CLARO = "https://programacao.claro.com.br/gatekeeper"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/all/scoreboard?lang=pt&region=br&dates="

GUIA_ANTES_H = 2      # guia: desde 2 h atrás...
GUIA_DEPOIS_H = 36    # ...até 36 h à frente (a TV baixa de novo a cada poucas horas)
AGENDA_DIAS = 3       # agenda de esportes: hoje e os próximos 3 dias

# Nomes que os addons costumam usar para o mesmo canal (chave normalizada -> apelidos).
APELIDOS = {
    "globo": ["tv globo", "rede globo", "globo sp", "globo rj", "globo mg", "globo rs", "globo df",
              "globo brasilia", "globo nordeste", "globo minas", "globo sao paulo", "globo rio"],
    "record": ["record tv", "recordtv", "record sp", "record rj", "rede record"],
    "rede tv": ["redetv", "rede tv sp"],
    "sbt": ["sbt sp", "sbt rj", "tv sbt"],
    "band": ["band sp", "band rj", "tv band", "rede bandeirantes", "bandeirantes"],
    "cultura": ["tv cultura"],
    "gazeta": ["tv gazeta"],
    "premiere clubes": ["premiere", "premiere 1", "premiere fc"],
    "sportv": ["sportv 1", "sport tv", "sport tv 1"],
    "sportv 2": ["sport tv 2"],
    "sportv 3": ["sport tv 3"],
    "espn": ["espn 1", "espn brasil"],
    "band sports": ["bandsports"],
    "the history channel": ["history", "history channel"],
    "history": ["history channel", "the history channel"],
    "history 2": ["h2"],
    "discovery": ["discovery channel"],
    "discovery channel": ["discovery"],
    "national geographic": ["nat geo", "natgeo", "national geographic channel"],
    "universal tv": ["universal", "universal channel"],
    "star channel": ["star"],
    "warner channel": ["warner", "warner tv"],
    "hbo +": ["hbo plus"],
    "hbo 2": ["hbo2"],
    "a e": ["ae", "aande"],
    "id": ["investigation discovery", "id investigation discovery"],
    "e": ["e entertainment", "e entertainment television"],
    "tnt series": ["tnt serie"],
    "dw tv": ["dw", "deutsche welle"],
    "globonews": ["globo news"],
    "tv brasil": ["tvbrasil"],
    "off": ["canal off"],
    "tv aparecida": ["aparecida"],
    "conmebol tv 4": ["conmebol tv"],
}

# Campeonato pelo "slug" da temporada da ESPN (ex.: "2026-27-portuguese-primeira-liga").
LIGAS = [
    ("english-premier-league", "Premier League"), ("english-championship", "Championship"),
    ("english-fa-cup", "Copa da Inglaterra"), ("english-carabao-cup", "Copa da Liga Inglesa"),
    ("english-league-cup", "Copa da Liga Inglesa"),
    ("laliga", "La Liga"), ("spanish-copa-del-rey", "Copa do Rei"),
    ("italian-serie-a", "Série A Italiana"), ("italian-coppa-italia", "Copa da Itália"),
    ("german-bundesliga", "Bundesliga"), ("german-2-bundesliga", "Bundesliga 2"),
    ("german-dfb-pokal", "Copa da Alemanha"),
    ("french-ligue-1", "Ligue 1"), ("portuguese-primeira-liga", "Liga Portugal"),
    ("dutch-eredivisie", "Campeonato Holandês"), ("turkish-super-lig", "Campeonato Turco"),
    ("saudi-pro-league", "Campeonato Saudita"), ("argentine", "Campeonato Argentino"),
    ("uefa-champions-league", "Champions League"), ("uefa-europa-league", "Liga Europa"),
    ("uefa-europa-conference-league", "Conference League"), ("uefa-conference-league", "Conference League"),
    ("conmebol-libertadores", "Libertadores"), ("conmebol-sudamericana", "Sul-Americana"),
    ("brazilian-serie-a", "Brasileirão"), ("brazilian-serie-b", "Brasileirão Série B"),
    ("copa-do-brasil", "Copa do Brasil"), ("fifa-club-world-cup", "Mundial de Clubes"),
    ("fifa-world-cup", "Copa do Mundo"), ("mls", "MLS"),
]

# Grafia certa quando a Claro escreve diferente ("Espn 4", "PREMIERE 3")
NOMES = {"espn 4": "ESPN 4", "premiere 3": "Premiere 3", "hbo pop": "HBO Pop", "hbo mundi": "HBO Mundi",
         "cartoonito": "Cartoonito", "baby tv": "Baby TV", "tnt novelas": "TNT Novelas", "tnt series": "TNT Séries",
         "discovery world": "Discovery World", "tv aparecida": "TV Aparecida", "dw tv": "DW", "playboy": "Playboy TV",
         "the history channel": "History Channel", "history": "History"}

# Títulos curtos que são só a vinheta da transmissão, não um evento
VINHETAS = {"nfl", "nba", "nhl", "mlb", "g4", "espn league"}

GENERICAS = {"fc", "cf", "sc", "ac", "afc", "club", "clube", "de", "da", "do", "del", "the", "city", "united",
             "real", "sporting", "athletic", "atletico", "esporte", "ec", "cd", "ud", "rc", "sv", "x", "vs"}


# ------------------------------------------------------------------ normalização (igual ao app)
ACENTOS = str.maketrans({"á": "a", "à": "a", "â": "a", "ã": "a", "é": "e", "ê": "e", "í": "i",
                         "ó": "o", "ô": "o", "õ": "o", "ú": "u", "ç": "c"})
TIRAR = {"hd", "fhd", "sd", "uhd", "4k", "h265", "hevc", "canal", "ao", "vivo", "live"}


def live_norm(titulo):
    """Cópia de Live_Norm: 'Premiere HD 2' e 'PREMIERE 2 (HD)' viram 'premiere 2'."""
    t = titulo.strip().lower()
    t = re.sub(r"\[[^\]]*\]|\([^\)]*\)", " ", t)
    t = t.translate(ACENTOS)
    t = re.sub(r"[^a-z0-9+ ]", " ", t)
    out = " ".join(w for w in t.split(" ") if w and w not in TIRAR)
    return out or titulo.strip().lower()


def palavras(s):
    return {w for w in live_norm(s).split() if len(w) > 2 and w not in GENERICAS}


# ------------------------------------------------------------------ rede
def baixar(url, tentativas=3):
    for n in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"  falhou ({n + 1}/{tentativas}): {url[:80]}... {e}", file=sys.stderr)
            time.sleep(5 * (n + 1))
    return None


def claro_hora(s):
    """A Claro escreve a hora de Brasília com um 'Z' no fim ('2026-12-14T17:10Z')."""
    return datetime.strptime(s.rstrip("Z"), "%Y-%m-%dT%H:%M").replace(tzinfo=BRT)


def fmt_claro(dt):
    return dt.astimezone(BRT).strftime("%Y-%m-%dT%H:%M:00Z")


# ------------------------------------------------------------------ Claro
def claro_canais():
    d = baixar(f"{CLARO}/canal/select?q=id_cidade:1&rows=1000&wt=json&sort=cn_canal+asc"
               f"&fl=id_canal,nome,cn_canal&fq=nome:*")
    if not d:
        return None
    return d["response"]["docs"]


def claro_grade(ini, fim):
    d = baixar(f"{CLARO}/exibicao/select?q=id_cidade:1&wt=json&rows=200000&start=0"
               f"&sort=id_canal+asc,dh_inicio+asc&fl=dh_fim,dh_inicio,titulo,id_canal,genero"
               f"&fq=dh_inicio:[{fmt_claro(ini)}+TO+{fmt_claro(fim)}]")
    if not d:
        return None
    return d["response"]["docs"]


# ------------------------------------------------------------------ ESPN
def espn_jogos(datas):
    jogos = []
    for d in datas:
        r = baixar(ESPN + d)
        if not r:
            continue
        for e in r.get("events", []):
            slug = (e.get("season") or {}).get("slug", "")
            liga = next((nome for chave, nome in LIGAS if chave in slug), "")
            if not liga:
                continue
            try:
                ini = datetime.strptime(e["date"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
                times = [c["team"] for c in e["competitions"][0]["competitors"]]
            except (KeyError, IndexError, ValueError):
                continue
            nomes = [palavras(t.get("displayName", "") + " " + t.get("shortDisplayName", "")) for t in times]
            jogos.append({"ini": ini, "liga": liga, "times": nomes})
    return jogos


def achar_liga(titulo, ini, jogos):
    lados = re.split(r"\s+x\s+", titulo, flags=re.I)
    if len(lados) != 2:
        return ""
    a, b = palavras(lados[0]), palavras(lados[1])
    for j in jogos:
        if abs((j["ini"] - ini).total_seconds()) > 50 * 60:
            continue
        t1, t2 = j["times"]
        if (a & t1 or a & t2) and (b & t1 or b & t2):
            return j["liga"]
    for j in jogos:  # um lado só, mas com horário bem perto
        if abs((j["ini"] - ini).total_seconds()) <= 20 * 60:
            t1, t2 = j["times"]
            if a & t1 or a & t2 or b & t1 or b & t2:
                return j["liga"]
    return ""


# ------------------------------------------------------------------ montagem
def limpar_titulo(t):
    t = re.sub(r"\s*[-–]\s*ao vivo\s*$", "", t.strip(), flags=re.I)
    t = re.sub(r"^ao vivo\s*[-–:]\s*", "", t, flags=re.I)
    return t.strip()


def main():
    saida = sys.argv[1] if len(sys.argv) > 1 else "tv.json"
    agora = datetime.now(timezone.utc)
    hoje = agora.astimezone(BRT).replace(hour=0, minute=0, second=0, microsecond=0)

    canais = claro_canais()
    if not canais:
        sys.exit("sem lista de canais da Claro")
    ini_busca = agora - timedelta(hours=8)          # programa longo que começou antes ainda aparece
    fim_busca = hoje + timedelta(days=AGENDA_DIAS + 1)
    grade = claro_grade(ini_busca, fim_busca)
    if not grade:
        sys.exit("sem grade da Claro")
    print(f"Claro: {len(canais)} canais, {len(grade)} programas", file=sys.stderr)

    # Programas por canal da Claro
    por_id = {}
    for p in grade:
        try:
            p["_ini"] = claro_hora(p["dh_inicio"])
            p["_fim"] = claro_hora(p["dh_fim"])
        except (KeyError, ValueError):
            continue
        por_id.setdefault(p["id_canal"], []).append(p)
    # Blocos seguidos do mesmo programa (o surfe vem dividido de hora em hora) viram um só
    for cid, progs in por_id.items():
        progs.sort(key=lambda p: p["_ini"])
        juntos = []
        for p in progs:
            q = juntos[-1] if juntos else None
            if q and (q.get("titulo") or "") == (p.get("titulo") or "") \
                    and abs((p["_ini"] - q["_fim"]).total_seconds()) <= 5 * 60:
                q["_fim"] = max(q["_fim"], p["_fim"])
                continue
            juntos.append(p)
        por_id[cid] = juntos

    # Um canal por nome normalizado (SD e HD viram um só; fica o que tem mais programas)
    escolhido = {}
    for c in canais:
        nome = re.sub(r"\s+", " ", c.get("nome", "").replace("³", "")).strip()
        progs = por_id.get(c["id_canal"], [])
        if not nome or not progs:
            continue
        k = live_norm(nome)
        if k not in escolhido or len(progs) > len(escolhido[k]["progs"]):
            nome_bonito = re.sub(r"\s+", " ", re.sub(r"\bHD\b|\([^)]*\)", " ", nome, flags=re.I)).strip() or nome
            nome_bonito = NOMES.get(k, nome_bonito)
            escolhido[k] = {"nome": nome_bonito, "progs": progs, "num": int(c.get("cn_canal") or 9999)}

    base = int((agora - timedelta(hours=GUIA_ANTES_H)).timestamp()) // 60 * 60
    g_ini = agora - timedelta(hours=GUIA_ANTES_H)
    g_fim = agora + timedelta(hours=GUIA_DEPOIS_H)

    lista, chaves, idx_por_chave = [], {}, {}
    for k, c in sorted(escolhido.items(), key=lambda kv: kv[1]["num"]):
        progs = sorted(c["progs"], key=lambda p: p["_ini"])
        g = []
        for p in progs:
            if p["_fim"] <= g_ini or p["_ini"] >= g_fim:
                continue
            m = int((p["_ini"].timestamp() - base) // 60)
            titulo = (p.get("titulo") or "").strip()
            if g and g[-1][0] == m:
                continue
            g.append([m, titulo])
        if not g:
            continue
        # fim do último programa, para a barrinha do "Agora"
        ultimo = next((p for p in reversed(progs) if p["_ini"] < g_fim), None)
        fim_ult = int((ultimo["_fim"].timestamp() - base) // 60) if ultimo else g[-1][0] + 60
        i = len(lista)
        lista.append({"n": c["nome"], "g": g, "f": fim_ult})
        idx_por_chave[k] = i
        for nome in [k] + APELIDOS.get(k, []):
            nk = live_norm(nome)
            for kk in (nk, nk.replace(" ", "")):
                chaves.setdefault(kk, i)
    # o nome exato do canal sempre ganha de um apelido
    for k, i in idx_por_chave.items():
        chaves[k] = i
        chaves[k.replace(" ", "")] = i

    # ---------------- agenda de esportes: "Ao Vivo" em programas de esporte
    datas = [(hoje + timedelta(days=d)).strftime("%Y%m%d") for d in range(AGENDA_DIAS + 1)]
    jogos = espn_jogos(datas)
    print(f"ESPN: {len(jogos)} jogos de futebol", file=sys.stderr)

    a_ini = agora - timedelta(hours=4)
    a_fim = hoje + timedelta(days=AGENDA_DIAS + 1)
    eventos, vistos = [], set()
    for k, c in escolhido.items():
        if k not in idx_por_chave:
            continue
        for p in sorted(c["progs"], key=lambda p: p["_ini"]):
            titulo = p.get("titulo") or ""
            if (p.get("genero") or "") != "Esporte" or "ao vivo" not in titulo.lower():
                continue
            if titulo.strip().upper().startswith("VT"):
                continue
            if p["_fim"] <= a_ini or p["_ini"] >= a_fim:
                continue
            t = limpar_titulo(titulo)
            if live_norm(t) in VINHETAS:
                continue
            comp = ""
            mm = re.match(r"^([^:]{2,40}):\s+(.+)$", t)
            if mm and " x " not in mm.group(1).lower():
                comp, t = mm.group(1).strip(), mm.group(2).strip()
            if not comp:
                comp = achar_liga(t, p["_ini"], jogos)
            # a Claro às vezes marca a reprise do jogo com "Ao Vivo": vale só a primeira vez no canal
            rep = (k, live_norm(t))
            if rep in vistos and " x " in t.lower():  # um jogo só acontece uma vez
                continue
            vistos.add(rep)
            ev = {"i": int(p["_ini"].timestamp()), "f": int(p["_fim"].timestamp()),
                  "t": t, "c": comp, "ch": [idx_por_chave[k]]}
            # mesmo jogo em outro canal (Globo e SporTV, por exemplo): junta
            chave_t = live_norm(t)
            for e in eventos:
                if live_norm(e["t"]) == chave_t and abs(e["i"] - ev["i"]) <= 30 * 60:
                    if ev["ch"][0] not in e["ch"]:
                        e["ch"].append(ev["ch"][0])
                    e["i"] = min(e["i"], ev["i"])
                    e["f"] = max(e["f"], ev["f"])
                    break
            else:
                eventos.append(ev)
    for e in eventos:
        e["ch"].sort()
    eventos.sort(key=lambda e: (e["i"], e["t"]))
    print(f"Agenda: {len(eventos)} eventos ao vivo", file=sys.stderr)

    out = {"v": 1, "gerado": int(agora.timestamp()), "base": base,
           "canais": lista, "chaves": chaves, "eventos": eventos}
    with open(saida, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{saida}: {len(lista)} canais, {len(eventos)} eventos", file=sys.stderr)


if __name__ == "__main__":
    main()
