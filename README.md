# AI Data Augmentor

An agentic company data enricher. Give it a CSV of company names and it fills in
each company's headquarters, main phone number, and official website by searching
the web, judging what it finds, and refusing to guess when it cannot verify a fact.

Built for the ELVTR Chief AI Officer program, Assignment 3. This run enriches a
roster of 50 outdoor gear and apparel companies.

## What makes it an agent, not a scraper

The script does not contain scraping rules, site specific selectors, or a fixed
search strategy. It tells the model what is wanted and lets the model decide how
to get it. Inside one call per company, the model:

1. Chooses its own web searches.
2. Judges whether a result is trustworthy, and searches again when it is not confident.
3. Reasons about ambiguous names, using the fact that every company in the batch
   sits in the outdoor gear and apparel space (clothing, footwear, packs, tents,
   sleep systems, drinkware, climbing and navigation hardware).
4. Marks a field `unverified` rather than inventing a value. A wrong fact is worse
   than an honest blank.

A confidence gate in code backs this up: any answer below the configured
confidence floor is forced to `unverified` before it reaches the output file. In
this run, 8 of the 50 companies carry at least one `unverified` field, because no
primary source phone line could be confirmed for them.

## The brand vs parent rule

Many outdoor brands are owned by larger holding companies. The agent returns the
brand's own headquarters, phone, and website, not the parent conglomerate's. For
example, The North Face resolves to its own Denver headquarters and
thenorthface.com, not to VF Corporation. Arc'teryx resolves to North Vancouver,
not to Amer Sports.

## Quick start

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...        # or put it in a local .env
python enrich_companies.py --input starter-companies.csv --output companies_enriched.csv
```

The run narrates its reasoning for each company as it goes, then writes a new
`companies_enriched.csv`. It never overwrites the original input, and it versions
the output rather than clobbering a previous run.

## Files

| File | Purpose |
|------|---------|
| `starter-companies.csv` | Input, one company name per row. 50 outdoor gear and apparel companies. |
| `enrich_companies.py` | The agent. Reads the input, enriches each row, writes the output. |
| `companies_enriched.csv` | Output. HQ, phone, website, plus the resolved entity, a confidence label, and the model's reasoning. |
| `companies_enriched.xlsx` | The same output as an Excel workbook, with unverified cells highlighted. |
| `reflection.pdf` | One page reflection on tools, prompt and code structure, and the challenges handled. |
| `requirements.txt` | Python dependencies. |

## The hard cases in this dataset

- **Stanley** is the outdoor drinkware brand (PMI Worldwide, Seattle), not Stanley
  Black and Decker the power tool company. Entity resolution has to pick the
  outdoor read.
- **Sonder** is Alpkit's in house bike brand in the UK, not the hospitality
  company of the same name. Its phone and website are left `unverified` because no
  brand specific line resolves from a primary source.
- **VF, Deckers, and Columbia rollups** own several of the listed brands. Each
  brand is resolved to its own footprint, not folded into the parent.

## Configuration

- `AUGMENTOR_MODEL` environment variable overrides the model id.
- `MIN_CONFIDENCE_TO_COMMIT` in the script sets how strict the no guessing gate is.
  Default is `medium`. Raise it to `high` for maximum caution, more `unverified`
  fields, zero hallucination tolerance.

## License

MIT.
