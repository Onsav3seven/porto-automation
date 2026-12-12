# Architecture
```mermaid
flowchart LR
  UI[CustomTkinter interface] --> Workflows[Workflow runner / scheduler]
  Workflows --> Modules[Invoices / documents / spreadsheets / files]
  Modules --> DB[SQLite audit history]
  Modules --> Output[Excel and PDF reports]
  Modules -. optional .-> AI[Provider adapters and OS keyring]
```
The offline `demo_cli.py` is independent of the GUI and invoice pipeline: synthetic files → extension folders → SHA-256 inventory CSV. It copies rather than moves inputs, preserves relative paths, rejects nested output directories and refuses to replace a differing file. The GUI can process real business data; keep its workspace outside the source repository.
