# AI-Powered Document Intelligence System

## Setup & Run (Windows `cmd` from `D:\AI Engineer`)
1. Activate virtual environment:
   `.venv\Scripts\activate`
2. Configure environment variables:
   `copy backend\.env.example backend\.env` (add `GEMINI_API_KEY` or `OPENAI_API_KEY` if desired).
3. Run automated tests:
   `set PYTHONPATH=backend`
   `pytest backend\tests -v`
4. Run evaluation benchmark:
   `python backend\eval\run_eval.py`
5. Start Backend API:
   `uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000`
6. Start Frontend (in a second terminal inside `frontend`):
   `python -m http.server 5173` (open `http://127.0.0.1:5173`)