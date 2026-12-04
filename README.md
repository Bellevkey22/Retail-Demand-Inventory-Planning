# Retail Demand and Inventory Planning

· December 2026 · *work in progress*

I take two years of real sales transactions from a UK online gift-ware wholesaler and act as its supply planner: when does demand peak, which products matter most, and how much safety stock do the key products need?

## Documents

- [Project overview](https://docs.google.com/document/d/1XCbL8Vi4xC_RDUhpoMbgWpIAdq6iT9UPneHUDeSwc9E/view)
- [Data quality and cleaning summary](https://docs.google.com/document/d/18nK91VOPR7vDYo3TU_J8_YBAEW_7ta_c3ctm-a1OhqU/view) (one page)
- [Data cleaning log](https://docs.google.com/document/d/1JghaGseoBrX0fZM-T9we4In0gIKlIAWgfjNk1-YmD4k/view)
- [Q1: Seasonal peak](https://docs.google.com/document/d/177dO7vvcHbi086w1duO2YUBX9krVZQwsPr4RCCGIhJ4/view)
- [Q2: ABC analysis](https://docs.google.com/document/d/1Yatg6qWbdc4lQBp-va6vLsBERDkvFQFUd2qchK6_Wuw/view)

## Data

- **Source:** [Online Retail II, UCI Machine Learning Repository](https://archive.ics.uci.edu/dataset/502/online+retail+ii) (dataset 502, CC BY 4.0). All transactions of a UK-based online retailer, 1 Dec 2009 to 9 Dec 2011.
- **Size:** 1,067,371 rows, 8 fields (invoice, product code, description, quantity, date, price, customer ID, country).
- The raw and clean data files are not stored in this repository because of their size. Download the raw file from UCI and run the notebook to recreate the clean file.

## Workflow

1. **Cleaning (Python, pandas):** `notebooks/Online_Retail_Cleaning.ipynb`
2. **Analysis (Excel):** SUMIFS summaries built directly on the clean data, one sheet per question
3. **Assumptions:** `assumptions/Planning_Assumptions.xlsx`, with lead time, cost and holding-cost figures and their sources

## 1. Data cleaning

The raw file is a sales ledger, not a demand history. Main issues I found and fixed:

| Issue | Rows | What I did |
|---|---|---|
| The two yearly sheets overlap on 1–9 Dec 2010 | 22,523 | Removed the second copy. Left in, it overstates December 2010 revenue by about 50% |
| Exact duplicate lines | 11,812 | Kept the first copy |
| Cancellations (invoice starts with C) | 17,914 | Moved to their own table and matched to the original sale |
| Orders cancelled within 24 hours | 1,331 | Removed the original sale (the order never shipped). Later cancellations are returns, so the sale was kept |
| £0 stock write-offs ("damaged", "missing") | 5,956 | Moved to a separate stock adjustments table |
| Postage, fees, vouchers, test codes | 5,870 | Removed |
| Product names spelled several ways | 596 products | One master name per product |

Result: **1,001,965 clean sales lines**, 4,717 products, 43 countries. The notebook's last check confirms every raw row is accounted for.

When I ran the notebook on my own laptop, one count came out 1 higher than expected (6,180 vs 6,179). The cause was tied values being sorted differently on different machines, so I added a fixed tie-break and the result is now the same everywhere.

Details: see the cleaning log and data quality summary linked above (PDF copies in `docs/`).

## 2. Findings so far

### Q1. How strong is the seasonal peak?
- Monthly units summed with SUMIFS across the three year sheets, then compared with the average month of the same 12-month cycle (Dec–Nov).
- **November runs at 1.64× an average month** (1.55 in 2010, 1.73 in 2011, so the peak got sharper).
- Demand starts rising in September. September to November is over a third of the year's units.
- March 2010 looks high (1.12) but March 2011 does not (0.87). The 2010 spike came from one wholesale customer's bulk order, not seasonality.

### Q2. Which products matter most? (ABC analysis)
- Products ranked by revenue with a running percentage.

| Class | Products | Share of products | Share of revenue |
|---|---|---|---|
| A | 1,042 | 22.1% | 80% |
| B | 1,260 | 26.7% | 15% |
| C | 2,415 | 51.2% | 5% |

- A fifth of the range makes 80% of revenue. Half the range makes only 5%, which makes it a candidate for range review and minimal stock.

### Q3. How much safety stock do the top products need? *(in progress)*
- Monthly demand for the top 5 products over the last 12 months, with lead time, cost and holding-cost assumptions from public sources.
- Will compare safety stock and its cost at 95% and 99% service.

## Assumptions

The data has sales only, with no supplier, cost or stock information, so these are sourced estimates:

| Assumption | Value | Source |
|---|---|---|
| Supplier lead time | ~72 days | 28 days production (my assumption) + World Bank LPI export/import times (2010) + Ningbo–Felixstowe sea transit |
| Lead-time variation | 4.5 days | Fastest to slowest sea transit (32–50 days) ÷ 4 |
| Cost of goods | 73% of selling price | Eurostat structural business statistics, UK wholesale of household goods, 2010–2011 |
| Holding cost | 25% of stock value per year | Middle of the common 20–30% benchmark |

## Limitations

- Sales show what was available, not true demand. Stockouts are invisible in the data.
- Only two full seasonal cycles are available.
- Lead time and cost are sector-level assumptions, not this company's figures.

## Repository

```
notebooks/     cleaning notebook (Python)
docs/          cleaning log and data quality summary
assumptions/   sourced planning assumptions (Excel)
images/        charts from the Excel analysis
```
