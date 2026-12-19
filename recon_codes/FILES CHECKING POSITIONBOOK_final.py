import pandas as pd
import os
from datetime import datetime, timedelta
from openpyxl import load_workbook
import re
from email.message import EmailMessage
import smtplib

# ================== INITIAL FILE CHECK BEFORE PROCESS STARTS ==================

folder_path = r"C:\FILES CHECKING POSITIONBOOK"

required_files = {
    "PositionBook.xlsx": None,
    "FO TXT (fo_position_kambala_*.txt)": None,
    "BSEF TXT (bsef_position_kamb_*.txt)": None,
    "CASH TXT (KAMB_CASH_POS_NRML_*.txt)": None,
    "RISK REPORT (risk_report*.csv/xlsx)": None,
}

all_files = os.listdir(folder_path)

# Check PositionBook
if "PositionBook.xlsx" in all_files:
    required_files["PositionBook.xlsx"] = True

# Identify files by pattern
for f in all_files:
    fname = f.lower()

    if fname.startswith("fo_position_kambala_") and fname.endswith(".txt"):
        required_files["FO TXT (fo_position_kambala_*.txt)"] = True

    if fname.startswith("bsef_position_kamb_") and fname.endswith(".txt"):
        required_files["BSEF TXT (bsef_position_kamb_*.txt)"] = True

    if fname.startswith("kamb_cash_pos_nrml_") and fname.endswith(".txt"):
        required_files["CASH TXT (KAMB_CASH_POS_NRML_*.txt)"] = True

    if fname.startswith("risk_report") and (fname.endswith(".csv") or fname.endswith(".xlsx")):
        required_files["RISK REPORT (risk_report*.csv/xlsx)"] = True

# Check results
missing_files = [name for name, found in required_files.items() if not found]

if missing_files:
    print("\n❌ Program stopped — missing required files:\n")
    for m in missing_files:
        print(f" - {m}")
    print("\n⚠️ Please keep all files in folder & run again.")
    exit()
else:
    print("✅ All required files found — proceeding...\n")



# ================== CONFIG ==================
folder_path = r"C:\FILES CHECKING POSITIONBOOK"
today_str = datetime.now().strftime("%d%m%Y")


# ================== HELPERS (unchanged style) ==================
compare_cols = ['Symbol','ExpDate','StrikePrice','OpType','CFBuyQty','CFSellQty']
all_cols = ['ClientID'] + compare_cols

def clean_name(filename):
    name = os.path.splitext(os.path.basename(filename))[0]
    prefix = re.split(r'\d', name, 1)[0].rstrip('_- ')
    prefix = prefix.replace('_', ' ').strip().title()
    return prefix

def parse_date_generic(x):
    if pd.isna(x) or str(x).strip() in [0,'0','', 'nan']:
        return pd.NaT
    x_str = str(x).strip()
    formats = [
        "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%d %b %y",
        "%d/%m/%Y", "%d/%m/%y", "%d/%b/%Y", "%d/%b/%y",
        "%d-%B-%Y", "%d-%B-%y", "%Y-%m-%d"
    ]
    for fmt in formats:
        try:
            return pd.to_datetime(x_str, format=fmt).date()
        except:
            continue
    try:
        return pd.to_datetime(x_str).date()
    except:
        return pd.NaT

def preprocess(df):
    df['OpType'] = df['OpType'].replace('XX','')
    df = df.fillna(0)
    for col in ['ClientID','Symbol','OpType']:
        df[col] = df[col].astype(str).str.strip().str.lower().apply(lambda x: re.sub(r'[^a-z0-9]', '', x))
    df['ExpDate'] = df['ExpDate'].apply(parse_date_generic)
    for col in ['StrikePrice','CFBuyQty','CFSellQty']:
        df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)
    return df

# ========== YOUR EXACT LOGIC (DITTO) ==========
def is_equal_str(v1,v2):
    vals = ['', '0', 0, 0.0, None, 'nan']
    return (str(v1).strip().lower() in [str(x).lower() for x in vals] and
            str(v2).strip().lower() in [str(x).lower() for x in vals]) or str(v1).strip().lower() == str(v2).strip().lower()

def rows_equal(r1,r2):
    for col in compare_cols:
        v1 = r1[col]
        v2 = r2[col]
        if col in ['StrikePrice','CFBuyQty','CFSellQty']:
            if float(v1) != float(v2):
                return False
        elif col == 'ExpDate':
            if pd.isna(v1) and pd.isna(v2):
                continue
            if v1 != v2:
                return False
        else:
            if not is_equal_str(v1,v2):
                return False
    return True
# ==============================================

# ================== FILE DISCOVERY ==================
files = [os.path.join(folder_path, f) for f in os.listdir(folder_path)]

# Risk Report
risk_file = None
for f in files:
    fname = os.path.basename(f).strip().lower()
    if fname.startswith("risk_report") and (fname.endswith(".csv") or fname.endswith(".xlsx")):
        risk_file = f
        break

if risk_file:
    print(f"✅ Risk Report file found: {os.path.basename(risk_file)}")
else:
    raise FileNotFoundError(f"⚠️ No Risk Report file found in folder: {folder_path}. Program stopped.")

# Header file: PositionBook.xlsx
position_book_path = os.path.join(folder_path, "PositionBook.xlsx")
if not os.path.exists(position_book_path):
    raise FileNotFoundError("⚠️ 'PositionBook.xlsx' not found. Program stopped.")
print(f"✅ Header file found: {os.path.basename(position_book_path)}")

