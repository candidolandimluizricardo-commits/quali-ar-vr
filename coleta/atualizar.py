"""Atualiza os dados do painel com o que o INEA (SIGQAr) publicou.

Busca, para as estações fixas de Volta Redonda, as médias horárias das estações automáticas
e os resultados de 24 h das semiautomáticas, refaz os valores diários e grava em site/dados/.

Uso:
  python coleta/atualizar.py                 # últimos 30 dias (automáticas) e 90 dias (semiautomáticas) até ontem
  python coleta/atualizar.py --dias 60       # outra janela
  python coleta/atualizar.py --desde 2024-01-01   # refaz tudo a partir dessa data

Só usa a biblioteca padrão do Python. Se o INEA não responder, sai com erro e não altera nada.
"""
import argparse
import csv
import datetime as dt
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.request
from collections import defaultdict

BASE = 'https://qualidadedoar.inea.rj.gov.br/INEAPublico/AMSTabularData'
AUTO = '69,70,71,637'                      # Belmonte, Retiro, Santa Cecília, Victoria Braile
SEMI = '257,256,255,254,116,244,650,117,119,238,148,120,651,118,146'
MIN_HORAS = 18                              # dia válido: pelo menos 18 horas medidas
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADOS = os.path.join(RAIZ, 'site', 'dados')
BRT = dt.timezone(dt.timedelta(hours=-3))

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
opener.addheaders = [('User-Agent', 'Mozilla/5.0 (painel qualidade do ar Volta Redonda)'),
                     ('Accept-Language', 'pt-BR,pt;q=0.9')]


def get(url, tentativas=4):
    for i in range(tentativas):
        try:
            with opener.open(url, timeout=300) as r:
                return r.read().decode('utf-8')
        except Exception as e:  # noqa: BLE001 - network errors of every kind get a retry
            if i == tentativas - 1:
                raise
            print(f'  falhou ({e}); tentando de novo', flush=True)
            time.sleep(15 * (i + 1))


def params(keys, period):
    d = json.loads(get(f'{BASE}/GetUpdatedParameters?aStationKeys={keys}&aPeriodKey={period}'))
    out = {}
    for i in d['parameters']['Items']:
        if i['Group']['Name'] == 'Meteorologia' or i['Text'].startswith('VZ-'):
            continue
        code, rest = i['Text'].split(' - ', 1)
        unit = re.search(r'\[([^\]]+)\]\s*$', rest).group(1)
        out[i['Value']] = (code, unit)
    return out


def clean(name):
    name = name.replace('\xa0', ' ')
    name = re.sub(r'^(S - VR - |VR - |S - Manual - Volta Redonda - |S - Manual - Volta Redonda )', '', name).strip()
    return 'Victoria Braile' if name.startswith('Victoria') else name


def fetch(stype, sites, avg, pid, s, e):
    q = (f'aSites={sites}&aStationType={stype}&aParameters={pid}&aStartDate={s}&aEndDate={e}'
         f'&aShowRawData=false&anAvgPeriod={avg}&aDataSouce=1&aAvgType=1&Context_Bootstrap_Flag=true')
    view = get(f'{BASE}/GetGridView?aStationCompany=&aDateRangeOption=&{q}')
    names = re.findall(r'name["\']?\s*:\s*["\']([^"\']+)["\']', view)
    cols = []
    for n in names:
        if n in cols:
            break
        cols.append(n)
    groups = re.findall(r'startColumnName["\']?\s*:\s*["\'](param_\d+)["\']\s*,\s*["\']?numberOfColumns["\']?\s*:\s*(\d+)'
                        r'\s*,\s*["\']?titleText["\']?\s*:\s*["\']([^"\']+)["\']', view)
    pcols = [c for c in cols if c.startswith('param_')]
    station = {}
    for start, n, title in groups:
        i = cols.index(start)
        for c in cols[i:i + int(n)]:
            if c.startswith('param_'):
                station[c] = clean(title)
    data = json.loads(get(f'{BASE}/GridData?{q}&gridId=TabularTimeGrid&_search=false&rows=50000&page=1&sidx=Time&sord=asc'
                          f'&ssSearchField=__ANY_COLUMN&ssSearchOper=cn&ssSearchString='))
    rows = []
    for r in data.get('rows') or []:
        cell = r['cell']
        t = re.search(r"data-value='([^']*)'", cell[2]).group(1)
        for c in pcols:
            i = cols.index(c)
            m = re.search(r"data-value='([^']*)'", cell[i] or '')
            flag = cell[i + 1] if i + 1 < len(cell) else ''
            if m and flag == '' and c in station:
                rows.append((t, station[c], float(m.group(1).replace(',', '.'))))
    return rows


def diarios(code, unit, rows):
    """Hourly values -> one row per station and day (24 h mean, max 1 h with time, max 8 h moving mean)."""
    nd = 3 if unit.strip().lower() == 'ppm' else 2
    hours = defaultdict(dict)
    for t, st, v in rows:
        hours[st][t] = v
    out = []
    for st, hmap in hours.items():
        byday = defaultdict(list)
        for t, v in hmap.items():
            byday[t[:10]].append((t, v))
        for d, tv in byday.items():
            if len(tv) < MIN_HORAS:
                continue
            vals = [v for _, v in tv]
            tmax = max(tv, key=lambda x: x[1])[0][11:16]
            m8 = []
            for h in range(24):
                win = [hmap[k] for k in (f'{d}T{h - j:02d}:00:00' for j in range(8) if h - j >= 0) if k in hmap]
                if len(win) >= 6:
                    m8.append(sum(win) / len(win))
            out.append({'data': d, 'estacao': st, 'poluente': code, 'valor': f'{sum(vals) / len(vals):.{nd}f}',
                        'maximo': f'{max(vals):.{nd}f}', 'hora_max': tmax, 'max8h': f'{max(m8):.{nd}f}' if m8 else '',
                        'horas': str(len(vals))})
    return out


