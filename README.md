# EcoPrompt

A local React dashboard that rewrites prompts into shorter, model-aware versions — estimating token savings and tracking lifetime costs across OpenAI, Claude, and Gemini models.

## Features

- Optimize prompts with Balanced or Aggressive modes
- Target-model-aware rewriting (OpenAI, Anthropic, Google, custom)
- Token savings estimation with cost breakdown
- Prompt validation and auto-repair
- High-risk prompt detection (legal, medical, financial, code-heavy, etc.)
- Lifetime savings stats persisted locally

## Requirements

- Python 3.8+
- OpenAI API key

## Setup

```bat
set OPENAI_API_KEY=your_key
start.bat
```

Or create a `.env` file in the project root:

```dotenv
OPENAI_API_KEY=your_key
```

Then open `http://127.0.0.1:8765` in your browser.

> The browser never receives your API key — it only talks to the local Python server.

## Notes

- The optimizer model is fixed as `gpt-5.5` in the backend.
- Target model catalog is in `data/models.json` — update pricing without touching backend code.
- Token counts are estimated unless the API returns usage metadata.
- Savings = target-model gross savings − optimizer + validation costs.
- Lifetime stats are saved in `data/stats.json`.
- The UI loads React from CDN — browser needs internet access.
