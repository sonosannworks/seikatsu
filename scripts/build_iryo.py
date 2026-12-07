"""医療機関検索 (iryo-search.html) のデータを作るスクリプト。

使い方は scripts/README.md を参照。Python 3.8 以上の標準機能だけで動きます。

  python scripts/build_iryo.py --mhlw <医療情報ネットのCSVフォルダ> --kyushu <九州厚生局の宮崎県ZIP>

出力:
  data/iryo.json                 … ページで使うデータ
  iryo-search.html               … /*IRYO_DATA_START*/ 〜 /*IRYO_DATA_END*/ の間を書き換え
  scripts/iryo_tel_unmatched.txt … 電話番号を突き合わせできなかった施設の一覧
"""
import argparse
import csv
import difflib
import glob
import json
import os
import re
import sys
import unicodedata
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PREF = '45'  # 宮崎県
CITIES = {'205': '小林市', '209': 'えびの市', '361': '高原町'}
KINDS = [  # (CSVの番号, 種類, 九州厚生局のファイル)
    ('01', '病院', 'ika'),
    ('02', '診療所', 'ika'),
    ('03', '歯科診療所', 'shika'),
]
DAYS = ['月', '火', '水', '木', '金', '土', '日', '祝']
OVERRIDE_CSV = os.path.join(ROOT, 'scripts', 'iryo_tel_override.csv')
EXCLUDE_CSV = os.path.join(ROOT, 'scripts', 'iryo_exclude.csv')  # 検索結果に出さない施設

# ---------------------------------------------------------------- 共通


def nfkc(s):
    return unicodedata.normalize('NFKC', s or '').strip()


