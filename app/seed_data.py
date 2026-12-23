"""Seed content: NSE F&O universe, journal articles, lessons and FAQ.

The universe below is a representative snapshot of NSE F&O names with approximate
sector tags and reference prices. In mock mode the reference prices only seed the
simulator. Replace/extend it freely (or import a fresh list from NSE) in Admin.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class StockSeed:
    symbol: str
    sector: str
    base_price: float
    adr_pct: float


_RAW_UNIVERSE = """
HDFCBANK|Banking|1710|1.1
ICICIBANK|Banking|1385|1.2
SBIN|PSU Bank|845|1.5
KOTAKBANK|Banking|1760|1.2
AXISBANK|Banking|1145|1.4
INDUSINDBK|Banking|720|1.8
BANKBARODA|PSU Bank|248|1.6
PNB|PSU Bank|112|1.8
CANBK|PSU Bank|118|1.7
UNIONBANK|PSU Bank|145|1.9
IDFCFIRSTB|Banking|72|2.0
AUBANK|Banking|640|1.7
BANDHANBNK|Banking|195|2.2
FEDERALBNK|Banking|210|1.5
RBLBANK|Banking|165|2.2
PFC|Financials|410|1.8
RECLTD|Financials|520|1.8
HUDCO|Financials|225|2.2
LICHSGFIN|Financials|640|1.8
MUTHOOTFIN|Financials|1950|1.9
CHOLAFIN|Financials|1450|1.8
BAJFINANCE|Financials|1020|1.7
BAJAJFINSV|Financials|1680|1.6
SHRIRAMFIN|Financials|610|1.8
SBILIFE|Insurance|1480|1.3
HDFCLIFE|Insurance|720|1.4
ICICIPRULI|Insurance|690|1.6
LICI|Insurance|960|1.4
ICICIGI|Insurance|1820|1.5
JIOFIN|Financials|310|1.9
PAYTM|Fintech|880|2.6
POLICYBZR|Fintech|1620|2.4
ANGELONE|Broking|2850|2.5
BSE|Capital Markets|2650|2.4
CDSL|Capital Markets|1420|2.3
MCX|Capital Markets|6200|2.1
TCS|IT|3450|1.1
INFY|IT|1580|1.2
WIPRO|IT|255|1.5
HCLTECH|IT|1620|1.4
TECHM|IT|1560|1.5
LTIM|IT|5450|1.6
PERSISTENT|IT|5600|2.0
COFORGE|IT|7800|2.1
MPHASIS|IT|2750|1.8
LTTS|IT|4950|1.7
TATAELXSI|IT|6100|2.0
OFSS|IT|9800|2.2
KPITTECH|IT|1450|2.4
CYIENT|IT|1650|2.0
MARUTI|Auto|11800|1.2
TATAMOTORS|Auto|720|1.9
M&M|Auto|2950|1.5
BAJAJ-AUTO|Auto|8850|1.4
HEROMOTOCO|Auto|4450|1.5
EICHERMOT|Auto|5150|1.5
TVSMOTOR|Auto|2950|1.7
ASHOKLEY|Auto|225|1.8
ESCORTS|Auto|3150|1.8
BHARATFORG|Auto Ancillary|1280|1.8
MOTHERSON|Auto Ancillary|175|1.9
BOSCHLTD|Auto Ancillary|34500|1.7
EXIDEIND|Auto Ancillary|420|2.0
MRF|Auto Ancillary|132000|1.6
APOLLOTYRE|Auto Ancillary|480|1.8
BALKRISIND|Auto Ancillary|2850|1.7
TIINDIA|Auto Ancillary|3650|2.0
SONACOMS|Auto Ancillary|620|2.1
SUNPHARMA|Pharma|1650|1.3
DRREDDY|Pharma|1320|1.5
CIPLA|Pharma|1420|1.4
DIVISLAB|Pharma|5900|1.7
AUROPHARMA|Pharma|1280|1.8
LUPIN|Pharma|2050|1.7
ALKEM|Pharma|5450|1.5
ZYDUSLIFE|Pharma|980|1.6
TORNTPHARM|Pharma|3350|1.5
GLENMARK|Pharma|1650|1.9
LAURUSLABS|Pharma|620|2.0
BIOCON|Pharma|345|2.0
APOLLOHOSP|Healthcare|6850|1.4
MAXHEALTH|Healthcare|1120|1.6
FORTIS|Healthcare|890|1.7
MANKIND|Healthcare|2550|1.8
GRANULES|Pharma|560|2.0
SYNGENE|Pharma|720|1.8
HINDUNILVR|FMCG|2550|1.1
ITC|FMCG|445|1.1
NESTLEIND|FMCG|2450|1.2
BRITANNIA|FMCG|5850|1.3
DABUR|FMCG|540|1.4
MARICO|FMCG|660|1.4
GODREJCP|FMCG|1180|1.4
COLPAL|FMCG|2950|1.3
TATACONSUM|FMCG|1080|1.5
VBL|FMCG|520|1.7
UBL|FMCG|1650|1.6
PGHH|FMCG|14500|1.2
EMAMILTD|FMCG|560|1.6
BALRAMCHIN|Sugar|580|2.0
TATASTEEL|Metal|165|1.8
JSWSTEEL|Metal|1020|1.6
HINDALCO|Metal|680|1.8
VEDL|Metal|485|2.0
JINDALSTEL|Metal|1050|2.0
SAIL|Metal|125|1.9
NMDC|Mining|72|1.8
NATIONALUM|Metal|185|2.0
HINDZINC|Metal|520|1.7
COALINDIA|Mining|385|1.5
APLAPOLLO|Metal|1950|1.8
LLOYDSME|Metal|1450|2.3
HINDCOPPER|Metal|265|2.2
RELIANCE|Energy|1450|1.3
ONGC|Oil & Gas|245|1.6
IOC|Oil & Gas|145|1.5
BPCL|Oil & Gas|335|1.6
HPCL|Oil & Gas|460|1.8
GAIL|Oil & Gas|195|1.6
PETRONET|Oil & Gas|330|1.6
IGL|Oil & Gas|215|1.7
MGL|Oil & Gas|1280|1.8
GUJGASLTD|Oil & Gas|480|1.7
ATGL|Oil & Gas|720|2.0
OIL|Oil & Gas|410|1.9
POWERGRID|Power|285|1.3
NTPC|Power|345|1.4
ADANIGREEN|Power|920|2.6
ADANIPOWER|Power|560|2.7
TATAPOWER|Power|395|1.8
JSWENERGY|Power|520|2.0
NHPC|Power|82|1.7
SJVN|Power|95|1.9
TORNTPOWER|Power|1520|1.6
LT|Infra|3650|1.3
ULTRACEMCO|Cement|11600|1.3
GRASIM|Cement|2750|1.4
SHREECEM|Cement|26500|1.5
AMBUJACEM|Cement|580|1.5
ACC|Cement|1950|1.5
DALBHARAT|Cement|1900|1.6
RAMCOCEM|Cement|980|1.6
JKCEMENT|Cement|4650|1.7
DLF|Realty|780|1.8
GODREJPROP|Realty|2350|1.9
OBEROIRLTY|Realty|1750|1.8
PRESTIGE|Realty|1620|2.0
LODHA|Realty|1150|2.0
PHOENIXLTD|Realty|1680|1.8
INDHOTEL|Hospitality|780|1.6
IRCTC|Travel|780|1.8
IRFC|Financials|155|2.0
RVNL|Infra|415|2.4
NBCC|Infra|95|2.5
GMRAIRPORT|Infra|95|1.8
ADANIENT|Diversified|2450|2.0
ADANIPORTS|Infra|1380|1.6
SIEMENS|Capital Goods|3450|1.6
ABB|Capital Goods|5450|1.6
BEL|Defence|415|2.0
HAL|Defence|4450|2.0
BDL|Defence|1750|2.4
BHEL|Capital Goods|265|2.0
CUMMINSIND|Capital Goods|3650|1.7
POLYCAB|Capital Goods|6850|1.8
HAVELLS|Consumer Durables|1580|1.6
VOLTAS|Consumer Durables|1450|1.7
BLUESTARCO|Consumer Durables|1650|1.8
THERMAX|Capital Goods|3850|1.8
KEI|Capital Goods|4250|1.8
DIXON|Consumer Durables|15800|2.2
AMBER|Consumer Durables|7250|2.4
PGEL|Capital Goods|620|2.3
ASTRAL|Building Materials|1750|1.7
PIDILITIND|Chemicals|2950|1.3
TITAN|Consumer|3650|1.4
DMART|Retail|4250|1.5
TRENT|Retail|5450|1.7
ABFRL|Retail|78|2.2
NYKAA|Retail|285|2.5
ZOMATO|Internet|285|2.4
JUBLFOOD|Consumer|680|1.9
DEVYANI|Consumer|165|2.0
PAGEIND|Consumer|14800|1.6
ASIANPAINT|Consumer|2450|1.4
BERGEPAINT|Consumer|580|1.6
SRF|Chemicals|2950|1.7
PIIND|Chemicals|3650|1.6
UPL|Chemicals|620|1.8
COROMANDEL|Chemicals|1850|1.7
CHAMBLFERT|Chemicals|480|1.8
DEEPAKNTR|Chemicals|2250|1.8
TATACHEM|Chemicals|1050|1.6
NAVINFLUOR|Chemicals|4650|1.8
ATUL|Chemicals|7450|1.6
BHARTIARTL|Telecom|1850|1.2
IDEA|Telecom|14|2.8
INDUSTOWER|Telecom|385|1.8
SUNTV|Media|720|1.6
PVRINOX|Media|1150|2.0
ZEEL|Media|145|2.4
"""


def load_universe() -> list[StockSeed]:
    out: list[StockSeed] = []
    seen: set[str] = set()
    for line in _RAW_UNIVERSE.strip().splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 4 or parts[0] in seen:
            continue
        seen.add(parts[0])
        out.append(StockSeed(parts[0], parts[1], float(parts[2]), float(parts[3])))
    return out


UNIVERSE = load_universe()


# ---------------------------------------------------------------------------
# Demo editorial content (original wording written for this local clone)
# ---------------------------------------------------------------------------

BLOG_POSTS = [
    {
        "slug": "what-is-an-order-block",
        "title": "What is an order block? A plain-English guide",
        "excerpt": "The last opposite candle before a forceful break of structure marks where large orders were likely left behind. Here is how to read the zone, the proof and the invalidation.",
        "tags": "Order blocks,Basics",
        "published_at": "2026-10-07",
        "body": """
