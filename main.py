
import os
import json
import re
import requests

from pathlib import Path
from urllib.parse import urljoin
from bs4 import BeautifulSoup

WEBHOOK = os.environ["DISCORD_NEWS_WEBHOOK"]

API_LATEST = "https://api.tibiadata.com/v5/news/latest"
API_NEWS = "https://api.tibiadata.com/v5/news/id/{}"

HISTORY_FILE = Path("seen_news.json")

session = requests.Session()
session.headers.update({
    "User-Agent": "Tibia-News-Discord-Bot/1.0"
})


def clean_text(text):
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def get_latest_news():
    response = session.get(API_LATEST, timeout=30)
    response.raise_for_status()

    data = response.json()
    news = data.get("news", [])

    if not isinstance(news, list):
        raise RuntimeError("Formato inesperado da API de notícias.")

    return news


def get_news_details(news_id):
    response = session.get(
        API_NEWS.format(news_id),
        timeout=30
    )
    response.raise_for_status()

    data = response.json()
    news = data.get("news", {})

    if not isinstance(news, dict):
        raise RuntimeError(
            f"Detalhes inválidos para a notícia {news_id}"
        )

    return news


def extract_content(html_content, base_url):
    soup = BeautifulSoup(html_content or "", "html.parser")

    # Remove elementos desnecessários
    for element in soup.select(
        "script, style, iframe, noscript"
    ):
        element.decompose()

    # Procura a imagem original da notícia
    image_url = None

    for img in soup.find_all("img"):
        src = (
            img.get("src")
            or img.get("data-src")
            or img.get("data-original")
        )

        if src:
            candidate = urljoin(base_url, src)

            if candidate.startswith(("http://", "https://")):
                image_url = candidate
                break

    # Extrai o texto completo
    text = clean_text(
        soup.get_text(separator="\n", strip=True)
    )

    return text, image_url


def prepare_news(item):
    news_id = item.get("id")

    if not news_id:
        return None

    details = get_news_details(news_id)

    title = (
        details.get("title")
        or item.get("news")
        or item.get("title")
        or "Nova notícia do Tibia"
    )

    original_url = (
        details.get("url")
        or item.get("url")
        or "https://www.tibia.com/news/"
    )

    content_html = details.get("content", "")

    description, image = extract_content(
        content_html,
        original_url
    )

    # Evita repetir o título no início da descrição
    if description.startswith(title):
        description = description[len(title):].strip()

    return {
        "id": str(news_id),
        "title": title[:256],
        "url": original_url,
        "date": details.get("date") or item.get("date", ""),
        "category": details.get("category") or item.get("category", ""),
        "description": description,
        "image": image
    }


def load_history():
    if not HISTORY_FILE.exists():
        return None

    with open(HISTORY_FILE, "r", encoding="utf-8") as file:
        return set(json.load(file))


def save_history(seen):
    with open(HISTORY_FILE, "w", encoding="utf-8") as file:
        json.dump(
            sorted(seen),
            file,
            ensure_ascii=False,
            indent=2
        )


def send_discord(item):
    embed = {
        "title": item["title"],
        "url": item["url"],
        "description": (
            item["description"][:4096]
            or "Uma nova notícia foi publicada no Tibia."
        ),
        "color": 0xE5A12A,
        "footer": {
            "text": "Tibia News Bot | Tibia Oficial"
        }
    }

    if item["image"]:
        embed["image"] = {
            "url": item["image"]
        }

    fields = []

    if item["date"]:
        fields.append({
            "name": "Data",
            "value": item["date"][:100],
            "inline": True
        })

    if item["category"]:
        fields.append({
            "name": "Categoria",
            "value": item["category"].capitalize()[:100],
            "inline": True
        })

    if fields:
        embed["fields"] = fields

    payload = {
        "username": "Tibia News",
        "embeds": [embed]
    }

    response = requests.post(
        WEBHOOK,
        json=payload,
        timeout=30
    )

    response.raise_for_status()


def main():
    latest = get_latest_news()

    seen = load_history()

    # Primeira execução: registra o histórico
    if seen is None:
        save_history({
            str(item["id"])
            for item in latest
            if item.get("id") is not None
        })

        requests.post(
            WEBHOOK,
            json={
                "content": (
                    "📰 **TIBIA NEWS BOT ATIVO!**\n"
                    "Monitoramento via TibiaData iniciado."
                )
            },
            timeout=30
        ).raise_for_status()

        print("Histórico inicial registrado.")
        return

    new_items = [
        item for item in latest
        if str(item.get("id")) not in seen
        and item.get("id") is not None
    ]

    for item in reversed(new_items):
        try:
            news = prepare_news(item)

            if not news:
                continue

            send_discord(news)

            seen.add(news["id"])
            save_history(seen)

            print(f"Notícia enviada: {news['title']}")

        except Exception as error:
            print(
                f"Erro na notícia {item.get('id')}: {error}"
            )

    if not new_items:
        print("Nenhuma notícia nova encontrada.")


if __name__ == "__main__":
    main()
