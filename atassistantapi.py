from dotenv import load_dotenv

load_dotenv()  # первым делом, до импорта langfuse: читает ключи из .env
from answer_rules import build_answer
from fastapi import FastAPI, HTTPException, Query, Body
from pydantic import BaseModel
from typing import List
import psycopg2
import ollama

from langfuse import get_client

from embeddings import CONN_INFO, calcEmbed

app = FastAPI()


OLLAMA_MODEL = "qwen3:1.7b"

_client = get_client()  # клиент Langfuse (читает LANGFUSE_* из .env)

SYSTEM_PROMPT = (
    "You are a helpful and formal assistant. "
    "Use the following context to answer the user's question. "
    "Be concise and professional.\n\n"
    "Use only following context as factual information:\n{context}"
)


class PageInfo(BaseModel):
    page: str
    title: str
    context: str
    page_vector: List[float]
    title_vector: List[float]
    context_vector: List[float]


def getDbCon():
    return psycopg2.connect(CONN_INFO)


# ---------- Поиск ----------

@app.get("/at_data/search")
def search_by_context(query: str = Query(...), limit: int = 5):
    if not query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    conn = None
    cur = None
    try:
        query_vector = calcEmbed(query)
        conn = getDbCon()
        cur = conn.cursor()
        cur.execute("""
            SELECT context, context_vector <=> %s::vector AS distance
            FROM at_data
            WHERE context_vector <=> %s::vector < 0.5
            ORDER BY context_vector <=> %s::vector
            LIMIT %s
        """, (query_vector, query_vector, query_vector, limit))
        rows = cur.fetchall()

        return [row[0] for row in rows]

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()


# ---------- Ответы с проверкой цитат и источниками ----------

def retrieve_answer_documents(question):
    with _client.start_as_current_observation(
        name="embed",
        input={"query": question},
    ) as span:
        vector = calcEmbed(question)
        span.update(output={"dimensions": len(vector)})

    conn = None
    cur = None

    try:
        conn = getDbCon()
        cur = conn.cursor()
        cur.execute("""
            SELECT id, page, title, context
            FROM at_data
            WHERE context_vector IS NOT NULL
              AND context_vector <=> %s::vector < 0.5
            ORDER BY context_vector <=> %s::vector
            LIMIT 5
        """, (vector, vector))

        return [
            {
                "id": row[0],
                "page": row[1],
                "title": row[2],
                "context": row[3],
            }
            for row in cur.fetchall()
        ]
    finally:
        if cur is not None:
            cur.close()
        if conn is not None:
            conn.close()


