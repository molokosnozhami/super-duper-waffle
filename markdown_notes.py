"""Markdown file metadata and safe rendering helpers."""
import json
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

FONTS = {'Sans': 'DejaVu Sans', 'Serif': 'DejaVu Serif', 'Mono': 'DejaVu Sans Mono'}
FIELD = re.compile(r'[A-Za-z_][\w-]*', re.ASCII)
INLINE = re.compile(
    r'<span style="(?P<key>color|font-family):(?P<value>[^"<>]+)">'
    r'|`(?P<code>[^`\n]+)`|\*\*(?P<bold>[^*\n]+)\*\*|\*(?P<italic>[^*\n]+)\*', re.S
)
SPAN_TOKEN = re.compile(r'<span style="(?:color|font-family):[^"<>]+">|</span>')
HEADING = re.compile(r'^(#{1,6}) +(.*)$')
TASK = re.compile(r'^(\s*)[-*+] \[([ xX])\] +(.*)$')
BULLET = re.compile(r'^(\s*)[-*+] +(.*)$')
QUOTE = re.compile(r'^\s*> ?(.*)$')
RULE = re.compile(r'^\s*(?:-{3,}|\*{3,}|_{3,})\s*$')
_ALLOWED_TAGS = {'a', 'abbr', 'b', 'blockquote', 'br', 'code', 'del', 'div',
                 'em', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'hr', 'i', 'img',
                 'li', 'ol', 'p', 'pre', 's', 'span', 'strong', 'sub', 'sup',
                 'table', 'tbody', 'td', 'th', 'thead', 'tr', 'u', 'ul'}
_ALLOWED_ATTRS = {'a': {'href', 'title'}, 'img': {'src', 'alt', 'title', 'width', 'height'},
                  'td': {'align'}, 'th': {'align'}, 'ol': {'start'},
                  'li': {'class'}, 'span': {'style'}, 'code': {'class'},
                  'pre': {'class'}}
_ALLOWED_STYLES = {'color', 'font-family', 'font-size', 'font-weight', 'font-style',
                   'text-decoration', 'text-align', 'background-color', 'white-space'}


def _safe_url(value, *, image=False):
    value = value.strip()
    parsed = urlsplit(value)
    if parsed.scheme.lower() in {'http', 'https', 'mailto'}:
        return value
    if not parsed.scheme and not value.startswith('//'):
        return value
    if image and parsed.scheme.lower() == 'data' and value.lower().startswith('data:image/'):
        return value
    return ''


class _Sanitizer(HTMLParser):
    """Keep common Markdown HTML while dropping executable content and URLs."""
    VOID = {'br', 'hr', 'img'}

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts = []
        self.drop_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in {'script', 'style', 'iframe', 'object', 'embed', 'svg', 'math'}:
            self.drop_depth += 1
            return
        if self.drop_depth or tag not in _ALLOWED_TAGS:
            return
        clean = []
        for key, value in attrs:
            key = key.lower()
            if key.startswith('on') or key not in _ALLOWED_ATTRS.get(tag, set()) or value is None:
                continue
            if key in {'href', 'src'}:
                value = _safe_url(value, image=(tag == 'img' and key == 'src'))
                if not value:
                    continue
            elif key == 'style':
                styles = []
                for declaration in value.split(';'):
                    name, colon, item = declaration.partition(':')
                    name, item = name.strip().lower(), item.strip()
                    if (colon and name in _ALLOWED_STYLES and not re.search(r'url\s*\(|expression|[<>]', item, re.I)
                            and len(item) < 120):
                        styles.append(f'{name}:{item}')
                if not styles:
                    continue
                value = ';'.join(styles)
            elif key == 'class':
                value = ' '.join(re.findall(r'[\w-]{1,40}', value)[:8])
                if not value:
                    continue
            else:
                value = value[:256]
            clean.append(f' {key}="{value.replace("&", "&amp;").replace(chr(34), "&quot;")}"')
        self.parts.append(f'<{tag}{"".join(clean)}>')

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in {'script', 'style', 'iframe', 'object', 'embed', 'svg', 'math'}:
            self.drop_depth = max(0, self.drop_depth - 1)
            return
        if not self.drop_depth and tag in _ALLOWED_TAGS and tag not in self.VOID:
            self.parts.append(f'</{tag}>')

    def handle_data(self, data):
        if not self.drop_depth:
            self.parts.append(data.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))

    def handle_entityref(self, name):
        if not self.drop_depth:
            self.parts.append(f'&{name};')

    def handle_charref(self, name):
        if not self.drop_depth:
            self.parts.append(f'&#{name};')

    def result(self):
        return ''.join(self.parts)


