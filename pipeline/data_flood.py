"""Flood insurance coverage and NFIP claim payouts by state from OpenFEMA. Writes data/flood_insurance.json.
Usage: python pipeline/data_flood.py"""
import json, statistics, time, urllib.parse, urllib.request
from collections import defaultdict
from datetime import date
from pathlib import Path

UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36', 'Accept': 'application/json'}
API = 'https://www.fema.gov/api/open'
NAMES = {'AL': 'Alabama', 'AK': 'Alaska', 'AZ': 'Arizona', 'AR': 'Arkansas', 'CA': 'California', 'CO': 'Colorado', 'CT': 'Connecticut', 'DE': 'Delaware',
         'DC': 'District of Columbia', 'FL': 'Florida', 'GA': 'Georgia', 'HI': 'Hawaii', 'ID': 'Idaho', 'IL': 'Illinois', 'IN': 'Indiana', 'IA': 'Iowa',
         'KS': 'Kansas', 'KY': 'Kentucky', 'LA': 'Louisiana', 'ME': 'Maine', 'MD': 'Maryland', 'MA': 'Massachusetts', 'MI': 'Michigan', 'MN': 'Minnesota',
         'MS': 'Mississippi', 'MO': 'Missouri', 'MT': 'Montana', 'NE': 'Nebraska', 'NV': 'Nevada', 'NH': 'New Hampshire', 'NJ': 'New Jersey',
         'NM': 'New Mexico', 'NY': 'New York', 'NC': 'North Carolina', 'ND': 'North Dakota', 'OH': 'Ohio', 'OK': 'Oklahoma', 'OR': 'Oregon',
         'PA': 'Pennsylvania', 'RI': 'Rhode Island', 'SC': 'South Carolina', 'SD': 'South Dakota', 'TN': 'Tennessee', 'TX': 'Texas', 'UT': 'Utah',
         'VT': 'Vermont', 'VA': 'Virginia', 'WA': 'Washington', 'WV': 'West Virginia', 'WI': 'Wisconsin', 'WY': 'Wyoming'}


def get(path, **q):
    url = f'{API}/{path}?' + urllib.parse.urlencode(q, safe='$,() ')
    for a in range(5):
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(url.replace(' ', '%20'), headers=UA), timeout=180).read())
        except Exception:
            time.sleep(10 * (a + 1))
    raise RuntimeError(url)


pen = defaultdict(lambda: [0, 0, 0, 0])
asof_pen = ''
skip = 0
while True:
    d = get('v1/NfipResidentialPenetrationRates', **{'$top': 10000, '$skip': skip})
    rows = d['NfipResidentialPenetrationRates']
    for r in rows:
        p = pen[r['state']]
        p[0] += r.get('resContractsInForce') or 0
        p[1] += r.get('totalResStructures') or 0
        p[2] += r.get('resContractsInForceSfha') or 0
        p[3] += r.get('totalResStructuresSfha') or 0
        asof_pen = asof_pen or (r.get('asOfDate') or '')[:10]
    if len(rows) < 10000:
        break
    skip += 10000

last = date.today().year - 1
first = last - 9
paid = defaultdict(list)
claims = defaultdict(int)
skip = 0
while True:
    d = get('v3/NfipClaims', **{'$select': 'id,state,amountPaidOnBuildingClaim,amountPaidOnContentsClaim', '$filter': f'yearOfLoss ge {first} and yearOfLoss le {last}',
                               '$orderby': 'id', '$top': 10000, '$skip': skip})
    rows = d['NfipClaims']
    for r in rows:
        st = r.get('state')
        if st not in NAMES:
            continue
        claims[st] += 1
        amt = (r.get('amountPaidOnBuildingClaim') or 0) + (r.get('amountPaidOnContentsClaim') or 0)
        if amt > 0:
            paid[st].append(amt)
    if len(rows) < 10000:
        break
    skip += 10000
    time.sleep(0.5)

