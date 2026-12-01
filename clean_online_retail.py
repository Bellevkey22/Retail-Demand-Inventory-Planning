"""
Online Retail II - cleaning script
Portfolio project: Retail Demand & Inventory Planning (Victoria Kolawole)

Input : online_retail_II.xlsx from UCI (both sheets) or a CSV export of it, (1,067,371 rows; sheet 2009-10 followed by sheet 2010-11)
Usage : python clean_online_retail.py <raw file> <output folder>
Output: clean sales lines + cancellations + stock adjustments + product list + cleaning log

Every row of the raw file ends up in exactly one place (clean sales, cancellations,
stock adjustments, or a 'removed' bucket with a reason). The log reconciles to the raw total.
"""
import os
import re
import sys
import pandas as pd

RAW = sys.argv[1] if len(sys.argv) > 1 else 'online_retail_II_raw.csv'
OUT = sys.argv[2] if len(sys.argv) > 2 else '.'
os.makedirs(OUT, exist_ok=True)

log = []  # (step, rule, rows, units, note)
def note(step, rule, df, n_note=''):
    log.append({'Step': step, 'Rule': rule, 'Rows': len(df),
                'Units': int(df['Quantity'].abs().sum()) if len(df) else 0, 'Note': n_note})

# ---------------------------------------------------------------- load
if RAW.lower().endswith('.xlsx'):
    # Original UCI file: two sheets ('Year 2009-2010', 'Year 2010-2011'), read in order and stacked
    sheets = pd.read_excel(RAW, sheet_name=None, dtype={'Invoice': str, 'StockCode': str})
    d = pd.concat(sheets.values(), ignore_index=True).rename(columns={'Customer ID': 'CustomerID'})
    d['CustomerID'] = d['CustomerID'].astype('Int64')
    d['InvoiceDate'] = pd.to_datetime(d['InvoiceDate'])
else:
    d = pd.read_csv(RAW, dtype={'Invoice': str, 'StockCode': str, 'CustomerID': 'Int64'},
                    parse_dates=['InvoiceDate'])
d['RawRow'] = d.index + 2          # row number in the raw CSV (1 = header)
RAW_ROWS = len(d)
log.append({'Step': 0, 'Rule': 'Raw rows loaded', 'Rows': RAW_ROWS,
            'Units': int(d['Quantity'].abs().sum()),
            'Note': 'Matches UCI published count' if RAW_ROWS == 1067371 else 'Does NOT match UCI count of 1,067,371 - check input'})

# ---------------------------------------------------------------- 1. trim & standardise text
d['Invoice'] = d['Invoice'].str.strip().str.upper()
d['StockCode'] = d['StockCode'].str.strip().str.upper()
d['Description'] = (d['Description'].str.strip().str.replace(r'\s+', ' ', regex=True))
d['Country'] = d['Country'].str.strip().replace({'EIRE': 'Ireland', 'RSA': 'South Africa',
                                                  'USA': 'United States', 'Korea': 'South Korea'})

# ---------------------------------------------------------------- 2. year overlap (sheet 2 copy of 1-9 Dec 2010)
order_break = d.index[d['InvoiceDate'].diff() < pd.Timedelta(0)]
SHEET2_START = int(order_break[0])                       # first row of the 2010-11 sheet
overlap = (d.index >= SHEET2_START) & (d['InvoiceDate'] < '2010-12-10')
note(2, 'Removed: second copy of 1-9 Dec 2010 (the two source sheets overlap)', d[overlap],
     "Rows in sheet 'Year 2010-2011' dated 1-9 Dec 2010 (already in sheet 'Year 2009-2010')")
d = d[~overlap]

# ---------------------------------------------------------------- 3. exact duplicate lines
dup = d.duplicated(subset=['Invoice', 'StockCode', 'Description', 'Quantity', 'InvoiceDate',
                           'Price', 'CustomerID', 'Country'], keep='first')
note(3, 'Removed: exact duplicate lines (same invoice, product, qty, price, minute)', d[dup],
     'First copy kept')