def generate_evidence(messages):
    with _client.start_as_current_observation(
        as_type="generation",
        name="ollama-chat",
        model=OLLAMA_MODEL,
        input=messages,
    ) as span:
        response = ollama.chat(
            model=OLLAMA_MODEL,
            messages=messages,
            format={
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": ["supported", "insufficient"],
                    },
                    "evidence": {
                        "type": "array",
                        "maxItems": 3,
                        "items": {
                            "type": "object",
                            "properties": {
                                "source_id": {"type": "integer"},
                                "quote": {"type": "string"},
                            },
                            "required": ["source_id", "quote"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["status", "evidence"],
                "additionalProperties": False,
            },
            options={"temperature": 0},
        )
        raw = response["message"]["content"]
        print("MODEL EVIDENCE:", repr(raw), flush=True)
        span.update(output=raw)
        return raw


def answer_with_rules(question, history):
    if not question.strip():
        raise HTTPException(
            status_code=400,
            detail="Question cannot be empty",
        )

    try:
        with _client.start_as_current_observation(
            name="answer",
            input={"query": question},
        ) as trace:
            data = build_answer(
                question=question,
                history=history,
                retrieve=retrieve_answer_documents,
                generate=generate_evidence,
            )
            trace.update(output=data)
            return data

    except HTTPException:
        raise
    except Exception as error:
        print("Answer error:", repr(error), flush=True)
        raise HTTPException(
            status_code=500,
            detail="The assistant could not process the request. "
                   "Check the API terminal.",
        ) from error


@app.get("/at_data/answer")
def generate_ollama_answer(
    question: str = Query(..., description="User's question"),
):
    return answer_with_rules(question, [])


@app.post("/at_data/answer")
def generate_ollama_answer_chat(messages: List[str] = Body(...)):
    if not messages or not messages[-1].strip():
        raise HTTPException(
            status_code=400,
            detail="Question cannot be empty",
        )

    if len(messages) % 2 == 0:
        raise HTTPException(
            status_code=400,
            detail="Expected alternating user/assistant messages "
                   "ending with a user question",
        )

    return answer_with_rules(messages[-1], messages[:-1])

# ---------- CRUD (без изменений) ----------

@app.get("/at_data/")
def show_pages():
    conn = None
    cur = None
    try:
        conn = getDbCon()
        cur = conn.cursor()
        cur.execute("SELECT id, page, title, context, page_vector, title_vector, context_vector FROM at_data")
        rows = cur.fetchall()
        return [
            {
                "id": row[0], "page": row[1], "title": row[2], "context": row[3],
                "page_vector": row[4], "title_vector": row[5], "context_vector": row[6]
            }
            for row in rows
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if cur is not None:
            cur.close()
        if conn is not None:
            conn.close()


@app.post("/at_data/", status_code=201)
def add_page(info: PageInfo):
    if not info.page.strip() or not info.title.strip() or not info.context.strip():
        raise HTTPException(status_code=400, detail="Fields must not be empty")
    conn = None
    cur = None
    try:
        conn = getDbCon()
        cur = conn.cursor()

        page_vector = calcEmbed(info.page)
        title_vector = calcEmbed(info.title)
        context_vector = calcEmbed(info.context)

        cur.execute("""
            INSERT INTO at_data (page, title, context, page_vector, title_vector, context_vector)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
        """, (
            info.page.strip(), info.title.strip(), info.context.strip(),
            page_vector, title_vector, context_vector
        ))
        new_id = cur.fetchone()[0]
        conn.commit()
        return {"message": "Added", "id": new_id}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if cur is not None:
            cur.close()
        if conn is not None:
            conn.close()


@app.get("/at_data/{page_id}")
def get_page_by_id(page_id: int):
    conn = None
    cur = None
    try:
        conn = getDbCon()
        cur = conn.cursor()
        cur.execute("""
            SELECT id, page, title, context, page_vector, title_vector, context_vector
            FROM at_data WHERE id = %s
        """, (page_id,))
        row = cur.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Record not found")

        return {
            "id": row[0], "page": row[1], "title": row[2], "context": row[3],
            "page_vector": row[4], "title_vector": row[5], "context_vector": row[6]
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if cur is not None:
            cur.close()
        if conn is not None:
            conn.close()


@app.put("/at_data/{page_id}")
def update_page(page_id: int, info: PageInfo):
    if not info.page.strip() or not info.title.strip() or not info.context.strip():
        raise HTTPException(status_code=400, detail="Fields must not be empty")
    conn = None
    cur = None
    try:
        conn = getDbCon()
        cur = conn.cursor()

        page_vector = calcEmbed(info.page)
        title_vector = calcEmbed(info.title)
        context_vector = calcEmbed(info.context)

        cur.execute("""
            UPDATE at_data
            SET page = %s, title = %s, context = %s,
                page_vector = %s, title_vector = %s, context_vector = %s
            WHERE id = %s
        """, (
            info.page.strip(), info.title.strip(), info.context.strip(),
            page_vector, title_vector, context_vector, page_id
        ))

        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Data not found")

        conn.commit()
        return {"message": "Updated", "id": page_id}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if cur is not None:
            cur.close()
        if conn is not None:
            conn.close()


@app.delete("/at_data/{page_id}")
def delete_page(page_id: int):
    conn = None
    cur = None
    try:
        conn = getDbCon()
        cur = conn.cursor()
        cur.execute("DELETE FROM at_data WHERE id = %s", (page_id,))

        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Data not found")

        conn.commit()
        return {"message": "Deleted", "id": page_id}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if cur is not None:
            cur.close()
        if conn is not None:
            conn.close()


# ---------- Запуск и самопроверка в этом же файле ----------
# python atassistantapi.py        -> просто запустить сервер
# python atassistantapi.py test   -> запустить сервер, вызвать оба эндпоинта
#                                    ответа и отправить трассы в Langfuse
if __name__ == "__main__":
    import sys
    import threading
    import time

    import requests
    import uvicorn

    if len(sys.argv) > 1 and sys.argv[1] == "test":
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=8000, log_level="warning")
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        while not server.started:
            time.sleep(0.2)

        base = "http://127.0.0.1:8000"
        q = "Что такое RAG?"
        try:
            r = requests.get(f"{base}/at_data/answer", params={"question": q}, timeout=180)
            print("GET  /at_data/answer:", r.status_code, r.json())

            r = requests.post(
                f"{base}/at_data/answer",
                json=["Привет", "Здравствуйте! Чем могу помочь?", q],
                timeout=180,
            )
            print("POST /at_data/answer:", r.status_code, r.json())
        finally:
            _client.flush()  # отправить трассы в Langfuse до выхода
            server.should_exit = True
            thread.join(timeout=10)
        print("Готово. Открой http://localhost:3000 -> Tracing")
    else:
        uvicorn.run(app, host="127.0.0.1", port=8000)