by_name = {v.upper(): k for k, v in NAMES.items()}
out_rows = []
for name, (c, s, cs, ss) in pen.items():
    st = by_name.get(name.upper())
    if not st or not s:
        continue
    name = NAMES[st]
    pd = paid.get(st, [])
    out_rows.append(dict(state=name, share=c / s, sfha_ins=cs / ss if ss else None, sfha=ss / s, claims=claims.get(st, 0), paid=len(pd),
                         median=statistics.median(pd) if len(pd) >= 50 else None, total=sum(pd)))
out_rows.sort(key=lambda r: r['state'])
pct = lambda x: f'{x * 100:.1f}%'
money = lambda x: f'${x:,.0f}'
tc = sum(p[0] for p in pen.values()); ts = sum(p[1] for p in pen.values())
tcs = sum(p[2] for p in pen.values()); tss = sum(p[3] for p in pen.values())
allpaid = [a for v in paid.values() for a in v]
big = sorted([r for r in out_rows if r['median']], key=lambda r: -r['median'])
most = sorted(out_rows, key=lambda r: -r['total'])
low = sorted([r for r in out_rows if r['sfha_ins'] is not None and r['sfha'] >= 0.02], key=lambda r: r['sfha_ins'])
lst = lambda rs, k, f: ', '.join(r['state'] + ' (' + f(r[k]) + ')' for r in rs)
findings = [
    f"Only {pct(tc / ts)} of U.S. homes carry federal flood insurance. Even in FEMA's high-risk flood zones, where federally backed mortgages require it, just {pct(tcs / tss)} of homes are covered.",
    f"From {first} to {last}, the NFIP paid {len(allpaid):,} flood claims totaling ${sum(allpaid) / 1e9:,.1f} billion. The median paid claim was {money(statistics.median(allpaid))}.",
    f"Most money paid out: {lst(most[:3], 'total', lambda x: money(x / 1e9) + 'B')}.",
    f"Highest median payout per claim: {lst(big[:3], 'median', money)}.",
    f"Lowest share of high-risk-zone homes insured (states where at least 2% of homes are in those zones): {lst(low[:3], 'sfha_ins', pct)}.",
]
out = {
    'title': 'Flood Insurance Coverage and Claim Payouts by State',
    'as_of': f'NFIP coverage as of {asof_pen}; NFIP claims for losses in {first} to {last}; retrieved {date.today().isoformat()}',
    'source': 'FEMA OpenFEMA: NFIP residential penetration rates and redacted claims',
    'source_url': 'https://www.fema.gov/about/openfema/data-sets',
    'findings': findings,
    'bars': {'title': f'Median paid flood claim, {first} to {last}', 'items': [{'label': r['state'], 'value': round(r['median']), 'display': money(r['median'])} for r in big[:12]]},
    'note': ('Homes insured = NFIP residential policies in force divided by residential structures (FEMA penetration rates). High-risk zones = FEMA Special Flood Hazard Areas. '
             'Private flood policies are not included, so coverage is somewhat understated. Claims and payouts cover all NFIP claims (building plus contents) with a loss date in the period; '
             'the median uses paid claims only and is shown where a state had at least 50.'),
    'search_placeholder': 'Search your state…',
    'columns': [{'key': 'state', 'label': 'State', 'primary': True}, {'key': 'share', 'label': 'Homes with flood insurance'},
                {'key': 'sfha', 'label': 'Homes in high-risk zones'}, {'key': 'sfha_ins', 'label': 'High-risk homes insured'},
                {'key': 'claims', 'label': f'Claims {first}-{str(last)[2:]}'}, {'key': 'median', 'label': 'Median paid claim'}, {'key': 'total', 'label': 'Total paid'}],
    'rows': [{'state': r['state'], 'share': pct(r['share']), 'sfha': pct(r['sfha']), 'sfha_ins': pct(r['sfha_ins']) if r['sfha_ins'] is not None else '',
              'claims': f"{r['claims']:,}", 'median': money(r['median']) if r['median'] else 'n/a',
              'total': f"${r['total'] / 1e6:,.1f}M"} for r in out_rows],
}
Path('data/flood_insurance.json').write_text(json.dumps(out, indent=1), encoding='utf-8')
print('\n'.join(findings)); print(len(out_rows), 'states')
