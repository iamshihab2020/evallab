# Model retirement list

`retirements.json` lists models that providers have announced they will shut down. EvalLab matches it against the models its agents and judges use, warns before the date, and refuses to call a Groq model after it. The list is kept by hand: nothing scrapes it.

## Each entry

| Field | Meaning |
|---|---|
| `provider` | Lower-case letters and digits, as EvalLab names it: `groq`, `openai` |
| `model` | The exact model ID the provider's API takes. One entry per ID: a dated snapshot and its alias are two entries |
| `retires_on` | The shutdown date the provider gives, `YYYY-MM-DD` |
| `replacement` | The model the provider recommends instead, or `null` when it names none |
| `source_url` | The provider's official deprecation page. No blogs, forums or news |
| `checked_on` | The date a person last read that page and confirmed this entry, `YYYY-MM-DD` |
| `note` | Optional: anything that limits the retirement, such as a tier |

The API refuses to start if an entry has a missing field, an unknown field, a malformed date, a source that is not `https://`, or the same provider and model twice.

## Monthly upkeep (about 15 minutes)

1. Open each source page:
   - Groq: <https://console.groq.com/docs/deprecations>
   - OpenAI: <https://developers.openai.com/api/docs/deprecations>
2. For every entry from that provider, confirm the date and the replacement against the page, then set `checked_on` to today.
3. Add new chat-model retirements from the page. Leave out audio, image, realtime and embedding models: EvalLab never calls those.
4. Leave past entries in place. Old agents and runs still use those models, and the run refusal reads them.
5. Run `uv run pytest tests/test_retirements.py`.

If a month is skipped, the app says "Retirement list last checked N days ago" once the oldest `checked_on` is more than 30 days old.

## Known gaps

- Only Groq and OpenAI are tracked.
- OpenAI's plain alias `gpt-4o` is not on its deprecation page, so it is not listed.
- Groq warns that Preview models "may be discontinued at short notice". A monthly check can miss those, so EvalLab offers Production models only.
