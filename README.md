# NetPilot

NetPilot is a Windows desktop assistant for building and checking Cisco Packet Tracer labs. It reads lab documents, creates a structured network plan, runs build steps through PTBuilder, and verifies results using screen inspection and Packet Tracer commands.

## Requirements

- Windows 10 or later
- Python 3.10–3.12 (64-bit; Python 3.11 recommended)
- Cisco Packet Tracer 8.2.x
- PTBuilder installed in Packet Tracer
- An API key for a supported AI provider, unless using Ollama or offline mode

To install PTBuilder, open Packet Tracer and go to **Extensions > Scripting > Configure PT Script Modules**. Add the PTBuilder `.pts` module, then restart Packet Tracer. Windows display scaling at 100% is recommended for screen-based controls.

## Setup

1. Clone or download this repository.
2. Run `setup.bat` to create the virtual environment and install dependencies.
3. Copy `.env.example` to `.env` and add a provider API key.
4. Open Packet Tracer and run `run.bat`.

To use the command-line interface, run `run.bat --cli`.

## Configuration

Set `PROVIDER` to `gemini` (default), `groq`, `openrouter`, or `ollama`. Add the matching key as `GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENROUTER_API_KEY`. For Ollama, start its local server and set `AGENT_MODEL` and `PLANNER_MODEL` to installed model names.

`AGENT_MODEL` and `PLANNER_MODEL` select the models for tool execution and document planning. `MODEL_POOL` can contain comma-separated model names or `provider:model` entries for fallback. Set `OFFLINE=1` to prevent external AI requests, `PARSER=0` to disable local document parsing, or `EVIDENCE=0` to skip extra report evidence captures.

To create the optional Ollama model configured by this project, run `ollama create netpilot-qwen -f Modelfile.netpilot`, then set both model variables to `netpilot-qwen`.

## Using the app

- Describe a network in chat or attach a PDF, Word, text, or JSON lab file.
- Review the plan before building and use **Pause**, **Step**, **Stop**, or **Resume plan** to control execution.
- Enable **Learning mode** to confirm each build step.
- Use **Offline mode** for supported rule-based commands without AI requests.
- Use **Test vision** and **Dock windows side by side** to prepare Packet Tracer.

The app can save lab state, generate diagrams and reports, and run connectivity checks. Verification depends on screen OCR and Packet Tracer behavior, so keep Packet Tracer visible and avoid moving the mouse during automated actions. Device command automation can vary by Packet Tracer version.

## Project layout

- `main.py`, `ui.py`: desktop and command-line entry points
- `netpilot/`: planning, parsing, templates, execution, Packet Tracer integration, verification, and reporting
- `netpilot/recipes.json`: reusable network configuration recipes
- `requirements.txt`: Python dependencies
- `setup.bat`, `run.bat`: Windows setup and launch scripts
- `.env.example`: sample configuration with no credentials

Runtime state and generated files are written under `workspace/` and are excluded from Git.
