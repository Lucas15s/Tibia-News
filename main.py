
import os
import json
import html
import requests
import cloudscraper

from pathlib import Path
from urllib.parse import urljoin
from bs4 import BeautifulSoup

WEBHOOK = os.environ["DISCORD_NEWS_WEBHOOK"]

URL = "https://www.tibia.com/news/?subtopic=latestnews"
HISTORY_FILE = Path("seen_news.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0"
}

def create_scraper():
    return cloudscraper.create_scraper(
        browser={
            "browser": "chrome",
            "platform": "windows",
            "desktop": True
        }
    )


def clean_text(text):
    return " ".join(text.split()).strip()


def absolute_url(url, base_url):
    if not url:
        return None

    url = url.strip()

    if url.startswith("//"):
        return "https:" + url

    return urljoin(base_url, url)


def extract_image(soup, base_url, content=None):
    # Primeiro tenta encontrar a imagem oficial da notícia
    for selector in [
        'meta[property="og:image"]',
        'meta[name="twitter:image"]'
    ]:
        element = soup.select_one(selector)

        if element and element.get("content"):
            return absolute_url(element["content"], base_url)

    # Se não houver imagem Open Graph, procura no conteúdo
    if content:
        for image in content.find_all("img"):
            src = (
                image.get("src")
                or image.get("data-src")
            )

            if src:
                return absolute_url(src, base_url)

    return None


def extract_news_details(scraper, news_url):
    response = scraper.get(
        news_url,
        headers=HEADERS,
        timeout=30
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    # Remove elementos que não fazem parte da notícia
    for element in soup.select(
        "script, style, nav, footer, header, form, iframe"
    ):
        element.decompose()

    # Procura o conteúdo principal da notícia
    content = None

    selectors = [
        ".NewsBody",
        ".NewsContent",
        ".NewsText",
        ".BoxContent",
        "article",
        "main"
    ]

    for selector in selectors:
        candidates = soup.select(selector)

        if candidates:
            candidate = max(
                candidates,
                key=lambda el: len(el.get_text(" ", strip=True))
            )

            if len(candidate.get_text(" ", strip=True)) > 80:
                content = candidate
                break

    # Extrai o texto completo
    description = ""

    if content:
        description = clean_text(
            content.get_text(" ", strip=True)
        )

    # Tenta obter a descrição Open Graph
    if not description:
        meta = (
            soup.select_one('meta[property="og:description"]')
            or soup.select_one('meta[name="description"]')
        )

        if meta:
            description = clean_text(
                meta.get("content", "")
            )

    # Imagem da notícia
    image = extract_image(
        soup,
        news_url,
        content
    )

    # Data da notícia
    date = ""

    for selector in [
        "time",
        ".NewsDate",
        ".newsdate"
    ]:
        element = soup.select_one(selector)

        if element:
            date = clean_text(
                element.get("datetime")
                or element.get_text(" ", strip=True)
            )
            if date:
                break

    if not date:
        meta_date = soup.select_one(
            'meta[property="article:published_time"]'
        )

        if meta_date:
            date = meta_date.get("content", "")

    return {
        "description": description[:4000],
        "image": image,
        "date": date
    }


def download_news():
    scraper = create_scraper()

    response = scraper.get(URL, timeout=30)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    news_items = []
    seen_ids_in_run = set()

    for box in soup.select("div.BoxContent"):

        title_el = box.find(["h2", "h3", "b"])
        link_el = box.find("a", href=True)

        if not title_el or not link_el:
            continue

        title = clean_text(
            title_el.get_text(" ", strip=True)
        )

        if not title or len(title) < 4:
            continue

        full_url = absolute_url(
            link_el["href"],
            URL
        )

        if not full_url or "tibia.com" not in full_url:
            continue

        news_id = f"{title}|{full_url}"

        if news_id in seen_ids_in_run:
            continue

        seen_ids_in_run.add(news_id)

        # Abre a página individual da notícia
        try:
            details = extract_news_details(
                scraper,
                full_url
            )
        except Exception as error:
            print(f"Erro ao abrir notícia {title}: {error}")

            details = {
                "description": clean_text(
                    box.get_text(" ", strip=True)
                ),
                "image": None,
                "date": ""
            }

        description = details["description"]

        # Evita repetir o título na descrição
        if description.startswith(title):
            description = description[len(title):].strip()

        news_items.append({
            "id": news_id,
            "title": title[:256],
            "url": full_url,
            "description": description[:4000],
            "image": details["image"],
            "date": details["date"]
        })

    if not news_items:
        raise RuntimeError(
            "Nenhuma notícia encontrada. "
            "Verifique os seletores HTML do Tibia.com."
        )

    return news_items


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
            item["description"]
            or "Uma nova notícia foi publicada no Tibia!"
        ),
        "color": 0xE5A12A,
        "footer": {
            "text": "Tibia News Bot | Tibia Oficial"
        }
    }

    if item.get("image"):
        embed["image"] = {
            "url": item["image"]
        }

    if item.get("date"):
        embed["fields"] = [
            {
                "name": "Data da publicação",
                "value": item["date"][:100],
                "inline": True
            }
        ]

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
    news_items = download_news()

    seen = load_history()

    # Primeira execução: registra as notícias existentes
    if seen is None:
        save_history({
            item["id"] for item in news_items
        })

        requests.post(
            WEBHOOK,
            json={
                "content": "📰 **TIBIA NEWS BOT ATIVO!**\n"
                           "Monitoramento de notícias oficiais iniciado."
            },
            timeout=30
        ).raise_for_status()

        print("Histórico inicial registrado.")
        return

    new_items = [
        item for item in news_items
        if item["id"] not in seen
    ]

    for item in reversed(new_items):

        try:
            send_discord(item)

            seen.add(item["id"])
            save_history(seen)

            print(f"Notícia enviada: {item['title']}")

        except Exception as error:
            print(
                f"Erro ao enviar {item['title']}: {error}"
            )

    if not new_items:
        print("Nenhuma notícia nova encontrada.")


if __name__ == "__main__":
    main()
