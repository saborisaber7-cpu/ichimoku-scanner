import streamlit as st
import pandas as pd
import numpy as np
import requests
import time

# ==========================================================
# تنظیمات صفحه Streamlit
# ==========================================================
st.set_page_config(page_title="اسکنر ایچیموکو (Twist)", layout="wide")
st.title("📊 اسکنر چرخش ابر ایچیموکو (MEXC)")

# ==========================================================
# دریافت لیست جفت‌ارزها و داده‌های کندل از صرافی MEXC
# ==========================================================
@st.cache_data(ttl=300)
def get_mexc_futures_symbols():
    """دریافت لیست تمام نمادهای فعال فیوچرز MEXC"""
    try:
        url = "https://contract.mexc.com/api/v1/contract/detail"
        response = requests.get(url, timeout=10)
        data = response.json()
        if data.get("success"):
            symbols = [item['symbol'] for item in data['data'] if item['symbol'].endswith('_USDT')]
            return symbols
        return ["BTC_USDT", "ETH_USDT", "SOL_USDT", "LDO_USDT"]
    except Exception as e:
        st.error(f"خطا در دریافت لیست نمادها: {e}")
        return ["BTC_USDT", "ETH_USDT", "SOL_USDT", "LDO_USDT"]

def get_klines(symbol, interval='60', limit=150):
    """دریافت داده‌های OHLCV از MEXC برای یک نماد مشخص"""
    try:
        url = f"https://contract.mexc.com/api/v1/contract/kline/{symbol}?interval=Min{interval}&limit={limit}"
        response = requests.get(url, timeout=5)
        data = response.json()
        if data.get("success") and data.get("data"):
            df = pd.DataFrame({
                'time': data['data']['time'],
                'open': data['data']['open'],
                'high': data['data']['high'],
                'low': data['data']['low'],
                'close': data['data']['close'],
                'volume': data['data']['vol']
            })
            df['time'] = pd.to_datetime(df['time'], unit='s')
            df.set_index('time', inplace=True)
            return df
        return None
    except Exception:
        return None

# ==========================================================
# محاسبات ریاضی ایچیموکو و شبیه‌سازی ابر آینده
# ==========================================================
def calculate_ichimoku_extended(df):
    """محاسبه ایچیموکو و افزودن ۲۶ کندل آینده برای شناسایی Twist"""
    # Tenkan-sen (9)
    high_9 = df['high'].rolling(window=9).max()
    low_9 = df['low'].rolling(window=9).min()
    tenkan = (high_9 + low_9) / 2

    # Kijun-sen (26)
    high_26 = df['high'].rolling(window=26).max()
    low_26 = df['low'].rolling(window=26).min()
    kijun = (high_26 + low_26) / 2

    # Raw Span A & B
    raw_span_a = (tenkan + kijun) / 2
    high_52 = df['high'].rolling(window=52).max()
    low_52 = df['low'].rolling(window=52).min()
    raw_span_b = (high_52 + low_52) / 2

    # ساخت ۲۶ کندل خالی در انتهای DataFrame (فضای ابر آینده)
    last_timestamp = df.index[-1]
    future_indices = [last_timestamp + pd.Timedelta(hours=i) for i in range(1, 27)]
    df_future = pd.DataFrame(index=future_indices)
    df_extended = pd.concat([df, df_future])

    # انتقال ۲۶ کندلی ابر به آینده (Shift)
    df_extended['span_a'] = pd.concat([raw_span_a, pd.Series([np.nan]*26, index=future_indices)]).shift(26).values
    df_extended['span_b'] = pd.concat([raw_span_b, pd.Series([np.nan]*26, index=future_indices)]).shift(26).values

    # وضعیت رنگ ابر (True = سبز / False = قرمز)
    df_extended['is_green'] = df_extended['span_a'] > df_extended['span_b']

    # تشخیص دقیق نقطه تقاطع (Twist)
    df_extended['twist'] = df_extended['is_green'].diff() != 0
    # کندل اول را خنثی می‌کنیم
    df_extended.iloc[0, df_extended.columns.get_loc('twist')] = False

    return df_extended