# TXT files by prefix
fo_txt = None
bsef_txt = None
for f in files:
    base = os.path.basename(f).strip().lower()
    if base.startswith("fo_position_kambala_") and base.endswith(".txt"):
        fo_txt = f
    elif base.startswith("bsef_position_kamb_") and base.endswith(".txt"):
        bsef_txt = f

if not fo_txt:
    raise FileNotFoundError("⚠️ No 'fo_position_kambala_*.txt' file found.")
if not bsef_txt:
    raise FileNotFoundError("⚠️ No 'bsef_position_kamb_*.txt' file found.")

print(f"✅ FO TXT:   {os.path.basename(fo_txt)}")
print(f"✅ BSEF TXT: {os.path.basename(bsef_txt)}")

# ================== READ POSITION BOOK ==================
df_pb = pd.read_excel(position_book_path, dtype=str)
df_pb.columns = df_pb.columns.str.strip()

# StrikePrice = -0.01 -> 0 (as requested)
if 'StrikePrice' in df_pb.columns:
    df_pb['StrikePrice'] = pd.to_numeric(df_pb['StrikePrice'], errors='coerce').fillna(0)
    df_pb.loc[df_pb['StrikePrice'] == -0.01, 'StrikePrice'] = 0
    df_pb['StrikePrice'] = df_pb['StrikePrice'].astype(str)

# Validate required columns
required_pb_cols = ['ClientID','Symbol','ExpDate','StrikePrice','OpType','CFSellQty','CFBuyQty','Exch']
missing = [c for c in required_pb_cols if c not in df_pb.columns]
if missing:
    raise Exception(f"⚠️ Missing columns in PositionBook.xlsx: {missing}")

# Split by Exch
df1_nfo = df_pb[df_pb['Exch'].astype(str).str.strip().str.upper() == 'NFO'][all_cols].copy()
df1_bfo = df_pb[df_pb['Exch'].astype(str).str.strip().str.upper() == 'BFO'][all_cols].copy()

# ================== READ TXT (NO HEADER, COMMA, SKIP FIRST ROW) ==================
# Mapping: A→ClientID(0), C→Symbol(2), E→ExpDate(4), F→StrikePrice(5), G→OpType(6), H→CFBuyQty(7), J→CFSellQty(9)
txt_pick_idx = [0, 2, 4, 5, 6, 7, 9]  # order must align to all_cols

def read_position_txt(path):
    df_raw = pd.read_csv(path, header=None, dtype=str, skiprows=1)
    max_idx = max(txt_pick_idx)
    if df_raw.shape[1] <= max_idx:
        raise Exception(f"File {os.path.basename(path)} does not have required columns.")
    df = df_raw.iloc[:, txt_pick_idx].copy()
    df.columns = all_cols
    return df

df2_fo  = read_position_txt(fo_txt)
df2_bse = read_position_txt(bsef_txt)

# ================== BSE SYMBOL FIX (BSXOPT -> SENSEX etc.) ==================
# The BSEF position TXT carries the BSE PRODUCT CODE in the Symbol column (BSXOPT, BSXFUT, BKXOPT, AXISOPT ...) while the
# PositionBook carries the real symbol (SENSEX, BANKEX, AXISBANK ...). The BSE "Market Summary" file (MS_YYYYMMDD-01.csv)
# lists every contract: Product Code (BSXOPT), Series Code (SENSEX26D1081500CE = SENSEX + 26D10 + 81500 + CE), Expiry,
# Strike and Option Type - so the real symbol is read from there. The Series Code is cut up using the Strike and the
# option type (CE / PE / FUT) and the 5-character expiry code, so no symbol list is typed in by hand.
BSE_MS_URL = "https://www.bseindia.com/download/BhavCopy/Derivative/MS_{d}-01.csv"
BSE_MS_REFERER = "https://www.bseindia.com/markets/marketinfo/bhavcopy"
BSE_HEADERS = {
    "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "accept-language": "en-US,en;q=0.9",
    "referer": BSE_MS_REFERER,
    "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/157.0.0.0 Safari/537.36",
}


def find_ms_file(folder):
    """Newest MS_*.csv already in the folder, else None."""
    found = [os.path.join(folder, f) for f in os.listdir(folder)
             if f.lower().startswith("ms_") and f.lower().endswith(".csv")]
    return max(found, key=os.path.getmtime) if found else None


def download_ms_file(folder, days_back=7):
    """Download the latest BSE Market Summary file (today, else the last trading day within `days_back` days)."""
    try:
        import requests
        try:                                   # Windows certificate store, like the console
            import truststore
            truststore.inject_into_ssl()
        except Exception:
            pass
        s = requests.Session()
        s.headers.update(BSE_HEADERS)
        try:
            s.get(BSE_MS_REFERER, timeout=30)  # picks up the site cookies first
        except Exception:
            pass
        for back in range(days_back + 1):
            d = (datetime.now() - timedelta(days=back)).strftime("%Y%m%d")
            r = s.get(BSE_MS_URL.format(d=d), timeout=60)
            if r.status_code == 200 and b"series code" in r.content[:3000].lower():
                path = os.path.join(folder, f"MS_{d}-01.csv")
                with open(path, "wb") as fh:
                    fh.write(r.content)
                print(f"✅ BSE Market Summary downloaded: {os.path.basename(path)}")
                return path
        print(f"⚠️ BSE Market Summary not available for the last {days_back + 1} days.")
    except Exception as e:
        print(f"⚠️ BSE Market Summary download failed: {type(e).__name__}: {e}")
    return None


