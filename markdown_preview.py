"""CommonMark/GFM preview and portable local images, shared by both editors."""
from functools import lru_cache
from hashlib import blake2s
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
import re
from urllib.parse import quote, unquote, urlsplit

MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp'}
IMAGE_FORMATS = {'PNG', 'JPEG', 'GIF', 'BMP', 'WEBP'}
STYLED_SPAN = re.compile(
    r'<span style="(?:color:#[0-9a-fA-F]{6}|font-family:DejaVu (?:Sans(?: Mono)?|Serif))">|</span>'
)


def _styled_span(state, silent):
    # A narrow, inert extension for the color/font metadata used by older notes.
    match = STYLED_SPAN.match(state.src, state.pos, state.posMax)
    if not match:
        return False
    if not silent:
        token = state.push('html_inline', '', 0)
        token.content = match.group()
    state.pos = match.end()
    return True


@lru_cache(maxsize=2)
def _parser(html=False):
    from markdown_it import MarkdownIt
    from mdit_py_plugins.footnote import footnote_plugin
    from mdit_py_plugins.tasklists import tasklists_plugin

    parser = MarkdownIt('gfm-like', {'html': html}).use(tasklists_plugin).use(footnote_plugin)
    parser.inline.ruler.before('html_inline', 'ocean_styled_span', _styled_span)
    return parser


def render_markdown(source, *, plain_checkboxes=False):
    """Treat raw HTML as text, except for strictly validated legacy style spans."""
    rendered = _parser().render(source)
    if plain_checkboxes:
        # Qt's rich text engine does not display HTML form inputs.
        rendered = re.sub(r'<input class="task-list-item-checkbox"[^>]*>',
                          lambda match: '☑' if 'checked="checked"' in match.group() else '☐',
                          rendered)
    return rendered


# Match the relative forms written by the old editor and CommonMark references.
_LEGACY_ASSET_PREFIX = re.compile(
    r'''(\]\(<?|src=["']|^ {0,3}\[[^\]\n]+\]:\s*<?)assets/''', re.M
)


def rebase_legacy_assets(source, iid):
    """Rewrite live Markdown destinations, not identical text in examples."""
    if not _LEGACY_ASSET_PREFIX.search(source):
        return source

    # Markdown tokens don't expose destination offsets. Temporarily mark each
    # candidate; the parser tells us which marks are actually destinations.
    prefix = 'ocean-migration-marker-'
    while prefix in source:
        prefix += 'x'
    number = 0

    def mark(match):
        nonlocal number
        number += 1
        return f'{match[1]}{prefix}{number}/'

    env = {}
    # Parse HTML for migration only so genuine hand-authored image tags
    # retain their paths in external Markdown readers. Nothing is rendered.
    tokens = _parser(html=True).parse(_LEGACY_ASSET_PREFIX.sub(mark, source), env)
    used = set()
    marker = re.compile(r'^' + re.escape(prefix) + r'([0-9]+)/')

    def remember(url):
        if url and (match := marker.match(url)):
            used.add(int(match[1]))

    class LocalSources(HTMLParser):
        def handle_starttag(self, tag, attrs):
            remember(dict(attrs).get('src'))

    for reference in env.get('references', {}).values():
        remember(reference.get('href'))
    pending = list(tokens)
    while pending:
        token = pending.pop()
        if token.type == 'image':
            remember(token.attrGet('src'))
        elif token.type == 'link_open':
            remember(token.attrGet('href'))
        elif token.type in {'html_block', 'html_inline'}:
            parser = LocalSources()
            parser.feed(token.content)
            parser.close()
        pending.extend(token.children or ())

    number = 0

    def replace(match):
        nonlocal number
        number += 1
        return f'{match[1]}.assets/{iid}/' if number in used else match[0]

    return _LEGACY_ASSET_PREFIX.sub(replace, source)


def resolve_image(note_dir, url, *, legacy_root=None):
    """Permit only images inside the archipelago, or backwards-compatible attachments."""
    try:
        parts = urlsplit(url)
        path = unquote(parts.path)
        if (parts.scheme or parts.netloc or path.startswith(('/', '\\'))
                or '\\' in path or '\x00' in path):
            return None
        note_dir = Path(note_dir).resolve()
        target = (note_dir / path).resolve()
        allowed = target.is_relative_to(note_dir)
        if not allowed and legacy_root is not None:
            allowed = target.is_relative_to(Path(legacy_root).resolve())
        if allowed and target.suffix.lower() in IMAGE_EXTENSIONS and target.is_file():
            return target
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def verified_image(path):
    """Read and validate a bounded raster. Return the original bytes and size."""
    from PIL import Image, UnidentifiedImageError

    with Path(path).open('rb') as file:
        payload = file.read(MAX_IMAGE_BYTES + 1)
    if len(payload) > MAX_IMAGE_BYTES:
        raise ValueError('Изображение больше 25 МБ.')
    try:
        with Image.open(BytesIO(payload)) as image:
            if image.format not in IMAGE_FORMATS or image.width * image.height > MAX_IMAGE_PIXELS:
                raise ValueError('Формат изображения не поддерживается или размер слишком большой.')
            size = image.size
            image.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError('Не удалось прочитать изображение.') from exc
    return payload, size


def save_image(store, iid, path):
    """Copy an image into the archipelago’s attachment store and return a portable Markdown URL."""
    source = Path(path)
    suffix = source.suffix.lower()
    if suffix not in IMAGE_EXTENSIONS:
        raise ValueError('Формат изображения не поддерживается.')
    payload, _ = verified_image(source)
    assets = store.attachment_directory(iid)
    assets.mkdir(exist_ok=True, parents=True)
    if assets.is_symlink():
        raise ValueError('Папка вложений не должна быть символической ссылкой.')
    name = blake2s(payload, digest_size=16).hexdigest() + suffix
    try:
        with (assets / name).open('xb') as file:
            file.write(payload)
    except FileExistsError:
        existing = assets / name
        if existing.is_symlink() or existing.stat().st_size != len(payload) or existing.read_bytes() != payload:
            raise ValueError('Не удалось безопасно сохранить вложение.')
    return f'.assets/{iid}/{quote(name)}'


def markdown_link(label, url, *, image=False):
    label = re.sub(r'([\\\[\]])', r'\\\1', label.replace('\n', ' '))
    url = quote(url.strip(), safe=":/?&=~#%+@!$'*,;[]_-")
    return ('!' if image else '') + f'[{label}]({url})'


def prefix_lines(source, marker):
    """Prefix each selected line, preserving leading indentation."""
    return '\n'.join(re.sub(r'^([ \t]*)', lambda m: m[1] + marker(i), line, count=1)
                     for i, line in enumerate(source.split('\n'), 1))


def fenced_code(source):
    length = max((len(run) for run in re.findall(r'`+', source)), default=0) + 1
    fence = '`' * max(3, length)
    return f'{fence}\n{source}\n{fence}'