<p>Most candles on a five-minute chart are noise. A small number of them matter more, because a large participant was likely working an order there. Traders call those candles <strong>order blocks</strong>.</p>
<h2>The definition we use</h2>
<p>A bullish order block is the <strong>last red candle before a rise that closes above an earlier swing high</strong>. A bearish order block is the mirror: the last green candle before a fall that closes below an earlier swing low.</p>
<p>The colour of the candle comes first; the name comes from the move that follows. Without the break of structure, it is just another candle.</p>
<h2>Three parts: candle, proof, zone</h2>
<ol>
<li><strong>The candle.</strong> Price was moving against the eventual direction. That is the footprint of the large order being filled.</li>
<li><strong>The proof.</strong> A later candle closes beyond a recent high (or low). Only a close counts, not a wick.</li>
<li><strong>The zone.</strong> The body of that candle becomes a price band drawn forward. When price comes back, that band is where you look for a reaction.</li>
</ol>
<h2>Why it can work</h2>
<p>A fund that wants a large quantity cannot buy it at a single price. It fills part of the order, price runs away, and the rest of the order waits near the same level. That waiting interest is why a zone can act like support (bullish) or resistance (bearish) when price returns.</p>
<h2>What separates a real zone from a lookalike</h2>
<ul>
<li><strong>Displacement.</strong> The move away has to be fast: it should leave an imbalance or close well beyond the candle body.</li>
<li><strong>Structure break.</strong> A close beyond the recent swing high or low, not just a wick.</li>
<li><strong>Location.</strong> A zone on the strongest stock in the strongest sector on a one-sided day is worth more than the same candles in a choppy name.</li>
<li><strong>Clean invalidation.</strong> For a bullish block, a finished five-minute close below the far edge of the zone ends the idea.</li>
</ul>
<h2>Order blocks vs fair value gaps</h2>
<p>A fair value gap is empty space inside a fast three-candle move. It tells you the move was urgent. An order block tells you <em>where the move began</em>. We use a gap as evidence that a move is real, but we draw the level from the candle that started it.</p>
<blockquote>Strength tells you where to look. The zone tells you when.</blockquote>
<h2>How the terminal applies it</h2>
<p>Every finished five-minute candle is checked across the whole F&amp;O universe. On the strongest names on each side, the last valid block is drawn with a zone level <code>Z</code>, an invalidation level just beyond the far edge, and liquidity targets ahead. Old zones stay on the chart, unlabelled, so you can see how the session was built.</p>
<p><em>Educational content only. Nothing here is investment advice.</em></p>
""",
    },
    {
        "slug": "how-to-read-the-terminal",
        "title": "How to read the terminal in ten seconds",
        "excerpt": "Market picture, breadth, sector flow, then the stock popup: rank, rule, zone, invalidation, targets and R:R. A repeatable order for reading the screen.",
        "tags": "Terminal guide,Process",
        "published_at": "2026-09-18",
        "body": """
