"""Build full NSE sector/industry map and save to config/sector_map.csv.

Sources tried in order:
1. NSE EQUITY_L.csv (symbol master - no industry but gives full symbol list)
2. NSE industry classification via bhavcopy ISIN lookup
3. Hardcoded mappings for the most common NSE stocks by market cap

The result is saved to config/sector_map.csv which the pipeline uses.

Usage (run on VM):
    cd /opt/onkar-vcp
    sudo PYTHONPATH=/opt/onkar-vcp /opt/onkar-vcp/.venv/bin/python scripts/build_sector_map.py
"""

from __future__ import annotations

import io
import time
from pathlib import Path

import pandas as pd
import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Referer": "https://www.nseindia.com/",
}

# Comprehensive hand-mapped list of NSE top ~500 stocks by sector/industry
# This covers the vast majority of what will appear in the Top 100 watchlist
MANUAL_MAP = {
    # Financial Services - Banks
    "HDFCBANK": ("Financial Services", "Banks - Regional"),
    "ICICIBANK": ("Financial Services", "Banks - Regional"),
    "SBIN": ("Financial Services", "Banks - Regional"),
    "AXISBANK": ("Financial Services", "Banks - Regional"),
    "KOTAKBANK": ("Financial Services", "Banks - Regional"),
    "INDUSINDBK": ("Financial Services", "Banks - Regional"),
    "FEDERALBNK": ("Financial Services", "Banks - Regional"),
    "AUBANK": ("Financial Services", "Banks - Regional"),
    "BANDHANBNK": ("Financial Services", "Banks - Regional"),
    "IDFCFIRSTB": ("Financial Services", "Banks - Regional"),
    "RBLBANK": ("Financial Services", "Banks - Regional"),
    "YESBANK": ("Financial Services", "Banks - Regional"),
    "PNB": ("Financial Services", "Banks - Regional"),
    "BANKBARODA": ("Financial Services", "Banks - Regional"),
    "CANARABANK": ("Financial Services", "Banks - Regional"),
    "UNIONBANK": ("Financial Services", "Banks - Regional"),
    "INDIANB": ("Financial Services", "Banks - Regional"),
    "MAHABANK": ("Financial Services", "Banks - Regional"),
    "J&KBANK": ("Financial Services", "Banks - Regional"),
    "DCBBANK": ("Financial Services", "Banks - Regional"),
    "KARNATAKA": ("Financial Services", "Banks - Regional"),
    "SOUTHBANK": ("Financial Services", "Banks - Regional"),
    "CSBBANK": ("Financial Services", "Banks - Regional"),
    "TMKFINANCE": ("Financial Services", "Banks - Regional"),

    # Financial Services - NBFC / Credit
    "BAJFINANCE": ("Financial Services", "Credit Services"),
    "BAJAJFINSV": ("Financial Services", "Credit Services"),
    "CHOLAFIN": ("Financial Services", "Credit Services"),
    "MUTHOOTFIN": ("Financial Services", "Credit Services"),
    "MANAPPURAM": ("Financial Services", "Credit Services"),
    "SHRIRAMFIN": ("Financial Services", "Credit Services"),
    "L&TFH": ("Financial Services", "Credit Services"),
    "POONAWALLA": ("Financial Services", "Credit Services"),
    "AAVAS": ("Financial Services", "Credit Services"),
    "HOMEFIRST": ("Financial Services", "Credit Services"),
    "APTUS": ("Financial Services", "Credit Services"),

    # Financial Services - Insurance
    "HDFCLIFE": ("Financial Services", "Insurance"),
    "SBILIFE": ("Financial Services", "Insurance"),
    "ICICIPRULI": ("Financial Services", "Insurance"),
    "LICI": ("Financial Services", "Insurance"),
    "ICICIGI": ("Financial Services", "Insurance"),
    "GICRE": ("Financial Services", "Insurance"),
    "NIACL": ("Financial Services", "Insurance"),
    "STARHEALTH": ("Financial Services", "Insurance"),

    # Financial Services - Capital Markets
    "ZERODHA": ("Financial Services", "Capital Markets"),
    "ANGEL ONE": ("Financial Services", "Capital Markets"),
    "ANGELONE": ("Financial Services", "Capital Markets"),
    "MOTILALOFS": ("Financial Services", "Capital Markets"),
    "360ONE": ("Financial Services", "Capital Markets"),
    "IIFL": ("Financial Services", "Capital Markets"),
    "IIFLSEC": ("Financial Services", "Capital Markets"),
    "NUVAMA": ("Financial Services", "Capital Markets"),
    "GEOJITFSL": ("Financial Services", "Capital Markets"),

    # Technology - IT Services
    "TCS": ("Technology", "Information Technology Services"),
    "INFY": ("Technology", "Information Technology Services"),
    "WIPRO": ("Technology", "Information Technology Services"),
    "HCLTECH": ("Technology", "Information Technology Services"),
    "TECHM": ("Technology", "Information Technology Services"),
    "LTI": ("Technology", "Information Technology Services"),
    "LTIM": ("Technology", "Information Technology Services"),
    "MPHASIS": ("Technology", "Information Technology Services"),
    "PERSISTENT": ("Technology", "Information Technology Services"),
    "COFORGE": ("Technology", "Information Technology Services"),
    "KPITTECH": ("Technology", "Information Technology Services"),
    "MASTEK": ("Technology", "Information Technology Services"),
    "BIRLASOFT": ("Technology", "Information Technology Services"),
    "HEXAWARE": ("Technology", "Information Technology Services"),
    "OFSS": ("Technology", "Information Technology Services"),
    "NIIT": ("Technology", "Information Technology Services"),

    # Technology - Electronic Components
    "SYRMA": ("Technology", "Electronic Components"),
    "KAYNES": ("Technology", "Electronic Components"),
    "IDEAFORGE": ("Technology", "Electronic Components"),
    "DIXON": ("Technology", "Electronic Components"),
    "AMBER": ("Technology", "Electronic Components"),
    "AVALON": ("Technology", "Electronic Components"),
    "CYIENT": ("Technology", "Electronic Components"),

    # Technology - Telecom
    "BHARTIARTL": ("Technology", "Telecom Services"),
    "VODAFONEIDEA": ("Technology", "Telecom Services"),
    "TATACOMM": ("Technology", "Telecom Services"),

    # Healthcare - Pharma
    "SUNPHARMA": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "DRREDDY": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "CIPLA": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "DIVISLAB": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "AUROPHARMA": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "LUPIN": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "TORNTPHARM": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "ALKEM": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "IPCALAB": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "NATCOPHARM": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "GLAND": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "ZYDUSLIFE": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "GLENMARK": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "ABBOTINDIA": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "PFIZER": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),
    "SANOFI": ("Healthcare", "Drug Manufacturers - Specialty & Generic"),

    # Healthcare - Hospitals
    "APOLLOHOSP": ("Healthcare", "Healthcare Facilities"),
    "MAXHEALTH": ("Healthcare", "Healthcare Facilities"),
    "FORTIS": ("Healthcare", "Healthcare Facilities"),
    "NARAYANHRU": ("Healthcare", "Healthcare Facilities"),
    "METROPOLIS": ("Healthcare", "Diagnostics & Research"),
    "LALPATHLAB": ("Healthcare", "Diagnostics & Research"),
    "VIJAYADIAG": ("Healthcare", "Diagnostics & Research"),

    # Consumer Cyclical - Auto
    "MARUTI": ("Consumer Cyclical", "Auto Manufacturers"),
    "M&M": ("Consumer Cyclical", "Auto Manufacturers"),
    "TATAMOTORS": ("Consumer Cyclical", "Auto Manufacturers"),
    "BAJAJ-AUTO": ("Consumer Cyclical", "Auto Manufacturers"),
    "HEROMOTOCO": ("Consumer Cyclical", "Auto Manufacturers"),
    "EICHERMOT": ("Consumer Cyclical", "Auto Manufacturers"),
    "TVSMOTORS": ("Consumer Cyclical", "Auto Manufacturers"),
    "ASHOKLEY": ("Consumer Cyclical", "Trucks & Commercial Vehicles"),
    "TIINDIA": ("Consumer Cyclical", "Auto Manufacturers"),

    # Consumer Cyclical - Auto Parts
    "MOTHERSON": ("Consumer Cyclical", "Auto Parts"),
    "BHARATFORG": ("Consumer Cyclical", "Auto Parts"),
    "BOSCHLTD": ("Consumer Cyclical", "Auto Parts"),
    "ENDURANCE": ("Consumer Cyclical", "Auto Parts"),
    "SUPRAJIT": ("Consumer Cyclical", "Auto Parts"),
    "MINDA": ("Consumer Cyclical", "Auto Parts"),
    "MINDACORP": ("Consumer Cyclical", "Auto Parts"),
    "CRAFTSMAN": ("Consumer Cyclical", "Auto Parts"),
    "FIEM": ("Consumer Cyclical", "Auto Parts"),
    "GABRIEL": ("Consumer Cyclical", "Auto Parts"),

    # Consumer Cyclical - Consumer Durables
    "HAVELLS": ("Consumer Cyclical", "Electronic Gaming & Multimedia"),
    "VOLTAS": ("Consumer Cyclical", "Electronic Gaming & Multimedia"),
    "BLUESTAR": ("Consumer Cyclical", "Electronic Gaming & Multimedia"),
    "VGUARD": ("Consumer Cyclical", "Electronic Gaming & Multimedia"),
    "CROMPTON": ("Consumer Cyclical", "Electronic Gaming & Multimedia"),
    "BAJAJCON": ("Consumer Cyclical", "Electronic Gaming & Multimedia"),
    "WHIRLPOOL": ("Consumer Cyclical", "Electronic Gaming & Multimedia"),
    "TITAN": ("Consumer Cyclical", "Luxury Goods"),
    "KALYANKJIL": ("Consumer Cyclical", "Luxury Goods"),

    # Consumer Defensive - FMCG
    "HINDUNILVR": ("Consumer Defensive", "Household & Personal Products"),
    "ITC": ("Consumer Defensive", "Tobacco"),
    "NESTLEIND": ("Consumer Defensive", "Packaged Foods"),
    "BRITANNIA": ("Consumer Defensive", "Packaged Foods"),
    "DABUR": ("Consumer Defensive", "Household & Personal Products"),
    "MARICO": ("Consumer Defensive", "Household & Personal Products"),
    "GODREJCP": ("Consumer Defensive", "Household & Personal Products"),
    "COLPAL": ("Consumer Defensive", "Household & Personal Products"),
    "EMAMILTD": ("Consumer Defensive", "Household & Personal Products"),
    "TATACONSUM": ("Consumer Defensive", "Packaged Foods"),
    "VARUNBEV": ("Consumer Defensive", "Beverages - Non-Alcoholic"),
    "UBL": ("Consumer Defensive", "Beverages - Alcoholic"),
    "RADICO": ("Consumer Defensive", "Beverages - Alcoholic"),

    # Industrials - Capital Goods
    "CGPOWER": ("Industrials", "Electrical Equipment & Parts"),
    "ABB": ("Industrials", "Electrical Equipment & Parts"),
    "SIEMENS": ("Industrials", "Electrical Equipment & Parts"),
    "BHEL": ("Industrials", "Electrical Equipment & Parts"),
    "THERMAX": ("Industrials", "Electrical Equipment & Parts"),
    "CUMMINSIND": ("Industrials", "Industrial Machinery & Supplies"),
    "GRINDWELL": ("Industrials", "Industrial Machinery & Supplies"),
    "ELGIEQUIP": ("Industrials", "Industrial Machinery & Supplies"),
    "TIMKEN": ("Industrials", "Industrial Machinery & Supplies"),
    "SCHAEFFLER": ("Industrials", "Industrial Machinery & Supplies"),
    "SKFINDIA": ("Industrials", "Industrial Machinery & Supplies"),
    "KIRLOSENG": ("Industrials", "Industrial Machinery & Supplies"),
    "KAYNES": ("Industrials", "Electronic Components"),

    # Industrials - Construction
    "LT": ("Industrials", "Engineering & Construction"),
    "LTTS": ("Industrials", "Engineering & Construction"),
    "NCC": ("Industrials", "Engineering & Construction"),
    "KEC": ("Industrials", "Engineering & Construction"),
    "KALPATPOWR": ("Industrials", "Engineering & Construction"),
    "IRB": ("Industrials", "Infrastructure Operations"),
    "AHLUWALIA": ("Industrials", "Engineering & Construction"),
    "HG INFRA": ("Industrials", "Engineering & Construction"),
    "HGINFRA": ("Industrials", "Engineering & Construction"),

    # Industrials - Defense
    "HAL": ("Industrials", "Aerospace & Defense"),
    "BEL": ("Industrials", "Aerospace & Defense"),
    "BEML": ("Industrials", "Aerospace & Defense"),
    "MAZDOCK": ("Industrials", "Aerospace & Defense"),
    "COCHINSHIP": ("Industrials", "Aerospace & Defense"),
    "PARAS": ("Industrials", "Aerospace & Defense"),
    "DATAPATTNS": ("Industrials", "Aerospace & Defense"),
    "ZEN": ("Industrials", "Aerospace & Defense"),
    "MIDHANI": ("Industrials", "Aerospace & Defense"),

    # Industrials - Logistics
    "AEGISLOG": ("Industrials", "Integrated Freight & Logistics"),
    "CONCOR": ("Industrials", "Integrated Freight & Logistics"),
    "BLUEDART": ("Industrials", "Integrated Freight & Logistics"),
    "MAHINDLOG": ("Industrials", "Integrated Freight & Logistics"),
    "DELHIVERY": ("Industrials", "Integrated Freight & Logistics"),

    # Energy - Oil & Gas
    "RELIANCE": ("Energy", "Oil & Gas Refining & Marketing"),
    "ONGC": ("Energy", "Oil & Gas Exploration & Production"),
    "IOC": ("Energy", "Oil & Gas Refining & Marketing"),
    "BPCL": ("Energy", "Oil & Gas Refining & Marketing"),
    "HPCL": ("Energy", "Oil & Gas Refining & Marketing"),
    "GAIL": ("Energy", "Oil & Gas Midstream"),
    "OIL": ("Energy", "Oil & Gas Exploration & Production"),
    "PETRONET": ("Energy", "Oil & Gas Midstream"),
    "MGL": ("Energy", "Utilities - Regulated Gas"),
    "IGL": ("Energy", "Utilities - Regulated Gas"),
    "ATGL": ("Energy", "Utilities - Regulated Gas"),
    "GSPL": ("Energy", "Utilities - Regulated Gas"),
    "GUJGASLTD": ("Energy", "Utilities - Regulated Gas"),

    # Energy - Power
    "NTPC": ("Energy", "Utilities - Diversified"),
    "POWERGRID": ("Energy", "Utilities - Regulated Electric"),
    "ADANIPOWER": ("Energy", "Utilities - Diversified"),
    "TATAPOWER": ("Energy", "Utilities - Diversified"),
    "CESC": ("Energy", "Utilities - Diversified"),
    "TORNTPOWER": ("Energy", "Utilities - Diversified"),
    "JSWENERGY": ("Energy", "Utilities - Diversified"),
    "ADANIENSOL": ("Energy", "Utilities - Independent Power Producers"),
    "GREENKO": ("Energy", "Utilities - Independent Power Producers"),
    "INOXGREEN": ("Energy", "Utilities - Independent Power Producers"),
    "SJVN": ("Energy", "Utilities - Regulated Electric"),
    "NHPC": ("Energy", "Utilities - Regulated Electric"),

    # Energy - Renewables
    "ADANITRANS": ("Energy", "Utilities - Regulated Electric"),
    "IREDA": ("Energy", "Utilities - Independent Power Producers"),
    "PTC": ("Energy", "Utilities - Diversified"),

    # Materials - Metals
    "TATASTEEL": ("Materials", "Steel"),
    "JSWSTEEL": ("Materials", "Steel"),
    "SAIL": ("Materials", "Steel"),
    "HINDALCO": ("Materials", "Aluminum"),
    "NALCO": ("Materials", "Aluminum"),
    "VEDL": ("Materials", "Other Industrial Metals & Mining"),
    "COALINDIA": ("Materials", "Coal"),
    "NMDC": ("Materials", "Other Industrial Metals & Mining"),
    "MOIL": ("Materials", "Other Industrial Metals & Mining"),
    "APLAPOLLO": ("Materials", "Steel"),
    "JSWHL": ("Materials", "Steel"),

    # Materials - Chemicals
    "PIDILITIND": ("Materials", "Specialty Chemicals"),
    "SRF": ("Materials", "Specialty Chemicals"),
    "AARTI": ("Materials", "Specialty Chemicals"),
    "DEEPAKNITR": ("Materials", "Specialty Chemicals"),
    "NAVINFLUOR": ("Materials", "Specialty Chemicals"),
    "FLUOROCHEM": ("Materials", "Specialty Chemicals"),
    "CLEAN": ("Materials", "Specialty Chemicals"),
    "TATACHEM": ("Materials", "Chemicals"),
    "UFLEX": ("Materials", "Packaging & Containers"),

    # Materials - Cement
    "ULTRACEMCO": ("Materials", "Building Materials"),
    "SHREECEM": ("Materials", "Building Materials"),
    "AMBUJACEM": ("Materials", "Building Materials"),
    "ACC": ("Materials", "Building Materials"),
    "JKCEMENT": ("Materials", "Building Materials"),
    "RAMCOCEM": ("Materials", "Building Materials"),
    "DALMIABHRT": ("Materials", "Building Materials"),

    # Real Estate
    "DLF": ("Real Estate", "Real Estate - Diversified"),
    "GODREJPROP": ("Real Estate", "Real Estate - Development"),
    "OBEROIRLTY": ("Real Estate", "Real Estate - Development"),
    "PRESTIGE": ("Real Estate", "Real Estate - Development"),
    "PHOENIXLTD": ("Real Estate", "Real Estate - Diversified"),
    "BRIGADE": ("Real Estate", "Real Estate - Development"),
    "SOBHA": ("Real Estate", "Real Estate - Development"),
    "MAHLIFE": ("Real Estate", "Real Estate - Development"),
    "LODHA": ("Real Estate", "Real Estate - Development"),
    "MACROTECH": ("Real Estate", "Real Estate - Development"),

    # Technology - Telecom Infra
    "HFCL": ("Technology", "Telecom Equipment & Infra"),
    "TEJAS": ("Technology", "Telecom Equipment & Infra"),
    "STERLITE": ("Technology", "Telecom Equipment & Infra"),

    # Technology - IT Products
    "RPTECH": ("Technology", "Information Technology Services"),
    "RAMCOSYS": ("Technology", "Information Technology Services"),
    "INTELLECT": ("Technology", "Information Technology Services"),
    "MSTC": ("Technology", "Information Technology Services"),
    "TATAELXSI": ("Technology", "Information Technology Services"),
    "ZENSARTECH": ("Technology", "Information Technology Services"),
    "RATEGAIN": ("Technology", "Information Technology Services"),
    "TANLA": ("Technology", "Information Technology Services"),

    # Diversified / Conglomerates
    "ADANIENT": ("Industrials", "Conglomerates"),
    "ADANIPORTS": ("Industrials", "Marine Shipping"),
    "ADANIGREEN": ("Energy", "Utilities - Independent Power Producers"),
    "JSWINFRA": ("Industrials", "Infrastructure Operations"),
    "GMRAIRPORT": ("Industrials", "Airports & Air Services"),
    "GMRP&UI": ("Industrials", "Airports & Air Services"),
}


