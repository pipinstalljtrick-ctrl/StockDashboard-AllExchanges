"""
S&P 500 Stock Dashboard - Simple Table View
Shows: Last Close, YTD Change, 1Y Change, 5Y Change
"""

import streamlit as st
import pandas as pd
import yfinance as yf
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
import warnings
warnings.filterwarnings('ignore')

st.set_page_config(
    page_title="S&P 500 Dashboard",
    page_icon="ðŸ“ˆ",
    layout="wide"
)

# Full S&P 500 tickers list (as of 2024)
SP500_TICKERS = [
    "A", "AAL", "AAPL", "ABBV", "ABNB", "ABT", "ACGL", "ACN", "ADBE", "ADI",
    "ADM", "ADP", "ADSK", "AEE", "AEP", "AES", "AFL", "AIG", "AIZ", "AJG",
    "AKAM", "ALB", "ALGN", "ALL", "ALLE", "AMAT", "AMCR", "AMD", "AME", "AMGN",
    "AMP", "AMT", "AMZN", "ANET", "AON", "AOS", "APA", "APD", "APH",
    "APTV", "ARE", "ATO", "AVB", "AVGO", "AVY", "AWK", "AXON", "AXP", "AZO",
    "BA", "BAC", "BALL", "BAX", "BBWI", "BBY", "BDX", "BEN", "BF-B", "BG",
    "BIIB", "BIO", "BK", "BKNG", "BKR", "BLDR", "BLK", "BMY", "BR", "BRK-B",
    "BRO", "BSX", "BWA", "BX", "BXP", "C", "CAG", "CAH", "CARR", "CAT",
    "CB", "CBOE", "CBRE", "CCI", "CCL", "CDNS", "CDW", "CE", "CEG", "CF",
    "CFG", "CHD", "CHRW", "CHTR", "CI", "CINF", "CL", "CLX", "CMCSA", "CME",
    "CMG", "CMI", "CMS", "CNC", "CNP", "COF", "COO", "COP", "COR", "COST",
    "CPAY", "CPB", "CPRT", "CPT", "CRL", "CRM", "CRWD", "CSCO", "CSGP", "CSX",
    "CTAS", "CTRA", "CTSH", "CTVA", "CVS", "CVX", "CZR", "D", "DAL",
    "DAY", "DD", "DE", "DECK", "DG", "DGX", "DHI", "DHR", "DIS",
    "DLR", "DLTR", "DOC", "DOV", "DOW", "DPZ", "DRI", "DTE", "DUK", "DVA",
    "DVN", "DXCM", "EA", "EBAY", "ECL", "ED", "EFX", "EG", "EIX", "EL",
    "ELV", "EMN", "EMR", "ENPH", "EOG", "EPAM", "EQIX", "EQR", "EQT", "ES",
    "ESS", "ETN", "ETR", "EVRG", "EW", "EXC", "EXPD", "EXPE", "EXR", "F",
    "FANG", "FAST", "FCX", "FDS", "FDX", "FE", "FFIV", "FI", "FICO", "FIS",
    "FITB", "FMC", "FOX", "FOXA", "FRT", "FSLR", "FTNT", "FTV", "GD",
    "GDDY", "GE", "GEHC", "GEN", "GEV", "GILD", "GIS", "GL", "GLW", "GM",
    "GNRC", "GOOG", "GOOGL", "GPC", "GPN", "GRMN", "GS", "GWW", "HAL", "HAS",
    "HBAN", "HCA", "HD", "HIG", "HII", "HLT", "HOLX", "HON", "HPE",
    "HPQ", "HRL", "HSIC", "HST", "HSY", "HUBB", "HUM", "HWM", "IBM", "ICE",
    "IDXX", "IEX", "IFF", "ILMN", "INCY", "INTC", "INTU", "INVH", "IP", "IPG",
    "IQV", "IR", "IRM", "ISRG", "IT", "ITW", "IVZ", "J", "JBHT", "JBL",
    "JCI", "JKHY", "JNJ", "JPM", "K", "KDP", "KEY", "KEYS", "KHC",
    "KIM", "KKR", "KLAC", "KMB", "KMI", "KMX", "KO", "KR", "KVUE", "L",
    "LDOS", "LEN", "LH", "LHX", "LIN", "LKQ", "LLY", "LMT", "LNT", "LOW",
    "LRCX", "LULU", "LUV", "LVS", "LW", "LYB", "LYV", "MA", "MAA", "MAR",
    "MAS", "MCD", "MCHP", "MCK", "MCO", "MDLZ", "MDT", "MET", "META", "MGM",
    "MHK", "MKC", "MKTX", "MLM", "MMC", "MMM", "MNST", "MO", "MOH", "MOS",
    "MPC", "MPWR", "MRK", "MRNA", "MS", "MSCI", "MSFT", "MSI", "MTB",
    "MTCH", "MTD", "MU", "NCLH", "NDAQ", "NDSN", "NEE", "NEM", "NFLX", "NI",
    "NKE", "NOC", "NOW", "NRG", "NSC", "NTAP", "NTRS", "NUE", "NVDA", "NVR",
    "NWS", "NWSA", "NXPI", "O", "ODFL", "OKE", "OMC", "ON", "ORCL", "ORLY",
    "OTIS", "OXY", "PANW", "PAYC", "PAYX", "PCAR", "PCG", "PEG", "PEP",
    "PFE", "PFG", "PG", "PGR", "PH", "PHM", "PKG", "PLD", "PM", "PNC",
    "PNR", "PNW", "PODD", "POOL", "PPG", "PPL", "PRU", "PSA", "PSX", "PTC",
    "PWR", "PYPL", "QCOM", "QRVO", "RCL", "REG", "REGN", "RF", "RJF", "RL",
    "RMD", "ROK", "ROL", "ROP", "ROST", "RSG", "RTX", "RVTY", "SBAC", "SBUX",
    "SCHW", "SHW", "SJM", "SLB", "SMCI", "SNA", "SNPS", "SO", "SOLV", "SPG",
    "SPGI", "SRE", "STE", "STLD", "STT", "STX", "STZ", "SWK", "SWKS", "SYF",
    "SYK", "SYY", "T", "TAP", "TDG", "TDY", "TECH", "TEL", "TER", "TFC",
    "TFX", "TGT", "TJX", "TMO", "TMUS", "TPR", "TRGP", "TRMB", "TROW", "TRV",
    "TSCO", "TSLA", "TSN", "TT", "TTWO", "TXN", "TXT", "TYL", "UAL", "UBER",
    "UDR", "UHS", "ULTA", "UNH", "UNP", "UPS", "URI", "USB", "V", "VICI",
    "VLO", "VLTO", "VMC", "VRSK", "VRSN", "VRTX", "VST", "VTR", "VTRS", "VZ",
    "WAB", "WAT", "WBD", "WDC", "WEC", "WELL", "WFC", "WM", "WMB", "WMT",
    "WRB", "WST", "WTW", "WY", "WYNN", "XEL", "XOM", "XYL", "YUM", "ZBH",
    "ZBRA", "ZTS"
]


