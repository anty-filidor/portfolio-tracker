# Portfolio tracker — project brief

## Purpose

Build a small, single-user, local web application for tracking personal assets, purchases/sales,
investment performance and periodic historical valuations. The owner is comfortable with Python,
SQL, Mac and Git. Updates are occasional (roughly every two months) and can be prepared from broker
statements and screenshots by ChatGPT.

This is a handoff from a discussion and a prototype Excel workbook. Start with a simple MVP. Do not
copy the spreadsheet layout or its complex formulas into the interface.

## Core requirements agreed with the owner

- Six primary asset categories include cash, Polish retail government bonds, exchange-traded
  securities, physical precious metals, real estate and retirement provision (ZUS, PPK).
- Separate the asset type, account/wrapper and intended use. Accounts are ordinary domestic
  brokerage, ordinary international brokerage, brokerage IKZE, ordinary retail bonds and
  IKE-Obligacje. Display an ordinary/IKZE or ordinary/IKE badge/filter where relevant.
- Exchange-traded securities: stocks, ETFs and ETCs (keep the last distinct). A bond ETF is an ETF
  with bond exposure and a gold/silver ETC is a traded security. For each holding, display
  instrument name, ISIN, account, units, acquisition cost, average unit purchase price, market
  value, currency and gain. Selecting a holding shows purchases by date, units, unit price, currency
  and fees when known. Multiple purchases and accounts must be represented separately. Provide
  aggregate groupings by instrument without double-counting account-specific lots.
- Retail bonds: group by ordinary and IKE; show series, units, purchase date or derived date,
  nominal value, current value and estimated excess above nominal. Use the series as the issue
  identifier and record separate purchases by account and date. Display maturity dates in the main
  table and chart current value by type and recorded redemption units by calendar quarter. No
  maturity forecasts or planning simulations.
- Cash: personal reserve and broker cash, with account and currency. Broker cash must count exactly
  once in total assets. Account totals may include cash, but a breakdown by asset class must
  separate securities and cash.
- Physical precious metals: keep bars and coins by purchase lot, date or known purchase period,
  weight, purchase cost and documented valuation. Record the valuation source and date and show the
  unrealised gain against the purchase cost. Include bullion in investment totals and net worth.
- Real estate: preserve dated acquisition, expense and liability evidence for each property. Show
  the purchase price, combined fit-out and financing costs, dated estimated sale price and gain over
  documented costs. A documented period CPI factor can provide an approximate real gain. Retain the
  valuation method and deduct the remaining mortgage from net worth. Do not forecast prices.
- Retirement: group ZUS main account, subaccount and any initial capital as separate entries; show
  total ZUS. Keep PPK as separate account(s) when provided. ZUS is an accrued pension record, not
  liquid/investable property. PPK is a retirement asset with its own withdrawal restrictions, not a
  fully locked ZUS balance.
- The owner considers ZUS and IKZE earmarked for retirement; ordinary brokerage, IKE and
  non-registered bonds may eventually be liquidated for a home. Keep intended use as a separate
  optional tag.
- Support historical snapshots with as-of dates. An update creates/updates an explicitly identified
  snapshot. Never silently overwrite or fabricate historical valuations.

## UI

A clear main dashboard with category totals defaulting to PLN, investable assets distinct from the
estimated total private net worth, and restricted retirement amounts separately visible. Six asset
sections. Select a security to see transaction lots below the holdings table. The overview answers
how much the portfolio is worth, what makes up its net worth, and how its value changed since the
preceding valuation when both are comparable. The IKZE switch applies to net worth, its breakdown,
cash and investments, and the historical comparison. Composition uses property equity after mortgage
debt. ZUS, PPK and IKZE balances appear in a separate retirement section. Show a historical value
chart once there are at least two comparable valuations. Show the valuation date, currency and data
coverage. The valuation date and display currency are shared across sections. Display conversion
uses saved rates from each valuation date. Polish labels initially; code and schema identifiers in
English.

The owner asked to remove technical control sheets and excessive forecasting. Validations should run
during import and be conveyed only as helpful errors or a concise import summary. No forecast,
automated trading, investment advice or live account integrations in the MVP.

## Technical implementation

Use Python 3.12+, Streamlit for the UI, SQLite through `sqlite3`, and Pydantic for import
validation. Keep financial calculations independent of the UI. Selecting a security/account row
shows its purchase history immediately below the holdings table. Serve on loopback by default. Use a
relational schema with instruments, accounts, transactions/operations, snapshot headers, holdings or
asset valuations, exchange rates and provenance. Distinguish cash movements from purchases/sales,
dividends, fees and internal transfers. Keep dates ISO 8601, store money as Decimal or integer minor
units, and preserve the original currency and precise historic FX rate. Avoid floating-point
rounding in financial accounting.

Implement an explicit import preview with validation and an import commit, repeatable on overlapping
exports without duplicate transactions. Start from the prepared private seed JSON rather than
deriving current balances from scratch. Source statements and CSVs remain available for deeper
lot-level reconciliation. Preserve source evidence and do not infer missing facts. Treat unavailable
data as null, not zero. Corporate actions can make transaction history alone insufficient to
reconstruct current lots; preserve verified statement holdings and mark unresolved cost-lot
genealogy clearly.

## Financial calculations

- Position gain = current position value minus acquisition cost of current held units, in the same
  reported currency. Mark it as unrealized and disclose when acquisition cost is estimated or
  average. Where cost currency and quote currency differ, explicitly convert on a dated basis.
- Total brokerage account gain vs zero-interest cash in PLN = ending value including broker cash +
  external withdrawals − external deposits (from inception), after matching internal transfers. Cash
  dividends and realized results already retained in balances are not added again. Do not add FX
  conversion legs or trades as external deposits. Foreign contributions converted at documented
  historical FX; offer a secondary original-deposit-currency cash benchmark only if useful.
  Annualized XIRR using dated external flows and final marked value is optional. State that tax
  relief and future exit costs are excluded.
- Total retail-bond profit needs account cash-flow history for paid coupons, redeemed bonds and
  reinvestments. The current lot-level surplus above nominal is useful, but label it accurately,
  before potential taxes/exit fees and historical cash flows.
- Real estate acquisition expenses and financing expenses are separate from market valuation. Keep
  estimated value dated; gains in nominal PLN. Do not count ZUS account/subaccount values twice or
  include them as liquid private wealth.

## Data, privacy and backups

Keep financial data local. The application must never automatically transmit actual data to external
analytics, AI or cloud services. Provide a local JSON export for backups.

The private seed JSON is the starting point for migration. The owner can provide updated statements,
CSVs or screenshots for later imports.

## Initial milestone

Create a runnable local MVP and tests from synthetic data, then import the provided seed locally,
validate the totals and select securities to inspect known purchase operations. If a field is
missing, display the uncertainty and leave it editable. Do not invent purchase lots or historical
snapshots. Write commands to run and back up the application.

See the [implementation plan](implementation-plan.md) for the commit sequence.
