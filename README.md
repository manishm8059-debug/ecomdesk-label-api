# EcomDesk Fast Bulk Backend — Free Test

This is a FastAPI + PyMuPDF backend for testing Meesho PDF sorting/cropping on a free Render web service.

## Important

- This is a **test backend**, not a 2,000-label production worker.
- Render free may sleep when idle; the first request can take time to start.
- Test with 20-100 labels first. Use text-selectable Meesho PDFs.
- Do not use this endpoint with customer PDFs until you set `ALLOWED_ORIGINS` to your real Netlify domain.

## Deploy on Render

1. Create a new GitHub repository, e.g. `ecomdesk-label-api`.
2. Upload these files to the repository root.
3. On Render: **New +** -> **Blueprint** -> connect that repository.
4. Render reads `render.yaml`; click **Apply**.
5. After deployment, open `https://YOUR-SERVICE.onrender.com/health`.
6. It should return: `{"ok":true}`.
7. Copy the Render service URL. You will paste it into the EcomDesk frontend code.

## Configure CORS after deployment

In Render -> Environment, add:

```text
ALLOWED_ORIGINS=https://YOUR-NETLIFY-SITE.netlify.app,https://YOUR-DOMAIN.com
```

Redeploy after adding it.

## API

`POST /api/process-meesho` with multipart form data:

- `file`: PDF file
- `sort_keys`: comma-separated values from `courier,sku,quantity`
- `mode`: `sort` or `crop`

Example test command:

```bash
curl -X POST https://YOUR-SERVICE.onrender.com/api/process-meesho \
  -F "file=@labels.pdf" \
  -F "sort_keys=courier,sku,quantity" \
  -F "mode=sort" \
  --output meesho-processed-labels.pdf
```

## Frontend change

Do not delete the current browser tool yet. After Render gives you the service URL, replace the current Prepare button code with an API call that uploads the PDF and downloads the returned file. Ask for the frontend snippet after you have the Render URL.
