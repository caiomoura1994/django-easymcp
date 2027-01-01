# /// script
# requires-python = ">=3.11"
# dependencies = ["markdown-it-py==4.4.0", "mdurl==0.1.2", "Pygments==2.21.1"]
# ///
"""Build the public documentation only. Run with uv run website/build.py."""

import json
import re
import shutil
import tomllib
from html import escape
from pathlib import Path
from string import Template

from markdown_it import MarkdownIt
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "_site"
SITE = "https://caiomoura1994.github.io/django-easymcp"
REPO = "https://github.com/caiomoura1994/django-easymcp"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
TEMPLATE = Template((HERE / "page.html").read_text())
GROUPS = {
    "Getting started": ["index", "installation", "shop"],
    "Guides": ["functions", "drf", "oauth"],
    "Reference": ["api", "protocol", "security", "troubleshooting"],
}
PAGES = {
    "index": ("Quickstart", "rocket", "docs/quickstart.md"),
    "quickstart-drf": ("Quickstart with DRF", "layers", "docs/quickstart-drf.md"),
    "installation": ("Installation", "box", "docs/installation.md"),
    "shop": ("Example shop", "shop", "examples/shop/README.md"),
    "functions": ("Python functions", "code", "docs/functions.md"),
    "drf": ("Django REST Framework", "layers", "docs/drf.md"),
    "oauth": ("OAuth", "key", "docs/oauth.md"),
    "api": ("Python API", "book", "docs/api.md"),
    "protocol": ("MCP protocol", "network", "docs/protocol.md"),
    "security": ("Security", "shield", "SECURITY.md"),
    "troubleshooting": ("Troubleshooting", "help", "docs/troubleshooting.md"),
}
ASSETS = (
    "inter.woff2",
    "inter-OFL.txt",
    "jetbrainsmono.woff2",
    "jetbrainsmono-OFL.txt",
    "mark.svg",
    "icons.svg",
    "manual.css",
    "manual.js",
)
CHAPTERS = [key for group in GROUPS.values() for key in group]
LANGUAGES = {"sh": "Terminal", "python": "Python", "json": "JSON", "text": "Signature"}


def icon(name):
    return (
        f'<svg class="icon i-{name}" aria-hidden="true"><use href="assets/icons.svg#{name}"/></svg>'
    )


def panel(tokens, idx, options, env):
    token = tokens[idx]
    language, _, filename = token.info.partition(" ")
    label = escape(filename or LANGUAGES[language])
    text = token.content.rstrip("\n")
    code = highlight(text, get_lexer_by_name(language), HtmlFormatter(nowrap=True)).rstrip("\n")
    symbol = {"sh": "terminal", "python": "code"}.get(language, "file")
    copy = (
        f'<button data-copy="code" aria-label="Copy code">{icon("copy")}<span>Copy</span></button>'
    )
    if language == "sh" and "\n" not in text:
        return (
            f'<div class="command"><pre tabindex="0"><code>{escape(text)}</code></pre>{copy}</div>'
        )
    return f"""<div class="snippet"><div class="file">{icon(symbol)}{label}{copy}</div>
<pre tabindex="0"><code>{code}</code></pre></div>"""


def navigation(active):
    parts = []
    for group, keys in GROUPS.items():
        parts.append(f"<section><strong>{group}</strong>")
        for key in keys:
            label, symbol, _ = PAGES[key]
            selected = ' aria-current="page"' if key == active else ""
            parts.append(f'<a href="{key}.html"{selected}>{icon(symbol)}{label}</a>')
        parts.append("</section>")
    return "".join(parts)


def pager(active):
    links = []
    i = CHAPTERS.index(active)
    for offset, rel, label in [(-1, "prev", "Previous"), (1, "next", "Next")]:
        if 0 <= i + offset < len(CHAPTERS):
            key = CHAPTERS[i + offset]
            links.append(
                f'<a rel="{rel}" href="{key}.html"><small>{label}</small>'
                f"<span>{PAGES[key][0]}{icon('arrow')}</span></a>"
            )
    return "".join(links)


def paths(key):
    """Link guides to the manual and source files to the project's GitHub repository."""
    path = ROOT / PAGES[key][2]
    source = path.read_text()
    destinations = {ROOT / page[2]: f"{k}.html" for k, page in PAGES.items()}
    destinations.update(
        {
            ROOT / "README.md": "quickstart-drf.html",
            ROOT / "examples/shop": "shop.html",
            ROOT / "docs/images/shop.png": "assets/shop.png",
        }
    )

    def resolve(match):
        label, href = match.groups()
        if href.startswith(("https://", "http://", "#")):
            return match[0]
        target, _, anchor = href.partition("#")
        file = (path.parent / target).resolve()
        if file == ROOT / "README.md":
            anchor = ""
        if file.is_relative_to(ROOT / "src") or (key == "shop" and file.suffix in {".py", ".js"}):
            if not file.exists():
                raise ValueError(f"Missing source link in {path}: {target}")
            kind = "tree" if file.is_dir() else "blob"
            url = f"{REPO}/{kind}/main/{file.relative_to(ROOT).as_posix()}"
        else:
            url = destinations[file]
        if anchor:
            url += f"#{anchor}"
        return f"[{label}]({url})"

    return re.sub(r"\[([^\[\]]+)\]\(([^)]+)\)", resolve, source)


