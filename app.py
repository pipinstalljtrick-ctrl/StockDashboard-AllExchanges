"""
NYSE + NASDAQ Stock Dashboard with AI Portfolio Builder
Features: Stock screener, Monte Carlo VaR, News sentiment analysis
"""

import streamlit as st
import pandas as pd
import numpy as np
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from datetime import datetime, date, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import warnings
warnings.filterwarnings('ignore')

st.set_page_config(page_title="Stock Dashboard + Portfolio Builder", layout="wide")

# Constants
HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
CACHE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_FILE = os.path.join(CACHE_DIR, 'stock_cache.json')
PORTFOLIO_CACHE = os.path.join(CACHE_DIR, 'portfolio_cache.json')
MAX_WORKERS = 25

def create_session():
    session = requests.Session()
    retry = Retry(total=2, backoff_factor=0.1, status_forcelist=[500, 502, 503, 504])
    adapter = HTTPAdapter(max_retries=retry, pool_connections=25, pool_maxsize=25)
    session.mount('http://', adapter)
    session.mount('https://', adapter)
    session.headers.update(HEADERS)
    return session

SESSION = create_session()

# Benford's Law probabilities for first digits 1-9
BENFORD_PROBS = {
    1: 30.1,
    2: 17.6,
    3: 12.5,
    4: 9.7,
    5: 7.9,
    6: 6.7,
    7: 5.8,
    8: 5.1,
    9: 4.6
}

def calculate_benford_score(price):
    """Calculate Benford's Law conformity score based on all digits of the price"""
    if price is None or price <= 0:
        return 50.0
    
    # Get all digits from the price (remove decimal point)
    price_str = str(price).replace('.', '')
    digits = [int(d) for d in price_str if d.isdigit() and d != '0']
    
    if not digits:
        return 50.0
    
    # Calculate average Benford probability across all non-zero digits
    total_prob = sum(BENFORD_PROBS.get(d, 0) for d in digits)
    avg_prob = total_prob / len(digits)
    
    return round(avg_prob, 1)

# Cache for S&P 500 growth rates
_sp500_growth_rates = None

def get_sp500_growth_rates():
    """Fetch S&P 500 (SPY) growth rates for Day%, Week%, Month%, 6Mo%, Year%"""
    global _sp500_growth_rates
    if _sp500_growth_rates is not None:
        return _sp500_growth_rates
    
    try:
        url = 'https://query1.finance.yahoo.com/v8/finance/chart/SPY?interval=1d&range=1y'
        r = SESSION.get(url, timeout=10)
        if r.status_code == 200:
            data = r.json()
            result = data.get('chart', {}).get('result')
            if result:
                closes = result[0].get('indicators', {}).get('quote', [{}])[0].get('close', [])
                valid_closes = [c for c in closes if c is not None]
                if len(valid_closes) > 1:
                    current_price = valid_closes[-1]
                    n = len(valid_closes)
                    
                    day_change = ((current_price - valid_closes[-2]) / valid_closes[-2]) * 100
                    week_idx = min(5, n - 1)
                    week_change = ((current_price - valid_closes[-week_idx]) / valid_closes[-week_idx]) * 100
                    month_idx = min(21, n - 1)
                    month_change = ((current_price - valid_closes[-month_idx]) / valid_closes[-month_idx]) * 100
                    six_month_idx = min(126, n - 1)
                    six_month_change = ((current_price - valid_closes[-six_month_idx]) / valid_closes[-six_month_idx]) * 100
                    year_change = ((current_price - valid_closes[0]) / valid_closes[0]) * 100
                    
                    _sp500_growth_rates = [day_change, week_change, month_change, six_month_change, year_change]
                    return _sp500_growth_rates
    except:
        pass
    return None

def calculate_r_squared(stock_growth_rates, sp500_growth_rates):
    """Calculate R-squared correlation between stock and S&P 500 growth rates"""
    if stock_growth_rates is None or sp500_growth_rates is None:
        return 0.0
    
    if len(stock_growth_rates) != 5 or len(sp500_growth_rates) != 5:
        return 0.0
    
    stock = np.array(stock_growth_rates)
    sp500 = np.array(sp500_growth_rates)
    
    # Calculate correlation coefficient
    correlation = np.corrcoef(stock, sp500)[0, 1]
    
    # Handle NaN (if one array has no variance)
    if np.isnan(correlation):
        return 0.0
    
    # R-squared is correlation squared
    r_squared = correlation ** 2
    
    return round(r_squared * 100, 1)  # Return as percentage