d = d[~dup]

# ---------------------------------------------------------------- 4. accounting adjustments
acct = d['Invoice'].str.startswith('A')
note(4, 'Removed: accounting adjustments (invoice starts with A, "Adjust bad debt")', d[acct])
d = d[~acct]

# ---------------------------------------------------------------- 5. non-product lines
NON_PRODUCT = {'POST', 'DOT', 'M', 'C2', 'C3', 'D', 'S', 'B', 'BANK CHARGES', 'AMAZONFEE', 'CRUK',
               'ADJUST', 'ADJUST2', 'TEST001', 'TEST002', 'PADS', 'GIFT',
               'DCGSSGIRL', 'DCGSSBOY', 'DCGSLGIRL', 'DCGSLBOY'}
nonprod = d['StockCode'].isin(NON_PRODUCT) | d['StockCode'].str.startswith('GIFT_')
note(5, 'Removed: non-product lines (postage, fees, discounts, manual, samples, vouchers, tests)',
     d[nonprod], ', '.join(sorted(NON_PRODUCT)) + ', GIFT_*')
d = d[~nonprod]

# ---------------------------------------------------------------- master description per product
good_desc = d[(d['Price'] > 0) & d['Description'].notna()]
master = (good_desc.groupby(['StockCode', 'Description']).size().reset_index(name='n')
          .sort_values(['StockCode', 'n'], ascending=[True, False])
          .drop_duplicates('StockCode').set_index('StockCode')['Description'].str.upper())
variants = good_desc.groupby('StockCode')['Description'].nunique()

# ---------------------------------------------------------------- 6. stock adjustments (price = 0)
adj = d[d['Price'] == 0].copy()
d = d[d['Price'] != 0]
adj['AdjustmentType'] = adj['Quantity'].map(lambda q: 'Write-off (stock out)' if q < 0 else 'Found / added (stock in)')
adj['Note'] = adj['Description'].where(adj['Description'].str.upper() != adj['StockCode'].map(master), '').fillna('')
adj['Description'] = adj['StockCode'].map(master)
note(6, 'Moved to Stock_Adjustments: price = 0 lines (write-offs and stock found)', adj,
     f"{(adj.Quantity < 0).sum():,} write-off lines, {(adj.Quantity > 0).sum():,} stock-in lines")

# ---------------------------------------------------------------- 7. cancellations + matching reversed orders
canc = d[d['Invoice'].str.startswith('C')].copy()
sales = d[~d['Invoice'].str.startswith('C')].copy()
assert (canc['Quantity'] < 0).all() or (canc['Quantity'] > 0).sum() <= 1

# Reversed order = a cancellation line with the same customer, same product and the same
# quantity as an earlier sale line. Each sale line can be matched only once (latest earlier one).
canc['MatchedSaleInvoice'] = pd.NA
canc['MatchedSaleDate'] = pd.NaT
canc['MatchType'] = 'No exact match'
sales['_key'] = list(zip(sales['CustomerID'], sales['StockCode'], sales['Quantity']))
pool = {}
for idx, k, t in sales.loc[sales['CustomerID'].notna(), ['_key', 'InvoiceDate']].itertuples(name=None):
    pool.setdefault(k, []).append((t, idx))
for k in pool:
    pool[k].sort()
reversed_sale_idx_tmp = []
for ci, cust, code, q, t in canc.loc[canc['CustomerID'].notna(),
                                     ['CustomerID', 'StockCode', 'Quantity', 'InvoiceDate']].itertuples(name=None):
    cand = pool.get((cust, code, -q))
    if not cand:
        continue
    best = None
    for j in range(len(cand) - 1, -1, -1):
        if cand[j][0] <= t:
            best = j
            break
    if best is None:
        continue
    st, si = cand.pop(best)
    reversed_sale_idx_tmp.append(si)
    canc.at[ci, 'MatchedSaleInvoice'] = sales.at[si, 'Invoice']
    canc.at[ci, 'MatchedSaleDate'] = st
    canc.at[ci, 'MatchType'] = 'Exact match (reversed order)'
