# Gmail → Discord 転送Bot

Gmail Push通知を受け取り、指定チャンネルにリアルタイム転送するBotです。

---

## 構成図

```
Gmail受信
  └─ Google Cloud Pub/Sub (Push)
       └─ ngrok (ローカルへトンネル)
            └─ FastAPI (localhost:8000)
                 └─ Discord Webhook → チャンネルに投稿
```

---

## セットアップ手順

### 1. Google Cloud プロジェクト作成

1. https://console.cloud.google.com/ でプロジェクト作成
2. 「APIとサービス」→「ライブラリ」で以下を有効化
   - **Gmail API**
   - **Cloud Pub/Sub API**

### 2. OAuth2 認証情報の作成

1. 「APIとサービス」→「認証情報」→「認証情報を作成」→「OAuthクライアントID」
2. アプリケーションの種類: **デスクトップアプリ**
3. JSONをダウンロードして `credentials.json` としてこのフォルダに配置

### 3. Pub/Sub トピックの作成

```bash
# Google Cloud CLIで実行（または Console UIでも可）
gcloud pubsub topics create gmail-push

# GmailサービスアカウントにPub/Sub発行権限を付与
gcloud pubsub topics add-iam-policy-binding gmail-push \
  --member="serviceAccount:gmail-api-push@system.gserviceaccount.com" \
  --role="roles/pubsub.publisher"

# サブスクリプション（Pushタイプ）を作成 ← ngrok URLが必要なので後で
```

### 4. ngrokのインストールと起動

```bash
# インストール（未インストールの場合）
# https://ngrok.com/ からダウンロード or:
brew install ngrok  # Mac
# Windows: 公式サイトからexeをダウンロード

# 起動（ターミナル1）
ngrok http 8000
# → "Forwarding https://xxxx.ngrok-free.app" のURLをメモ
```

### 5. Pub/Sub サブスクリプション作成

```bash
# 上でメモしたngrok URLを使う
gcloud pubsub subscriptions create gmail-push-sub \
  --topic=gmail-push \
  --push-endpoint="https://xxxx.ngrok-free.app/pubsub/push" \
  --ack-deadline=60
```

### 6. config.py を編集

```python
DISCORD_WEBHOOK_URL = "https://discord.com/api/webhooks/..."  # DiscordのWebhook URL
WATCH_FROM_ADDRESSES = ["転送したい送信元@example.com"]       # フィルタするアドレス
GMAIL_TOPIC_NAME = "projects/YOUR_PROJECT_ID/topics/gmail-push"
```

### 7. Bot起動

```bash
# ターミナル2（ngrokとは別）
bash start.sh
```

初回起動時にブラウザが開いてGmailのOAuth認証を求められます。許可してください。

### 8. Gmail Watch を登録

```bash
# サーバー起動後、一度だけ実行
curl -X POST http://localhost:8000/setup/watch
```

これでGmailへのメール受信がDiscordに流れるようになります。

---

## Watch の有効期限について

Gmail Push通知のWatchは **7日間で失効** します。
定期的に再登録が必要です。Windowsならタスクスケジューラ、Mac/Linuxならcronで自動化できます：

```bash
# 毎日0時に再登録（crontab -e に追加）
0 0 * * * curl -X POST http://localhost:8000/setup/watch
```

---

## ファイル構成

```
gmail_discord_bot/
├── main.py           # FastAPIサーバー本体
├── config.py         # 設定ファイル（要編集）
├── requirements.txt  # 依存ライブラリ
├── start.sh          # 起動スクリプト
├── credentials.json  # Google OAuthキー（自分でダウンロード）
└── token.json        # 認証トークン（初回認証後に自動生成）
```
