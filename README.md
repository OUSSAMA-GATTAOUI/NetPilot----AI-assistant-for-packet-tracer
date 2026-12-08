<div align="center">

# 🛰️ NetPilot

**AI assistant that builds and verifies Cisco Packet Tracer labs for you**

![Platform](https://img.shields.io/badge/platform-Windows%2010%2B-0078D6?logo=windows)
![Python](https://img.shields.io/badge/python-3.10--3.12-3776AB?logo=python&logoColor=white)
![Packet Tracer](https://img.shields.io/badge/Packet%20Tracer-8.2.x-1BA0D7)
![AI](https://img.shields.io/badge/AI-Gemini%20%7C%20Groq%20%7C%20OpenRouter%20%7C%20Ollama-8A2BE2)

</div>

---

## Overview

NetPilot is a Windows desktop assistant that turns a lab description into a working Packet Tracer topology. Give it a PDF, Word, text, or JSON lab file (or just describe the network in chat) and it will:

1. **Read** the lab document
2. **Plan**: generate a structured network plan you can review
3. **Build**: run each step through [PTBuilder](https://github.com/kimmknight/PTBuilder)
4. **Verify**: check the result using screen inspection and Packet Tracer commands

## Features

- 💬 **Chat-driven labs**: describe a network in plain language or attach a lab file
- 📄 **Document parsing**: PDF, Word, text, and JSON inputs
- 🗺️ **Reviewable plans**: approve the plan before anything is built
- 🎛️ **Execution control**: Pause, Step, Stop, and Resume plan
- 🎓 **Learning mode**: confirm every build step one by one
- ✅ **Verification**: screen OCR and Packet Tracer commands, plus connectivity checks
- 📊 **Reports and diagrams**: save lab state and generate reports
- 🔌 **Multiple AI providers**: Gemini, Groq, OpenRouter, or fully local with Ollama
- 📴 **Offline mode**: rule-based commands with no external AI requests

## How it works

```
Lab file / chat  →  Parser  →  Planner  →  Plan review  →  Executor (PTBuilder)  →  Verifier (OCR + PT commands)  →  Report
```

## Requirements

| Requirement | Details |
|---|---|
| OS | Windows 10 or later |
| Python | 3.10–3.12, 64-bit (3.11 recommended) |
| Cisco Packet Tracer | 8.2.x |
| PTBuilder | [PTBuilder](https://github.com/kimmknight/PTBuilder) installed in Packet Tracer (see below) |
| AI provider | An API key, unless using Ollama or offline mode |

> 💡 Set Windows display scaling to **100%** for reliable screen-based controls.

### Installing PTBuilder

NetPilot relies on [PTBuilder](https://github.com/kimmknight/PTBuilder), a Packet Tracer extension by [@kimmknight](https://github.com/kimmknight) that lets scripts create networks.

1. Download the `Builder.pts` module from the [PTBuilder repository](https://github.com/kimmknight/PTBuilder).
2. Open Packet Tracer.
3. Go to **Extensions → Scripting → Configure PT Script Modules**.
4. Add the downloaded `.pts` file.
5. Restart Packet Tracer.

## Quick start

```bash
git clone https://github.com/OUSSAMA-GATTAOUI/NetPilot----AI-assistant-for-packet-tracer.git
cd NetPilot----AI-assistant-for-packet-tracer

setup.bat                 # creates the virtual environment and installs dependencies
copy .env.example .env    # then add your provider API key in .env
run.bat                   # start Packet Tracer first, then launch NetPilot
```

To use the command-line interface instead of the desktop UI:

```bash
run.bat --cli
```

## Configuration

All settings live in `.env`.

### Provider

| Variable | Description |
|---|---|
| `PROVIDER` | `gemini` (default), `groq`, `openrouter`, or `ollama` |
| `GEMINI_API_KEY` | Key for Gemini |
| `GROQ_API_KEY` | Key for Groq |
| `OPENROUTER_API_KEY` | Key for OpenRouter |

### Models

| Variable | Description |
|---|---|
| `AGENT_MODEL` | Model used for tool execution |
| `PLANNER_MODEL` | Model used for document planning |
| `MODEL_POOL` | Comma-separated fallback models; entries can be `model` or `provider:model` |

### Options

| Variable | Effect |
|---|---|
| `OFFLINE=1` | Blocks all external AI requests |
| `PARSER=0` | Disables local document parsing |
| `EVIDENCE=0` | Skips extra evidence captures for reports |

### Using Ollama (local models)

1. Start the Ollama local server.
2. Set `PROVIDER=ollama`.
3. Set `AGENT_MODEL` and `PLANNER_MODEL` to installed model names.

Optional: create the model configured by this project, then set both variables to `netpilot-qwen`:

```bash
ollama create netpilot-qwen -f Modelfile.netpilot
```

## Using the app

1. Describe a network in chat, or attach a PDF, Word, text, or JSON lab file.
2. Review the generated plan.
3. Run it, and use **Pause**, **Step**, **Stop**, or **Resume plan** to stay in control.

Useful tools:

- **Learning mode**: confirm each build step
- **Offline mode**: rule-based commands only, no AI requests
- **Test vision**: check that NetPilot can read the Packet Tracer window
- **Dock windows side by side**: arrange NetPilot and Packet Tracer for you

## Tips and limitations

- Keep Packet Tracer **visible** and **don't move the mouse** during automated actions.
- Verification relies on screen OCR and Packet Tracer behavior, so results can vary.
- Device command automation can differ between Packet Tracer versions; 8.2.x is the target.

## Troubleshooting

| Problem | What to try |
|---|---|
| NetPilot can't see Packet Tracer | Run **Test vision**, dock the windows, set display scaling to 100% |
| PTBuilder actions do nothing | Confirm the `.pts` module is added and Packet Tracer was restarted |
| AI errors or rate limits | Check your API key, or add fallbacks in `MODEL_POOL` |
| No internet or no key | Use Ollama or set `OFFLINE=1` |
| Setup fails | Check you're on 64-bit Python 3.10–3.12 |

## Project layout

```
.
├── main.py, ui.py          # Desktop and CLI entry points
├── netpilot/               # Planning, parsing, templates, execution,
│                           # Packet Tracer integration, verification, reporting
│   └── recipes.json        # Reusable network configuration recipes
├── requirements.txt        # Python dependencies
├── setup.bat, run.bat      # Windows setup and launch scripts
├── Modelfile.netpilot      # Optional Ollama model definition
└── .env.example            # Sample configuration (no credentials)
```

Runtime state and generated files are written to `workspace/` and are excluded from Git.

## Security

Never commit your `.env` file. Only `.env.example` (no credentials) belongs in the repository.

## Acknowledgments

- [PTBuilder](https://github.com/kimmknight/PTBuilder) by Kim Knight, the Packet Tracer extension that makes scripted topology creation possible.

## License

<!-- Add your license, e.g. MIT -->

## Author

Built by [Oussama Gattaoui](https://github.com/OUSSAMA-GATTAOUI).
