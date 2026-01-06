# S&P 500 Dashboard

A simple Streamlit dashboard showing S&P 500 stock performance data.

## Features

- **500+ S&P 500 stocks** with real-time data from Yahoo Finance
- **Performance metrics**: Last Close, YTD %, 1Y %, 5Y %
- **Color-coded changes** (green = positive, red = negative)
- **Summary statistics** (average YTD, gainers/losers count)
- **CSV export** for further analysis
- **Fast parallel loading** with caching

## Screenshot

| Ticker | Last Close | YTD % | 1Y % | 5Y % |
|--------|-----------|-------|------|------|
| AAPL   | $267.26   | -1.38%| +24.5%| +198.3% |
| MSFT   | $421.50   | +0.82%| +18.2%| +245.1% |
| ...    | ...       | ...   | ...  | ...  |

## Installation

```bash
pip install -r requirements.txt
```

## Usage

```bash
streamlit run app.py
```

Or double-click `launch.bat` on Windows.

Open http://localhost:8502 in your browser.

## Requirements

- Python 3.8+
- streamlit
- yfinance
- pandas

## Data Source

Stock data is fetched from [Yahoo Finance](https://finance.yahoo.com/) via the `yfinance` library.

## License

MIT