<p>The terminal is built around one funnel: the whole market, then one side, then twenty stocks, then three picks, then one zone. Read it in that order every day and the screen stops feeling dense.</p>
<h2>1. The market picture</h2>
<p>Every F&amp;O stock is a dot placed at its percentage move for the day. Bullish stocks sit above the zero line, bearish below it. Two counts tell you how lopsided the day is; two callouts name the leading and lagging sector. The six picks are ringed, so you can see where the day's strongest names sit.</p>
<h2>2. Breadth and sector flow</h2>
<p>The breadth bar counts stocks up versus down. The sector panel ranks sectors by their average move and shows a small cell per stock, so you can tell a broad sector move from one or two names dragging an average.</p>
<h2>3. The board</h2>
<p>The Bullish and Bearish boards list the twenty strongest stocks on each side, re-ranked every minute by clean one-directional strength. A stock that ran up and came straight back down does not qualify, however big its range.</p>
<p>At the top sit the <strong>picks</strong>: the three strongest names on each side, with no more than two from the same sector and event-risk stocks excluded.</p>
<h2>4. The popup</h2>
<table>
<thead><tr><th>Row</th><th>Question it answers</th></tr></thead>
<tbody>
<tr><td>Rank</td><td>How strong is this relative to the whole board? <code>p99.4 · #1/72</code> means top percentile and rank on its side.</td></tr>
<tr><td>Rule</td><td>Is it a pick? If not, why not: outside top three, sector cap, or event risk.</td></tr>
<tr><td>OB</td><td>The order block's price range.</td></tr>
<tr><td>Z</td><td>The zone level the setup is built around.</td></tr>
<tr><td>S1 / R1</td><td>The level where the idea is wrong, just beyond the far edge of the block.</td></tr>
<tr><td>R1 / R2</td><td>The liquidity levels ahead: unclosed swing highs, the day's high, an opposing block.</td></tr>
<tr><td>R:R</td><td>Room to the second target divided by risk from the zone to the invalidation level.</td></tr>
<tr><td>VWAP</td><td>The day's volume-weighted average price. Bullish setups above it have the average participant on their side.</td></tr>
</tbody>
</table>
<h2>5. The ten-second read</h2>
<ol>
<li>Is the stock a pick, and on which side?</li>
<li>Is price at the zone, or far away from it?</li>
<li>What is the risk per share from Z to S1 (or R1)?</li>
<li>Does the reward to R2 justify it?</li>
<li>Is price on the right side of VWAP?</li>
</ol>
<p>If any answer is no, close it and open the next one. There are twenty names per side for a reason: you are supposed to reject most of them.</p>
<p><em>Educational content only. Not investment advice.</em></p>
""",
    },
    {
        "slug": "risk-first-position-sizing",
        "title": "Risk first: sizing every trade from the zone",
        "excerpt": "The distance from the zone to the invalidation level is your risk per share. A simple four-step routine turns it into a position size and a break-even win rate.",
        "tags": "Risk management,Process",
        "published_at": "2026-09-24",
        "body": """
