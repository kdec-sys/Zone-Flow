# Zone-Flow
a local, single-user F&amp;O trading terminal with clean-strength ranking, order-block zones, liquidity levels, a continuously updated engine-generated news desk, trading journal, lessons, and community board. FastAPI + SQLite + lightweight-charts. Runs instantly on a built-in market simulator - no login, no payments, no credentials required.



ZONEFLOW is a self-hosted, personal-use market terminal for NSE F&O. It ranks stocks by clean, one-directional strength; draws order-block zones, invalidation levels, liquidity pools, targets and reward-to-risk on finished 5-minute candles; and surfaces a continuously updating live news desk generated from the same engine readings. It also includes a trading journal, short lessons, a community board and an admin console.

Built with FastAPI, Jinja2, lightweight-charts and SQLite. It opens directly into a local workspace with no login, accounts or payments, and works out of the box on a deterministic built-in simulator (no market-data credentials needed). A free Upstox feed can be configured via .env. Simulated headlines and prices are clearly labelled as simulated.

Personal use only. Research and learning tool — not investment advice.
