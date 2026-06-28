"""
Gmail Push通知 → Discord転送Bot
Gmail API (Pub/Sub) でメール受信を検知し、Discord Webhookに投稿する
"""

import os
import base64
import json
import logging
from datetime import datetime
from email import message_from_bytes
from email.header import decode_header

import httpx
from fastapi import FastAPI, Request, HTTPException
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request as GoogleRequest
from googleapiclient.discovery import build

# ─── 設定 ───────────────────────────────────────────────
from config import (
    DISCORD_WEBHOOK_URL,
    WATCH_FROM_ADDRESSES,
    GMAIL_TOPIC_NAME,
    GOOGLE_CREDENTIALS_FILE,
    GMAIL_TOKEN_FILE,
)

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.modify"]

# ─── ログ ────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="Gmail→Discord Bot")

# ─── Gmail認証 ──────────────────────────────────────────
def get_gmail_service():
    creds = None
    if os.path.exists(GMAIL_TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(GMAIL_TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(GoogleRequest())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(GOOGLE_CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(GMAIL_TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)


# ─── メール取得 ─────────────────────────────────────────
def get_message_detail(service, msg_id: str) -> dict | None:
    """メッセージIDからメール詳細を取得する"""
    try:
        msg = service.users().messages().get(userId="me", id=msg_id, format="full").execute()
        headers = {h["name"].lower(): h["value"] for h in msg["payload"]["headers"]}

        sender = headers.get("from", "")
        subject_raw = headers.get("subject", "(件名なし)")
        date_str = headers.get("date", "")

        # 件名デコード
        subject_parts = decode_header(subject_raw)
        subject = ""
        for part, enc in subject_parts:
            if isinstance(part, bytes):
                subject += part.decode(enc or "utf-8", errors="replace")
            else:
                subject += part

        # 送信元フィルタ
        if WATCH_FROM_ADDRESSES:
            matched = any(addr.lower() in sender.lower() for addr in WATCH_FROM_ADDRESSES)
            if not matched:
                logger.info(f"スキップ（対象外送信元）: {sender}")
                return None

        # 本文取得
        body = extract_body(msg["payload"])

        return {
            "msg_id": msg_id,
            "sender": sender,
            "subject": subject,
            "date": date_str,
            "body": body[:1000] + ("..." if len(body) > 1000 else ""),
            "snippet": msg.get("snippet", ""),
        }
    except Exception as e:
        logger.error(f"メッセージ取得エラー: {e}")
        return None


def extract_body(payload: dict) -> str:
    """メールペイロードからプレーンテキスト本文を抽出する"""
    if payload.get("mimeType") == "text/plain":
        data = payload.get("body", {}).get("data", "")
        if data:
            return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")

    for part in payload.get("parts", []):
        result = extract_body(part)
        if result:
            return result

    # text/htmlフォールバック
    if payload.get("mimeType") == "text/html":
        data = payload.get("body", {}).get("data", "")
        if data:
            html = base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")
            # 簡易タグ除去
            import re
            return re.sub(r"<[^>]+>", "", html)

    return payload.get("snippet", "(本文なし)")


# ─── Discord投稿 ────────────────────────────────────────
async def post_to_discord(detail: dict):
    embed = {
        "title": f"📧 {detail['subject']}",
        "description": detail["body"],
        "color": 0x4A90D9,
        "fields": [
            {"name": "From", "value": detail["sender"], "inline": True},
            {"name": "Date", "value": detail["date"], "inline": True},
        ],
        "footer": {"text": f"Gmail Bot • {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"},
    }
    payload = {"embeds": [embed]}

    async with httpx.AsyncClient() as client:
        resp = await client.post(DISCORD_WEBHOOK_URL, json=payload)
        resp.raise_for_status()
    logger.info(f"Discord投稿完了: {detail['subject']}")


# ─── Pub/Sub Webhook ────────────────────────────────────
processed_ids: set[str] = set()  # 重複防止（再起動でリセット）

@app.post("/pubsub/push")
async def pubsub_push(request: Request):
    """Google Cloud Pub/SubからのPush通知を受け取るエンドポイント"""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    message = body.get("message", {})
    data_b64 = message.get("data", "")
    if not data_b64:
        return {"status": "no data"}

    try:
        data = json.loads(base64.b64decode(data_b64).decode("utf-8"))
    except Exception as e:
        logger.error(f"Pub/Subデータ解析エラー: {e}")
        return {"status": "parse error"}

    logger.info(f"Pub/Sub受信: {data}")
    email_address = data.get("emailAddress", "")
    history_id = data.get("historyId")

    if not history_id:
        return {"status": "no historyId"}

    # Gmail APIから新着メールを取得
    service = get_gmail_service()
    try:
        history = service.users().history().list(
            userId="me",
            startHistoryId=str(int(history_id) - 1),
            historyTypes=["messageAdded"],
        ).execute()
    except Exception as e:
        logger.error(f"History取得エラー: {e}")
        return {"status": "history error"}

    logger.info(f"History応答: {history}")

    history_list = history.get("history", [])
    if not history_list:
        # historyが空の場合、直接メッセージ一覧から最新を取得
        logger.info("historyが空のため最新メッセージを直接取得します")
        try:
            messages = service.users().messages().list(
                userId="me", labelIds=["INBOX"], maxResults=1
            ).execute()
            for msg in messages.get("messages", []):
                msg_id = msg["id"]
                if msg_id in processed_ids:
                    logger.info(f"処理済みスキップ: {msg_id}")
                    continue
                processed_ids.add(msg_id)
                detail = get_message_detail(service, msg_id)
                if detail:
                    await post_to_discord(detail)
        except Exception as e:
            logger.error(f"メッセージ直接取得エラー: {e}")
        return {"status": "ok (fallback)"}

    for record in history_list:
        for added in record.get("messagesAdded", []):
            msg_id = added["message"]["id"]
            if msg_id in processed_ids:
                continue
            processed_ids.add(msg_id)

            detail = get_message_detail(service, msg_id)
            if detail:
                await post_to_discord(detail)

    return {"status": "ok"}


# ─── Gmail Watch登録 ────────────────────────────────────
@app.post("/setup/watch")
async def setup_watch():
    """Gmail Watch（Push通知）をGoogleに登録する"""
    service = get_gmail_service()
    request_body = {
        "labelIds": ["INBOX"],
        "topicName": GMAIL_TOPIC_NAME,
    }
    result = service.users().watch(userId="me", body=request_body).execute()
    logger.info(f"Watch登録完了: {result}")
    return result


@app.get("/health")
async def health():
    return {"status": "ok", "time": datetime.now().isoformat()}
