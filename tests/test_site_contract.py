"""Offline contracts for the single-file site. No network, browser or App required."""
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.build_release import version

DOCS = ROOT / 'docs'
SOURCE = (DOCS / 'index.html').read_text(encoding='utf-8')
REPO = 'https://github.com/pay-and-gain/ClawBoard'
SHOTS = {f'images/v4-{name}.png' for name in
         ('main', 'search', 'phrases', 'workbench', 'data', 'import')}
NODE = shutil.which('node')


class Site(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.blocks = {'style': [], 'script': []}
        self.block = None
        self.feed(SOURCE)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag in self.blocks:
            self.block = tag
            self.blocks[tag].append('')

    def handle_data(self, data):
        if self.block:
            self.blocks[self.block][-1] += data

    def handle_endtag(self, tag):
        if tag == self.block:
            self.block = None

    def elements(self, tag):
        return [attrs for name, attrs in self.tags if name == tag]


def luminance(hex_color):
    digits = hex_color.lstrip('#')
    if len(digits) == 3:
        digits = ''.join(c * 2 for c in digits)
    rgb = [int(digits[i:i+2], 16) / 255 for i in (0, 2, 4)]
    linear = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in rgb]
    return sum(v*w for v, w in zip(linear, (.2126, .7152, .0722)))


class SiteContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = Site()
        cls.css = '\n'.join(cls.page.blocks['style'])
        cls.js = '\n'.join(cls.page.blocks['script'])
        cls.links = {a.get('href') for a in cls.page.elements('a')}

    def test_self_contained_assets(self):
        for tag, attrs in self.page.tags:
            if tag == 'script':
                self.assertNotIn('src', attrs)
            if tag == 'link':
                self.assertNotIn('stylesheet', attrs.get('rel', '').lower().split())
            if tag != 'a':
                for key in ('href', 'src', 'srcset', 'poster', 'xlink:href'):
                    self.assertNotRegex(attrs.get(key, ''), r'(?i)(?:https?:)?//')
        self.assertNotRegex(SOURCE, r"""(?i)@import\b|url\(\s*['"]?\s*(?:https?:)?//""")

    def test_screenshots_and_no_script_fallback(self):
        images = [img for img in self.page.elements('img') if img.get('id') != 'full']
        self.assertEqual({img['src'] for img in images}, SHOTS)
        self.assertTrue(SHOTS <= self.links)
        for img in images:
            self.assertTrue(img['alt'].strip() and img['data-alt-en'].strip())
            self.assertGreater(int(img['width']), 0)
            self.assertGreater(int(img['height']), 0)
            src = re.escape(img['src'])
            self.assertRegex(SOURCE, rf'<a href="{src}">\s*<img src="{src}"')
        paths = {v for _, attrs in self.page.tags for v in attrs.values()
                 if v and v.startswith('images/')}
        paths.update(re.findall(r"""(?:["'(])((?:images/)[^"'()\s?#]+)""", SOURCE))
        for path in paths:
            file = (DOCS / path).resolve()
            self.assertTrue(file.is_relative_to(DOCS / 'images') and file.is_file(), path)
        self.assertRegex(self.css, r'\.js-only[^{]*\{display:none')
        self.assertNotRegex(self.css, r'\.switches\s*(?:,[^{}]*)?\{[^{}]*display:\s*flex')
        self.assertIn('.js .js-only', self.css)

    def test_bilingual_content_and_accessible_names(self):
        # Parse the literal object without evaluating JavaScript, even without Node.
        literal = self.js.split('const copy = ', 1)[1]
        copy, _ = json.JSONDecoder().raw_decode(literal)
        self.assertEqual(set(copy), {'zh', 'en'})
        used = {attrs[key] for _, attrs in self.page.tags
                for key in ('data-i18n', 'data-label') if key in attrs}
        self.assertTrue({'viewer', 'close', 'original', 'prev', 'next', 'preview', 'langSwitch',
                         'heroCaption', 'theme', 'nav', 'prefs', 'scroll'} <= used)
        for tag, attrs in self.page.tags:
            if 'aria-label' in attrs and attrs['aria-label'] != 'ClawBoard':
                self.assertEqual(attrs['aria-label'], copy['zh'][attrs['data-label']], tag)
        for lang, words in copy.items():
            self.assertEqual(set(words), used, lang)
            for key, value in words.items():
                self.assertTrue(isinstance(value, str) and value.strip(), (lang, key))

    def test_release_docs_and_privacy(self):
        current = version()
        tag = f'v{current}'
        self.assertIn(f'Windows <b>{tag}</b>', SOURCE)
        assets = {f'ClawBoard-{current}-{suffix}' for suffix in
                  ('portable.zip', 'setup.exe', 'windows.zip')}
        assets.add('SHA256SUMS.txt')
        downloads = f'{REPO}/releases/download/'
        self.assertEqual({url for url in self.links if url and url.startswith(downloads)},
                         {f'{downloads}{tag}/{file}' for file in assets})
        for path in ('docs/getting-started.md', 'docs/WINDOWS_VALIDATION.md',
                     'CHANGELOG.md', 'docs/maintenance/HANDOFF.md'):
            self.assertIn(f'{REPO}/blob/{tag}/{path}', self.links)
        self.assertIn(f"'{REPO}/blob/{tag}/docs/getting-started'", self.js)
        self.assertEqual(set(re.findall(re.escape(REPO) + r'/blob/([^/]+)/', SOURCE)), {tag})
        self.assertIn(REPO, self.links)
        self.assertIn("english ? '.en' : ''", self.js)
        self.assertIn({'name': 'referrer', 'content': 'no-referrer'}, self.page.elements('meta'))
        for item in ('language', 'theme'):
            for op in ('getItem', 'setItem'):
                self.assertIn(f"localStorage.{op}('clawboard-site-{item}'", self.js)

    def test_original_brand_and_icon_references(self):
        brand = re.search(r'<a class="brand"[^>]*>\s*(<svg .*?</svg>)', SOURCE, re.S)
        self.assertIsNotNone(brand)
        self.assertEqual(hashlib.sha256(brand[1].encode()).hexdigest(),
                         '07ab7b75b059b33b8519e96f906c6af7ab546f5a8388d84a4973e31b60645812')
        symbols = self.page.elements('symbol')
        targets = {'#' + s['id'] for s in symbols}
        self.assertEqual(len(targets), len(symbols))
        self.assertTrue(all(s['viewbox'] == '0 0 24 24' for s in symbols))
        refs = {u['href'] for u in self.page.elements('use')}
        self.assertEqual(refs, targets)
        self.assertTrue({'#i-' + name for name in (
            'download', 'book', 'install', 'package', 'shield', 'copy', 'history', 'paste',
            'search', 'bookmark', 'export', 'backup', 'merge', 'trash', 'check', 'user',
            'laptop', 'sun', 'moon', 'down', 'zoom')} <= refs)
        for svg in self.page.elements('svg'):
            if svg.get('class') == 'icon':
                for key, value in {'stroke': 'currentColor', 'stroke-width': '1.8',
                                   'stroke-linecap': 'round', 'stroke-linejoin': 'round',
                                   'fill': 'none', 'aria-hidden': 'true'}.items():
                    self.assertEqual(svg[key], value)

    def test_light_dark_contrast(self):
        palettes = {}
        for selector, block in re.findall(r'(:root[^{]*)\{([^}]+)\}', self.css):
            palettes[selector.strip()] = dict(re.findall(r'--([\w-]+):\s*(#[a-fA-F0-9]+)', block))
        light, dark = palettes[':root'], palettes[':root[data-theme=dark]']
        self.assertEqual(palettes[':root:not([data-theme=light])'], dark)
        for colors, bg, acc in [(light, '#fafbf8', '#235b50'), (dark, '#202822', '#b2d6bc')]:
            self.assertEqual((colors['bg'], colors['acc']), (bg, acc))
            pairs = [(fg, surface) for fg in ('fg', 'muted', 'acc')
                     for surface in ('bg', 'panel', 'card')] + [('on-acc', 'acc')]
            for fg, surface in pairs:
                low, high = sorted(luminance(colors[k]) for k in (fg, surface))
                self.assertGreaterEqual((high+.05)/(low+.05), 4.5, (bg, fg, surface))

    def test_modal_and_navigation(self):
        dialog, = self.page.elements('dialog')
        self.assertEqual(dialog['aria-modal'], 'true')
        self.assertEqual(dialog['data-label'], 'viewer')
        self.assertEqual(dialog['aria-describedby'], 'caption')
        inside = SOURCE.split('<dialog ', 1)[1].split('</dialog>', 1)[0]
        for key in ('caption', 'full', 'count', 'close', 'prev', 'next', 'original', 'translate'):
            self.assertIn(f'id="{key}"', inside)
        self.assertIn('aria-live="polite"', inside)
        original, = [a for a in self.page.elements('a') if a.get('id') == 'original']
        self.assertEqual(original['target'], '_blank')
        self.assertIn('noopener', original['rel'].split())
        for marker in ('dialog.showModal()', 'ArrowLeft', 'ArrowRight', 'dialog.close()',
                       'opener?.focus(', "byId('close').focus()", 'if (dialog.open) showShot(index)'):
            self.assertIn(marker, self.js)

    def test_focus_and_motion(self):
        self.assertIn(':focus-visible', self.css)
        self.assertRegex(self.css, r'prefers-reduced-motion:\s*reduce')
        self.assertRegex(self.css, r'\.section\s*\{[^}]*opacity:\s*1')
        self.assertIn('prefers-reduced-motion: reduce', self.js)
        self.assertIn('IntersectionObserver', self.js)
        self.assertIn('rotate(180deg)', self.css)

    @unittest.skipUnless(NODE, 'Node.js unavailable for inline script syntax check')
    def test_inline_javascript_syntax(self):
        self.assertTrue(self.page.blocks['script'])
        for script in self.page.blocks['script']:
            result = subprocess.run([NODE, '--check', '-'], input=script, encoding='utf-8',
                                    capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
