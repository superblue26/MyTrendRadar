import asyncio
import datetime
import glob
import json
import os
import re
import urllib.request
import edge_tts
from openai import OpenAI

# 基础配置
SITE_URL = "https://superblue26.github.io/MyTrendRadar"
DOCS_DIR = "docs"
AUDIO_DIR = os.path.join(DOCS_DIR, "audio")
VOICE = "zh-CN-XiaoxiaoNeural"


def get_latest_news_content():
    """读取 TrendRadar 最新抓取的热点文本"""
    candidates = []
    for ext in ("output/**/*.txt", "output/**/*.md", "output/**/*.html"):
        candidates.extend(glob.glob(ext, recursive=True))
    if not candidates:
        return "今日暂无抓取到新的热点新闻数据。"
    latest_file = max(candidates, key=os.path.getmtime)
    with open(latest_file, "r", encoding="utf-8", errors="ignore") as f:
        text = f.read()
    clean_text = re.sub(r"<[^>]+>", " ", text)
    clean_text = re.sub(r"\s+", " ", clean_text).strip()
    return clean_text[:6000]


def generate_podcast_script(news_text):
    """优先使用 Gemini-3.8-flash，失败自动降级到 DeepSeek-chat"""
    prompt = (
        "你是一位专业、干练的科技与财经播客主播。请根据以下今日热点新闻素材，"
        "整理一份约 500 字的每日音频播报稿。要求：\n"
        "1. 重点提炼 AI 科技与金融财经相关的高价值信息；\n"
        "2. 口语化表达，适合直接朗读，不要使用 Markdown 符号、星号或网址；\n"
        "3. 开头简短问候，结尾自然收束。\n\n"
        f"热点素材：\n{news_text}"
    )

    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("AI_API_KEY")
    if gemini_key:
        try:
            client = OpenAI(
                api_key=gemini_key,
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            )
            resp = client.chat.completions.create(
                model="gemini-3.8-flash",
                messages=[{"role": "user", "content": prompt}],
            )
            return resp.choices[0].message.content.strip()
        except Exception as e:
            print(f"Gemini 调用失败，尝试切换 DeepSeek: {e}")

    deepseek_key = os.getenv("DEEPSEEK_API_KEY")
    if deepseek_key:
        try:
            client = OpenAI(
                api_key=deepseek_key,
                base_url="https://api.deepseek.com",
            )
            resp = client.chat.completions.create(
                model="deepseek-chat",
                messages=[{"role": "user", "content": prompt}],
            )
            return resp.choices[0].message.content.strip()
        except Exception as e:
            print(f"DeepSeek 调用失败: {e}")

    return "大家好，欢迎收听今日热点播报。由于 AI 摘要服务暂时不可用，请直接前往网页查看今日原始热点列表。"


async def text_to_speech(text, output_path):
    communicate = edge_tts.Communicate(text, VOICE)
    await communicate.save(output_path)


def build_html_page(date_str, script_text, audio_rel_path):
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>TrendRadar 每日热点播客 - {date_str}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 720px; margin: 40px auto; padding: 0 20px; line-height: 1.7; color: #222; }}
    h1 {{ font-size: 1.6rem; margin-bottom: 0.5rem; }}
    .date {{ color: #666; font-size: 0.9rem; margin-bottom: 1.5rem; }}
    audio {{ width: 100%; margin: 1rem 0 2rem; }}
    .script {{ white-space: pre-wrap; background: #f8f9fa; padding: 20px; border-radius: 8px; }}
  </style>
</head>
<body>
  <h1>🎙️ TrendRadar 每日热点播客</h1>
  <div class="date">更新日期：{date_str}</div>
  <audio controls src="{audio_rel_path}">您的浏览器不支持音频播放。</audio>
  <div class="script">{script_text}</div>
</body>
</html>
"""
    with open(os.path.join(DOCS_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)


def push_to_feishu(date_str, script_text):
    webhook = os.getenv("FEISHU_WEBHOOK_URL")
    if not webhook:
        print("未配置 FEISHU_WEBHOOK_URL，跳过飞书推送。")
        return
    payload = {
        "msg_type": "text",
        "content": {
            "text": f"🎙️ TrendRadar 每日热点播客已更新（{date_str}）\n\n在线收听与全文：{SITE_URL}\n\n摘要预览：\n{script_text[:200]}..."
        },
    }
    req = urllib.request.Request(
        webhook,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            print("飞书推送状态:", resp.status)
    except Exception as e:
        print(f"飞书推送失败: {e}")


def main():
    os.makedirs(AUDIO_DIR, exist_ok=True)
    date_str = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d")
    news_text = get_latest_news_content()
    script_text = generate_podcast_script(news_text)

    audio_filename = f"{date_str}.mp3"
    audio_path = os.path.join(AUDIO_DIR, audio_filename)
    asyncio.run(text_to_speech(script_text, audio_path))

    build_html_page(date_str, script_text, f"audio/{audio_filename}")
    push_to_feishu(date_str, script_text)
    print("✅ 播客与静态页面生成完成")


if __name__ == "__main__":
    main()