def read_csv(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        r = csv.reader(f)
        header = next(r)
        for row in r:
            yield dict(zip(header, row))


def find_one(folder, pattern):
    hits = sorted(glob.glob(os.path.join(folder, pattern)))
    if not hits:
        sys.exit(f'見つかりません: {os.path.join(folder, pattern)}')
    return hits[-1]


def hm(t):
    """'09:00' -> '9:00'"""
    t = (t or '').strip()
    return re.sub(r'^0(\d):', r'\1:', t)


# ---------------------------------------------------------------- 診療時間


def day_bands(rows, kind):
    """1つの診療科の行(時間帯1〜3)から、曜日ごとの時間帯リストを作る。kind='診療' or '外来受付'"""
    start = '診療開始時間' if kind == '診療' else '外来受付開始時間'
    end = '診療終了時間' if kind == '診療' else '外来受付終了時間'
    out = {d: [] for d in DAYS}
    for row in sorted(rows, key=lambda r: r.get('診療時間帯', '')):
        for d in DAYS:
            s, e = hm(row.get(f'{d}_{start}')), hm(row.get(f'{d}_{end}'))
            if s and e:
                band = f'{s}-{e}'
                if band not in out[d]:
                    out[d].append(band)
    return out


def compress(bands):
    """{'月':['9:00-12:30','14:00-18:00'], ...} -> [['月火水金', '9:00-12:30／14:00-18:00'], ...]"""
    groups = []
    for d in DAYS:
        if not bands[d]:
            continue
        txt = '／'.join(bands[d])
        for g in groups:
            if g[1] == txt:
                g[0] += d
                break
        else:
            groups.append([d, txt])
    return groups


# ---------------------------------------------------------------- 休診日


def fmt_days(ds):
    """['月','火','水','木'] -> '月〜木'、['月','水'] -> '月・水'"""
    idx = sorted(DAYS.index(d) for d in ds)
    runs = []
    for n in idx:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    out = []
    for a, b in runs:
        if b - a >= 2:
            out.append(DAYS[a] + '〜' + DAYS[b])
        else:
            out.extend(DAYS[a:b + 1])
    return '・'.join(out)


def closed_days(f):
    weekly = []
    for d in DAYS[:7]:
        if f.get(f'毎週決まった曜日に休診（{d}）') == '0':
            weekly.append(d)
    nth = {}
    for d in DAYS[:7]:
        if d in weekly:
            continue
        weeks = [str(w) for w in range(1, 6)
                 if f.get(f'決まった週に休診（定期週）第{w}週（{d}）') == '0']
        if weeks and len(weeks) < 5:
            nth[d] = weeks
    parts = []
    # 7曜日すべて休診 = 不定期の開設（例: へき地診療所）。毎週の休診としては出さない
    if weekly and len(weekly) < 7:
        parts.append('毎週' + fmt_days(weekly) + '曜')
    # 同じ週の組み合わせは曜日をまとめる（第1・5週の月・火… → 第1・5週の月・火曜）
    by_weeks = {}
    for d, ws in nth.items():
        by_weeks.setdefault('・'.join(ws), []).append(d)
    for ws, ds in by_weeks.items():
        if len(ds) == 1:
            parts.append('第' + ws + ds[0] + '曜')
        else:
            parts.append('第' + ws + '週の' + fmt_days(ds) + '曜')
    if f.get('祝日に休診') == '0':
        parts.append('祝日')
    other = f.get('その他の休診日（GW、お盆等）') or f.get('その他の休診日（gw、お盆等）') or ''
    other = nfkc(other.replace('（改行）', '\n'))
    other = '\n'.join(re.sub(r'[ \t]+', ' ', line).strip() for line in other.split('\n')).strip()
    return '、'.join(parts), other


# ---------------------------------------------------------------- 九州厚生局の一覧（電話番号）


def xlsx_rows(data):
    z = zipfile.ZipFile(data)
    ss = []
    if 'xl/sharedStrings.xml' in z.namelist():
        for si in re.findall(r'<si>(.*?)</si>', z.read('xl/sharedStrings.xml').decode('utf-8'), re.S):
            ss.append(''.join(re.findall(r'<t[^>]*>(.*?)</t>', si, re.S)))
    for name in sorted(n for n in z.namelist() if n.startswith('xl/worksheets/sheet')):
        xml = z.read(name).decode('utf-8')
        for r in re.findall(r'<row[^>]*>(.*?)</row>', xml, re.S):
            cells = {}
            for ref, attrs, body in re.findall(r'<c r="([A-Z]+)\d+"([^>]*?)(?:/>|>(.*?)</c>)', r, re.S):
                body = body or ''
                v = re.search(r'<v>(.*?)</v>', body)
                t = re.search(r'<t[^>]*>(.*?)</t>', body, re.S)
                if 't="s"' in attrs and v:
                    val = ss[int(v.group(1))]
                elif t:
                    val = t.group(1)
                elif v:
                    val = v.group(1)
                else:
                    val = ''
                cells[ref] = unescape_xml(val)
            yield cells


def unescape_xml(s):
    return s.replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"').replace('&apos;', "'").replace('&amp;', '&')


def load_kyushu(path):
    """{'ika': [...], 'shika': [...]} 各要素 {name, addr, tel, status}"""
    files = {}
    if os.path.isdir(path):
        for p in glob.glob(os.path.join(path, '*.xlsx')):
            files[os.path.basename(p)] = open(p, 'rb').read()
    else:
        z = zipfile.ZipFile(path)
        for n in z.namelist():
            if n.lower().endswith('.xlsx'):
                files[n] = z.read(n)
    out = {'ika': [], 'shika': []}
    asof = ''
    import io
    for fname, data in files.items():
        key = 'shika' if '_shika' in fname else 'ika' if '_ika' in fname else None
        if not key:
            continue
        cur = None
        for c in xlsx_rows(io.BytesIO(data)):
            a = c.get('A', '')
            m = re.search(r'令和\s*(\d+)年\s*(\d+)月\s*(\d+)日現在', a)
            if m and not asof:
                asof = f'令和{m.group(1)}年{m.group(2)}月{m.group(3)}日現在'
            if re.fullmatch(r'\d+', a.strip()) and c.get('C'):
                cur = {'name': c.get('C', ''), 'addr': c.get('D', ''), 'tel': nfkc(c.get('E', '')), 'status': ''}
                out[key].append(cur)
            elif cur is not None and c.get('J') in ('現存', '休止'):
                cur['status'] = c['J']
    return out, asof


# ---------------------------------------------------------------- 名前・住所の突き合わせ

NAME_DROP = re.compile(
    r'(医療法人社団|医療法人財団|社会医療法人|医療法人|社会福祉法人|一般社団法人|公益社団法人|独立行政法人|'
    r'地方独立行政法人|国家公務員共済組合連合会|特定医療法人|宗教法人)')


def name_key(s):
    s = nfkc(s).replace(' ', '').replace('　', '')
    s = NAME_DROP.sub('', s)
    # 「〇〇会」で始まる法人名を除く（例: 浩然会内村病院 -> 内村病院）
    s2 = re.sub(r'^[^病医院科診療所クリニック]{1,8}?会', '', s)
    return s2 if len(s2) >= 3 else s


def addr_key(s):
    s = nfkc(s)
    s = re.sub(r'〒?\d{3}[-－‐]\d{4}', '', s)
    s = s.replace(' ', '').replace('宮崎県', '').replace('西諸県郡', '').replace('大字', '')
    for city in CITIES.values():
        if city in s:
            s = s[s.index(city):]
    s = re.sub(r'(番地|番|丁目)', '-', s)
    s = s.replace('号', '').replace('の', '-')
    s = re.sub(r'[-ー−‐－]+', '-', s).strip('-')
    return s


def match_tel(fac, candidates):
    """戻り値: (電話, 一致した名前, 方法) または None"""
    nk, ak = name_key(fac['n_full']), addr_key(fac['a'])
    nk2 = name_key(fac['n'])
    best = None
    for c in candidates:
        if fac['city'] not in nfkc(c['addr']):
            continue
        cn, ca = name_key(c['name']), addr_key(c['addr'])
        name_ok = cn in (nk, nk2) or (len(cn) >= 3 and (cn in nk or nk in cn or cn in nk2 or nk2 in cn))
        addr_ok = ca == ak or (len(ak) >= 6 and (ca.startswith(ak) or ak.startswith(ca)))
        ratio = max(difflib.SequenceMatcher(None, cn, nk).ratio(), difflib.SequenceMatcher(None, cn, nk2).ratio())
        if name_ok and addr_ok:
            score, how = 3, '名前と住所'
        elif name_ok:
            score, how = 2, '名前'
        elif addr_ok and ratio >= 0.5:
            score, how = 1, '住所と名前の一部'
        else:
            continue
        if c.get('status') == '休止':
            score -= 0.5
        if best is None or score > best[0]:
            best = (score, c, how)
    if best:
        return best[1]['tel'], best[1]['name'], best[2]
    return None


CORP_PREFIX = re.compile(
    r'^(?:医療法人社団|医療法人財団|社会医療法人|特定医療法人|医療法人)\s*[^\s]*?会\s*(?=\S)')


def display_name(s):
    """カードに大きく出す名前。「医療法人〇〇会 内村病院」→「内村病院」（法人名は n_full で別に表示）"""
    s = re.sub(r'\s+', ' ', s).strip()
    m = CORP_PREFIX.match(s)
    if m and len(s[m.end():]) >= 3:
        return s[m.end():].strip()
    if re.match(r'^(?:医療法人|医療法人社団)\s', s):
        rest = re.sub(r'^(?:医療法人|医療法人社団)\s+', '', s)
        if len(rest) >= 3:
            return rest
    return s


def load_exclude():
    out = {}
    if os.path.exists(EXCLUDE_CSV):
        for row in read_csv(EXCLUDE_CSV):
            if row.get('ID'):
                out[row['ID'].strip()] = row.get('名前', '')
    return out


def load_override():
    out = {}
    if os.path.exists(OVERRIDE_CSV):
        for row in read_csv(OVERRIDE_CSV):
            if row.get('ID') and row.get('電話'):
                out[row['ID'].strip()] = row['電話'].strip()
    return out


# ---------------------------------------------------------------- メイン


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mhlw', required=True, help='医療情報ネットのCSVを置いたフォルダ（ZIPを展開したもの）')
    ap.add_argument('--kyushu', required=True, help='九州厚生局「コード内容別医療機関一覧表」宮崎県のZIP（またはxlsxを置いたフォルダ）')
    args = ap.parse_args()

    kyushu, kyushu_asof = load_kyushu(args.kyushu)
    if not kyushu['ika'] or not kyushu['shika']:
        sys.exit('九州厚生局の医科・歯科の一覧が読めませんでした')
    override = load_override()
    exclude = load_exclude()
    excluded = []

    items, asof_raw, unmatched, matched = [], '', [], []
    for no, kind, kkey in KINDS:
        fpath = find_one(args.mhlw, f'{no}-1_*facility_info_*.csv')
        spath = find_one(args.mhlw, f'{no}-2_*speciality_hours_*.csv')
        asof_raw = re.search(r'_(\d{8})\.csv$', fpath).group(1)
        facs = {}
        for f in read_csv(fpath):
            if f['都道府県コード'] != PREF or f['市区町村コード'] not in CITIES:
                continue
            facs[f['ID']] = f
        sched = {}
        for s in read_csv(spath):
            if s['ID'] in facs:
                sched.setdefault(s['ID'], {}).setdefault((s['診療科目コード'], s['診療科目名']), []).append(s)

        for fid, f in facs.items():
            if fid in exclude:
                excluded.append(f"{fid} {nfkc(f['正式名称'])}")
                continue
            full = nfkc(f['正式名称'])
            short = display_name(nfkc(f['略称']) or full)
            kana = []
            for kk in (nfkc(f['正式名称（フリガナ）']), nfkc(f['略称（フリガナ）'])):
                if kk and kk not in kana:
                    kana.append(kk)
            deps, groups = [], []
            for (code, dep), rows in sorted(sched.get(fid, {}).items()):
                dep = nfkc(dep)
                if dep not in deps:
                    deps.append(dep)
                sig = (compress(day_bands(rows, '診療')), compress(day_bands(rows, '外来受付')))
                if not sig[0] and not sig[1]:
                    continue
                for g in groups:
                    if g['sig'] == sig:
                        g['d'].append(dep)
                        break
                else:
                    groups.append({'sig': sig, 'd': [dep]})
            hours = []
            for g in groups:
                h = {'d': g['d'], 't': g['sig'][0]}
                if g['sig'][1] and g['sig'][1] != g['sig'][0]:
                    h['u'] = g['sig'][1]
                hours.append(h)
            if len(hours) == 1:
                hours[0]['d'] = []  # 全科共通
            closed, other = closed_days(f)
            item = {
                'id': fid,
                'kind': kind,
                'n': short,
                'n_full': full,
                'k': ' '.join(kana),
                'city': CITIES[f['市区町村コード']],
                'a': nfkc(f['所在地']),
                'lat': float(f['所在地座標（緯度）']) if f['所在地座標（緯度）'] else None,
                'lng': float(f['所在地座標（経度）']) if f['所在地座標（経度）'] else None,
                'url': nfkc(f['案内用ホームページアドレス']),
                'deps': deps,
                'hours': hours,
                'closed': closed,
                'closedNote': other,
            }
            if fid in override:
                item['tel'] = override[fid]
            else:
                m = match_tel(item, kyushu[kkey])
                if m:
                    item['tel'] = m[0]
                    matched.append((item, m))
                else:
                    unmatched.append(item)
            items.append(item)

    order = {'小林市': 0, 'えびの市': 1, '高原町': 2}
    kind_order = {'病院': 0, '診療所': 1, '歯科診療所': 2}
    items.sort(key=lambda i: (order[i['city']], kind_order[i['kind']], i['k']))
    for i in items:
        if i['n'] == i['n_full']:
            del i['n_full']
        for k in [k for k, v in i.items() if v in ('', None, [])]:
            del i[k]

    y, m, d = asof_raw[:4], int(asof_raw[4:6]), int(asof_raw[6:])
    data = {
        'source': '厚生労働省 医療情報ネット',
        'asOf': f'{y}年{m}月{d}日時点',
        'telSource': f'九州厚生局 コード内容別医療機関一覧表（{kyushu_asof}）',
        'items': items,
    }
    js = json.dumps(data, ensure_ascii=False, separators=(',', ':'))

    with open(os.path.join(ROOT, 'data', 'iryo.json'), 'w', encoding='utf-8') as fp:
        json.dump(data, fp, ensure_ascii=False, indent=1)
        fp.write('\n')

    html_path = os.path.join(ROOT, 'iryo-search.html')
    if os.path.exists(html_path):
        html = open(html_path, encoding='utf-8').read()
        new, n = re.subn(r'/\*IRYO_DATA_START\*/.*?/\*IRYO_DATA_END\*/',
                         lambda _: '/*IRYO_DATA_START*/' + js + '/*IRYO_DATA_END*/', html, flags=re.S)
        if n != 1:
            sys.exit('iryo-search.html に /*IRYO_DATA_START*/ 〜 /*IRYO_DATA_END*/ が見つかりません')
        with open(html_path, 'w', encoding='utf-8', newline='\n') as fp:
            fp.write(new)

    with open(os.path.join(ROOT, 'scripts', 'iryo_tel_unmatched.txt'), 'w', encoding='utf-8') as fp:
        fp.write(f'電話番号を突き合わせできなかった施設（{len(unmatched)}件）\n')
        fp.write('scripts/iryo_tel_override.csv に ID と電話を書くと、次回から反映されます。\n\n')
        for i in unmatched:
            fp.write(f"{i['id']}\t{i['city']}\t{i['kind']}\t{i.get('n_full', i['n'])}\t{i['a']}\n")
        fp.write(f'\n\n参考：自動で突き合わせた施設（{len(matched)}件）'
                 '… 医療情報ネットの名前 ／ 九州厚生局の名前 ／ 電話 ／ 一致した項目\n\n')
        for i, m in matched:
            fp.write(f"{i.get('n_full', i['n'])}\t{m[1]}\t{m[0]}\t{m[2]}\n")

    # 確認用の集計（コンソール）
    from collections import Counter
    print('除外（iryo_exclude.csv）:', len(excluded), excluded)
    missing = set(exclude) - {e.split(' ')[0] for e in excluded}
    if missing:
        print('※ 除外リストにあるが今回のデータに無いID（閉院などで消えた可能性）:', sorted(missing))
    print('件数:', dict(Counter((i['city'], i['kind']) for i in items)))
    print('電話あり:', sum(1 for i in items if 'tel' in i), '/', len(items), ' 突き合わせできず:', len(unmatched))
    print('診療科:', dict(Counter(d for i in items for d in i.get('deps', []))))


if __name__ == '__main__':
    main()
