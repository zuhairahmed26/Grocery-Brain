# GroceryBrain Backend

FastAPI foundation for GroceryBrain. Run commands from this directory with the
backend virtual environment active:

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

The service reads `APP_ENV`, `COHERE_API_KEY`, `COHERE_MODEL`, `SUPABASE_URL`,
and `SUPABASE_KEY` from `.env`. Copy `.env.example` to `.env` and fill in real
credentials before starting the application. The `.env` file is ignored by Git.

Available foundation endpoints are `/` and `/health`. No external API requests
or database writes are made during client initialization.