def get_stock_data(ticker):
    """Fetch stock data for a single ticker."""
    try:
        stock = yf.Ticker(ticker)
        hist = stock.history(period="5y")
        
        if hist.empty or len(hist) < 5:
            return None
        
        # Make index timezone-naive for comparison
        hist.index = hist.index.tz_localize(None)
        
        # Current price
        last_close = float(hist['Close'].iloc[-1])
        
        # YTD change
        current_year = datetime.now().year
        ytd_data = hist[hist.index.year == current_year]
        if not ytd_data.empty and len(ytd_data) > 0:
            ytd_start_price = float(ytd_data['Close'].iloc[0])
            ytd_change = ((last_close - ytd_start_price) / ytd_start_price) * 100
        else:
            ytd_change = 0.0
        
        # 1 year change
        one_year_ago = datetime.now() - timedelta(days=365)
        hist_1y = hist[hist.index >= one_year_ago]
        if not hist_1y.empty and len(hist_1y) > 0:
            one_year_price = float(hist_1y['Close'].iloc[0])
            one_year_change = ((last_close - one_year_price) / one_year_price) * 100
        else:
            one_year_change = 0.0
        
        # 5 year change
        five_year_price = float(hist['Close'].iloc[0])
        five_year_change = ((last_close - five_year_price) / five_year_price) * 100
        
        return {
            'Ticker': ticker,
            'Last Close': round(last_close, 2),
            'YTD %': round(ytd_change, 2),
            '1Y %': round(one_year_change, 2),
            '5Y %': round(five_year_change, 2)
        }
    except Exception as e:
        return None