@st.cache_data(ttl=86400)
def get_nyse_tickers():
    try:
        url = 'https://raw.githubusercontent.com/rreichel3/US-Stock-Symbols/main/nyse/nyse_tickers.txt'
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            tickers = [t.strip() for t in r.text.strip().split('\n') if t.strip()]
            return sorted(list(set([t for t in tickers if len(t) <= 5 and t.isalpha()])))
    except:
        pass
    return []

@st.cache_data(ttl=86400)
def get_nasdaq_tickers():
    try:
        url = 'https://raw.githubusercontent.com/rreichel3/US-Stock-Symbols/main/nasdaq/nasdaq_tickers.txt'
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            tickers = [t.strip() for t in r.text.strip().split('\n') if t.strip()]
            return sorted(list(set([t for t in tickers if len(t) <= 5 and t.isalpha()])))
    except:
        pass
    return []

@st.cache_data(ttl=86400)
def get_all_tickers():
    nyse = get_nyse_tickers()
    nasdaq = get_nasdaq_tickers()
    all_tickers = sorted(list(set(nyse + nasdaq)))
    return all_tickers, nyse, nasdaq

def get_stock_data(ticker):
    """Fetch stock data with historical prices"""
    try:
        url = f'https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d&range=1y'
        r = SESSION.get(url, timeout=8)
        if r.status_code != 200:
            return None
        data = r.json()
        result = data.get('chart', {}).get('result')
        if not result:
            return None
        meta = result[0].get('meta', {})
        quote = result[0].get('indicators', {}).get('quote', [{}])[0]
        closes = quote.get('close', [])
        if not closes:
            return None
        valid_closes = [c for c in closes if c is not None]
        if len(valid_closes) < 2:
            return None
        current_price = valid_closes[-1]
        n = len(valid_closes)
        day_change = ((current_price - valid_closes[-2]) / valid_closes[-2]) * 100
        week_idx = min(5, n - 1)
        week_change = ((current_price - valid_closes[-week_idx]) / valid_closes[-week_idx]) * 100
        month_idx = min(21, n - 1)
        month_change = ((current_price - valid_closes[-month_idx]) / valid_closes[-month_idx]) * 100
        six_month_idx = min(126, n - 1)
        six_month_change = ((current_price - valid_closes[-six_month_idx]) / valid_closes[-six_month_idx]) * 100
        year_change = ((current_price - valid_closes[0]) / valid_closes[0]) * 100
        
        # Calculate daily returns for VaR
        returns = []
        for i in range(1, len(valid_closes)):
            ret = (valid_closes[i] - valid_closes[i-1]) / valid_closes[i-1]
            returns.append(ret)
        
        # Calculate Benford's Law probability score (price only)
        benford = calculate_benford_score(current_price)
        
        # Calculate R-squared correlation with S&P 500 using growth rates
        stock_growth_rates = [day_change, week_change, month_change, six_month_change, year_change]
        sp500_growth_rates = get_sp500_growth_rates()
        r_squared = calculate_r_squared(stock_growth_rates, sp500_growth_rates)
        
        return {
            'Ticker': ticker,
            'Company': meta.get('shortName', ticker)[:30] if meta.get('shortName') else ticker,
            'Price': round(current_price, 2),
            'Day %': round(day_change, 2),
            'Week %': round(week_change, 2),
            'Month %': round(month_change, 2),
            '6Mo %': round(six_month_change, 2),
            'Year %': round(year_change, 2),
            'Benford %': benford,
            'R2 SPY %': r_squared,
            'Returns': returns,
            'Volatility': np.std(returns) * np.sqrt(252) * 100 if returns else 0
        }
    except Exception:
        return None

def get_news_sentiment(ticker):
    """Get news sentiment score using Google News RSS"""
    try:
        url = f'https://news.google.com/rss/search?q={ticker}+stock&hl=en-US&gl=US&ceid=US:en'
        r = requests.get(url, timeout=5)
        if r.status_code == 200:
            # Count positive/negative words in titles
            text = r.text.lower()
            positive = ['surge', 'jump', 'gain', 'rise', 'high', 'bull', 'growth', 'profit', 'beat', 'strong', 'up', 'buy', 'upgrade']
            negative = ['drop', 'fall', 'crash', 'low', 'bear', 'loss', 'miss', 'weak', 'down', 'sell', 'downgrade', 'decline', 'plunge']
            pos_count = sum(text.count(w) for w in positive)
            neg_count = sum(text.count(w) for w in negative)
            total = pos_count + neg_count
            if total > 0:
                return (pos_count - neg_count) / total  # -1 to 1 scale
        return 0
    except:
        return 0

