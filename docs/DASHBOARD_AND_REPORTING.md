# Azure Capacity Dashboard and Python Reports

## Angular frontend

Requires Node.js 20.19+ and npm. Start the API with `dotnet run --project AzureCapacityService --urls http://localhost:5000`. Then run `cd frontend && npm install && npm start`. Open http://localhost:4200 and enter an Azure subscription ID and region. The Angular development server proxies /api to the .NET backend, avoiding cross-origin requests during local development.

The dashboard lists quota families, supports filtering, GET details, and a POST report preview action. POST /api/reports/preview calculates a summary without persisting data or changing Azure quotas. This is a safe write-method demonstration, not persistent CRUD.

## Python reporting

```bash
python -m pip install -r python/requirements.txt
python python/quota_report.py --api-url http://localhost:5000 --subscription YOUR_SUBSCRIPTION_ID --region swedencentral --output reports
```

Produces CSV, HTML, and a PNG utilization chart. The script uses requests, pandas, and matplotlib. The API authenticates to Azure using its existing credential configuration. Avoid committing reports with sensitive subscription data.

## Security

Do not expose Azure subscription data publicly without authentication and authorization. No Azure resource changes are made by this feature.

## Interactive PDF reports (Python-backed)

The dashboard's **Generate report** button posts visible quota rows to `POST /api/reports/preview`.
The **Download PDF** button posts the same rows to `POST /api/reports/pdf` and downloads the returned PDF.
Both endpoints execute `python/web_report.py` via a subprocess. The Python script uses pandas for statistics,
matplotlib for the utilization chart, and ReportLab for PDF generation. The original CLI script
`python/quota_report.py` remains available for CSV/HTML/PNG exports.

For local development install Python 3 and `python -m pip install -r python/requirements.txt`.
Start the .NET backend from the repository root and the Angular frontend separately.
If Python is not on PATH as `python3` (common on Windows), set the environment variable
`Reports__PythonExecutable=python` before starting the API.

**Azure runtime prerequisite:** The Linux App Service must have an accessible Python executable.
The CD workflow bundles Python dependencies, but the built-in .NET App Service runtime is not
guaranteed to include Python. If absent, the endpoints return HTTP 503; a custom container
with .NET and Python or a separately deployed Python reporting service is required.
