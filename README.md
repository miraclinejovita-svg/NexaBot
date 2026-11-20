# NexaBot

NexaBot is a free, local AI chatbot. React displays the conversation, FastAPI
validates chat requests, and Hugging Face Transformers runs the public
`Qwen/Qwen3-0.6B` model with PyTorch on your computer. No API key, paid service,
or Ollama installation is used.

## Project files

- `backend/main.py` defines the FastAPI endpoints, validates chat and history,
  downloads the model once, and runs local CPU inference.
- `backend/requirements.txt` lists FastAPI, PyTorch CPU, Transformers, and model
  loading dependencies for the existing Python 3.10 environment.
- `backend/.gitignore` ignores Python environments, cache files, and local
  `.env` files.
- `frontend/src/App.jsx` contains the NexaBot conversation UI, loading state,
  retry behavior, new-chat action, and backend status.
- `frontend/src/App.css` and `frontend/src/index.css` style the responsive chat.
- `frontend/vite.config.js` proxies `/api` requests to FastAPI on port 8000.
- `netlify.toml` configures Netlify to build and publish the Vite frontend.
- `frontend/src/main.jsx` mounts the React app.
- `frontend/package.json` defines the frontend dependencies and commands.

## Before you start

The first chat request downloads the model from Hugging Face. The model weights
are about 1.5 GB; an internet connection is needed for that first download, and
the files are cached locally for later runs. Local inference needs additional
memory beyond the weights. Close other memory-heavy apps if model loading fails.
The model is Apache-2.0 licensed and there is no hosted-inference charge.

## 1. Install backend dependencies

Open PowerShell in the project folder and activate the existing Python 3.10
environment:

```powershell
Set-Location C:\Users\mirac\NexaBot
.\backend\.venv310\Scripts\Activate.ps1
python --version
```

Expected: Python 3.10.x. Install the CPU-only PyTorch wheel and the other
dependencies into this existing environment:

```powershell
python -m pip install -r backend\requirements.txt
python -m pip check
```

No existing virtual environment is removed. If PowerShell will not activate
the environment, call its interpreter directly:

```powershell
.\backend\.venv310\Scripts\python.exe -m pip install -r backend\requirements.txt
```

## 2. Start FastAPI

In the activated terminal, from the project folder:

```powershell
python -m uvicorn main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

Expected: Uvicorn reports `http://127.0.0.1:8000`. Keep this terminal open.
Check the health endpoint from another PowerShell terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

Expected response: `status` is `healthy`. The model loads lazily on the first
chat request, so the health check does not wait for the model download.

## 3. Start React and Vite

In a second terminal:

```powershell
Set-Location C:\Users\mirac\NexaBot\frontend
npm install
npm run dev
```

Expected: Vite starts at `http://localhost:5173`. Open that URL. The browser
calls `/api/chat`, and Vite forwards it to FastAPI; no CORS configuration is
needed for local development.

## 4. Send a test message

After both servers are running, use PowerShell:

```powershell
$body = @{ message = "Say hello in one sentence."; history = @() } | ConvertTo-Json -Depth 5
Invoke-RestMethod -Uri http://127.0.0.1:8000/chat -Method Post -ContentType "application/json" -Body $body
```

The first request downloads and loads the model and can take several minutes.
Expected success shape:

```json
{"response":"..."}
```

The React app sends previous conversation turns so Qwen3 can use chat context.
The backend accepts at most eight history messages and 4,000 characters for the
current message.

## Troubleshooting

- **Port 8000 is in use:** close the app using that port, then restart Uvicorn.
- **Not enough memory:** close other apps and retry. The API returns a clear
  error instead of pretending to have generated a reply.
- **First download fails:** confirm the computer is online and retry. Later
  runs use the Hugging Face cache when the model is already downloaded.
- **No API key:** none is needed. NexaBot does not send chat messages to a
  hosted inference API.

Optional frontend checks, from `frontend`:

```powershell
npm run lint
npm run build
```

## Publish the frontend with Netlify

Netlify hosts the React frontend; it does not host this local PyTorch model. To
keep inference free, FastAPI and Qwen3 continue running on your computer, which
must remain online while people use the public site.

1. Start FastAPI as above. In a separate PowerShell terminal, create a
   temporary public URL for the **backend**:

   ```powershell
   cloudflared tunnel --url http://127.0.0.1:8000
   ```

   Keep this terminal open and copy the HTTPS `trycloudflare.com` URL it prints.
   The URL changes when the temporary tunnel is restarted.

2. In Netlify, create a site and set the build environment variable
   `VITE_API_BASE_URL` to that backend URL (for example,
   `https://example.trycloudflare.com`). This is a public URL, not a secret.

3. If connecting a Git repository, `netlify.toml` already sets the base
   directory (`frontend`), build command, and publish directory. If deploying
   manually, build with the same variable in PowerShell and upload
   `frontend\dist`:

   ```powershell
   Set-Location C:\Users\mirac\NexaBot\frontend
   $env:VITE_API_BASE_URL = "https://example.trycloudflare.com"
   npm run build
   ```

4. Copy your Netlify site URL (for example, `https://your-site.netlify.app`).
   Stop and restart FastAPI with that exact origin allowed:

   ```powershell
   Set-Location C:\Users\mirac\NexaBot
   .\backend\.venv310\Scripts\Activate.ps1
   $env:NEXABOT_ALLOWED_ORIGINS = "https://your-site.netlify.app"
   python -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
   ```

The Netlify build calls FastAPI directly; local development still uses Vite's
`/api` proxy. Keep the backend and tunnel terminals open. The tunnel URL is
temporary, and the API has no user authentication: anyone who can reach the
backend URL may use your computer's CPU. Do not share that URL broadly without
adding access controls. CORS limits browser origins but is not authentication.