def _num_text(x):
    return ("%.5f" % float(x)).rstrip("0").rstrip(".")


def load_ms_symbols(path):
    """-> (by_contract, by_product): by_contract[(product, expiry date, strike, optype)] = symbol,
    by_product[product] = symbol (only where a product code has exactly one symbol)."""
    ms = pd.read_csv(path, dtype=str)
    ms.columns = ms.columns.str.strip()
    by_contract, seen = {}, {}
    for _, r in ms.iterrows():
        prod = str(r.get("Product Code", "")).strip().upper()
        series = str(r.get("Series Code", "")).strip().upper()
        if not prod or not series:
            continue
        try:
            strike = float(r.get("Strike Price") or 0)
        except ValueError:
            strike = 0.0
        op = str(r.get("Option Type (Call/Put)", "")).strip().upper()
        op = op if op in ("CE", "PE") else ""
        tail = (_num_text(strike) + op) if op else "FUT"
        if not series.endswith(tail) or len(series) <= len(tail) + 5:
            continue
        symbol = series[:-len(tail) - 5]               # drop strike+CE/PE (or FUT) and the 5-char expiry code (26D10 / 26NOV)
        exp = parse_date_generic(r.get("Expiry Date"))
        by_contract[(prod, exp, strike, op)] = symbol
        seen.setdefault(prod, set()).add(symbol)
    by_product = {p: next(iter(s)) for p, s in seen.items() if len(s) == 1}
    return by_contract, by_product


def fix_bse_symbols(df, ms_path):
    """df = raw BSEF rows (columns Symbol, ExpDate, StrikePrice, OpType as read from the TXT). Symbol -> real symbol."""
    by_contract, by_product = load_ms_symbols(ms_path)
    out_sym, n_contract, n_product, unknown = [], 0, 0, set()
    for sym, exp, strike, op in zip(df['Symbol'], df['ExpDate'], df['StrikePrice'], df['OpType']):
        prod = str(sym).strip().upper()
        op_n = str(op).strip().upper()
        op_n = op_n if op_n in ("CE", "PE") else ""
        try:
            k = float(strike)
        except (TypeError, ValueError):
            k = 0.0
        real = by_contract.get((prod, parse_date_generic(exp), k, op_n))
        if real:
            n_contract += 1
        elif prod in by_product:
            real = by_product[prod]
            n_product += 1
        else:
            real = sym
            unknown.add(prod)
        out_sym.append(real)
    df = df.copy()
    df['Symbol'] = out_sym
    print(f"✅ BSE symbols fixed from {os.path.basename(ms_path)}: {n_contract} rows by contract, "
          f"{n_product} rows by product code, {len(unknown)} product code(s) not found")
    if unknown:
        print(f"⚠️ Not found in the Market Summary (left as they are): {', '.join(sorted(unknown))}")
    return df


ms_file = find_ms_file(folder_path) or download_ms_file(folder_path)
if ms_file:
    print(f"✅ BSE Market Summary file: {os.path.basename(ms_file)}")
    df2_bse = fix_bse_symbols(df2_bse, ms_file)
else:
    print("⚠️ No BSE Market Summary file (MS_*.csv) - BSEF symbols (BSXOPT ...) are NOT converted, BFO will show "
          "false mismatches. Put MS_YYYYMMDD-01.csv in the folder and run again.")

# ================== PREPROCESS (same as your code) ==================
df1_nfo = preprocess(df1_nfo)
df1_bfo = preprocess(df1_bfo)
df2_fo  = preprocess(df2_fo)
df2_bse = preprocess(df2_bse)