canc['HoursToCancel'] = ((canc['InvoiceDate'] - canc['MatchedSaleDate']).dt.total_seconds() / 3600).round(1)
# Within 24 h = order reversed before it was fulfilled -> the demand never happened, remove the sale.
# Later = a return of goods that were delivered -> keep the sale as demand, track the return separately.
REVERSAL_HOURS = 24
quick = canc['HoursToCancel'] <= REVERSAL_HOURS
canc.loc[canc['MatchType'].ne('No exact match') & quick, 'MatchType'] = 'Reversed order (cancelled within 24 h)'
canc.loc[canc['MatchType'].ne('No exact match') & ~quick, 'MatchType'] = 'Return (matched sale, later than 24 h)'
match_sale = dict(zip(canc.index, canc['MatchedSaleInvoice']))
reversed_sale_idx = [si for ci, si in zip(canc.index[canc['MatchType'].ne('No exact match')], reversed_sale_idx_tmp) if quick.loc[ci]]
canc['Description'] = canc['StockCode'].map(master).fillna(canc['Description'])
note(7, 'Moved to Cancellations: cancelled lines (invoice starts with C)', canc,
     f"{canc.MatchType.str.startswith('Reversed').sum():,} reversed within 24 h; {canc.MatchType.str.startswith('Return').sum():,} later returns; {canc.MatchType.eq('No exact match').sum():,} unmatched")
rev = sales.loc[reversed_sale_idx]
note(7, 'Removed from sales: original sale lines of orders reversed within 24 h (demand never happened)', rev,
     'Kept for reference in Cancellations (MatchedSaleInvoice)')
sales = sales.drop(index=reversed_sale_idx).drop(columns='_key')