def monte_carlo_var(returns, investment=10000, days=21, simulations=1000, confidence=0.95):
    """Calculate Value at Risk using Monte Carlo simulation"""
    if not returns or len(returns) < 10:
        return 0, 0, []
    
    returns = np.array(returns)
    mean_return = np.mean(returns)
    std_return = np.std(returns)
    
    # Run simulations
    simulated_returns = np.random.normal(mean_return, std_return, (simulations, days))
    portfolio_values = investment * np.cumprod(1 + simulated_returns, axis=1)
    final_values = portfolio_values[:, -1]
    
    # Calculate VaR at confidence level
    var_percentile = np.percentile(final_values, (1 - confidence) * 100)
    var_amount = investment - var_percentile
    expected_return = np.mean(final_values) - investment
    
    return var_amount, expected_return, final_values.tolist()

def calculate_portfolio_score(stock_data, news_sentiment):
    """Calculate composite score for portfolio selection"""
    # Historical growth score (40%)
    growth_score = (
        stock_data.get('Year %', 0) * 0.4 +
        stock_data.get('6Mo %', 0) * 0.3 +
        stock_data.get('Month %', 0) * 0.2 +
        stock_data.get('Week %', 0) * 0.1
    ) / 100
    
    # Normalize to 0-1 (cap at -50% to +100%)
    growth_score = max(0, min(1, (growth_score + 0.5) / 1.5))
    
    # Volatility score - lower is better (30%)
    volatility = stock_data.get('Volatility', 50)
    vol_score = max(0, min(1, 1 - (volatility / 100)))
    
    # News sentiment score (30%)
    sentiment_score = (news_sentiment + 1) / 2  # Convert -1 to 1 to 0 to 1
    
    # Composite score
    composite = growth_score * 0.4 + vol_score * 0.3 + sentiment_score * 0.3
    
    return {
        'Growth Score': round(growth_score * 100, 1),
        'Risk Score': round(vol_score * 100, 1),
        'Sentiment Score': round(sentiment_score * 100, 1),
        'Total Score': round(composite * 100, 1)
    }

def is_cache_valid():
    """Check if cache is valid - refreshes daily at 4:30 PM"""
    try:
        if not os.path.exists(CACHE_FILE):
            return False
        
        with open(CACHE_FILE, 'r') as f:
            cache = json.load(f)
        
        cache_timestamp = cache.get('timestamp')
        if not cache_timestamp:
            return False
        
        cache_time = datetime.fromisoformat(cache_timestamp)
        now = datetime.now()
        
        # Define 4:30 PM refresh time
        refresh_time_today = now.replace(hour=16, minute=30, second=0, microsecond=0)
        
        # If current time is after 4:30 PM today
        if now >= refresh_time_today:
            # Cache is valid only if it was created after 4:30 PM today
            return cache_time >= refresh_time_today
        else:
            # Before 4:30 PM today - cache is valid if created after 4:30 PM yesterday
            refresh_time_yesterday = refresh_time_today - timedelta(days=1)
            return cache_time >= refresh_time_yesterday
    except:
        return False

def load_cache():
    try:
        if os.path.exists(CACHE_FILE) and is_cache_valid():
            with open(CACHE_FILE, 'r') as f:
                cache = json.load(f)
            return cache.get('data', {})
    except:
        pass
    return {}

def save_cache(data_dict):
    try:
        cache = {
            'date': str(date.today()),
            'timestamp': datetime.now().isoformat(),
            'data': data_dict
        }
        with open(CACHE_FILE, 'w') as f:
            json.dump(cache, f)
    except:
        pass

def fetch_stocks(tickers, progress_bar=None, status_text=None):
    cache = load_cache()
    results = []
    tickers_to_fetch = []
    for t in tickers:
        if t in cache:
            results.append(cache[t])
        else:
            tickers_to_fetch.append(t)
    cached_count = len(results)
    if status_text and cached_count:
        status_text.text(f"{cached_count} from cache, fetching {len(tickers_to_fetch)} new...")
    if tickers_to_fetch:
        total = len(tickers_to_fetch)
        done = 0
        last_update = 0
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
            futures = {ex.submit(get_stock_data, t): t for t in tickers_to_fetch}
            for future in as_completed(futures):
                done += 1
                result = future.result()
                if result:
                    results.append(result)
                    # Don't cache Returns array (too large)
                    cache_data = {k: v for k, v in result.items() if k != 'Returns'}
                    cache[result['Ticker']] = cache_data
                if done - last_update >= 20 or done == total:
                    last_update = done
                    if progress_bar:
                        progress_bar.progress(done / total)
                    if status_text:
                        status_text.text(f"Fetching {done}/{total} - Found: {len(results)}")
        save_cache(cache)
    return results

