# finance_news_ntfy.py
import os
import requests
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

# ---------- 配置 ----------
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "your-secret-topic")
NTFY_SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh")
MAX_BYTES = 4000  # 留一点余量，ntfy 硬上限 4096

# 各地区关键词（用于从综合财经源中粗筛）
REGION_KEYWORDS = {
    "中国": ["中国", "A股", "人民币", "央行", "证监会", "沪深"],
    "美国": ["美国", "美股", "美联储", "华尔街", "纳斯达克", "标普"],
    "日本": ["日本", "日经", "日元", "日本央行"],
    "中国台湾": ["台湾", "台股", "台积电", "台湾央行"],
    "韩国": ["韩国", "韩元", "KOSPI", "三星"],
    "印度": ["印度", "卢比", "Sensex", "Nifty"],
    "澳洲": ["澳洲", "澳大利亚", "澳元", "ASX"],
    "英国": ["英国", "英镑", "富时", "英国央行"],
    "德国": ["德国", "欧元", "DAX", "德国央行"],
    "法国": ["法国", "CAC", "法国央行"],
}

# 可替换为多个 RSS 源；这里用 VsNews 中文财经快讯作为示例[citation:11]
RSS_URLS = [
    "https://www.vsnews.ai/news/rss.xml",
]


def fetch_news():
    """拉取 RSS 并返回条目列表 (title, link, description)。"""
    items = []
    for url in RSS_URLS:
        try:
            resp = requests.get(url, timeout=30, headers={"User-Agent": "finance-ntfy/1.0"})
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
            for item in root.iter("item"):
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                desc = (item.findtext("description") or "").strip()
                if title:
                    items.append((title, link, desc))
        except Exception as e:
            print(f"RSS 拉取失败 {url}: {e}")
    return items


def classify_by_region(items):
    """按地区关键词粗分类；未命中任何地区的归入‘其他’。"""
    buckets = {r: [] for r in REGION_KEYWORDS}
    buckets["其他"] = []
    for title, link, desc in items:
        text = f"{title} {desc}"
        matched = False
        for region, kws in REGION_KEYWORDS.items():
            if any(kw in text for kw in kws):
                buckets[region].append((title, link))
                matched = True
                break
        if not matched:
            buckets["其他"].append((title, link))
    return buckets


def build_message(buckets):
    """生成完整消息文本。"""
    today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    lines = [f"📊 财经新闻速览 {today}", ""]
    for region in list(REGION_KEYWORDS.keys()) + ["其他"]:
        entries = buckets.get(region, [])
        if not entries:
            continue
        lines.append(f"【{region}】")
        for title, link in entries[:5]:  # 每个地区最多 5 条，避免过长
            lines.append(f"· {title}")
            if link:
                lines.append(f"  {link}")
        lines.append("")
    return "\n".join(lines)


def split_by_bytes(text, max_bytes=MAX_BYTES):
    """按 UTF-8 字节数切分文本，保证每段不超过 max_bytes。"""
    parts = []
    current = ""
    for line in text.split("\n"):
        candidate = current + ("\n" if current else "") + line
        if len(candidate.encode("utf-8")) <= max_bytes:
            current = candidate
        else:
            if current:
                parts.append(current)
            # 如果单行本身就超限，按字符硬切
            while len(line.encode("utf-8")) > max_bytes:
                # 逐字符累加直到接近上限
                cut = ""
                for ch in line:
                    if len((cut + ch).encode("utf-8")) <= max_bytes:
                        cut += ch
                    else:
                        break
                if cut:
                    parts.append(cut)
                line = line[len(cut):]
            current = line
    if current:
        parts.append(current)
    return parts


def send_ntfy(message, title="财经新闻"):
    """发送单条 ntfy 消息。"""
    url = f"{NTFY_SERVER}/{NTFY_TOPIC}"
    try:
        resp = requests.post(
            url,
            data=message.encode("utf-8"),
            headers={
                "Title": title.encode("utf-8").decode("latin-1"),  # ntfy Title 头需兼容
                "Priority": "default",
                "Tags": "chart_with_upwards_trend",
            },
            timeout=30,
        )
        resp.raise_for_status()
        print(f"发送成功: {len(message.encode('utf-8'))} bytes")
    except Exception as e:
        print(f"发送失败: {e}")


def main():
    items = fetch_news()
    if not items:
        print("未获取到新闻，退出")
        return
    buckets = classify_by_region(items)
    full_text = build_message(buckets)
    parts = split_by_bytes(full_text, MAX_BYTES)

    total = len(parts)
    for i, part in enumerate(parts, 1):
        title = f"财经新闻 ({i}/{total})" if total > 1 else "财经新闻"
        send_ntfy(part, title=title)


if __name__ == "__main__":
    main()