<p>Consistent trading is less about finding more setups and more about taking every setup at the same size with the same risk. The popup gives you the numbers to do that before you act.</p>
<h2>Size from the zone</h2>
<p>Your risk per share is the distance from the zone level <code>Z</code> to the level where the setup is wrong: <code>S1</code> on bullish charts, <code>R1</code> on bearish charts. Multiply by your quantity and you have the rupee risk.</p>
<ol>
<li><strong>Pick a risk ceiling.</strong> One percent of capital per trade is a common starting point.</li>
<li><strong>Measure risk per share.</strong> For example, Z minus S1.</li>
<li><strong>Divide.</strong> Risk budget divided by risk per share gives the largest quantity.</li>
<li><strong>Round down</strong> to whole lots or a sensible share count.</li>
</ol>
<p>If the size rounds down to zero, the setup is too wide for your account. Skip it rather than dragging the invalidation level closer.</p>
<h2>What R:R does to the win rate you need</h2>
<p>Break-even win rate is simply <code>risk / (risk + reward)</code> before costs.</p>
<table>
<thead><tr><th>R:R</th><th>Right this often to break even</th></tr></thead>
<tbody>
<tr><td>1 : 0.5</td><td>67%</td></tr>
<tr><td>1 : 1</td><td>50%</td></tr>
<tr><td>1 : 1.5</td><td>40%</td></tr>
<tr><td>1 : 2</td><td>33%</td></tr>
<tr><td>1 : 3</td><td>25%</td></tr>
</tbody>
</table>
<p>Chasing a strong stock far from its zone does not change the stock or the day. It only changes the arithmetic: the same setup that offered 1 : 2.7 at the zone might offer 1 : 0.4 at the top of the move.</p>
<h2>Two limits that protect a bad day</h2>
<ul>
<li><strong>A daily loss limit.</strong> Stop for the day at a fixed percentage of capital or after two losing trades, whichever comes first.</li>
<li><strong>No size-ups after a loss.</strong> The next trade is sized exactly like the last one.</li>
</ul>
<h2>Log it and review weekly</h2>
<p>Write the setup and one habit tag on every trade in the journal. Once a month, sort by setup and by tag. The pattern is usually obvious: one habit, often chasing, explains most of the damage.</p>
<p><em>Educational content only. Not investment advice. Trading in derivatives involves substantial risk.</em></p>
""",
    },
]

LESSONS = [
    {
        "title": "Reading strength in one minute",
        "description": "How the one-directional strength score is built and why the 2x cleanliness rule removes round trips.",
        "duration": "6 min",
        "notes": "Strength = today's clean net move from the open divided by the stock's average daily range over roughly the last 35 sessions. A move only counts when the favourable excursion is more than twice the adverse excursion and price is still on the right side of the open. The reading restarts at 09:20 to skip opening auction noise.",
        "url": "",
    },
    {
        "title": "Order blocks: candle, proof, zone",
        "description": "The exact rules the engine uses on finished five-minute candles, and why a wick through a zone is not a break.",
        "duration": "9 min",
        "notes": "Bullish block: the last red candle before a close above the recent swing high. Displacement must exceed one average five-minute range or leave a fair value gap. The block is the candle body. A finished five-minute close below the body low invalidates it.",
        "url": "",
    },
    {
        "title": "Liquidity levels and R:R",
        "description": "Where targets come from: unclosed swing highs, the day's high, opposing blocks, and measured fallbacks when no pool is in range.",
        "duration": "7 min",
        "notes": "Liquidity pools are highs or lows that no candle has closed beyond. R1 and R2 are the nearest pools in the direction of the trade above the zone and current price. If no pool is in range, measured 1.5x and 2.5x risk extensions are used. R:R compares the room to R2 with the risk from Z to the invalidation level.",
        "url": "",
    },
    {
        "title": "Sizing from the zone",
        "description": "Turn the distance from Z to S1 into a position size and check the break-even win rate before you act.",
        "duration": "5 min",
        "notes": "Risk budget = capital x 1%. Risk per share = Z - S1 (or R1 - Z on bearish setups). Quantity = risk budget / risk per share, rounded down. Break-even win rate = risk / (risk + reward). Skip any setup that rounds to zero size.",
        "url": "",
    },
]

FAQ = [
    ("What exactly does the terminal show?", "It scans the F&amp;O universe every minute and ranks stocks by clean one-directional strength. The strongest twenty on each side make the boards, the top three per side become picks, and the active order block is drawn with its zone, invalidation level, liquidity targets and R:R."),
    ("When is the board live?", "From 09:20 to 15:30 IST on trading days. It restarts its strength reading after the opening five minutes because the opening auction produces unreliable moves. Outside market hours you can replay the latest session."),
    ("How is strength calculated?", "Today's one-directional move from the open divided by the stock's average daily range over roughly 35 sessions, fixed shortly after the open. A reading of 2.0 means the stock has moved twice its normal day in one direction."),
    ("Can I use it on my phone?", "Yes. The terminal is responsive: boards stack, and tapping any stock opens its chart sheet. The whole terminal works on a phone browser."),
    ("Is this investment advice?", "No. It is a market analytics tool. Every ranking is mechanical and every decision is yours."),
    ("Do I need to sign in or pay?", "No. This local build is a single-user workspace with no login, accounts or payments. It opens straight into the terminal, and everything runs against the local database on the machine hosting the server."),
    ("Where does the live news come from?", "A built-in news desk writes short headlines from the same engine readings that drive the boards: breadth, sector flow, clean-strength leaders, picks, order blocks and event-risk flags. They update continuously on the home page and the News page. When the simulator is running, each item is labelled simulated so it is never mistaken for real-world reporting."),
    ("Where is my journal stored?", "Your journal, lesson progress, posts and settings live in the local SQLite database on the machine running this build. Nothing is synced to a remote account, so back up that database file if you want a portable copy."),
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