# ================== RUN YOUR EXACT GROUPED COMPARISON (twice) ==================
def run_one(df1, df2, header_file, without_header_file, out_suffix):
    header_display = clean_name(header_file)
    noheader_display = clean_name(without_header_file)

    # ---------- Grouped Comparison ----------
    mismatch_rows = []

    for client_id in set(df1['ClientID'].unique()).union(set(df2['ClientID'].unique())):
        grp1 = df1[df1['ClientID'] == client_id].copy()
        grp2 = df2[df2['ClientID'] == client_id].copy()
        used2 = set()
        
        # Exact matches
        for idx1, row1 in grp1.iterrows():
            for idx2, row2 in grp2.iterrows():
                if idx2 in used2:
                    continue
                if rows_equal(row1, row2):
                    used2.add(idx2)
                    break

        # Partial/Not found matches
        for idx1, row1 in grp1.iterrows():
            already_matched = any(rows_equal(row1, grp2.loc[i]) for i in used2 if i in grp2.index)
            if already_matched:
                continue
            matched = False
            for idx2, row2 in grp2.iterrows():
                if idx2 in used2:
                    continue
                diffs = []
                for col in compare_cols:
                    v1 = row1[col]
                    v2 = row2[col]
                    if col in ['StrikePrice','CFBuyQty','CFSellQty']:
                        if float(v1) != float(v2):
                            diffs.append(f"{col}: {header_display}={v1} | {noheader_display}={v2}")
                    elif col=='ExpDate':
                        if pd.isna(v1) and pd.isna(v2):
                            continue
                        if v1!=v2:
                            diffs.append(f"{col}: {header_display}={v1} | {noheader_display}={v2}")
                    else:
                        if not is_equal_str(v1,v2):
                            diffs.append(f"{col}: {header_display}={v1} | {noheader_display}={v2}")

                if diffs:
                    mismatch_rows.append({
                        'Headerfile_Row(file1)': idx1+2,
                        'Withoutheaderfile_Row(file2)': idx2+2,
                        'ClientID': client_id,
                        'Mismatch':'Values differ',
                        'Differences': "; ".join(diffs)
                    })
                    used2.add(idx2)
                    matched = True
                    break
            if not matched:
                mismatch_rows.append({
                    'Headerfile_Row(file1)': idx1+2,
                    'Withoutheaderfile_Row(file2)': '',
                    'ClientID': client_id,
                    'Mismatch':'Not in File2',
                    'Differences':''
                })

        # Remaining unmatched in File2
        for idx2, row2 in grp2.iterrows():
            if idx2 not in used2:
                mismatch_rows.append({
                    'Headerfile_Row(file1)':'',
                    'Withoutheaderfile_Row(file2)': idx2+2,
                    'ClientID': client_id,
                    'Mismatch':'Not in File1',
                    'Differences':''
                })

    # ---------- Save output ----------
    output_file = os.path.join(folder_path, f"Mismatched_{out_suffix}_KAMBALA_{today_str}.xlsx")
    df_out = pd.DataFrame(mismatch_rows)
    if df_out.empty:
        print("✅ No mismatch found!")
        df_out = pd.DataFrame([{"Message": "No mismatch found"}])
    else:
        print("⚠️ Mismatches found, saving details...")

    # ---------- Rename columns/messages to display names ----------
    header_display    = clean_name(header_file)         # "Positionbook"
    noheader_display  = clean_name(without_header_file) # e.g. "Fo Position Kambala"

    df_out.rename(columns={
        'Headerfile_Row(file1)': f"Mismatched Row in {header_display}",
        'Withoutheaderfile_Row(file2)': f"Mismatched Row in {noheader_display} File"
    }, inplace=True)

    if 'Mismatch' in df_out.columns:
        df_out['Mismatch'] = df_out['Mismatch'].replace({
            'Not in File1': f"Record not exist in {header_display} File",
            'Not in File2': f"Record not exist in {noheader_display} File"
        })

    # ---------- Risk report identification (same as your code) ----------
    df_out["Identification by Auto"] = "Virtual ID"
    if risk_file:
        df_risk = pd.read_csv(risk_file, dtype=str) if risk_file.endswith('.csv') else pd.read_excel(risk_file, dtype=str)
        df_risk.columns = df_risk.columns.str.strip().str.upper()
        if "ACCOUNTID" in df_risk.columns:
            risk_ids = set(df_risk["ACCOUNTID"].astype(str).str.strip().str.lower())
            if 'ClientID' in df_out.columns:
                df_out["Identification by Auto"] = df_out["ClientID"].astype(str).str.strip().str.lower().apply(
                    lambda cid: "Exists in Risk Report" if cid in risk_ids else "Virtual ID"
                )
        else:
            print("⚠️ ACCOUNTID column missing in Risk Report")
    else:
        print("⚠️ No RISK_REPORT file found, skipping identification.")

    # Save Excel + autosize
    df_out.to_excel(output_file, index=False)
    wb = load_workbook(output_file); ws = wb.active
    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter
        for cell in col:
            try:
                if cell.value:
                    max_length = max(max_length, len(str(cell.value)))
            except:
                pass
        ws.column_dimensions[column].width = max_length + 5
    wb.save(output_file)

    print(f"Comparison done! Output saved to: {output_file}")
    return output_file

# Run NFO vs FO TXT
file_out_nfo = run_one(df1_nfo, df2_fo, position_book_path, fo_txt, "NFO")

# Run BFO vs BSEF TXT
file_out_bfo = run_one(df1_bfo, df2_bse, position_book_path, bsef_txt, "BFO")



# ================== CASH (DITTO LOGIC) ==================

# ================== CASH FILE COMPARISON (EXACT SAME LOGIC, 3 COLUMNS) ==================

# find CASH file
cash_txt = None
for f in files:
    base = os.path.basename(f).strip().lower()
    if base.startswith("kamb_cash_pos_nrml_") and base.endswith(".txt"):
        cash_txt = f
        break

if not cash_txt:
    raise FileNotFoundError("⚠️ CASH file 'KAMB_CASH_POS_NRML_*.txt' not found")

print(f"✅ CASH TXT: {os.path.basename(cash_txt)}")

# read TXT (A,C,F) skip first line
df2_cash = pd.read_csv(cash_txt, header=None, dtype=str, skiprows=1)
df2_cash = df2_cash.iloc[:, [0, 2, 4]]
df2_cash.columns = ['ClientID','Symbol','NetQty']

# filter PB for NSE
df1_cash = df_pb[df_pb['Exch'].astype(str).str.strip().str.upper() == 'NSE'][['ClientID','Symbol','NetQty']].copy()

# cleaning like your code style
df1_cash = df1_cash.fillna(0)
df2_cash = df2_cash.fillna(0)

for col in ['ClientID','Symbol']:
    df1_cash[col] = df1_cash[col].astype(str).str.strip().str.lower().apply(lambda x: re.sub(r'[^a-z0-9]', '', x))
    df2_cash[col] = df2_cash[col].astype(str).str.strip().str.lower().apply(lambda x: re.sub(r'[^a-z0-9]', '', x))

df1_cash['NetQty'] = pd.to_numeric(df1_cash['NetQty'], errors='coerce').fillna(0)
df2_cash['NetQty'] = pd.to_numeric(df2_cash['NetQty'], errors='coerce').fillna(0)

