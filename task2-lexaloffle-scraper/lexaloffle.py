"""Minimal client + HTML parsers for the Lexaloffle BBS (PICO-8 carts).

Only the public BBS is used, with a normal browser User-Agent and polite
delays.  All parsing is done with BeautifulSoup against server-rendered HTML;
no JavaScript is executed.

Board constants
---------------
``cat=7``   the PICO-8 board
``sub=2``   the "Cartridges" sub-forum (i.e. games)
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.lexaloffle.com"
BOARD_CAT = 7
CARTS_SUB = 2
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64; rv:130.0) Gecko/20100101 Firefox/130.0"
)

_TID_RE = re.compile(r"\?tid=(\d+)")
_CART_URL_RE = re.compile(r'href="(/bbs/cposts/[0-9a-z]{2}/[^"/]+\.p8\.png)"')
_COMMENT_ID_RE = re.compile(r"^p\d+$")


@dataclass
class Comment:
    author: str
    text: str


@dataclass
class Game:
    tid: int
    cart_id: str
    name: str
    author: str
    author_uid: str
    artwork_url: str
    cart_url: str
    license: str
    likes: int
    description: str
    posted: str
    tags: list[str] = field(default_factory=list)
    comments: list[Comment] = field(default_factory=list)
    code: str = ""


class BBSClient:
    """Thin HTTP client with a pooled session, retries and rate limiting."""

    def __init__(self, delay: float = 0.4, timeout: float = 30.0) -> None:
        self.delay = delay
        self.timeout = timeout
        self._local = threading.local()

    @property
    def session(self) -> requests.Session:
        """One pooled session per thread (``requests.Session`` is not thread-safe)."""
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers["User-Agent"] = USER_AGENT
            self._local.session = session
        return session

    def get(self, url: str, *, binary: bool = False, retries: int = 3):
        """GET ``url``, retrying transient failures with backoff."""
        last_error: Exception | None = None
        for attempt in range(retries):
            try:
                response = self.session.get(url, timeout=self.timeout)
                response.raise_for_status()
                if not binary and "charset" not in response.headers.get(
                    "content-type", ""
                ):
                    response.encoding = "utf-8"
                time.sleep(self.delay)
                return response.content if binary else response.text
            except requests.RequestException as error:  # pragma: no cover - network
                last_error = error
                time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"failed to fetch {url}: {last_error}")

    def list_tids(self, page: int) -> list[int]:
        """Return the thread ids on one page of the Cartridges listing."""
        url = (
            f"{BASE_URL}/bbs/?sub={CARTS_SUB}&cat={BOARD_CAT}"
            f"&mode=carts&page={page}"
        )
        html = self.get(url)
        seen: list[int] = []
        for tid in _TID_RE.findall(html):
            number = int(tid)
            if number not in seen:
                seen.append(number)
        return seen

    def thread_html(self, tid: int) -> str:
        return self.get(f"{BASE_URL}/bbs/?tid={tid}")

    def cart_png(self, cart_url: str) -> bytes:
        """Download a cartridge. ``cart_url`` may be absolute or root-relative."""
        url = cart_url if cart_url.startswith("http") else f"{BASE_URL}{cart_url}"
        return self.get(url, binary=True)


def _text(node) -> str:
    return node.get_text(" ", strip=True) if node else ""


def parse_thread(html: str, tid: int) -> Game:
    """Parse a thread page into a :class:`Game` (everything except ``code``)."""
    soup = BeautifulSoup(html, "lxml")

    cart_match = _CART_URL_RE.search(html)
    cart_url = cart_match.group(1) if cart_match else ""
    cart_id = cart_url.rsplit("/", 1)[-1][: -len(".p8.png")] if cart_url else str(tid)

    title_tag = soup.select_one('div[style*="font-size:15pt"] a')
    name = _text(title_tag)

    author_tag = soup.select_one('div[style*="font-size:11pt"] a')
    author = _text(author_tag)
    author_uid = ""
    if author_tag and (href := author_tag.get("href")):
        uid = re.search(r"uid=(\d+)", href)
        author_uid = uid.group(1) if uid else ""

    license_text = ""
    license_label = soup.find("span", string=re.compile(r"License:"))
    if license_label:
        license_text = _text(license_label.find_next_sibling("a"))

    likes = 0
    like_icon = soup.find("img", src="/gfx/set_like0.png")
    if like_icon:
        count = like_icon.find_next("div", style=re.compile(r"font-size:9pt"))
        if count and count.get_text(strip=True).isdigit():
            likes = int(count.get_text(strip=True))

    artwork = soup.find("img", src=re.compile(r"/bbs/thumbs/"))
    artwork_url = artwork["src"] if artwork else ""

    posted = ""
    date_link = soup.find("span", title=re.compile(r"\d{4}-\d{2}-\d{2}"))
    if date_link:
        posted = date_link.get("title", "")

    description = _parse_description(soup)

    tags = [span.get_text(strip=True) for span in soup.select("span.tag")]

    container = soup.find(id="comments")
    comments: list[Comment] = []
    if container:
        wrapper = container.find_next("div", id="p")
        if wrapper:
            for node in wrapper.find_all("div", id=_COMMENT_ID_RE):
                name_tag = node.find("b", style=re.compile(r"font-size:12pt"))
                body = node.find("div", style=re.compile(r"min-height:44px"))
                comments.append(Comment(author=_text(name_tag), text=_text(body)))

    return Game(
        tid=tid,
        cart_id=cart_id,
        name=name,
        author=author,
        author_uid=author_uid,
        artwork_url=f"{BASE_URL}{artwork_url}" if artwork_url.startswith("/") else artwork_url,
        cart_url=f"{BASE_URL}{cart_url}" if cart_url.startswith("/") else cart_url,
        license=license_text,
        likes=likes,
        description=description,
        posted=posted,
        tags=tags,
        comments=comments,
    )


def _parse_description(soup: BeautifulSoup) -> str:
    """The post body is the run of <p>/<ul> blocks in the cart's post container."""
    embed = soup.find("div", id=re.compile(r"^cartembed_"))
    if not embed:
        return ""
    container = embed.parent
    blocks: list[str] = []
    for block in container.find_all(["p", "ul"], recursive=True):
        text = _text(block)
        if text:
            blocks.append(text)
    return "\n".join(blocks)


def main() -> int:
    import sys

    html = open(sys.argv[1], encoding="utf-8").read()
    game = parse_thread(html, tid=int(sys.argv[2]) if len(sys.argv) > 2 else 0)
    print(f"name:        {game.name!r}")
    print(f"author:      {game.author!r} (uid {game.author_uid})")
    print(f"cart_id:     {game.cart_id!r}")
    print(f"cart_url:    {game.cart_url}")
    print(f"artwork:     {game.artwork_url}")
    print(f"license:     {game.license!r}")
    print(f"likes:       {game.likes}")
    print(f"posted:      {game.posted}")
    print(f"tags:        {game.tags}")
    print(f"description: {game.description[:200]!r}")
    print(f"comments:    {len(game.comments)}")
    for comment in game.comments[:5]:
        print(f"  - {comment.author}: {comment.text[:80]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
