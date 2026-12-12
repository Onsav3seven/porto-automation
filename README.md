# Porto Automation

Administrative automation prototype by Fernando Vidal Porto. Python 3.12, CustomTkinter, SQLite, pandas/openpyxl, PDF extraction and optional OCR/AI providers.

[Download complete source, including the application icon](downloads/Porto-Automation-Source.zip?raw=true). Alternatively clone this repository.

## Run on Windows 10/11
```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:PORTO_BASE_DIR = "$PWD/demo-workspace"
.\.venv\Scripts\python scripts/gerar_notas_exemplo.py
.\.venv\Scripts\python main.py
```
The generator creates synthetic XML invoices under `sample_data/notas`. Copy them into `demo-workspace/entrada`, process invoices in the UI and generate a report. These are demonstration records, not fiscal documents. Do not use personal or customer records for a public demo.

```powershell
.\.venv\Scripts\python -m pytest -q
```

For an isolated, non-GUI reproducible demonstration, run `python demo_cli.py --output demo-output`. It organizes synthetic files by extension and writes a SHA-256 inventory CSV, without network access or third-party dependencies. This CLI is a new portfolio companion, not a claim about earlier releases.

The full application uses a writable workspace configured by `PORTO_BASE_DIR`. Credentials belong in the OS keyring. OCR requires Tesseract; AI features require separately configured provider credentials and can incur provider charges. Neither is needed for the standard-library CLI demo. Fiscal validation is local and is not a replacement for SEFAZ validation, certificate-chain checks or accounting advice.

See [Portuguese application manual](MANUAL.md), [original technical README](README.pt-BR.md) and [architecture](docs/ARCHITECTURE.md). Author code is provided for portfolio review; no redistribution license is granted unless separately agreed.

## Verification
104 application and companion tests passed locally with Python 3.12. The CI workflow runs the offline companion tests. No private invoices, databases or credentials are distributed.
