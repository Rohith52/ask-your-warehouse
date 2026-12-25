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
    A[Your question] --> B[Planner<br/>rules, or local LLM]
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

The planner reads your question, matches it to a metric, an optional dimension (month, quarter, category, region, channel, product), and any filters it recognizes. Then it builds SQL only from those definitions. It never invents a column.

I want to be honest about what this is. It is not free-form text-to-SQL. There are two planners. The default one is rule-based. The optional one uses a local LLM through Ollama, for messier phrasing. Both have to output the same kind of plan (metric, dimension, filters) and pass the same checks. Neither gets to write raw SQL. Raw text-to-SQL demos look great until the model quietly defines revenue three different ways in three answers. Here, revenue means one thing everywhere, whichever planner you use.

## The optional AI planner (v2)

The rule-based planner is fine with clear questions like "Revenue by category". It is weaker on loose phrasing like "which categories made the most money out West last quarter". That is what the LLM planner is for.

The important part is what the model is allowed to do. It never writes SQL. It only picks from the definitions in `semantic/metrics.yml` and answers with a small JSON plan: a metric, an optional dimension, filters, a ranking, and a period. The code checks every name and value in that plan against the semantic layer. An unknown metric, an unknown filter value, or a stray `sql` key gets the whole plan rejected. Only then does the same SQL builder and the same guardrails run it. Forecast and churn questions are refused before the model is even asked, same as with the rules planner.

It runs a local model through [Ollama](https://ollama.com), so it is free and needs no API key. Nothing leaves your machine. If Ollama is not running, or the model returns a plan that fails the checks, the rule-based planner answers instead and the output says so. Every answer shows which planner produced it.

To try it:

1. Install Ollama from ollama.com. On Windows it is a normal installer.
2. Pull a model. This downloads a few GB, once:

```bash
ollama pull llama3.1
```

3. Ask with the LLM planner:

```bash
python -m ask_warehouse --planner llm "Which categories made the most money?"
```

Or switch it on for every question, including the Streamlit app. PowerShell:

```powershell
$env:ASK_WAREHOUSE_LLM = "ollama"
python -m ask_warehouse "Which categories made the most money?"
```

macOS or Linux:

```bash
ASK_WAREHOUSE_LLM=ollama python -m ask_warehouse "Which categories made the most money?"
```

Two more settings if you want them: `OLLAMA_MODEL` picks a different model you have pulled, like `qwen2.5`. `OLLAMA_HOST` points at a different Ollama address. The defaults are `llama3.1` and `http://localhost:11434`.

Honest limits: a small local model can still pick the wrong metric or miss a filter. The guardrails stop it from inventing columns or writing its own SQL, but they cannot stop it from misunderstanding you. That is why the answer always shows the SQL and the metric definition. If the plan looks wrong, you can see it. The rule-based planner is still the default, and it needs none of this setup.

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

Pick a planner explicitly if you want. `auto` is the default: LLM only when `ASK_WAREHOUSE_LLM=ollama` is set, rules otherwise. `llm` tries local Ollama and falls back to rules if it is not running:

```bash
python -m ask_warehouse --planner rules "Revenue by category"
python -m ask_warehouse --planner llm "Which categories made the most money?"
```

Or use the Streamlit app, which shows a chart plus the SQL:

```bash
streamlit run app.py
```

Run the tests:

```bash
python -m pytest -q
```

There are 55 tests. They cover the data build, the semantic layer, the question shapes the planners support, the SQL guardrails, and end-to-end answers. The LLM planner tests fake the model call, so they run with no Ollama installed. They check that a good plan gets through, an unknown metric or a `sql` key gets rejected, bad JSON falls back to the rules planner, and churn questions are refused before the model is asked. One test checks that revenue by category adds up to total revenue, which is the kind of thing that breaks quietly if a metric definition drifts.

There is also a small evaluation set in `eval/questions.json`: 16 fixed questions with the answers the sample data should give, including two questions it should refuse. Run it with:

```bash
python scripts/run_eval.py
```

That runs the rules planner, so the result is the same every time. With Ollama running you can measure the LLM planner against the same questions:

```bash
python scripts/run_eval.py --planner llm
```

The seed is fixed, so if one of those numbers moves, the planner or a metric definition changed. I would rather find that out from a failing eval case than from someone reading a wrong number in a chart.

## Questions it can answer

- Totals: "What was total revenue?"
- Breakdowns: "Revenue by category", "Average order value by region"
- Trends: "Monthly revenue trend" (24 months, peak was December 2025 at $330,727), "Quarterly revenue trend" (8 quarters, peak was 2025-Q4 at $870,452)
- Rankings: "Top 5 products by revenue", "Bottom 5 products by revenue"
- Filters: "Revenue by category in the West", "Units sold by channel in December 2025", "Revenue by category in Q4 2025"
- Year comparisons: "Compare revenue in 2024 vs 2025"

More examples are in `examples.txt`.

## What it cannot do yet

- It only knows the five metrics and six dimensions in the semantic layer. Ask about churn or forecasts and it will say so, then suggest questions it can answer.
- The rules planner can miss odd phrasing. "Revenue by category" works. A long sentence with three filters and a comparison in it probably does not. The optional LLM planner handles looser wording, but a small local model can still pick the wrong metric. Check the SQL under the answer.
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
    planner.py               English question to governed plan (rules)
    llm_planner.py           optional local Ollama planner, same governed plan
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

- Measuring the LLM planner against the rules planner on a bigger eval set, so I know where the model actually helps
- More metrics, like repeat customer rate, once the customer dimension earns it
- Growing the evaluation set as new question shapes land, so planner changes keep getting measured instead of guessed
