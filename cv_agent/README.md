# CV Agent

A small local agent for searching across multiple CV versions, returning only the requested result, and writing the result to `generated/answer.docx` by default.

## Folder layout

```text
cv_agent/
  cv_agent.py
  cvs/
    put-your-cv-files-here.docx
  generated/
    answer.docx
```

## Supported input files

- `.txt`
- `.md`
- `.docx`
- `.pdf`

Older `.doc` files are not parsed directly. Keep a `.docx` or `.pdf` copy in `cvs/`.

## Quick start

From this folder:

```powershell
& "C:\Users\rupde\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" .\cv_agent.py index
& "C:\Users\rupde\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" .\cv_agent.py ask "Which roles mention machine learning?"
& "C:\Users\rupde\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" .\cv_agent.py ask "Provide me list of journals in my CV"
& "C:\Users\rupde\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" .\cv_agent.py ask "working institutes"
& "C:\Users\rupde\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" .\cv_agent.py add journals "Journal of Business Analytics"
```

If you prefer system Python, install `python-docx` first for Word document support.

## Usage

Index all CV files:

```powershell
python .\cv_agent.py index --cv-dir .\cvs
```

Ask a question:

```powershell
python .\cv_agent.py ask "What leadership experience appears across my CVs?"
```

Every `ask` command prints the result in the terminal and writes the same result to:

```text
generated/answer.docx
```

To skip file generation:

```powershell
python .\cv_agent.py ask "working institutes" --out none
```

Get only the list of journals:

```powershell
python .\cv_agent.py ask "Provide me list of journals in my CV"
```

Add a new journal to the generated answer list:

```powershell
python .\cv_agent.py add journals "Journal name here"
```

You can also add through the ask command:

```powershell
python .\cv_agent.py ask "Add new journal Journal name here"
```

Get working institutions:

```powershell
python .\cv_agent.py ask "working institutes"
```

Save the answer as text:

```powershell
python .\cv_agent.py ask "Create a short recruiter summary for data roles" --out recruiter-summary.txt
```

Save the answer as Word:

```powershell
python .\cv_agent.py ask "Draft a one-page profile summary" --out profile-summary.docx
```

Use OpenAI for semantic interpretation:

```powershell
$env:OPENAI_API_KEY="your-api-key"
python .\cv_agent.py ask "Write a verified profile summary for academic roles" --llm
```

Allow public web verification for institution or journal context:

```powershell
python .\cv_agent.py ask "Verify and list my journals" --llm --web
```

In LLM mode, local CV snippets are sent to the OpenAI API. Use `--web` only when you want public web context checked too.

List indexed documents:

```powershell
python .\cv_agent.py list
```

## Notes

This first version is deliberately source-grounded and local. It uses lexical retrieval to find relevant CV sections and returns concise result-only output. A later version can add:

- A small web UI.
- Version comparison reports.
- Custom templates for recruiter summaries, cover letters, and role-specific CV rewrites.