# define compare cols for this run
compare_cols_cash = ['Symbol','NetQty']

def rows_equal_cash(r1,r2):
    for col in compare_cols_cash:
        v1 = r1[col]
        v2 = r2[col]
        if col == 'NetQty':
            if float(v1) != float(v2): return False
        else:
            if not is_equal_str(v1,v2): return False
    return True

# run comparison (same loop style)
mismatch_rows_cash = []
header_display = "PositionBook"
noheader_display = clean_name(cash_txt)

for client in set(df1_cash['ClientID']).union(df2_cash['ClientID']):
    grp1 = df1_cash[df1_cash['ClientID']==client]
    grp2 = df2_cash[df2_cash['ClientID']==client]
    used = set()

    # exact matches
    for i1,r1 in grp1.iterrows():
        for i2,r2 in grp2.iterrows():
            if i2 in used: continue
            if rows_equal_cash(r1,r2):
                used.add(i2)
                break

    # differences + missing in file2
    for i1,r1 in grp1.iterrows():
        if any(rows_equal_cash(r1, grp2.loc[i]) for i in used if i in grp2.index):
            continue
        matched = False
        for i2,r2 in grp2.iterrows():
            if i2 in used: continue
            diffs=[]
            for col in compare_cols_cash:
                v1=r1[col]; v2=r2[col]
                if col=='NetQty':
                    if float(v1)!=float(v2):
                        diffs.append(f"{col}: {header_display}={v1} | {noheader_display}={v2}")
                else:
                    if not is_equal_str(v1,v2):
                        diffs.append(f"{col}: {header_display}={v1} | {noheader_display}={v2}")
            if diffs:
                mismatch_rows_cash.append({
                    'Headerfile_Row(file1)': i1+2,
                    'Withoutheaderfile_Row(file2)': i2+2,
                    'ClientID': client,
                    'Mismatch': 'Values differ',
                    'Differences': "; ".join(diffs)
                })
                used.add(i2)
                matched = True
                break
        if not matched:
            mismatch_rows_cash.append({
                'Headerfile_Row(file1)': i1+2,
                'Withoutheaderfile_Row(file2)': '',
                'ClientID': client,
                'Mismatch': 'Record not exist in Cash File',
                'Differences': ''
            })

    # remaining in file2 not used
    for i2,r2 in grp2.iterrows():
        if i2 not in used:
            mismatch_rows_cash.append({
                'Headerfile_Row(file1)': '',
                'Withoutheaderfile_Row(file2)': i2+2,
                'ClientID': client,
                'Mismatch': 'Record not exist in PositionBook',
                'Differences': ''
            })

# save excel
cash_output = os.path.join(folder_path, f"Mismatched_MTFS_KAMBALA_{today_str}.xlsx")
df_out_cash = pd.DataFrame(mismatch_rows_cash)

# Rename headers same as NFO/BFO output
header_display = "PositionBook"
noheader_display = clean_name(cash_txt)

df_out_cash.rename(columns={
    'Headerfile_Row(file1)': f"Mismatched Row in {header_display}",
    'Withoutheaderfile_Row(file2)': f"Mismatched Row in {noheader_display} File"
}, inplace=True)

# Normalize mismatch message
df_out_cash['Mismatch'] = df_out_cash['Mismatch'].replace({
    'Record not exist in Cash File': f"Record not exist in {noheader_display} File",
    'Record not exist in PositionBook': f"Record not exist in {header_display} File"
})

# Add Identification by Auto column (same logic as NFO/BFO)
df_out_cash["Identification by Auto"] = "Virtual ID"

if risk_file:
    df_risk = pd.read_csv(risk_file, dtype=str) if risk_file.endswith('.csv') else pd.read_excel(risk_file, dtype=str)
    df_risk.columns = df_risk.columns.str.strip().str.upper()

    if "ACCOUNTID" in df_risk.columns:
        risk_ids = set(df_risk["ACCOUNTID"].astype(str).str.strip().str.lower())

        df_out_cash["Identification by Auto"] = df_out_cash["ClientID"].astype(str).str.strip().str.lower().apply(
            lambda cid: "Exists in Risk Report" if cid in risk_ids else "Virtual ID"
        )
    else:
        print("⚠ ACCOUNTID column missing in Risk Report")
else:
    print("⚠ No RISK_REPORT file found")



if df_out_cash.empty:
    print("✅ No CASH mismatch found!")
    df_out_cash = pd.DataFrame([{"Message":"No mismatch found"}])
else:
    print("⚠️ CASH mismatches found")

df_out_cash.to_excel(cash_output, index=False)
wb = load_workbook(cash_output); ws = wb.active
for col in ws.columns:
    ml = max(len(str(c.value)) if c.value else 0 for c in col)
    ws.column_dimensions[col[0].column_letter].width = ml+5
wb.save(cash_output)

print(f"✅ MTF comparison done → {os.path.basename(cash_output)}")