# ==================== MAIN APP ====================

def dashboard_tab():
    """Stock Dashboard Tab"""
    st.header("Stock Dashboard")
    
    if 'data' not in st.session_state:
        st.session_state.data = None
    
    all_tickers, nyse_tickers, nasdaq_tickers = get_all_tickers()
    if not all_tickers:
        st.error("Could not load tickers")
        return
    
    cache = load_cache()
    col1, col2 = st.columns([2, 3])
    with col1:
        if cache:
            st.success(f"{len(cache)} stocks cached (refreshes daily at 4:30 PM)")
        else:
            st.info("No cache - click Load Data (refreshes at 4:30 PM)")
    with col2:
        st.markdown(f"**{len(all_tickers):,} stocks** (NYSE: {len(nyse_tickers):,} | NASDAQ: {len(nasdaq_tickers):,})")
    
    # Sidebar controls
    st.sidebar.header("Dashboard Settings")
    opt = st.sidebar.radio("Load", ["Top 100", "Top 250", "Top 500", "Top 1000", "Top 2500", "All Stocks"], key="dash_load")
    counts = {"Top 100": 100, "Top 250": 250, "Top 500": 500, "Top 1000": 1000, "Top 2500": 2500, "All Stocks": len(all_tickers)}
    tickers = all_tickers[:counts[opt]]
    
    search = st.sidebar.text_input("Search Ticker", "", key="dash_search").upper()
    if search:
        tickers = [t for t in all_tickers if search in t]
    
    sort_by = st.sidebar.selectbox("Sort by", ["Ticker", "Company", "Price", "Day %", "Week %", "Month %", "6Mo %", "Year %", "Benford %", "R2 SPY %"], key="dash_sort")
    sort_asc = st.sidebar.radio("Order", ["Ascending", "Descending"], key="dash_order") == "Ascending"
    st.sidebar.info(f"Will load {len(tickers):,} stocks")
    
    col1, col2, _ = st.columns([1, 1, 4])
    if col1.button("Load Data", type="primary", key="dash_load_btn"):
        progress = st.progress(0)
        status = st.empty()
        start = datetime.now()
        results = fetch_stocks(tickers, progress, status)
        elapsed = (datetime.now() - start).total_seconds()
        progress.empty()
        status.empty()
        st.success(f"Loaded {len(results):,} stocks in {elapsed:.1f}s")
        st.session_state.data = results
    
    if col2.button("Clear Cache", key="dash_clear"):
        if os.path.exists(CACHE_FILE):
            os.remove(CACHE_FILE)
        st.session_state.data = None
        st.rerun()
    
    if st.session_state.data:
        df = pd.DataFrame(st.session_state.data)
        columns = ['Ticker', 'Company', 'Price', 'Day %', 'Week %', 'Month %', '6Mo %', 'Year %', 'Benford %', 'R2 SPY %']
        for col in columns:
            if col not in df.columns:
                df[col] = 0.0
        df = df[columns]
        df = df.sort_values(sort_by, ascending=sort_asc).reset_index(drop=True)
        
        st.divider()
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Loaded", f"{len(df):,}")
        c2.metric("Gainers", len(df[df['Day %'] > 0]))
        c3.metric("Losers", len(df[df['Day %'] < 0]))
        c4.metric("Avg Day", f"{df['Day %'].mean():+.2f}%")
        
        st.dataframe(df, height=500, hide_index=True, column_config={
            "Ticker": st.column_config.TextColumn("Ticker", width=80),
            "Company": st.column_config.TextColumn("Company", width=200),
            "Price": st.column_config.NumberColumn("Price", width=100),
            "Day %": st.column_config.NumberColumn("Day %", width=80),
            "Week %": st.column_config.NumberColumn("Week %", width=80),
            "Month %": st.column_config.NumberColumn("Month %", width=80),
            "6Mo %": st.column_config.NumberColumn("6Mo %", width=80),
            "Year %": st.column_config.NumberColumn("Year %", width=80),
            "Benford %": st.column_config.NumberColumn("Benford %", width=90, help="Benford's Law probability - Higher values (closer to 30%) suggest first digits follow natural distribution. Very low values may indicate anomalies."),
            "R2 SPY %": st.column_config.NumberColumn("R2 SPY %", width=90, help="R-squared correlation with S&P 500. Higher values (closer to 100%) mean the stock moves more closely with the market. Lower values indicate more independent movement."),
        })
        
        st.divider()
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Top 10 Gainers")
            st.dataframe(df.nlargest(10, 'Day %')[['Ticker', 'Company', 'Price', 'Day %']], hide_index=True)
        with c2:
            st.subheader("Top 10 Losers")
            st.dataframe(df.nsmallest(10, 'Day %')[['Ticker', 'Company', 'Price', 'Day %']], hide_index=True)
    else:
        st.info("Click 'Load Data' to fetch stocks")


