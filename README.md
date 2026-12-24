# Ask-Your-Warehouse

I built this because of a simple problem. Someone on a business team has a question like "how did revenue look by category last month," and then they wait. They file a request, an analyst writes SQL, and the answer comes back a day or two later. The data was sitting there the whole time.

So this project lets you ask the warehouse in plain English:

```bash
python -m ask_warehouse "Revenue by category"
```

You get the answer, a small table, the exact SQL that ran, and the table it read from. If you do not trust the number, you can copy the SQL into DuckDB and check it yourself. That last part mattered to me. An answer you cannot check is not worth much.

![Revenue by category](docs/demo-revenue-by-category.png)

That chart comes from the sample data in this repo. Electronics is way ahead of the other categories, mostly because the items cost more, not because it sells the most units.

## How it works

```mermaid
flowchart LR
    A[Your question] --> B[Planner]
    B --> C[Semantic layer<br/>metrics.yml]
    C --> D[SQL built from<br/>governed definitions]
    D --> E[Guardrails<br/>read-only checks]
    E --> F[(DuckDB warehouse<br/>fct_order_items)]
    F --> G[Answer + table<br/>+ SQL + source]
```

The important piece is the semantic layer in `semantic/metrics.yml`. It defines each metric once, in one place:

- **Revenue** is net revenue from items that were not returned.
- **Orders** counts distinct orders with at least one item that was not returned.
- **Average order value** is net revenue divided by those orders.
- **Units sold** and **return rate** are defined the same way, in the same file.

The planner reads your question, matches it to a metric, an optional dimension (month, category, region, channel, product), and any filters it recognizes. Then it builds SQL only from those definitions. It never invents a column.

I want to be honest about what this is. It is not free-form text-to-SQL, and there is no LLM in the loop right now. It is a governed semantic-layer agent with a rule-based planner. I picked that on purpose. Raw text-to-SQL demos look great until the model quietly defines revenue three different ways in three answers. Here, revenue means one thing everywhere. If I add an LLM planner later, it will have to output the same kind of plan (metric, dimension, filters) and pass the same checks. It will not get to write raw SQL.

Before anything runs, the SQL goes through guardrails in `ask_warehouse/guardrails.py`:

- SELECT statements only, one statement at a time
- only allowlisted mart tables (`fct_order_items`, `dim_products`, `dim_customers`)
- no comments, no UNION, no write keywords
- a LIMIT is required, capped at 500 rows

## The sample data

No download and no API key. A seed script generates synthetic retail data with a fixed seed, so you get the same numbers I get:

- 18,000 orders and 33,120 order items, January 2024 to December 2025
- 2,500 customers, 144 products, 6 categories, 5 regions, 4 channels
- orders grow over time and spike in November and December, because flat data makes boring charts
- total net revenue in the sample data is $4,039,805, up 61.0% from 2024 to 2025

The warehouse follows a simple raw, staging, mart layout. SQL models live in `models/staging/` and `models/marts/`, and the mart the agent reads is `fct_order_items`, one row per order item.

## Try it yourself

You need Python 3.10 or newer.

```bash
git clone https://github.com/Rohith52/ask-your-warehouse.git
cd ask-your-warehouse
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Build the warehouse:

```bash
python -m ask_warehouse build
```

Ask questions from the terminal:

```bash
python -m ask_warehouse "Revenue by category"
python -m ask_warehouse "Top 5 products by revenue"
python -m ask_warehouse "Compare revenue in 2024 vs 2025"
python -m ask_warehouse examples
```

Or use the Streamlit app, which shows a chart plus the SQL:

```bash
streamlit run app.py
```

Run the tests:

```bash
python -m pytest -q
```

There are 37 tests. They cover the data build, the semantic layer, the question shapes the planner supports, the SQL guardrails, and end-to-end answers. One test checks that revenue by category adds up to total revenue, which is the kind of thing that breaks quietly if a metric definition drifts.

There is also a small evaluation set in `eval/questions.json`: 15 fixed questions with the answers the sample data should give, including two questions it should refuse. Run it with:

```bash
python scripts/run_eval.py
```

The seed is fixed, so if one of those numbers moves, the planner or a metric definition changed. I would rather find that out from a failing eval case than from someone reading a wrong number in a chart.

## Questions it can answer

- Totals: "What was total revenue?"
- Breakdowns: "Revenue by category", "Average order value by region"
- Trends: "Monthly revenue trend" (24 months, peak was December 2025 at $330,727)
- Rankings: "Top 5 products by revenue", "Bottom 5 products by revenue"
- Filters: "Revenue by category in the West", "Units sold by channel in December 2025", "Revenue by category in Q4 2025"
- Year comparisons: "Compare revenue in 2024 vs 2025"

More examples are in `examples.txt`.

## What it cannot do yet

- It only knows the five metrics and five dimensions in the semantic layer. Ask about churn or forecasts and it will say so, then suggest questions it can answer.
- The planner is rule-based, so odd phrasing can miss. "Revenue by category" works. A long sentence with three filters and a comparison in it probably does not.
- Filters only match the values in the sample data. A new region or category needs a line added to `metrics.yml`.
- The data is synthetic. The shape is realistic, but do not read anything into the actual dollar amounts.

## Design choices

**Why a semantic layer instead of raw text-to-SQL?** Because the hard part of self-service analytics is not generating SQL. It is making sure everyone means the same thing by "revenue." Defining metrics once and building every query from those definitions solves that, and it makes every answer easy to audit.

**Why DuckDB?** It runs locally, it is free, it handles this size of data easily, and there is no server to set up. Clone, install, run. That matters if you want someone to actually try the project.

**Why synthetic data with a fixed seed?** So the project runs anywhere with no downloads, no keys, and no private data, and so the numbers in this README match what you see when you run it.

## Project structure

```text
ask-your-warehouse/
  app.py                     Streamlit app
  ask_warehouse/
    build.py                 sample data generation and warehouse build
    semantic.py              loads semantic/metrics.yml
    planner.py               English question to governed plan
    guardrails.py            read-only SQL checks
    agent.py                 runs the plan, formats the answer
    evaluation.py            checks answers against eval/questions.json
    cli.py                   command line entry point
  semantic/
    metrics.yml              metric, dimension, and filter definitions
  models/
    staging/                 stg_orders, stg_order_items
    marts/                   fct_order_items, dim_products, dim_customers
  scripts/
    make_demo.py             rebuilds the chart at the top of this README
    run_eval.py              runs the evaluation question set
  eval/
    questions.json           fixed questions with expected answers
  tests/                     pytest suite
  examples.txt               questions to try
```

## Next steps I have in mind

- An optional LLM planner for messier phrasing, still forced to output a governed plan
- More metrics, like repeat customer rate, once the customer dimension earns it
- Growing the evaluation set as new question shapes land, so planner changes keep getting measured instead of guessed