# ================== BSE CASH FILE COMPARISON (PositionBook Exch = BSE  vs  KAMB_BSE_CASH_POS_NRML_<date>.txt) ==================
# The BSE file has a SECURITY CODE (e.g. 544937), the PositionBook has the SYMBOL (e.g. NSE). The code -> symbol list comes
# from the BSE VaR zip (downloaded with requests; if today's is not there the earlier days / the last saved one are used).
# NOTHING in this block can stop the run: every problem becomes a line in the e-mail (bse_notes).
bse_notes = []
bse_output = None
bse_txt = None
try:
    import io
    import zipfile
    import requests

    for f in files:
        base = os.path.basename(f).strip().lower()
        if base.startswith("kamb_bse_cash_pos_nrml_") and base.endswith(".txt"):
            bse_txt = f
            break

    df1_bse = df_pb[df_pb['Exch'].astype(str).str.strip().str.upper() == 'BSE'][['ClientID', 'Symbol', 'NetQty']].copy()
    print(f"BSE: {len(df1_bse)} PositionBook row(s) with Exch = BSE; BSE cash file: "
          f"{os.path.basename(bse_txt) if bse_txt else 'not found'}")

    # ---- BSE VaR zip: security code -> symbol ----
    BSE_VAR_DIR = os.path.join(folder_path, "BSE_VAR_CACHE")          # a sub-folder: the end-of-run clean-up only removes files
    BSE_VAR_HEADERS = {
        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
        "accept-language": "en-US,en;q=0.9",
        "priority": "u=0, i",
        "referer": "https://www.bseindia.com/markets/equity/eqreports/margin",
        "sec-ch-ua": '"Microsoft Edge";v="159", "Not/A)Brand";v="8", "Chromium";v="159"',
        "sec-ch-ua-mobile": "?0", "sec-ch-ua-platform": '"Windows"',
        "sec-fetch-dest": "document", "sec-fetch-mode": "navigate", "sec-fetch-site": "same-origin", "sec-fetch-user": "?1",
        "upgrade-insecure-requests": "1",
        "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36 Edg/159.0.0.0",
    }

    def bse_table_from_zip(content, d):
        """code -> symbol. The zip holds the day's .xls and sometimes the next day's, with different column names."""
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            names = sorted((n for n in z.namelist() if n.lower().endswith((".xls", ".xlsx"))),
                           key=lambda n: (f"var{d:%d%m%y}" not in n.lower(), n))
            for n in names:
                dfv = pd.read_excel(io.BytesIO(z.read(n)), dtype=str)
                low = {str(c).strip().lower(): c for c in dfv.columns}
                code_c = next((low[k] for k in ("security_code", "scrip_code", "security code") if k in low), None)
                name_c = next((low[k] for k in ("securityname", "scripname", "security name") if k in low), None)
                if code_c is None or name_c is None:
                    continue
                tab = {}
                for c, s_ in zip(dfv[code_c], dfv[name_c]):
                    c, s_ = re.sub(r"\.0$", "", str(c).strip()), str(s_).strip()
                    if c and c.lower() != "nan" and s_ and s_.lower() != "nan":
                        tab.setdefault(c, s_)
                if tab:
                    return tab
        return None

    def get_bse_symbol_table():
        """-> (table or None, text about the file used / the problem)."""
        os.makedirs(BSE_VAR_DIR, exist_ok=True)
        today_d = datetime.now().date()
        problems = []
        for i in range(8):                                             # today, then the earlier days
            d = today_d - timedelta(days=i)
            if d.weekday() >= 5:
                continue
            url = f"https://www.bseindia.com/BSEDATA/margins/VAR{d:%d%m%y}.zip"
            try:
                r = requests.get(url, headers=BSE_VAR_HEADERS, timeout=90)
            except Exception as ex:
                problems.append(f"{d:%d-%m-%Y}: {type(ex).__name__}")
                print(f"   BSE VaR {d:%d-%m-%Y}: no answer ({ex})")
                continue
            print(f"   BSE VaR {d:%d-%m-%Y}: HTTP {r.status_code}, {len(r.content):,} bytes")
            if r.status_code == 200 and r.content[:2] == b"PK":
                try:
                    tab = bse_table_from_zip(r.content, d)
                except Exception as ex:
                    tab = None
                    problems.append(f"{d:%d-%m-%Y}: unreadable ({ex})")
                if tab:
                    with open(os.path.join(BSE_VAR_DIR, f"VAR{d:%d%m%y}.zip"), "wb") as fz:
                        fz.write(r.content)
                    for old in sorted(os.listdir(BSE_VAR_DIR), reverse=True)[10:]:      # keep the last ~10 saved zips
                        try:
                            os.remove(os.path.join(BSE_VAR_DIR, old))
                        except Exception:
                            pass
                    return tab, (None if i == 0 else f"BSE VaR file of {d:%d-%m-%Y} was used for the symbols "
                                                     f"(the file of {today_d:%d-%m-%Y} was not available)")
        # nothing could be downloaded: the newest zip saved on an earlier day
        saved = sorted((x for x in os.listdir(BSE_VAR_DIR) if re.match(r"VAR\d{6}\.zip$", x, re.I)),
                       key=lambda x: datetime.strptime(x[3:9], "%d%m%y"), reverse=True)
        for x in saved:
            dd = datetime.strptime(x[3:9], "%d%m%y").date()
            try:
                with open(os.path.join(BSE_VAR_DIR, x), "rb") as fz:
                    tab = bse_table_from_zip(fz.read(), dd)
                if tab:
                    return tab, f"BSE VaR file could not be downloaded - the saved file of {dd:%d-%m-%Y} was used for the symbols"
            except Exception:
                continue
        return None, "no VaR file"

    if df1_bse.empty:
        bse_notes.append("No BSE CODES were found in PositionBook, so no data of BSE is in this e-mail.")
        print("BSE: no BSE rows in the PositionBook - nothing to compare")
    elif not bse_txt:
        bse_notes.append("BSE cash check was NOT done: the file KAMB_BSE_CASH_POS_NRML_<date>.txt was not found "
                         "(PositionBook has BSE rows).")
        print("BSE: cash file not found - not compared")
    else:
        # file: first line is a title, then  ClientID, BSE, SecurityCode, NetQty, ...
        try:
            tx = pd.read_csv(bse_txt, header=None, dtype=str, skiprows=1)
            tx = tx.iloc[:, [0, 2, 3]]
        except (pd.errors.EmptyDataError, IndexError):
            tx = pd.DataFrame(columns=[0, 2, 3])
        tx.columns = ['ClientID', 'SecurityCode', 'NetQty']
        tx['SecurityCode'] = tx['SecurityCode'].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)

        table, var_note = get_bse_symbol_table()
        if table is None:
            bse_notes.append("BSE cash check was NOT done: no BSE VaR file could be downloaded and no earlier file is saved, "
                             "so the BSE security codes could not be matched with symbols (No symbol / no VaR file found).")
            print("BSE: no VaR file - not compared")
        else:
            if var_note:
                print(f"BSE: {var_note}")                       # only in the run log - not in the e-mail
            tx['Symbol'] = tx['SecurityCode'].map(table)
            nomap = sorted(set(tx.loc[tx['Symbol'].isna(), 'SecurityCode']))
            if nomap:
                bse_notes.append("No symbol found in the BSE VaR file for security code(s): " + ", ".join(nomap)
                                 + " (these were compared by the code itself).")
                tx['Symbol'] = tx['Symbol'].fillna(tx['SecurityCode'])
            df2_bse_cash = tx[['ClientID', 'Symbol', 'NetQty']].copy()

            df1_b = df1_bse.fillna(0).copy()
            df2_b = df2_bse_cash.fillna(0)
            for col in ['ClientID', 'Symbol']:
                df1_b[col] = df1_b[col].astype(str).str.strip().str.lower().apply(lambda x: re.sub(r'[^a-z0-9]', '', x))
                df2_b[col] = df2_b[col].astype(str).str.strip().str.lower().apply(lambda x: re.sub(r'[^a-z0-9]', '', x))
            df1_b['NetQty'] = pd.to_numeric(df1_b['NetQty'], errors='coerce').fillna(0)
            df2_b['NetQty'] = pd.to_numeric(df2_b['NetQty'], errors='coerce').fillna(0)
            df1_b = df1_b.reset_index(drop=True)
            df2_b = df2_b.reset_index(drop=True)

            def rows_equal_bse(r1, r2):
                return is_equal_str(r1['Symbol'], r2['Symbol']) and float(r1['NetQty']) == float(r2['NetQty'])

            header_display_b = "PositionBook"
            noheader_display_b = clean_name(bse_txt)
            mismatch_rows_bse = []
            for client in set(df1_b['ClientID']).union(df2_b['ClientID']):
                grp1 = df1_b[df1_b['ClientID'] == client]
                grp2 = df2_b[df2_b['ClientID'] == client]
                used = set()
                for i1, r1 in grp1.iterrows():
                    for i2, r2 in grp2.iterrows():
                        if i2 in used:
                            continue
                        if rows_equal_bse(r1, r2):
                            used.add(i2)
                            break
                for i1, r1 in grp1.iterrows():
                    if any(rows_equal_bse(r1, grp2.loc[i]) for i in used if i in grp2.index):
                        continue
                    matched = False
                    for i2, r2 in grp2.iterrows():
                        if i2 in used:
                            continue
                        diffs = []
                        if not is_equal_str(r1['Symbol'], r2['Symbol']):
                            diffs.append(f"Symbol: {header_display_b}={r1['Symbol']} | {noheader_display_b}={r2['Symbol']}")
                        if float(r1['NetQty']) != float(r2['NetQty']):
                            diffs.append(f"NetQty: {header_display_b}={r1['NetQty']} | {noheader_display_b}={r2['NetQty']}")
                        if diffs:
                            mismatch_rows_bse.append({
                                'Headerfile_Row(file1)': i1 + 2, 'Withoutheaderfile_Row(file2)': i2 + 2,
                                'ClientID': client, 'Mismatch': 'Values differ', 'Differences': "; ".join(diffs)})
                            used.add(i2)
                            matched = True
                            break
                    if not matched:
                        mismatch_rows_bse.append({
                            'Headerfile_Row(file1)': i1 + 2, 'Withoutheaderfile_Row(file2)': '',
                            'ClientID': client, 'Mismatch': f"Record not exist in {noheader_display_b} File", 'Differences': ''})
                for i2, r2 in grp2.iterrows():
                    if i2 not in used:
                        mismatch_rows_bse.append({
                            'Headerfile_Row(file1)': '', 'Withoutheaderfile_Row(file2)': i2 + 2,
                            'ClientID': client, 'Mismatch': f"Record not exist in {header_display_b} File", 'Differences': ''})

            bse_output = os.path.join(folder_path, f"Mismatched_BSE_CASH_KAMBALA_{today_str}.xlsx")
            df_out_bse = pd.DataFrame(mismatch_rows_bse)
            df_out_bse.rename(columns={
                'Headerfile_Row(file1)': f"Mismatched Row in {header_display_b}",
                'Withoutheaderfile_Row(file2)': f"Mismatched Row in {noheader_display_b} File"}, inplace=True)
            if not df_out_bse.empty:
                df_out_bse["Identification by Auto"] = "Virtual ID"
                if risk_file:
                    try:
                        df_rk = pd.read_csv(risk_file, dtype=str) if risk_file.endswith('.csv') else pd.read_excel(risk_file, dtype=str)
                        df_rk.columns = df_rk.columns.str.strip().str.upper()
                        if "ACCOUNTID" in df_rk.columns:
                            rk_ids = set(df_rk["ACCOUNTID"].astype(str).str.strip().str.lower())
                            df_out_bse["Identification by Auto"] = df_out_bse["ClientID"].astype(str).str.strip().str.lower().apply(
                                lambda cid: "Exists in Risk Report" if cid in rk_ids else "Virtual ID")
                    except Exception as ex:
                        print(f"⚠ BSE: Risk Report not used for the Identification column ({ex})")
                print("⚠️ BSE CASH mismatches found")
            else:
                df_out_bse = pd.DataFrame([{"Message": "No mismatch found"}])
                print("✅ No BSE CASH mismatch found!")
            df_out_bse.to_excel(bse_output, index=False)
            wb = load_workbook(bse_output); ws = wb.active
            for col in ws.columns:
                ml = max(len(str(c.value)) if c.value else 0 for c in col)
                ws.column_dimensions[col[0].column_letter].width = ml + 5
            wb.save(bse_output)
            print(f"✅ BSE comparison done → {os.path.basename(bse_output)}")
