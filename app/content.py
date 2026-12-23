"""Original editorial copy for the static pages (about, legal, contact).

Everything here is written from scratch for this local build; nothing is copied
from any other website. This build is a single-user local workspace: no login,
no accounts, no payments. All legal copy reflects that model.
"""

ABOUT = {
    "slug": "about",
    "kicker": "About",
    "title": "Built for one job: finding the level that matters",
    "sub": "ZONEFLOW is a single-screen trading terminal for Indian index and stock F&O. It watches the whole F&O universe, ranks clean one-directional moves, draws the order block and liquidity levels that go with them, and keeps a live news desk on the same tape.",
    "sections": [
        ("why", "Why we built it", """
<p>Most trading screens are built to show you everything at once: dozens of charts, indicators, news feeds and alerts. The problem is not a lack of information. It is deciding which two or three charts deserve attention in the next hour.</p>
<p>ZONEFLOW flips the order. The engine reads every stock in the F&amp;O universe on one-minute data, keeps only the moves that are clean and one-directional, and ranks them by how far they have travelled relative to their own normal daily range. What is left is a short, ordered list. Open the list, pick a name, and the chart already has the zone, the invalidation level, the targets and the reward-to-risk worked out.</p>
<p>The whole product fits on one screen and reloads every minute. There is no indicator to configure and no scanner to program.</p>
"""),
        ("how", "How the engine thinks", """
<p>Strength is measured from the day's open against a 35-session average daily range, and a move only counts if the favourable excursion is at least twice the adverse excursion. The board restarts a few minutes after the open so opening noise does not set the tone for the day.</p>
<p>Order blocks are detected on finished five-minute candles: a close beyond the prior structure, the last opposite candle before that break, and a displacement that is large relative to recent five-minute ranges. A zone stays valid until a five-minute close takes out its far edge. Levels are then anchored to the zone body, with liquidity pools and opposing blocks above and below. The full write-up lives in the <a href="/blog/what-is-an-order-block">journal</a>.</p>
"""),
        ("news", "The live news desk", """
<p>The news desk turns what the engine already computes into short, plain-English headlines: breadth shifts, sector flow, clean-strength leaders, fresh picks, active order blocks and event-risk flags. Headlines refresh continuously as the tape moves, so the home page and the <a href="/news">news page</a> always show the current read.</p>
<p>Every headline is generated mechanically from the configured feed. When the built-in simulator is running, each item is labelled simulated so it is never mistaken for real-world reporting. Nothing on the desk is sourced from a third-party news wire, and none of it is investment advice.</p>
"""),
        ("who", "Who it is for", """
<p>Discretionary intraday and swing traders who already read price action and want a faster shortlist, a consistent way to draw levels, and a journal that keeps them honest about what actually worked. It is not a signal service, not an algo box and not investment advice.</p>
"""),
        ("local", "A local, single-user workspace", """
<p>This build opens straight into the terminal. There is no login, no account creation, no subscription and no payment page. A single local profile is stored in the SQLite file on the machine running the server, and everything in the app is unlocked for it.</p>
<p>That makes it a personal tool: run it on your own laptop or a private machine, keep your journal and notes there, and delete the database file if you want a clean slate.</p>
"""),
        ("data", "Data and honesty", """
<p>This build is a personal-use terminal. It can run on a deterministic market simulator with no credentials, or on a free Upstox market-data connection that you configure yourself. Charts and headlines are derived from your configured feed. When the feed is simulated, the interface says so clearly.</p>
<p>Markets carry risk. Every setup shown is a scenario with an invalidation point, not a prediction. Position sizing and decisions remain yours.</p>
"""),
    ],
}

