from contextlib import asynccontextmanager
from pathlib import Path
import re
import uuid
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import requests

from .storage import Conflict

ROOT = Path(__file__).parent
COOKIE = "allied_browser"


class Title(BaseModel):
    title: str = Field(min_length=1, max_length=100)


class Turn(BaseModel):
    question: str = Field(default="", max_length=12000)
    retry: bool = False


def clean_answer(answer):
    if not isinstance(answer, str):
        raise ValueError("The API returned a non-text answer.")
    # Models may emit an opening think tag or only the closing one.
    if "</think>" in answer:
        answer = answer.rsplit("</think>", 1)[1]
    elif "<think>" in answer:
        raise ValueError("The model returned reasoning without a final answer. Please retry.")
    answer = answer.strip()
    if not answer:
        raise ValueError("The model returned an empty answer. Please retry.")
    return answer


def ask_api(messages, api_url):
    try:
        response = requests.post(api_url, json=messages, timeout=(5, 240))
        response.raise_for_status()
        return clean_answer(response.json()["answer"])
    except requests.Timeout as exc:
        raise HTTPException(504, "The model took too long to respond. Please try again.") from exc
    except requests.ConnectionError as exc:
        raise HTTPException(503, "Cannot reach the assistant API. Start atassistantapi.py on port 8000.") from exc
    except requests.HTTPError as exc:
        raise HTTPException(502, f"The assistant API returned HTTP {exc.response.status_code}. Check its terminal for details.") from exc
    except (ValueError, KeyError) as exc:
        raise HTTPException(502, "The API did not return a valid answer. Check its terminal and retry.") from exc


def demo_answer(messages):
    return ("**Preview only — this is not a live model response.**\n\n"
            "Allied Testing specializes in software testing and quality assurance.\n\n"
            "| Service | Focus |\n| --- | --- |\n"
            "| **Software testing** | Checking functionality, reliability and performance. |\n"
            "| **Test automation** | Building automated checks for repeatable testing. |\n"
            "| **QA consulting** | Improving quality assurance processes. |")


def create_app(store, api_url, demo=False, answer_fn=None):
    @asynccontextmanager
    async def lifespan(app):
        store.init()
        yield

    app = FastAPI(title="Allied Testing UI", lifespan=lifespan)
    app.state.store = store

    @app.middleware("http")
    async def browser_identity(request: Request, call_next):
        # Persistent, unpredictable browser identifier. Local-only app, not an account login.
        raw = request.cookies.get(COOKIE, "")
        valid = bool(re.fullmatch(r"[a-f0-9]{32}", raw))
        request.state.owner = raw if valid else uuid.uuid4().hex
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and urlsplit(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "Cross-origin writes are not allowed."}, status_code=403)
        response = await call_next(request)
        if not valid:
            response.set_cookie(COOKIE, request.state.owner, httponly=True, samesite="strict", max_age=31536000)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/ui-api") or request.url.path == "/":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return JSONResponse({"detail": "Conversation not found."}, status_code=404)

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.get("/")
    def index():
        return FileResponse(ROOT / "index.html")

    @app.get("/ui-api/config")
    def config():
        return {"demo": demo}

    @app.get("/ui-api/conversations")
    def listing(request: Request):
        return store.list(request.state.owner)

    @app.post("/ui-api/conversations", status_code=201)
    def new(request: Request):
        return store.create(request.state.owner)

    @app.get("/ui-api/conversations/{sid}")
    def get(sid: str, request: Request):
        return store.get(request.state.owner, sid)

    @app.patch("/ui-api/conversations/{sid}")
    def rename(sid: str, data: Title, request: Request):
        title = data.title.strip()
        if not title:
            raise HTTPException(422, "Please enter a conversation name.")
        return store.rename(request.state.owner, sid, title)

    @app.delete("/ui-api/conversations/{sid}")
    def delete(sid: str, request: Request):
        store.delete(request.state.owner, sid)
        return {"ok": True}

    @app.post("/ui-api/conversations/{sid}/clear")
    def clear(sid: str, request: Request):
        return store.clear(request.state.owner, sid)

    @app.post("/ui-api/conversations/{sid}/messages")
    def send(sid: str, data: Turn, request: Request):
        snapshot = store.get(request.state.owner, sid)
        history = snapshot["messages"]
        if data.retry:
            if len(history) < 2 or history[-1]["role"] != "assistant":
                raise HTTPException(422, "There is no answer to retry.")
            question = history[-2]["content"]
            payload = [m["content"] for m in history[:-1]]
        else:
            question = data.question.strip()
            if not question:
                raise HTTPException(422, "Please enter a question.")
            payload = [m["content"] for m in history] + [question]
        # Only successful user/assistant pairs enter the persistent model context.
        fn = answer_fn or (demo_answer if demo else lambda m: ask_api(m, api_url))
        answer = clean_answer(fn(payload))
        return store.save_turn(request.state.owner, snapshot, question, answer, retry=data.retry)

    app.mount("/assets", StaticFiles(directory=ROOT / "assets"), name="assets")
    return app


def mount_classic(app, api_url):
    import gradio as gr

    def to_text(content):
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
        return str(content)

    def ask_bot(message, history):
        try:
            return ask_api([to_text(m["content"]) for m in history] + [message], api_url)
        except HTTPException as exc:
            raise gr.Error(exc.detail)

    with gr.Blocks(title="Allied Testing — Classic") as classic:
        gr.Markdown("# Allied Testing\nClassic Gradio interface. [Open the new interface](/)")
        gr.ChatInterface(fn=ask_bot, textbox=gr.Textbox(placeholder="Ask question"))
    return gr.mount_gradio_app(app, classic, path="/classic")
