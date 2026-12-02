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