LEGAL_PAGES = {
    "privacy": {
        "slug": "privacy",
        "kicker": "Legal",
        "title": "Privacy Policy",
        "sub": "What this application stores, why it stores it, and how to remove it. Last updated 23 December 2026.",
        "sections": [
            ("overview", "Overview", """
<p>ZONEFLOW (this "local build") is designed to keep your data on the machine where it runs. The application stores your local profile, trading journal, learning progress, community posts and basic usage counters in a local SQLite database file. It does not sell, rent or share personal information with anyone.</p>
<p>There are no sign-in accounts, no email or phone collection, and no payment processing in this build. If you run it on a shared or public server, the operator of that server is responsible for it and for applicable data-protection laws.</p>
"""),
            ("collected", "What is stored", """
<ul>
<li><strong>Local profile</strong>: a display name you choose and a role marker, held in the local database. No email address, phone number or password is requested.</li>
<li><strong>Content you create</strong>: journal entries, community posts, comments and likes, and lesson progress.</li>
<li><strong>Usage counters</strong>: page paths and timestamps recorded in aggregate so the admin overview can show the most visited pages.</li>
<li><strong>Preferences</strong>: your light or dark theme choice, kept in browser local storage and a small cookie.</li>
</ul>
<p>No payment details are collected or stored, and no one-time codes or sign-in sessions exist in this build.</p>
"""),
            ("cookies", "Cookies and local storage", """
<p>The application uses a very small number of strictly necessary cookies: a security token cookie used to protect form submissions, and a preference cookie for your chosen light or dark theme. Theme selection is also kept in your browser's local storage. No advertising, analytics or cross-site tracking cookies are used.</p>
"""),
            ("processors", "Third-party services", """
<p>By default the app runs on its built-in market simulator and contacts no third parties at all. If you configure a live market-data provider (for example Upstox), the server contacts that provider to fetch public price data and receives only what is needed for that feature. No news wire, advertising network or payment gateway is contacted by this build.</p>
"""),
            ("rights", "Your choices", """
<p>You can update your display name from Settings at any time. Because all data lives in the local SQLite file on the machine running the server, deleting that file removes your profile, journal entries, lesson progress, posts and usage counters completely. There is no remote account to close.</p>
"""),
            ("contact", "Contact", """
<p>Questions about this policy can be sent to <a href="mailto:privacy@zoneflow.local">privacy@zoneflow.local</a>.</p>
"""),
        ],
    },
    "terms": {
        "slug": "terms",
        "kicker": "Legal",
        "title": "Terms of Use",
        "sub": "The agreement between you and the operator of this ZONEFLOW instance. Last updated 23 December 2026.",
        "sections": [
            ("acceptance", "Accepting these terms", """
<p>By opening or using this application you agree to these terms. If you do not agree, do not use the service. This is a personal-use build; if you install it for yourself, you are both the user and the operator.</p>
"""),
            ("service", "What the service is", """
<p>ZONEFLOW is a charting and market-analysis workspace. It calculates strength scores, order-block zones, invalidation levels and liquidity targets from price data and presents them in a terminal alongside a trading journal, short learning lessons, a community board and a live news desk.</p>
<p>The service is provided for information and education only. It is not a stock broker, exchange member, portfolio manager or research analyst, and nothing on the screen, including news headlines, is a recommendation to buy or sell any security.</p>
"""),
            ("access", "Access and local workspace", """
<p>This build has no login, no accounts, no subscriptions and no payment page. It opens directly into a single local profile on the machine running the server, and every feature in the terminal is available to that profile. You are responsible for who can reach that machine or server and for activity performed there.</p>
"""),
            ("use", "Acceptable use", """
<p>You may not attempt to disrupt the service, probe it for vulnerabilities outside your own instance, post unlawful or abusive content in the community, or redistribute the application as a hosted service. Community posts may be hidden or removed from the admin console.</p>
"""),
            ("no-fees", "No fees or payments", """
<p>This local build does not sell plans, take payments or operate a checkout. There is nothing to subscribe to and nothing to cancel. If you obtained a copy from someone who charged you for it, that arrangement was not part of this build.</p>
"""),
            ("ip", "Intellectual property", """
<p>The engine, interface, illustrations and written content of this build belong to its author. Nothing in these terms grants you a right to redistribute the application as a hosted service. You keep ownership of the content you post.</p>
"""),
            ("liability", "Disclaimers and liability", """
<p>The service is provided "as is" and "as available", without warranties of any kind, including accuracy, completeness, uninterrupted availability or fitness for a particular purpose. Market data and generated headlines may be delayed, simulated or contain errors. To the fullest extent permitted by law, the operator is not liable for any trading losses or other damages arising from use of the service.</p>
"""),
            ("changes", "Changes", """
<p>These terms may be updated as the product changes. Continued use after an update means you accept the revised terms.</p>
"""),
        ],
    },
    "disclosures": {
        "slug": "disclosures",
        "kicker": "Legal",
        "title": "Risk Disclosures",
        "sub": "Read this before acting on anything the terminal shows you.",
        "sections": [
            ("risk", "Trading involves risk", """
<p>Securities and derivatives trading carries a high risk of loss. Leveraged products such as futures and options can lose more than your initial margin. Past performance of any stock, setup or method does not indicate future results. Only risk capital you can afford to lose should be used.</p>
"""),
            ("no-advice", "No investment advice", """
<p>All scores, ranks, zones, targets, invalidation levels, reward-to-risk ratios, "pick" labels and news headlines are calculated outputs of a rules-based engine. They are not personalised advice, recommendations, solicitations or offers. The engine has no knowledge of your objectives, financial situation or risk tolerance.</p>
"""),
            ("engine", "How levels are produced", """
<p>Zones are derived from finished five-minute candles using a fixed break-of-structure and displacement rule. Invalidation levels are placed a buffer beyond the zone's far edge. Targets are derived from unclosed swing highs and lows, day extremes and opposing blocks, with fallbacks at multiples of the setup's risk. Liquidity levels mark resting pools such as the day's open, an unfilled gap, or swing points beyond the invalidation level. Reward-to-risk is a ratio of two prices, not a probability of success.</p>
"""),
            ("news", "Generated news headlines", """
<p>The news desk writes short summaries mechanically from the engine's own readings: breadth, sector flow, clean-strength leaders, picks, active order blocks and event-risk flags. Headlines are not reported by journalists, are not sourced from a news wire, and may lag or simplify the tape. When the built-in simulator is running, every item is labelled simulated and describes synthetic data, not real companies or events.</p>
"""),
            ("data", "Data source and simulation", """
<p>When no live broker feed is configured, this build runs on a deterministic simulator. In that mode prices, moves, setups and news headlines are synthetic, are generated locally, and must not be treated as real market information. Order-block detection, ranking, level logic and headline generation operate identically on simulated and live bars. Live market data, when enabled, is supplied by your configured broker feed and may be delayed or incomplete.</p>
"""),
            ("scores", "Meaning of scores", """
<p>Strength compares the net move from the open with the stock's average daily range over roughly 35 sessions. The percentile shown beside it describes where the move sits among the day's cleanest one-directional moves. Event-risk flags exclude stocks with an unusually large gap or an extreme move from being selected as picks and suppress their levels.</p>
"""),
            ("responsibility", "Your responsibility", """
<p>You are solely responsible for your trades, position sizing, order execution and tax compliance. Consider consulting a SEBI-registered investment adviser before making investment decisions.</p>
"""),
        ],
    },
    "contact": {
        "slug": "contact",
        "kicker": "Support",
        "title": "Contact",
        "sub": "Reach a human about bugs, the live news desk or data questions. There is no login or billing to sort out.",
        "sections": [
            ("channels", "Where to write", """
<p><strong>Support:</strong> <a href="mailto:support@zoneflow.local">support@zoneflow.local</a> — bugs, chart or board issues, and questions about the live news desk.<br>
<strong>Privacy:</strong> <a href="mailto:privacy@zoneflow.local">privacy@zoneflow.local</a> — data questions and deletion help.<br>
<strong>Community:</strong> the Community page inside the terminal, for anything trading-related.</p>
"""),
            ("response", "What to include", """
<p>Include your browser and device, the page you were on (home, news, journal, chart sheet and so on), the approximate time, and whether the status bar said the feed was simulated or live. Screenshots help with chart, board or headline issues. Never send any login or payment details — this build does not use them.</p>
"""),
            ("news", "About the news desk", """
<p>Headlines update continuously from the engine's current readings and are labelled simulated when the built-in simulator is running. If a headline looks wrong, quote its timestamp and headline text so it can be traced to the exact engine pass.</p>
"""),
            ("hours", "Response times", """
<p>We aim to reply to support emails within two working days. Market hours are busy; emails are answered in the order received.</p>
"""),
        ],
    },
}

PAGE_MAP = {**{"about": ABOUT}, **LEGAL_PAGES}
