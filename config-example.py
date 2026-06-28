# config.py
# ここを自分の環境に合わせて編集してください

# ─── Discord ────────────────────────────────────────────
# DiscordのWebhook URL
# チャンネル → 編集 → 連携サービス → ウェブフック → 新しいウェブフック
DISCORD_WEBHOOK_URL = ""

# ─── Gmail フィルタ ──────────────────────────────────────
# 転送したい送信元メールアドレス（部分一致）
# 空リストにすると全メールを転送
WATCH_FROM_ADDRESSES = [
    "@x.com",
    "@twitter.com",
]

# ─── Google Cloud ────────────────────────────────────────
# Google Cloud Pub/SubトピックのリソースID
# 例: projects/my-project-id/topics/gmail-push
GMAIL_TOPIC_NAME = ""

# OAuth2認証情報ファイル（Google Cloudからダウンロード）
GOOGLE_CREDENTIALS_FILE = "credentials.json"

# トークン保存先（初回認証後に自動生成）
GMAIL_TOKEN_FILE = "token.json"
