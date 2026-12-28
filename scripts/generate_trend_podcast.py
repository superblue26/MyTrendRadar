import asyncio
import datetime
from email.utils import format_datetime
import glob
import json
import os
import re
import shutil
import urllib.request
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
import edge_tts
from openai import OpenAI

# 基础配置
SITE_URL = "https://superblue26.github.io/MyTrendRadar"
FEED_URL = f"{SITE_URL}/feed.xml"
DOCS_DIR = "docs"
AUDIO_DIR = os.path.join(DOCS_DIR, "audio")
# 原生多语言女声 Ava（英文发音地道，中英切换自然）；想换男声可改为 "en-US-AndrewMultilingualNeural"
VOICE = "en-US-AvaMultilingualNeural"

# 彭博社官方 RSS 源（市场、科技、宏观经济）
BLOOMBERG_FEEDS = [
    ("Bloomberg Markets", "https://feeds.bloomberg.com/markets/news.rss"),
    ("Bloomberg Tech", "https://feeds.bloomberg.com/technology/news.rss"),
    ("Bloomberg Economics", "https://feeds.bloomberg.com/economics/news.rss"),
]


def get_latest_news_content():
    """读取 TrendRadar 最新抓取的热点文本"""
    candidates = []
    for ext in ("output/**/*.txt", "output/**/*.md", "output/**/*.html"):
        candidates.extend(glob.glob(ext, recursive=True))
    if not candidates:
        return "今日暂无抓取到新的国内热点新闻数据。"
    latest_file = max(candidates, key=os.path.getmtime)
    with open(latest_file, "r", encoding="utf-8", errors="ignore") as f:
        text = f.read()
    clean_text = re.sub(r"<[^>]+>", " ", text)
    clean_text = re.sub(r"\s+", " ", clean_text).strip()
    return clean_text[:4500]


def fetch_bloomberg_news(limit_per_feed=5):
    """抓取彭博社官方 RSS 最新头条与摘要"""
    items_text = []
    headers = {"User-Agent": "Mozilla/5.0"}
    for name, url in BLOOMBERG_FEEDS:
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=15) as resp:
                root = ET.fromstring(resp.read())
            items = root.findall(".//item")[:limit_per_feed]
            lines = [f"【{name}】"]
            for item in items:
                title = (item.findtext("title") or "").strip()
                desc = (item.findtext("description") or "").strip()
                desc = re.sub(r"<[^>]+>", "", desc).strip()
                if title:
                    lines.append(f"- {title}：{desc[:150]}")
            if len(lines) > 1:
                items_text.append("\n".join(lines))
        except Exception as e:
            print(f"⚠️ 抓取 {name} 失败: {e}")
    return "\n\n".join(items_text) if items_text else "今日暂未获取到彭博社最新资讯。"