# ---------------------------------------------------------------- 8. categories (rule-based on description)
sales['Description'] = sales['StockCode'].map(master).fillna(sales['Description'].str.upper())
CATS = [  # order matters: first match wins. Word boundaries (\b) stop partial-word matches.
    # specific overrides first
    ('Home Decor & Textiles', r'HOT WATER BOTTLE|HAND WARMER|BUILDING BLOCK|\bSIGNS?\b|DOORMAT|FLYING DUCK|WALL MIRROR'),
    ('Kitchen & Dining', r'POPCORN|LUNCH BAG|LUNCH BOX|FRYING PAN|\bPAN\b'),
    ('Toys, Crafts & Kids', r'SNAKES & LADDERS|GLIDER'),
    ('Bath & Beauty', r'TISSUES'),
    ('Christmas & Seasonal', r'CHRISTMAS|XMAS|ADVENT|SANTA|REINDEER|SNOWMAN|SNOWFLAKE|BAUBLE|EASTER|HALLOWEEN|NATIVITY|\bELF\b'),
    ('Lighting & Candles', r'CANDLE|T-LIGHT|TEALIGHT|LANTERN|\bLIGHTS?\b|\bLAMP|NIGHTLIGHT|INCENSE|OIL BURNER|FRAGRANCE'),
    ('Jewellery & Accessories', r'NECKLACE|BRACELET|EARRING|\bRING\b|\bCHARM|\bBEADS?\b|DIAMANTE|BROOCH|PENDANT|\bHAIR|KEYRING|KEY RING|UMBRELLA|\bSCARF|\bWATCH|SUNGLASS|HANDBAG|COSMETIC'),
    ('Party & Celebration', r'PARTY|BIRTHDAY|BUNTING|BALLOON|CONFETTI|WEDDING|CELEBRATION|NAPKIN'),
    ('Kitchen & Dining', r'\bMUGS?\b|\bCUPS?\b|PLATE|\bBOWL|\bCAKE|\bTEA\b|TEAPOT|COFFEE|CUTLERY|\bJUG|BAKING|\bDISH|SPOON|APRON|\bOVEN|BREAD|BISCUIT|EGG CUP|RECIPE|DINNER|PICNIC|CHOPSTICK|GLASS|\bBOTTLE|TUMBLER|\bSTRAWS?\b|\bJAM\b|PANTRY|KITCHEN|SAUCER|\bTRAY|COASTER|PLACEMAT|CHOCOLATE|\bSUGAR|\bMILK|\bICE\b|CAKESTAND|\bCASES\b'),
    ('Bags & Storage', r'\bBAGS?\b|\bBOX|\bTINS?\b|\bJARS?\b|BASKET|DRAWER|STORAGE|\bPURSE|WALLET|HAMPER|\bCRATE|TRUNK|HOLDALL|SHOPPER|\bTOTE|CARRIER|\bCASE\b'),
    ('Stationery & Gift Wrap', r'\bCARDS?\b|PAPER|\bWRAP|PENCIL|\bPENS?\b|NOTEBOOK|NOTE BOOK|STICKER|RIBBON|\bTAPE|ENVELOPE|CALENDAR|ERASER|CRAYON|\bCHALK|GIFT TAG|\bTAGS?\b|DIARY|JOURNAL|\bSTAMP|SCRAPBOOK|ORIGAMI|\bBOOK|LETTER|\bMEMO|RULER'),
    ('Toys, Crafts & Kids', r'\bTOYS?\b|\bGAMES?\b|PUZZLE|JIGSAW|\bDOLL|CHILDRENS|CHILDREN|\bCHILDS?\b|\bKIDS|SPACEBOY|SOLDIER|SKIPPING|PLAYHOUSE|TEDDY|BINGO|DOMINO|\bMAGIC|SPINNING|BUBBLE|\bKITE|RABBIT|BUNNY|MONKEY|DINOSAUR|ROBOT|CIRCUS|\bBABY|PIGGY|PAINT SET|\bCLAY|SEWING|FELTCRAFT|CRAFT|KNITTING|COLOURING'),
    ('Garden & Outdoor', r'GARDEN|\bPLANT|WATERING|\bBIRDS?\b|FEEDER|\bPOTS?\b|\bHERB|\bSEEDS?\b|\bTRUG|\bPEGS?\b|PARASOL|WINDMILL|\bBEACH'),
    ('Bath & Beauty', r'\bSOAP|\bBATH\b|TOWEL|TOILET|SPONGE|WASHBAG|SHOWER|\bLIP\b|\bNAIL'),
    ('Home Decor & Textiles', r'HEART|FRAME|MIRROR|CLOCK|CUSHION|\bMAT\b|\bWALL|HANGING|DECORATION|GARLAND|ORNAMENT|\bHOOKS?\b|\bVASE|DOORSTOP|CHALKBOARD|\bTHROW|BLANKET|QUILT|\bTILE|PICTURE|PLAQUE|WREATH|CHANDELIER|SHELF|CABINET|\bSTOOL|\bCHAIR|\bTABLE|\bDOOR|CURTAIN|FLOWER|\bROSE|BUTTERFLY|\bSTARS?\b|\bHOME|\bART\b|\bPRINT|FEATHER|\bDOVE|\bFAN\b|\bSTAND|\bCOAT|HANGER|\bWIRE|ZINC|METAL|\bWOOD|CERAMIC|ENAMEL|CRYSTAL|SILVER|GLITTER'),
]
cat_of = {}
for code, desc in master.items():
    cat_of[code] = next((c for c, pat in CATS if re.search(pat, desc)), 'Other')
sales['Category'] = sales['StockCode'].map(cat_of).fillna('Other')
canc['Category'] = canc['StockCode'].map(cat_of).fillna('Other')
adj['Category'] = adj['StockCode'].map(cat_of).fillna('Other')

# ---------------------------------------------------------------- 9. date / time fields + revenue
def add_time(df):
    df['Date'] = df['InvoiceDate'].dt.date
    df['Time'] = df['InvoiceDate'].dt.strftime('%H:%M')
    df['Year'] = df['InvoiceDate'].dt.year
    df['Month'] = df['InvoiceDate'].dt.month
    df['YearMonth'] = df['InvoiceDate'].dt.strftime('%Y-%m')
    iso = df['InvoiceDate'].dt.isocalendar()
    df['ISOWeek'] = iso['year'].astype(str) + '-W' + iso['week'].astype(str).str.zfill(2)
    df['Weekday'] = df['InvoiceDate'].dt.day_name()
    return df