@st.cache_data(ttl=300, show_spinner=False)
def fetch_all_stocks(tickers):
    """Fetch all stock data in parallel."""
    results = []
    
    with ThreadPoolExecutor(max_workers=15) as executor:
        futures = {executor.submit(get_stock_data, ticker): ticker for ticker in tickers}
        
        for future in as_completed(futures):
            try:
                result = future.result(timeout=30)
                if result:
                    results.append(result)
            except Exception:
                pass
    
    return pd.DataFrame(results) if results else pd.DataFrame()


def color_change(val):
    """Color positive values green, negative red."""
    if pd.isna(val):
        return ''
    color = '#00c853' if val > 0 else '#ff1744' if val < 0 else '#ffffff'
    return f'color: {color}'


# Header
st.title("ðŸ“ˆ S&P 500 Dashboard")
st.markdown(f"Real-time stock data from Yahoo Finance â€¢ **{len(SP500_TICKERS)} tickers**")

# Refresh button
col1, col2 = st.columns([1, 5])
with col1:
    if st.button("ðŸ”„ Refresh", type="primary"):
        st.cache_data.clear()
        st.rerun()

# Progress placeholder
progress_placeholder = st.empty()
progress_placeholder.info(f"â³ Loading {len(SP500_TICKERS)} S&P 500 stocks... This may take a moment on first load.")

# Load data
df = fetch_all_stocks(SP500_TICKERS)

# Clear progress message
progress_placeholder.empty()

if not df.empty and len(df) > 0:
    # Sort by ticker
    df = df.sort_values('Ticker').reset_index(drop=True)
    
    # Display metrics
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Stocks Loaded", f"{len(df)}/{len(SP500_TICKERS)}")
    with col2:
        avg_ytd = df['YTD %'].mean()
        st.metric("Avg YTD", f"{avg_ytd:.1f}%")
    with col3:
        gainers = len(df[df['YTD %'] > 0])
        st.metric("YTD Gainers", gainers)
    with col4:
        losers = len(df[df['YTD %'] < 0])
        st.metric("YTD Losers", losers)
    
    st.divider()
    
    # Style and display table
    styled_df = df.style.applymap(
        color_change, 
        subset=['YTD %', '1Y %', '5Y %']
    ).format({
        'Last Close': '${:.2f}',
        'YTD %': '{:+.2f}%',
        '1Y %': '{:+.2f}%',
        '5Y %': '{:+.2f}%'
    }, na_rep='-')
    
    st.dataframe(styled_df, use_container_width=True, height=600)
    
    # Download button
    csv = df.to_csv(index=False)
    st.download_button("ðŸ“¥ Download CSV", csv, "sp500_data.csv", "text/csv")
else:
    st.error("Failed to load stock data. Please try refreshing.")
    st.info("Tip: Yahoo Finance API may be rate-limiting. Wait a minute and try again.")

st.caption(f"Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")


