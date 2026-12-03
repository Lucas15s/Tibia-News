import os
import json
import requests
from pathlib import Path
from bs4 import BeautifulSoup

WEBHOOK = os.environ["DISCORD_NEWS_WEBHOOK"]

URL = "https://www.tibia.com/news/?subtopic=latestnews"
HISTORY_FILE = Path("seen_news.json")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9,pt-BR;q=0.8",
    "Referer": "https://www.tibia.com/",
    "Upgrade-Insecure-Requests": "1",
    "Connection": "keep-alive",
}


def download_news():
    session = requests.Session()
    session.headers.update(HEADERS)

    # Acessa a página inicial primeiro para obter cookies de sessão, se necessário
    session.get("https://www.tibia.com/", timeout=30)

    response = session.get(URL, timeout=30)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    news_items = []
    seen_ids_in_run = set()

    for box in soup.select("div.BoxContent"):
        title_el = box.find(["h2", "h3", "b"])
        link_el = box.find("a", href=True)

        if not title_el:
            continue

        title = title_el.get_text(" ", strip=True)
        if not title or len(title) < 4:
            continue

        href = link_el["href"] if link_el else URL
        if href.startswith("/"):
            full_url = f"https://www.tibia.com{href}"
        elif href.startswith("http"):
            full_url = href
        else:
            full_url = URL

        full_text = box.get_text(" ", strip=True)
        summary = full_text.replace(title, "", 1).strip()
        if len(summary) > 350:
            summary = summary[:347].rstrip() + "..."

        news_id = f"{title}|{full_url}"
        if news_id in seen_ids_in_run:
            continue

        seen_ids_in_run.add(news_id)
        news_items.append({
            "id": news_id,
            "title": title,
            "url": full_url,
            "summary": summary,
        })

    if not news_items:
        raise RuntimeError(
            "Nenhuma notícia encontrada. Verifique os seletores HTML do tibia.com."
        )

    return news_items


def load_history():
    if not HISTORY_FILE.exists():
        return None

    with open(HISTORY_FILE, "r", encoding="utf-8") as file:
        return set(json.load(file))


def save_history(seen):
    with open(HISTORY_FILE, "w", encoding="utf-8") as file:
        json.dump(sorted(seen), file, ensure_ascii=False, indent=2)


def send_discord(message):
    response = requests.post(
        WEBHOOK,
        json={"content": message},
        timeout=30,
    )
    response.raise_for_status()


def main():
    news_items = download_news()
    seen = load_history()

    if seen is None:
        save_history({item["id"] for item in news_items})
        send_discord(
            "📰 **TIBIA NEWS BOT ATIVO!**\n"
            "Monitoramento de notícias oficiais iniciado."
        )
        print("Histórico inicial de notícias registrado.")
        return

    new_items = [item for item in news_items if item["id"] not in seen]

    for item in reversed(new_items):
        message = (
            "📰 **NOVA NOTÍCIA NO TIBIA!**\n\n"
            f"📌 **{item['title']}**\n"
            f"{item['summary']}\n\n"
            f"🔗 {item['url']}"
        )

        if len(message) > 2000:
            message = message[:1997] + "..."

        send_discord(message)
        seen.add(item["id"])
        save_history(seen)

        print(f"Notícia enviada: {item['title']}")

    if not new_items:
        print("Nenhuma notícia nova encontrada.")


if __name__ == "__main__":
    main()