except Exception as _bse_err:                                  # never stops the run - the e-mail says what happened
    bse_output = None
    bse_notes.append(f"BSE cash check could not be completed ({type(_bse_err).__name__}: {_bse_err}).")
    print(f"⚠ BSE cash check failed: {_bse_err}")







import shutil
from email.message import EmailMessage
import smtplib
import os
import re

# ============================================================
# 🔍 Extract date from the TXT file names (e.g. _11022025.txt)
# ============================================================

def extract_date_from_filename(filename):
    m = re.search(r'(\d{8})', filename)
    if m:
        d = m.group(1)
        return f"{d[0:2]}-{d[2:4]}-{d[4:8]}"
    return today_str  # fallback

# pick date from FO file (or BSEF/CASH if needed)
date_from_file = extract_date_from_filename(os.path.basename(fo_txt))

# Backup folder base path
backup_base = r"C:\FILES CHECKING POSITIONBOOK\BACKUP FILES AUTOMATED"

# Today's subfolder inside backup path (based on file date)
backup_folder = os.path.join(backup_base, date_from_file)
os.makedirs(backup_folder, exist_ok=True)

print(f"📁 Backup folder created: {backup_folder}")

# ============================================================
# 📎 EMAIL SENDING – attach all 3 mismatch files
# ============================================================