def render_markdown(source):
    """Render GitHub-style Markdown using Qt and sanitize generated HTML.

    Qt is the existing GUI dependency and supports tables, tasks, fenced code,
    strikethrough, links and embedded Markdown HTML. Raw HTML is parsed as markup,
    but unsafe elements, attributes, and URL schemes are removed before display.
    """
    from PyQt6.QtGui import QTextDocument
    document = QTextDocument()
    document.setMarkdown(source, QTextDocument.MarkdownFeature.MarkdownDialectGitHub)
    sanitizer = _Sanitizer()
    sanitizer.feed(document.toHtml())
    sanitizer.close()
    return sanitizer.result()


def markdown_completion(prefix):
    """Return common Markdown starters for a lightweight completion menu."""
    if prefix.startswith('#'):
        return [f'{"#" * n} Заголовок {n}' for n in range(1, 7)]
    if prefix.startswith('>'):
        return ['> Цитата']
    if prefix.startswith('-'):
        return ['- Пункт списка', '- [ ] Задача']
    if prefix.startswith('`'):
        return ['```python\nкод\n```']
    if prefix.startswith('|'):
        return ['| Столбец 1 | Столбец 2 |\n| --- | --- |\n| Значение | Значение |']
    return []


def preview_line(line):
    """Classify one Markdown line for the lightweight, inert preview.

    The returned ``kind`` is one of ``heading``, ``task``, ``bullet``,
    ``quote``, ``rule`` or ``plain``.  The preview never executes raw HTML.
    """
    body = line.rstrip('\n')
    match = HEADING.match(body)
    if match:
        return {'kind': 'heading', 'level': len(match[1]), 'text': match[2], 'indent': 0}
    match = TASK.match(body)
    if match:
        return {'kind': 'task', 'done': match[2].lower() == 'x', 'text': match[3],
                'indent': len(match[1].expandtabs(2))}
    match = BULLET.match(body)
    if match:
        return {'kind': 'bullet', 'text': match[2],
                'indent': len(match[1].expandtabs(2))}
    match = QUOTE.match(body)
    if match:
        return {'kind': 'quote', 'text': match[1], 'indent': 0}
    if RULE.match(body):
        return {'kind': 'rule', 'text': '', 'indent': 0}
    return {'kind': 'plain', 'text': body, 'indent': 0}


def encode(note):
    fields = ''.join(f'{key}: {json.dumps(value, ensure_ascii=False)}\n'
                     for key, value in note.items() if key not in ('id', 'content'))
    return f'---\n{fields}---\n{note["content"]}'


def decode(text):
    if not text.startswith('---\n'):
        raise ValueError('missing note metadata')
    header, separator, content = text[4:].partition('\n---\n')
    if not separator:
        raise ValueError('unterminated note metadata')
    note = {}
    for line in header.splitlines():
        key, colon, value = line.partition(': ')
        if not colon or not FIELD.fullmatch(key) or key in ('id', 'content') or key in note:
            raise ValueError(f'invalid metadata field: {key}')
        note[key] = json.loads(value)
    return {**note, 'content': content}


def inline(text, styles=()):
    """Yield text and Tk tag descriptors; unrecognized HTML stays literal."""
    if len(styles) >= 24:
        yield text, styles
        return
    pos = 0
    while match := INLINE.search(text, pos):
        yield text[pos:match.start()], styles
        pos = match.end()
        if match['key'] is not None:
            key, value = match['key'], match['value']
            level = 1
            for token in SPAN_TOKEN.finditer(text, pos):
                level += -1 if token[0] == '</span>' else 1
                if level == 0:
                    break
            if level == 0 and ((key == 'color' and re.fullmatch(r'#[0-9a-fA-F]{6}', value))
                               or (key == 'font-family' and value in FONTS.values())):
                yield from inline(text[pos:token.start()], styles + (f'{key}:{value}',))
                pos = token.end()
            else:
                yield match[0], styles
        elif match['code'] is not None:
            yield match['code'], styles + ('code',)
        else:
            kind = 'bold' if match['bold'] is not None else 'italic'
            yield from inline(match[kind], styles + (kind,))
    yield text[pos:], styles
