"""Box art for Crate, from the libretro project's thumbnail server.

A game's picture goes to <its folder>/media/<file name>.png, which is where
Crate looks for it. A picture that is already there is never replaced. The
server sees which system's list and which pictures are asked for, nothing else.
"""
import difflib
import os
import queue
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import zipfile

SERVER = "https://thumbnails.libretro.com"
SYSTEMS = {
    "nds": "Nintendo - Nintendo DS",
    "n64": "Nintendo - Nintendo 64",
    "gba": "Nintendo - Game Boy Advance",
    "gbc": "Nintendo - Game Boy Color",
    "gb": "Nintendo - Game Boy",
    "snes": "Nintendo - Super Nintendo Entertainment System",
    "nes": "Nintendo - Nintendo Entertainment System",
    "genesis": "Sega - Mega Drive - Genesis",
}
INDEXES = os.path.expanduser("~/.cache/crate/art-index")
REGIONS = {"USA": 30, "World": 20, "Europe": 10}
UNWANTED = ("Demo", "Beta", "Proto", "Kiosk", "Virtual Console", "Pirate", "Hack", "Debug",
            "Aftermarket", "Unl", "Sample")
ROMAN = {"ii", "iii", "iv", "v", "vi", "vii", "viii", "ix"}


def words(name):
    """The words of a title that matter when two spellings of it are compared."""
    name = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", name)
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    name = name.lower().replace("'", "")
    return tuple(w for w in re.findall(r"[a-z0-9]+", name) if w not in ("the", "a", "an", "and"))


def numbers(title):
    return sorted(w for w in title if w.isdigit() or w in ROMAN)


def preference(candidate, wanted):
    """Of several releases of one game, which picture to take: the higher the better."""
    tags = " ".join(re.findall(r"\(([^)]*)\)", candidate))
    score = max((value for region, value in REGIONS.items() if region in tags), default=0)
    score += sum(40 for region in REGIONS if region in wanted and region in tags)
    score -= sum(100 for word in UNWANTED if word in tags)
    score -= 5 if "Rev " in tags else 0
    return score, -len(candidate)


def best_match(name, candidates):
    """The candidate that is this game, or None: no picture is better than a wrong one."""
    wanted = words(name)
    if not wanted:
        return None
    titles = {}
    for candidate in candidates:
        titles.setdefault(words(candidate), []).append(candidate)
    title = wanted if wanted in titles else None
    if title is None and len(wanted) >= 2:
        # every word of ours is in theirs: "Zelda - Ocarina of Time"
        wider = sorted((len(t) - len(wanted), t) for t in titles
                       if set(wanted) <= set(t) and len(t) - len(wanted) <= 4
                       and (not numbers(wanted) or numbers(wanted) == numbers(t)))
        if wider and (len(wider) == 1 or wider[0][0] < wider[1][0]):
            title = wider[0][1]
    if title is None:
        # a spelling mistake, but never a different number in a series
        joined = {" ".join(t): t for t in titles if numbers(t) == numbers(wanted)}
        close = difflib.get_close_matches(" ".join(wanted), joined, n=1, cutoff=0.92)
        title = joined[close[0]] if close else None
    return max(titles[title], key=lambda c: preference(c, name)) if title else None


def download(url, limit):
    request = urllib.request.Request(url, headers={"User-Agent": "Crate"})
    with urllib.request.urlopen(request, timeout=20) as answer:
        data = answer.read(limit + 1)
    if len(data) > limit:
        raise ValueError("larger than expected")
    return data


def address(platform, *parts):
    return "/".join([SERVER, urllib.parse.quote(SYSTEMS[platform]), "Named_Boxarts",
                     *(urllib.parse.quote(p) for p in parts)])


def index(platform):
    """The names the server has pictures for, kept for a month."""
    path = os.path.join(INDEXES, platform + ".txt")
    try:
        if time.time() - os.path.getmtime(path) < 30 * 86400:
            with open(path, encoding="utf-8") as stream:
                return stream.read().splitlines()
    except OSError:
        pass
    page = download(address(platform, ""), 16 << 20).decode("utf-8", "replace")
    names = [urllib.parse.unquote(n)[:-4] for n in re.findall(r'href="([^"/?]+\.png)"', page)]
    if not names:
        raise ValueError("no pictures listed")
    save(path, "\n".join(names).encode())
    return names


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "wb") as stream:
        stream.write(data)
    os.replace(path + ".part", path)


def picture_of(game):
    return os.path.join(os.path.dirname(game.path), "media", game.name + ".png")


def names_of(game):
    """What a game may be called: the file, and what is inside it if that is a zip."""
    yield game.name
    if game.path.lower().endswith(".zip"):
        try:
            with zipfile.ZipFile(game.path) as archive:
                inside = [i for i in archive.infolist() if not i.is_dir()]
            if inside:
                largest = max(inside, key=lambda i: i.file_size)
                yield os.path.splitext(os.path.basename(largest.filename))[0]
        except (OSError, zipfile.BadZipFile):
            return


def fetch(game):
    """Get one game's picture. True if it was saved, False if the server has none."""
    names = index(game.platform)
    for name in names_of(game):
        match = best_match(name, names)
        if match:
            data = download(address(game.platform, match + ".png"), 8 << 20)
            if not data.startswith(b"\x89PNG"):
                return False
            save(picture_of(game), data)
            return True
    return False


class Fetcher:
    """Gets missing pictures in the background, so the window never waits."""

    def __init__(self):
        self.queue = queue.Queue()
        self.waiting = set()        # queued or being fetched
        self.unknown = set()        # the server has no picture: not asked again
        self.changed = False        # a picture arrived, or the queue emptied
        self.offline = False
        threading.Thread(target=self.work, daemon=True).start()

    def want(self, games):
        self.offline = False
        for game in games:
            if (game.platform in SYSTEMS and game.path not in self.waiting
                    and game.path not in self.unknown and not os.path.isfile(picture_of(game))):
                self.waiting.add(game.path)
                self.queue.put(game)

    def work(self):
        while True:
            game = self.queue.get()
            try:
                # one failure means the rest of this round would only wait too
                if not self.offline and not fetch(game):
                    self.unknown.add(game.path)
            except (OSError, ValueError):       # no network, or a bad answer
                self.offline = True
            self.waiting.discard(game.path)
            self.changed = True