smtp_server = "smtp3.netcore.co.in"
smtp_port = 587
sender_email = "kartavya.dhillon@mastertrust.co.in"
password = "$Kartavya25*"

to_emails = ["kaushik.jana@mastertrust.co.in"]      # FILES CHECK POSITIONBOOK
cc_emails = ["rms_del@mastertrust.co.in","rms_chd@mastertrust.co.in"]

bse_note_text = ("\n" + "\n".join("Note: " + n for n in bse_notes) + "\n") if bse_notes else ""
subject = f"Reconciliation of Positions - NFO, BFO, MTFS, BSE"
body = f"""\
Hi Team,

Please find attached the mismatched files for {date_from_file}.
{bse_note_text}
Regards,
Kartavya Dhillon
Master Capital Services Ltd
📞 011-66331000 | Ext. 84
"""

msg = EmailMessage()
msg['From'] = sender_email
msg['To'] = ", ".join(to_emails)
msg['CC'] = ", ".join(cc_emails)
msg['Subject'] = subject
msg.set_content(body)

# Attach the three mismatch files
attachments = [file_out_nfo, file_out_bfo, cash_output] + ([bse_output] if bse_output else [])

for f in attachments:
    if os.path.exists(f):
        with open(f, "rb") as ff:
            msg.add_attachment(
                ff.read(),
                maintype='application',
                subtype='vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                filename=os.path.basename(f)
            )
        print(f"📎 Attached: {os.path.basename(f)}")
    else:
        print(f"⚠️ Attachment missing: {f}")

try:
    with smtplib.SMTP(smtp_server, smtp_port) as server:
        server.starttls()
        server.login(sender_email, password)
        server.send_message(msg)
    print("✅ Email sent successfully!")
except Exception as e:
    print(f"⚠️ Email failed: {e}")

# ============================================================
# 🗃️ BACKUP FILES BEFORE DELETE
# ============================================================

files_to_backup = [
    fo_txt, bsef_txt, cash_txt, bse_txt,
    position_book_path,
    file_out_nfo, file_out_bfo, cash_output, bse_output,
    risk_file, ms_file
]

for f in files_to_backup:
    if f and os.path.exists(f):
        try:
            shutil.copy(f, backup_folder)
            print(f"✅ Backup copied: {os.path.basename(f)}")
        except Exception as e:
            print(f"⚠️ Backup failed for {f}: {e}")

print("✅ Backup completed")

# ============================================================
# 🧹 DELETE everything except .py files
# ============================================================

for f in os.listdir(folder_path):
    full = os.path.join(folder_path, f)
    if os.path.isfile(full) and not (f.lower().endswith(".py") or f.lower().endswith(".bat")):

        try:
            os.remove(full)
            print(f"🗑️ Deleted: {f}")
        except:
            print(f"⚠️ Could not delete: {f}")

print("✅ Cleanup completed — .py and .bat files preserved")


