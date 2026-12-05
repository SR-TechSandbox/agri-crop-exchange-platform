# CropXchange Frontend (React + Vite PWA)

Mobile-first Progressive Web App for **CropXchange** connecting to the FastAPI backend (`/api/v1/*`) on `http://127.0.0.1:8000`.

## Local Development

```bash
cd frontend
npm install
npm run dev
```

- Dev server runs at `http://127.0.0.1:5173` and proxies `/api/*` and `/health` to `http://127.0.0.1:8000`.
- Production build check:

```bash
npm run build
```