sales = add_time(sales); canc = add_time(canc); adj = add_time(adj)
sales['Revenue'] = (sales['Quantity'] * sales['Price']).round(2)
canc['Value'] = (canc['Quantity'] * canc['Price']).round(2)
sales['HasCustomerID'] = sales['CustomerID'].notna().map({True: 'Yes', False: 'No'})

# ---------------------------------------------------------------- 10. checks
assert (sales['Quantity'] > 0).all() and (sales['Price'] > 0).all()
assert sales['Description'].notna().all()
accounted = sum(r['Rows'] for r in log if r['Step'] in (2, 3, 4, 5)) + len(adj) + len(canc) + len(rev) + len(sales)
assert accounted == RAW_ROWS, (accounted, RAW_ROWS)
log.append({'Step': 10, 'Rule': 'Clean sales lines (demand history)', 'Rows': len(sales),
            'Units': int(sales['Quantity'].sum()), 'Note': f'Reconciled: all {RAW_ROWS:,} raw rows accounted for'})

# ---------------------------------------------------------------- product list
prod = sales.groupby('StockCode').agg(Description=('Description', 'first'), Category=('Category', 'first'),
        NetUnitsSold=('Quantity', 'sum'), Revenue=('Revenue', 'sum'), Orders=('Invoice', 'nunique'),
        MedianPrice=('Price', 'median'), FirstSold=('Date', 'min'), LastSold=('Date', 'max')).reset_index()
prod['NameVariantsInRaw'] = prod['StockCode'].map(variants).fillna(1).astype(int)
prod['CancelledUnits'] = prod['StockCode'].map(canc.groupby('StockCode')['Quantity'].sum().abs()).fillna(0).astype(int)
prod['WriteOffUnits'] = prod['StockCode'].map(adj[adj.Quantity < 0].groupby('StockCode')['Quantity'].sum().abs()).fillna(0).astype(int)
prod['Revenue'] = prod['Revenue'].round(2)
prod = prod.sort_values('Revenue', ascending=False)

# ---------------------------------------------------------------- save
COLS = ['Invoice', 'StockCode', 'Description', 'Category', 'Quantity', 'Price', 'Revenue', 'Date', 'Time',
        'Year', 'Month', 'YearMonth', 'ISOWeek', 'Weekday', 'CustomerID', 'HasCustomerID', 'Country']
sales = sales.sort_values(['InvoiceDate', 'Invoice'])[COLS]
CCOLS = ['Invoice', 'StockCode', 'Description', 'Category', 'Quantity', 'Price', 'Value', 'Date', 'Time',
         'YearMonth', 'CustomerID', 'Country', 'MatchType', 'MatchedSaleInvoice', 'MatchedSaleDate', 'HoursToCancel']
canc = canc.sort_values('InvoiceDate')[CCOLS]
ACOLS = ['Invoice', 'StockCode', 'Description', 'Category', 'Quantity', 'AdjustmentType', 'Note', 'Date', 'Time', 'YearMonth']
adj = adj.sort_values('InvoiceDate')[ACOLS]
logdf = pd.DataFrame(log)

sales.to_pickle(f'{OUT}/sales.pkl'); canc.to_pickle(f'{OUT}/canc.pkl'); adj.to_pickle(f'{OUT}/adj.pkl')
prod.to_pickle(f'{OUT}/prod.pkl'); logdf.to_pickle(f'{OUT}/log.pkl')
print(logdf.to_string())
print('\nsales by year', sales.groupby('Year').size().to_dict())
print('category revenue share\n', (sales.groupby('Category')['Revenue'].sum() / sales['Revenue'].sum() * 100).round(1).sort_values(ascending=False).to_string())
