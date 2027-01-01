"""Tiny dependency-free HTML tree helpers for hoster scrapers."""

from __future__ import annotations

from collections.abc import Iterator
from html.parser import HTMLParser

_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


class HtmlNode:
    __slots__ = ("attrs", "children", "parent", "tag")

    def __init__(
        self,
        tag: str,
        attrs: dict[str, str | None],
        parent: HtmlNode | None,
    ) -> None:
        self.tag = tag.lower()
        self.attrs: dict[str, str] = {
            str(key).lower(): ("" if value is None else str(value))
            for key, value in attrs.items()
        }
        self.children: list[HtmlNode | str] = []
        self.parent = parent

    def get(self, name: str, default: str = "") -> str:
        return self.attrs.get(name.lower(), default)

    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def has_class(self, name: str) -> bool:
        return name in self.classes()

    def iter_descendants(self) -> Iterator[HtmlNode]:
        for child in self.children:
            if isinstance(child, HtmlNode):
                yield child
                yield from child.iter_descendants()

    def find_all(
        self,
        tag: str | None = None,
        *,
        class_: str | None = None,
        id_: str | None = None,
        attrs: dict[str, str] | None = None,
    ) -> list[HtmlNode]:
        matches: list[HtmlNode] = []
        for node in self.iter_descendants():
            if tag is not None and node.tag != tag.lower():
                continue
            if class_ is not None and not node.has_class(class_):
                continue
            if id_ is not None and node.attrs.get("id") != id_:
                continue
            if attrs and any(
                node.attrs.get(key.lower()) != value for key, value in attrs.items()
            ):
                continue
            matches.append(node)
        return matches

    def find(
        self,
        tag: str | None = None,
        *,
        class_: str | None = None,
        id_: str | None = None,
        attrs: dict[str, str] | None = None,
    ) -> HtmlNode | None:
        for node in self.iter_descendants():
            if tag is not None and node.tag != tag.lower():
                continue
            if class_ is not None and not node.has_class(class_):
                continue
            if id_ is not None and node.attrs.get("id") != id_:
                continue
            if attrs and any(
                node.attrs.get(key.lower()) != value for key, value in attrs.items()
            ):
                continue
            return node
        return None

    def text_content(self) -> str:
        parts: list[str] = []

        def _walk(node: HtmlNode) -> None:
            for child in node.children:
                if isinstance(child, str):
                    parts.append(child)
                else:
                    _walk(child)

        _walk(self)
        return "".join(parts)


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = HtmlNode("#document", {}, None)
        self.stack: list[HtmlNode] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = HtmlNode(tag, dict(attrs), self.stack[-1])
        self.stack[-1].children.append(node)
        if tag.lower() not in _VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = HtmlNode(tag, dict(attrs), self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == lowered:
                del self.stack[index:]
                break

    def handle_data(self, data: str) -> None:
        if data:
            self.stack[-1].children.append(data)


def parse_html(html: str) -> HtmlNode:
    builder = _TreeBuilder()
    builder.feed(html)
    builder.close()
    return builder.root