def ler(nome):
    p = os.path.join(DADOS, nome)
    if not os.path.exists(p):
        return [], None
    with open(p, encoding='utf-8', newline='') as f:
        r = csv.DictReader(f)
        return list(r), r.fieldnames


def gravar(nome, campos, linhas):
    p = os.path.join(DADOS, nome)
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=campos, lineterminator='\n')
        w.writeheader()
        w.writerows(linhas)
    os.replace(tmp, p)


def periodos(ini, fim):
    """Split into calendar years so each request stays small."""
    a = ini
    while a <= fim:
        b = min(fim, dt.date(a.year, 12, 31))
        yield a.isoformat(), b.isoformat()
        a = b + dt.timedelta(days=1)


def completar_ref(ate_ano):
    """The standards table is keyed by year: carry the latest stage forward (PI-2 runs to 2032)."""
    p = os.path.join(DADOS, 'ref.json')
    ref = json.load(open(p, encoding='utf-8'))
    mudou = False
    for r in ref:
        for k in ('padrao', 'padrao_anual'):
            tab = r.get(k)
            if not tab:
                continue
            for ano in range(2024, ate_ano + 1):
                a = str(ano)
                if a not in tab:
                    ant = max((x for x in tab if x < a), default=None)
                    if ant and ano <= 2032:
                        tab[a] = dict(tab[ant])
                        mudou = True
    if mudou:
        json.dump(ref, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if ate_ano >= 2033:
        print('AVISO: a partir de 2033 vale a etapa PI-3 da CONAMA 506/2024; atualize site/dados/ref.json.', flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dias', type=int, default=30)
    ap.add_argument('--desde')
    a = ap.parse_args()
    hoje = dt.datetime.now(BRT).date()
    ontem = hoje - dt.timedelta(days=1)
    ini_auto = dt.date.fromisoformat(a.desde) if a.desde else ontem - dt.timedelta(days=a.dias - 1)
    ini_semi = dt.date.fromisoformat(a.desde) if a.desde else ontem - dt.timedelta(days=max(a.dias, 90) - 1)
    print(f'Automáticas de {ini_auto} a {ontem}; semiautomáticas de {ini_semi} a {ontem}', flush=True)

    get(BASE)  # opens the session (cookie)
    pa, ps = params(AUTO, 1), params(SEMI, 5)
    if not pa:
        sys.exit('O INEA não devolveu a lista de parâmetros das estações automáticas.')

    novos_auto = []
    for pid, (code, unit) in sorted(pa.items(), key=lambda x: x[1][0]):
        rows = []
        for s, e in periodos(ini_auto, ontem):
            rows += fetch(1, AUTO, 1, pid, s, e)
        dias = diarios(code, unit, rows)
        print(f'  {code}: {len(rows)} horas, {len(dias)} dias válidos', flush=True)
        novos_auto += dias

    novos_semi = []
    for pid, (code, unit) in sorted(ps.items(), key=lambda x: x[1][0]):
        n = 0
        for s, e in periodos(ini_semi, ontem):
            for t, st, v in fetch(2, SEMI, 5, pid, s, e):
                novos_semi.append({'data': t[:10], 'estacao': st, 'poluente': code, 'valor': f'{v:.2f}'})
                n += 1
        print(f'  {code} (semi): {n} resultados', flush=True)

    if not novos_auto:
        sys.exit('Nenhum dado novo das estações automáticas: nada foi alterado.')

    auto, campos_a = ler('auto.csv')
    semi, campos_s = ler('semi.csv')
    campos_a = campos_a or ['data', 'estacao', 'poluente', 'valor', 'maximo', 'hora_max', 'max8h', 'horas']
    campos_s = campos_s or ['data', 'estacao', 'poluente', 'valor']
    # replace the refreshed window, keep everything older; a pollutant that came back empty keeps its old rows
    ca, cs = {r['poluente'] for r in novos_auto}, {r['poluente'] for r in novos_semi}
    auto = [r for r in auto if r['data'] < ini_auto.isoformat() or r['poluente'] not in ca] + novos_auto
    semi = [r for r in semi if r['data'] < ini_semi.isoformat() or r['poluente'] not in cs] + novos_semi
    auto.sort(key=lambda r: (r['poluente'], r['estacao'], r['data']))
    semi.sort(key=lambda r: (r['data'], r['estacao'], r['poluente']))
    gravar('auto.csv', campos_a, auto)
    gravar('semi.csv', campos_s, semi)

    ultima = max(r['data'] for r in auto)
    completar_ref(int(ultima[:4]))
    with open(os.path.join(DADOS, 'atualizado.json'), 'w', encoding='utf-8') as f:
        json.dump({'ultima_data': ultima, 'atualizado_em': dt.datetime.now(BRT).isoformat(timespec='seconds')}, f)
        f.write('\n')
    print(f'Pronto: {len(auto)} linhas automáticas, {len(semi)} semiautomáticas; último dia {ultima}.')


if __name__ == '__main__':
    main()