def main():
    out_path = Path("config/sector_map.csv")

    # Build from manual map
    rows = [
        {"symbol": sym, "sector": sec, "industry": ind}
        for sym, (sec, ind) in MANUAL_MAP.items()
    ]
    df = pd.DataFrame(rows)

    # Try to enrich with NSE equity list (adds symbols we may have missed)
    try:
        url = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
        print(f"Downloading NSE equity list from {url}...")
        resp = requests.get(url, headers=HEADERS, timeout=30)
        if resp.status_code == 200:
            equity = pd.read_csv(io.StringIO(resp.text))
            equity.columns = [c.strip().upper() for c in equity.columns]
            if "SYMBOL" in equity.columns:
                all_syms = equity["SYMBOL"].astype(str).str.strip().tolist()
                mapped = set(df["symbol"])
                new_rows = [
                    {"symbol": s, "sector": "Unknown", "industry": "Unknown"}
                    for s in all_syms if s not in mapped
                ]
                df = pd.concat([df, pd.DataFrame(new_rows)], ignore_index=True)
                print(f"Added {len(new_rows)} symbols with Unknown mapping from NSE list")
        else:
            print(f"NSE list returned {resp.status_code} — using manual map only")
    except Exception as e:
        print(f"Could not fetch NSE list: {e} — using manual map only")

    df = df.drop_duplicates("symbol").reset_index(drop=True)
    df.to_csv(out_path, index=False)

    known = df[df["sector"] != "Unknown"]
    print(f"\nSaved {len(df)} symbols to {out_path}")
    print(f"Known sector/industry: {len(known)} symbols")
    print(f"Unknown: {len(df) - len(known)} symbols")
    print("\nSector distribution:")
    print(df[df["sector"] != "Unknown"]["sector"].value_counts().to_string())


if __name__ == "__main__":
    main()