def portfolio_tab():
    """AI Portfolio Builder Tab"""
    st.header("AI Portfolio Builder")
    st.caption("Builds optimal 10-stock portfolio using historical growth, news sentiment, and Monte Carlo VaR")
    
    if 'portfolio' not in st.session_state:
        st.session_state.portfolio = None
    if 'portfolio_analysis' not in st.session_state:
        st.session_state.portfolio_analysis = None
    
    # Check if data is loaded from dashboard
    if not st.session_state.get('data'):
        st.warning("Please load stocks in the Stock Dashboard tab first, then return here to build your portfolio.")
        st.info("Go to Stock Dashboard tab → Select 'All Stocks' → Click 'Load Data'")
        return
    
    loaded_stocks = st.session_state.data
    st.success(f"Using {len(loaded_stocks):,} stocks loaded from Dashboard")
    
    # Sidebar settings
    st.sidebar.header("Portfolio Settings")
    investment = st.sidebar.number_input("Investment Amount ($)", min_value=1000, max_value=1000000, value=10000, step=1000, key="port_invest")
    risk_tolerance = st.sidebar.select_slider("Risk Tolerance", options=["Conservative", "Moderate", "Aggressive"], value="Moderate", key="port_risk")
    holding_period = st.sidebar.slider("Holding Period (days)", 5, 252, 21, key="port_days")
    confidence = st.sidebar.slider("VaR Confidence Level", 0.90, 0.99, 0.95, 0.01, key="port_conf")
    
    col1, col2 = st.columns([1, 3])
    build_clicked = col1.button("Build Portfolio", type="primary", key="port_build")
    
    if build_clicked:
        # Use tickers from loaded dashboard data
        pool = [s['Ticker'] for s in loaded_stocks]
        
        progress = st.progress(0)
        status = st.empty()
        
        # Step 1: Fetch stock data
        status.text("Step 1/3: Fetching stock data...")
        stock_data = []
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
            futures = {ex.submit(get_stock_data, t): t for t in pool}
            done = 0
            for future in as_completed(futures):
                done += 1
                progress.progress(done / len(pool) * 0.5)
                result = future.result()
                if result and result.get('Returns'):
                    stock_data.append(result)
        
        # Step 2: Get news sentiment for top candidates
        status.text("Step 2/3: Analyzing news sentiment...")
        # Pre-filter to top 50 by growth
        stock_data.sort(key=lambda x: x.get('Year %', 0), reverse=True)
        top_candidates = stock_data[:50]
        
        for i, stock in enumerate(top_candidates):
            progress.progress(0.5 + (i / len(top_candidates) * 0.3))
            sentiment = get_news_sentiment(stock['Ticker'])
            stock['Sentiment'] = sentiment
        
        # Step 3: Calculate scores and select top 10
        status.text("Step 3/3: Running Monte Carlo analysis...")
        scored_stocks = []
        for i, stock in enumerate(top_candidates):
            progress.progress(0.8 + (i / len(top_candidates) * 0.2))
            scores = calculate_portfolio_score(stock, stock.get('Sentiment', 0))
            
            # Apply risk tolerance modifier
            if risk_tolerance == "Conservative":
                scores['Total Score'] = scores['Total Score'] * 0.7 + scores['Risk Score'] * 0.3
            elif risk_tolerance == "Aggressive":
                scores['Total Score'] = scores['Total Score'] * 0.7 + scores['Growth Score'] * 0.3
            
            stock.update(scores)
            scored_stocks.append(stock)
        
        # Sort by total score and pick top 10
        scored_stocks.sort(key=lambda x: x.get('Total Score', 0), reverse=True)
        portfolio = scored_stocks[:10]
        
        # Calculate portfolio-level Monte Carlo VaR
        portfolio_returns = []
        for stock in portfolio:
            if stock.get('Returns'):
                portfolio_returns.extend(stock['Returns'])
        
        if portfolio_returns:
            var_amount, expected_return, simulations = monte_carlo_var(
                portfolio_returns, investment, holding_period, 5000, confidence
            )
        else:
            var_amount, expected_return, simulations = 0, 0, []
        
        progress.empty()
        status.empty()
        
        st.session_state.portfolio = portfolio
        st.session_state.portfolio_analysis = {
            'var': var_amount,
            'expected_return': expected_return,
            'simulations': simulations,
            'investment': investment,
            'holding_period': holding_period,
            'confidence': confidence
        }
        
        st.success("Portfolio built successfully!")
    
    # Display portfolio
    if st.session_state.portfolio:
        portfolio = st.session_state.portfolio
        analysis = st.session_state.portfolio_analysis
        
        st.divider()
        st.subheader("Recommended 10-Stock Portfolio")
        
        # Portfolio metrics
        c1, c2, c3, c4 = st.columns(4)
        avg_growth = np.mean([s.get('Year %', 0) for s in portfolio])
        avg_vol = np.mean([s.get('Volatility', 0) for s in portfolio])
        c1.metric("Avg Year Growth", f"{avg_growth:+.1f}%")
        c2.metric("Avg Volatility", f"{avg_vol:.1f}%")
        c3.metric(f"VaR ({analysis['confidence']*100:.0f}%)", f"${analysis['var']:,.0f}")
        c4.metric("Expected Return", f"${analysis['expected_return']:+,.0f}")
        
        # Portfolio table
        port_df = pd.DataFrame([{
            'Ticker': s['Ticker'],
            'Company': s['Company'],
            'Price': s['Price'],
            'Allocation': f"${analysis['investment']/10:,.0f}",
            'Year %': s['Year %'],
            'Volatility': f"{s.get('Volatility', 0):.1f}%",
            'Growth Score': s.get('Growth Score', 0),
            'Risk Score': s.get('Risk Score', 0),
            'Sentiment': s.get('Sentiment Score', 50),
            'Total Score': s.get('Total Score', 0)
        } for s in portfolio])
        
        st.dataframe(port_df, hide_index=True, height=400)
        
        # Monte Carlo visualization
        st.divider()
        st.subheader("Monte Carlo VaR Analysis")
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown(f"""
            **Investment:** ${analysis['investment']:,}  
            **Holding Period:** {analysis['holding_period']} days  
            **Confidence Level:** {analysis['confidence']*100:.0f}%  
            
            **Value at Risk (VaR):** ${analysis['var']:,.2f}  
            *This means there is a {(1-analysis['confidence'])*100:.0f}% chance of losing more than ${analysis['var']:,.0f} over {analysis['holding_period']} days*
            
            **Expected Return:** ${analysis['expected_return']:+,.2f}
            """)
        
        with col2:
            if analysis['simulations']:
                sim_df = pd.DataFrame({'Final Value': analysis['simulations'][:1000]})
                st.bar_chart(sim_df['Final Value'].value_counts(bins=50).sort_index())
                st.caption("Distribution of simulated portfolio values")
        
        # Individual stock breakdown
        st.divider()
        st.subheader("Stock Analysis Breakdown")
        
        for i, stock in enumerate(portfolio):
            with st.expander(f"{i+1}. {stock['Ticker']} - {stock['Company']} (Score: {stock.get('Total Score', 0):.1f})"):
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Price", f"${stock['Price']}")
                c2.metric("Year Growth", f"{stock['Year %']:+.1f}%")
                c3.metric("Volatility", f"{stock.get('Volatility', 0):.1f}%")
                c4.metric("Sentiment", f"{stock.get('Sentiment Score', 50):.0f}/100")
                
                # Individual stock VaR
                if stock.get('Returns'):
                    ind_var, ind_exp, _ = monte_carlo_var(
                        stock['Returns'], 
                        analysis['investment'] / 10, 
                        analysis['holding_period'],
                        1000,
                        analysis['confidence']
                    )
                    st.markdown(f"**Individual VaR:** ${ind_var:,.2f} | **Expected:** ${ind_exp:+,.2f}")


def main():
    st.title("Stock Dashboard + Portfolio Builder")
    
    # Create tabs
    tab1, tab2 = st.tabs(["Stock Dashboard", "AI Portfolio Builder"])
    
    with tab1:
        dashboard_tab()
    
    with tab2:
        portfolio_tab()


if __name__ == "__main__":
    main()