def generate_podcast_script(news_text):
    """优先使用 Gemini-3.8-flash，失败自动降级到 DeepSeek-chat"""
    prompt = (
        "你是一位专业、干练的科技与财经播客主播。请根据以下今日热点新闻素材（包含彭博社海外资讯与国内热点），"
        "整理一份约 600 字的每日音频播报稿。要求：\n"
        "1. 中英文素材统一用自然流畅的中文播报，优先解读彭博社的海外市场、宏观与科技动态，再结合国内 AI 科技与财经高价值信息；\n"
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
    communicate = edge_tts.Communicate(text, VOICE, rate="+0%")
    await communicate.save(output_path)


def sync_cover_image():
    """将仓库根目录 cover.jpg 同步到 docs/cover.jpg，随站点一起发布"""
    os.makedirs(DOCS_DIR, exist_ok=True)
    src_cover = "cover.jpg"
    dst_cover = os.path.join(DOCS_DIR, "cover.jpg")
    if os.path.exists(src_cover):
        shutil.copy2(src_cover, dst_cover)
        print(f"✅ 已同步播客封面至 {dst_cover}")
    else:
        print("⚠️ 仓库根目录未找到 cover.jpg")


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
    .meta {{ color: #666; font-size: 0.9rem; margin-bottom: 1.5rem; }}
    .meta a {{ color: #0969da; text-decoration: none; }}
    audio {{ width: 100%; margin: 1rem 0 2rem; }}
    .script {{ white-space: pre-wrap; background: #f8f9fa; padding: 20px; border-radius: 8px; }}
  </style>
</head>
<body>
  <h1>🎙️ TrendRadar 每日热点播客</h1>
  <div class="meta">更新日期：{date_str} ｜ <a href="feed.xml">Apple Podcasts RSS 订阅源</a></div>
  <audio controls src="{audio_rel_path}">您的浏览器不支持音频播放。</audio>
  <div class="script">{escape(script_text)}</div>
</body>
</html>
"""
    with open(os.path.join(DOCS_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)


def build_rss_feed(now_cn, date_str, script_text, audio_filename, audio_path):
    """生成符合 Apple Podcasts 规范的 feed.xml"""
    file_size = os.path.getsize(audio_path) if os.path.exists(audio_path) else 0
    pub_date = format_datetime(now_cn)
    audio_url = f"{SITE_URL}/audio/{audio_filename}"
    cover_url = f"{SITE_URL}/cover.jpg"
    ep_title = f"TrendRadar 每日热点播报 ({date_str})"
    ep_desc = escape(script_text)

    rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
  <channel>
    <title>TrendRadar 每日热点播客</title>
    <link>{SITE_URL}</link>
    <language>zh-cn</language>
    <description>每日自动抓取彭博社与全网科技、AI 及财经热点生成的专属语音播客。</description>
    <itunes:author>TrendRadar AI</itunes:author>
    <itunes:type>episodic</itunes:type>
    <itunes:explicit>false</itunes:explicit>
    <itunes:category text="Technology" />
    <itunes:category text="Business" />
    <itunes:image href="{cover_url}" />
    <image>
      <url>{cover_url}</url>
      <title>TrendRadar 每日热点播客</title>
      <link>{SITE_URL}</link>
    </image>
    <item>
      <title>{escape(ep_title)}</title>
      <link>{SITE_URL}</link>
      <description>{ep_desc}</description>
      <itunes:author>TrendRadar AI</itunes:author>
      <pubDate>{pub_date}</pubDate>
      <guid isPermaLink="false">trendradar-{date_str}</guid>
      <enclosure url="{audio_url}" length="{file_size}" type="audio/mpeg" />
    </item>
  </channel>
</rss>
"""
    with open(os.path.join(DOCS_DIR, "feed.xml"), "w", encoding="utf-8") as f:
        f.write(rss_xml)


def push_to_feishu(date_str, script_text):
    webhook = os.getenv("FEISHU_WEBHOOK_URL")
    if not webhook:
        print("未配置 FEISHU_WEBHOOK_URL，跳过飞书推送。")
        return
    payload = {
        "msg_type": "text",
        "content": {
            "text": (
                f"🎙️ TrendRadar 每日热点播客已更新（{date_str}）\n\n"
                f"🌐 在线收听与全文：{SITE_URL}\n"
                f"🎧 Apple Podcasts 订阅源：{FEED_URL}\n\n"
                f"摘要预览：\n{script_text[:200]}..."
            )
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
    sync_cover_image()
    now_cn = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    date_str = now_cn.strftime("%Y-%m-%d")

    news_text = get_latest_news_content()
    bloomberg_text = fetch_bloomberg_news(limit_per_feed=5)
    combined_news = f"=== 彭博社精选 ===\n{bloomberg_text}\n\n=== 国内热点 ===\n{news_text}"
    script_text = generate_podcast_script(combined_news[:7500])

    audio_filename = f"{date_str}.mp3"
    audio_path = os.path.join(AUDIO_DIR, audio_filename)
    asyncio.run(text_to_speech(script_text, audio_path))

    build_html_page(date_str, script_text, f"audio/{audio_filename}")
    build_rss_feed(now_cn, date_str, script_text, audio_filename, audio_path)
    push_to_feishu(date_str, script_text)
    print("✅ 播客、RSS 与静态页面生成完成")


if __name__ == "__main__":
    main()