def check_symbol(df_extended, target_bars, direction):
    """بررسی اینکه آیا نماد در فاصله تعیین‌شده از Twist قرار دارد یا خیر"""
    current_index = len(df_extended) - 27  # اندیس کندل حال حاضر
    twist_indices = np.where(df_extended['twist'])[0]

    if len(twist_indices) == 0:
        return False, None

    # پیدا کردن آخرین Twist
    last_twist_idx = twist_indices[-1]
    
    # فاصله به تعداد کندل بین کندل جاری و زمان وقوع Twist
    actual_distance = current_index - last_twist_idx

    # بررسی جهت Twist
    is_now_green = df_extended['is_green'].iloc[last_twist_idx]
    is_valid_direction = False

    if direction == "نزولی (سبز به قرمز)" and not is_now_green:
        is_valid_direction = True
    elif direction == "صعودی (قرمز به سبز)" and is_now_green:
        is_valid_direction = True
    elif direction == "هر دو":
        is_valid_direction = True

    if actual_distance == target_bars and is_valid_direction:
        return True, actual_distance

    return False, actual_distance

# ==========================================================
# بخش کنترل‌های سایدبار (Sidebar)
# ==========================================================
st.sidebar.header("⚙️ تنظیمات اسکنر")

target_bars = st.sidebar.slider(
    "فاصله کندل جاری از Twist:",
    min_value=1,
    max_value=30,
    value=9,
    help="تعداد کندل‌هایی که از زمان چرخش ابر گذشته است (طابق الگوی عکس شما)"
)

direction = st.sidebar.selectbox(
    "جهت چرخش ابر (Twist):",
    ["نزولی (سبز به قرمز)", "صعودی (قرمز به سبز)", "هر دو"]
)

timeframe = st.sidebar.selectbox(
    "تایم‌فریم:",
    ["60", "15", "240", "Day"],
    format_func=lambda x: {"60": "1 ساعته", "15": "15 دقیقه", "240": "4 ساعته", "Day": "روزانه"}[x]
)

max_symbols = st.sidebar.number_input("تعداد نمادها برای اسکن:", min_value=10, max_value=500, value=400, step=10)

start_scan = st.sidebar.button("🚀 شروع اسکن بازار")

# ==========================================================
# اجرای اسکنر و نمایش نتایج
# ==========================================================
if start_scan:
    symbols = get_mexc_futures_symbols()[:max_symbols]
    st.info(f"در حال بررسی {len(symbols)} نماد در صرافی MEXC...")
    
    progress_bar = st.progress(0)
    results = []

    for idx, sym in enumerate(symbols):
        # رعایت Rate Limit صرافی
        time.sleep(0.05)
        progress_bar.progress((idx + 1) / len(symbols))

        df = get_klines(sym, interval=timeframe, limit=150)
        if df is None or len(df) < 60:
            continue

        df_extended = calculate_ichimoku_extended(df)
        is_match, dist = check_symbol(df_extended, target_bars, direction)

        if is_match:
            clean_symbol = sym.replace('_USDT', 'USDT.P')
            tv_link = f"https://www.tradingview.com/chart/?symbol=MEXC:{clean_symbol}"
            
            results.append({
                "نماد": sym.replace('_USDT', '/USDT'),
                "قیمت فعلی": df['close'].iloc[-1],
                "فاصله تا Twist": f"{dist} کندل",
                "لینک تریدینگ‌ویو": tv_link
            })

    st.success("اسکن بازار با موفقیت انجام شد!")

    if results:
        res_df = pd.DataFrame(results)
        # نمایش لینک قابل کلیک
        st.dataframe(
            res_df,
            column_config={
                "لینک تریدینگ‌ویو": st.column_config.LinkColumn("مشاهده در TradingView")
            },
            use_container_width=True
        )
    else:
        st.warning("هیچ ارزی با مشخصات و فاصله تنظیم شده پیدا نشد.")