def switch(key):
    parts = ['<nav class="switch" aria-label="Quickstart examples">']
    for page, symbol, name in [
        ("index", "code", "Python function"),
        ("quickstart-drf", "layers", "DRF view"),
    ]:
        current = ' aria-current="page"' if page == key else ""
        parts.append(f'<a href="{page}.html"{current}>{icon(symbol)}{name}</a>')
    return "".join(parts) + "</nav>"


def page(key, records):
    source = paths(key)
    title = PAGES[key][0]
    active = "index" if key == "quickstart-drf" else key
    md = MarkdownIt("commonmark", {"html": False}).enable("table")
    md.renderer.rules["fence"] = panel
    tokens = md.parse(source)
    links = []
    sections = []
    for i, token in enumerate(tokens):
        if token.type == "heading_open":
            heading = tokens[i + 1].content.replace("`", "")
            slug = re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")
            token.attrSet("id", slug)
            if token.tag == "h2":
                links.append(f'<a href="#{slug}">{escape(heading)}</a>')
            sections.append(
                {
                    "title": title,
                    "heading": heading,
                    "body": "",
                    "href": key + ".html" + ("#" + slug if token.tag != "h1" else ""),
                }
            )
        elif token.type == "inline" and tokens[i - 1].type != "heading_open":
            sections[-1]["body"] += " " + " ".join(
                t.content for t in token.children if t.type in {"text", "code_inline"}
            )
    for section in sections:
        section["body"] = " ".join(section["body"].split())
    records.extend(sections)
    article = md.renderer.render(tokens, md.options, {})
    article = article.replace("<table>", '<div class="table" tabindex="0"><table>').replace(
        "</table>", "</table></div>"
    )
    if active == "index":
        article = article.replace("</p>", "</p>" + switch(key), 1)
    article = re.sub(
        r'<(h[23]) id="([^"]+)">(.+?)</\1>',
        lambda m: (
            f'<{m[1]} id="{m[2]}">{m[3]}<a class="anchor" href="#{m[2]}" aria-label="Link to section">{icon("link")}</a></{m[1]}>'
        ),
        article,
    )
    return TEMPLATE.substitute(
        title=title,
        filename="" if key == "index" else key + ".html",
        source=PAGES[key][2],
        description=escape(sections[0]["body"][:180]),
        version=VERSION,
        site=SITE,
        repo=REPO,
        navigation=navigation(active),
        kind="quick" if active == "index" else "guide",
        article=article,
        pager=pager(active),
        toc='<div class="toc">' + "".join(links) + "</div>",
        markdown=json.dumps(source).replace("<", "\\u003c"),
        **{
            name: icon(name)
            for name in ("menu", "search", "github", "moon", "sun", "close", "list", "copy", "down")
        },
    )


def check_links(pages):
    for name, html in pages.items():
        ids = re.findall(r' id="([^"]+)"', html)
        if len(ids) != len(set(ids)):
            raise ValueError(f"Duplicate ID on {name}")
        for target in re.findall(r'(?:src|href)="([^"]+)"', html):
            if target.startswith(("https://", "http://")):
                continue
            file, _, anchor = target.partition("#")
            file = file or name
            if not (OUT / file).is_file() or (
                file in pages and anchor and f'id="{anchor}"' not in pages[file]
            ):
                raise ValueError(f"Broken link on {name}: {target}")


def build():
    records = []
    pages = {key + ".html": page(key, records) for key in PAGES}
    if OUT.exists():
        if not (OUT / ".nojekyll").is_file() or OUT.is_symlink():
            raise ValueError("Expected a generated _site directory.")
        shutil.rmtree(OUT)
    (OUT / "assets").mkdir(parents=True)
    (OUT / ".nojekyll").touch()
    for asset in ASSETS:
        shutil.copyfile(HERE / "assets" / asset, OUT / "assets" / asset)
    shutil.copyfile(ROOT / "docs/images/shop.png", OUT / "assets/shop.png")
    for name, html in pages.items():
        (OUT / name).write_text(html)
    (OUT / "assets/index.js").write_text("const manualIndex = " + json.dumps(records) + ";\n")
    check_links(pages)
    print(f"Built {len(pages)} pages and {len(records)} search entries. Local links OK.")


if __name__ == "__main__":
    build()
