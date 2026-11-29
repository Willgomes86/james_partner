from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

from james_partner.knowledge import KnowledgeBase


@dataclass(frozen=True, slots=True)
class DocumentationSource:
    name: str
    repository: str
    paths: tuple[str, ...]


SOURCES = (
    DocumentationSource("python", "https://github.com/python/cpython.git", ("Doc",)),
    DocumentationSource("django", "https://github.com/django/django.git", ("docs",)),
    DocumentationSource(
        "django-rest-framework",
        "https://github.com/encode/django-rest-framework.git",
        ("docs",),
    ),
    DocumentationSource("celery", "https://github.com/celery/celery.git", ("docs",)),
    DocumentationSource("redis", "https://github.com/redis/docs.git", ("content",)),
    DocumentationSource(
        "javascript-mdn",
        "https://github.com/mdn/content.git",
        (
            "files/en-us/web/javascript",
            "files/en-us/web/html",
            "files/en-us/web/css",
            "files/en-us/web/http",
        ),
    ),
    DocumentationSource(
        "openapi",
        "https://github.com/OAI/OpenAPI-Specification.git",
        ("versions",),
    ),
    DocumentationSource(
        "postgresql",
        "https://github.com/postgres/postgres.git",
        ("doc/src/sgml",),
    ),
    DocumentationSource(
        "opencv",
        "https://github.com/opencv/opencv.git",
        (
            "doc/py_tutorials",
            "doc/tutorials",
            "modules/dnn/doc",
            "modules/imgproc/doc",
            "modules/objdetect/doc",
            "modules/videoio/doc",
        ),
    ),
    DocumentationSource(
        "github-docs",
        "https://github.com/github/docs.git",
        ("content/pull-requests", "content/repositories", "content/issues"),
    ),
    DocumentationSource(
        "fastapi",
        "https://github.com/fastapi/fastapi.git",
        ("docs/en/docs",),
    ),
    DocumentationSource(
        "owasp-cheatsheets",
        "https://github.com/OWASP/CheatSheetSeries.git",
        ("cheatsheets",),
    ),
    DocumentationSource(
        "docker",
        "https://github.com/docker/docs.git",
        ("content/get-started", "content/guides", "content/manuals"),
    ),
    DocumentationSource(
        "kubernetes",
        "https://github.com/kubernetes/website.git",
        ("content/en/docs/concepts", "content/en/docs/tasks", "content/en/docs/reference"),
    ),
    DocumentationSource(
        "pytest",
        "https://github.com/pytest-dev/pytest.git",
        ("doc/en",),
    ),
    DocumentationSource(
        "nodejs",
        "https://github.com/nodejs/node.git",
        ("doc/api",),
    ),
    DocumentationSource(
        "typescript",
        "https://github.com/microsoft/TypeScript-Website.git",
        ("packages/documentation/copy/en",),
    ),
    DocumentationSource(
        "react",
        "https://github.com/reactjs/react.dev.git",
        ("src/content/learn", "src/content/reference"),
    ),
    DocumentationSource(
        "git",
        "https://github.com/git/git.git",
        ("Documentation",),
    ),
)


@dataclass(frozen=True, slots=True)
class WebDocumentationSource:
    name: str
    pages: tuple[str, ...]


WEB_SOURCES = (
    WebDocumentationSource(
        "aws",
        (
            "https://docs.aws.amazon.com/wellarchitected/latest/framework/welcome.html",
            "https://docs.aws.amazon.com/lambda/latest/dg/welcome.html",
            "https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Welcome.html",
            "https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html",
        ),
    ),
    WebDocumentationSource(
        "gcp",
        (
            "https://cloud.google.com/docs/overview",
            "https://cloud.google.com/architecture/framework",
            "https://cloud.google.com/run/docs/overview/what-is-cloud-run",
            "https://cloud.google.com/sql/docs/introduction",
        ),
    ),
)


def sync_documentation(data_dir: Path, *, update: bool = False) -> dict[str, int]:
    if shutil.which("git") is None:
        raise RuntimeError("Git não está instalado; não consigo baixar a documentação.")
    root = Path(data_dir) / "knowledge_sources"
    root.mkdir(parents=True, exist_ok=True)
    for source in SOURCES:
        target = root / source.name
        if not (target / ".git").exists():
            subprocess.run(
                [
                    "git", "clone", "--depth", "1", "--filter=blob:none", "--sparse",
                    source.repository, str(target),
                ],
                check=True,
            )
        elif update:
            subprocess.run(["git", "-C", str(target), "pull", "--ff-only"], check=True)
        subprocess.run(
            ["git", "-C", str(target), "config", "core.longpaths", "true"],
            check=True,
        )
        subprocess.run(
            ["git", "-C", str(target), "sparse-checkout", "set", *source.paths],
            check=True,
        )
        commit = subprocess.run(
            ["git", "-C", str(target), "rev-parse", "--short=12", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        (target / ".james-version").write_text(commit, encoding="utf-8")
    _sync_web_documentation(root, update=update)
    knowledge = KnowledgeBase(data_dir)
    chunks = knowledge.rebuild()
    stats = knowledge.stats()
    stats["chunks"] = chunks
    return stats


class _DocumentationHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style", "svg", "noscript"}:
            self._ignored_depth += 1
        elif not self._ignored_depth and tag in {"br", "h1", "h2", "h3", "li", "p"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "svg", "noscript"} and self._ignored_depth:
            self._ignored_depth -= 1
        elif not self._ignored_depth and tag in {"h1", "h2", "h3", "li", "p"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._ignored_depth:
            self.parts.append(data)

    def text(self) -> str:
        joined = "".join(self.parts)
        joined = re.sub(r"[ \t]+", " ", joined)
        return re.sub(r"\n\s*\n+", "\n\n", joined).strip()


def _sync_web_documentation(root: Path, *, update: bool) -> None:
    for source in WEB_SOURCES:
        target = root / source.name
        target.mkdir(parents=True, exist_ok=True)
        for index, url in enumerate(source.pages, start=1):
            destination = target / f"page-{index}.txt"
            if destination.exists() and not update:
                continue
            request = urllib.request.Request(
                url, headers={"User-Agent": "James-Partner/0.1 documentation indexer"}
            )
            try:
                with urllib.request.urlopen(request, timeout=45) as response:
                    raw = response.read().decode("utf-8", errors="replace")
                parser = _DocumentationHTMLParser()
                parser.feed(raw)
                content = parser.text()
                if len(content) < 500:
                    raise RuntimeError("página sem conteúdo textual suficiente")
                page_title = (
                    url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".html")
                    .replace("-", " ")
                    .replace("_", " ")
                    .title()
                    or "Overview"
                )
                destination.write_text(
                    f"# {source.name.upper()} — {page_title}\n\n"
                    f"Official source: {url}\n\n{content}",
                    encoding="utf-8",
                )
            except Exception as exc:
                print(f"Aviso: não foi possível atualizar {url}: {exc}")
        (target / ".james-version").write_text("official-web-snapshot", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Baixa e indexa documentação do James")
    parser.add_argument("data_dir", type=Path)
    parser.add_argument("--update", action="store_true")
    args = parser.parse_args()
    stats = sync_documentation(args.data_dir, update=args.update)
    print(
        f"Base técnica local pronta: {stats['sources']} fontes, "
        f"{stats['chunks']} trechos indexados."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
