"""RSS auto-download. Feed contents are untrusted input."""
import hashlib
import os
from urllib.request import urlopen
from xml.etree import ElementTree


def fetch(url, limit=5_000_000):
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError("Only http and https links are supported")
    with urlopen(url, timeout=20) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Response is too large")
    return data


def check(feeds, words, seen, folder, queue, notices):
    """Run in a thread. Puts (link, magnet or .torrent path) pairs on `queue`."""
    for url in feeds:
        url, _, own = url.partition("|")  # "address|word,word" filters one feed
        needed = [w.strip().lower() for w in own.split(",") if w.strip()] or words
        try:
            found = 0
            root, atom = ElementTree.fromstring(fetch(url)), "{http://www.w3.org/2005/Atom}"
            for item in [*root.iter("item"), *root.iter(atom + "entry")]:
                title = (item.findtext("title") or item.findtext(atom + "title") or "").lower()
                links = {x.get("rel", ""): x.get("href", "") for x in item.findall(atom + "link")}
                enclosure = item.find("enclosure")
                if enclosure is not None:
                    link = enclosure.get("url", "")
                else:
                    link = (item.findtext("link") or links.get("enclosure")
                            or next(iter(links.values()), ""))
                link = link.strip()
                wanted = "*" in needed or any(word in title for word in needed)
                if not link or link in seen or not wanted:
                    continue
                target = link
                if not link.startswith("magnet:"):
                    name = "rss-" + hashlib.sha1(link.encode()).hexdigest() + ".torrent"
                    target = os.path.join(folder, name)
                    data = fetch(link)
                    with open(target, "wb") as f:
                        f.write(data)
                queue.append((link, target))
                found += 1
                if found == 5:  # per feed, per check
                    break
        except Exception as exc:  # one bad feed must not stop the others
            notices.append(f"RSS {url}: {exc}")
