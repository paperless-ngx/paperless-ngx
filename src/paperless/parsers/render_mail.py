"""Standalone WeasyPrint child. Resolve only the supplied inline images."""

import json
from pathlib import Path
from urllib.parse import unquote

import weasyprint  # type: ignore[import-untyped]
from weasyprint import urls


class EmbeddedImages(urls.URLFetcher):
    def __init__(self, images: dict[str, tuple[str, str]]) -> None:
        super().__init__()
        self.images = images

    def fetch(
        self,
        url: str,
        headers: dict[str, str] | None = None,
    ) -> urls.URLFetcherResponse:
        if unquote(url) not in self.images:
            raise ValueError("External resources are disabled")
        filename, mime = self.images[unquote(url)]
        return urls.URLFetcherResponse(
            url,
            Path(filename).read_bytes(),
            {"Content-Type": mime},
        )


if __name__ == "__main__":
    parts, images, level = json.loads(Path("mail.json").read_text())
    style = weasyprint.CSS(
        string="@page {size:A4; margin:12mm} body {font:11pt sans-serif; overflow-wrap:anywhere} img {max-width:100%;height:auto}",
    )
    summary = weasyprint.CSS(
        string="""
        .grid {background:#edf2f7;padding:1em;margin-bottom:1em}
        .col-start-1 {font-weight:bold;color:#405060;margin-top:.4em}
        .col-start-9 {text-align:right}
        .font-bold {font-weight:bold}
    """,
    )
    docs = [
        weasyprint.HTML(
            string=Path(part).read_text(encoding="utf-8"),
            url_fetcher=EmbeddedImages(images),
        ).render(
            stylesheets=[style, summary] if part == "email_as_html.html" else [style],
        )
        for part in parts
    ]
    combined = docs[0].copy([page for doc in docs for page in doc.pages])
    combined.write_pdf("mail.pdf", pdf_variant=f"pdf/a-{level}b" if level else None)
