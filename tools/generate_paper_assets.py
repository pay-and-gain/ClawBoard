"""开发工具，不参与产品运行：用 Pillow 生成原创纸感爪印 PNG/ICO 与离线动作蒙版。

应用标志和托盘轮廓分别对应docs/plans/v3-upgrade中的两枚原创SVG母版。
Pillow仅用于开发期抗锯齿与栅格化；产品只读取生成资源，不依赖Pillow。
"""
import argparse
from io import BytesIO
import json
import math
from pathlib import Path
import struct

from PIL import Image, ImageDraw

STROKE = 2.0
ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'packaging/ui-assets'
SIZES = (8, 10, 12, 14, 16, 18, 20, 22, 24, 28, 30, 32, 36, 40, 48, 64, 96, 128, 256)
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
NAMES = ('add', 'delete', 'split', 'clear', 'transform', 'settings', 'more', 'pin',
         'collapse', 'close', 'workbench', 'filter', 'text', 'link', 'image',
         'file', 'code', 'search', 'copy', 'edit', 'folder', 'check', 'back',
         'next', 'restore', 'clock')


def bezier(start, *curves):
    points = [start]
    for one, two, end in curves:
        for i in range(1, 25):
            t, a = i / 24, 1 - i / 24
            points.append(tuple(a ** 3 * start[k] + 3 * a * a * t * one[k]
                                + 3 * a * t * t * two[k] + t ** 3 * end[k] for k in (0, 1)))
        start = end
    return points


class Painter:
    def __init__(self, units, color=(0, 0, 0, 255), pixels=384):
        self.scale = pixels / units
        self.image = Image.new('RGBA', (pixels, pixels))
        self.draw = ImageDraw.Draw(self.image)
        self.color = color

    def coords(self, points):
        return [(x * self.scale, y * self.scale) for x, y in points]

    def path(self, points, color=None, width=1.8, closed=False, fill=False):
        points = self.coords(points)
        color = color or self.color
        if fill:
            self.draw.polygon(points, fill=color)
            return
        if closed:
            points += points[:1]
        self.draw.line(points, fill=color, width=max(1, round(width * self.scale)), joint='curve')
        radius = width * self.scale / 2
        for x, y in points:
            self.draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=color)

    def ellipse(self, box, color=None, width=None):
        box = tuple(v * self.scale for v in box)
        if width:
            self.draw.ellipse(box, outline=color or self.color, width=round(width * self.scale))
        else:
            self.draw.ellipse(box, fill=color or self.color)

    def rect(self, box, radius=0, color=None, width=None):
        box = tuple(v * self.scale for v in box)
        self.draw.rounded_rectangle(box, radius=radius*self.scale,
                                    fill=None if width else color or self.color,
                                    outline=color or self.color if width else None,
                                    width=round((width or 1)*self.scale))

    # Action geometry describes stroke centers. The original brand primitives
    # above use Pillow's inset outlines and keep their own rasterization.
    def stroke(self, *points, closed=False):
        self.path(points, width=STROKE, closed=closed)

    def curve(self, start, *segments):
        self.stroke(*bezier(start, *segments))

    def arc(self, cx, cy, radius, start, end):
        steps = max(1, math.ceil(abs(end - start) / 4))
        angles = (math.radians(start + (end-start)*i/steps) for i in range(steps+1))
        self.stroke(*[(cx + radius*math.cos(a), cy + radius*math.sin(a)) for a in angles])

    def frame(self, left, top, right, bottom, radius=2):
        half = STROKE / 2
        self.rect((left-half, top-half, right+half, bottom+half),
                  radius+half, width=STROKE)


def logo():
    p = Painter(256, pixels=1024)
    green, paper, fold = '#235b50', '#f8f5ea', '#bad7c6'
    p.rect((12, 12, 244, 244), 58, green)
    body = [(70, 57), (158, 57), (192, 91), (192, 191)]
    body += bezier((192, 191), ((192, 198), (186, 204), (179, 204)))[1:]
    body += [(70, 204)] + bezier((70, 204), ((63, 204), (57, 198), (57, 191)))[1:]
    body += [(57, 70)] + bezier((57, 70), ((57, 63), (63, 57), (70, 57)))[1:]
    p.path(body, paper, fill=True)
    p.path([(158, 57), (158, 81)] + bezier((158, 81), ((158, 87), (162, 91), (168, 91)))[1:]
           + [(192, 91)], fold, fill=True)
    for cx, cy, angle in ((103, 122, -28), (127, 112, 0), (151, 122, 28)):
        a = math.radians(angle)
        points = [(cx + 10*math.cos(t)*math.cos(a)-13*math.sin(t)*math.sin(a),
                   cy + 10*math.cos(t)*math.sin(a)+13*math.sin(t)*math.cos(a))
                  for t in (i*math.tau/100 for i in range(100))]
        p.path(points, green, fill=True)
    foot = bezier((104, 150), ((108, 132), (117, 126), (127, 126)),
                  ((137, 126), (146, 132), (150, 150)),
                  ((154, 165), (143, 172), (127, 167)),
                  ((111, 172), (100, 165), (104, 150)))
    p.path(foot, green, fill=True)
    return p.image


def tray(dark=False, paused=False):
    color = '#e6eee6' if dark else '#23352c'
    p = Painter(16, color, pixels=256)
    p.rect((3.5, 2.5, 12.5, 14.5), 1, width=1.4)
    p.rect((5.5, 1, 10.5, 4), 1.2)
    for x, y in ((5.5, 7), (8, 6), (10.5, 7)):
        p.ellipse((x-1, y-1, x+1, y+1))
    foot = bezier((5.7, 10.2), ((6.1, 8.8), (7, 8), (8, 8)),
                  ((9, 8), (9.9, 8.8), (10.3, 10.2)),
                  ((10.8, 11.6), (9.7, 12.2), (8, 11.7)),
                  ((6.3, 12.2), (5.2, 11.6), (5.7, 10.2)))
    p.path(foot, fill=True)
    if paused:
        # A visible pause mark survives monochrome/high contrast, unlike a tint.
        p.ellipse((9, 9, 16, 16), '#fafbf8' if not dark else '#202822')
        p.rect((10.7, 10.4, 12, 14.4), .4)
        p.rect((13.1, 10.4, 14.4, 14.4), .4)
    return p.image


def action(name):
    p = Painter(24, pixels=384)
    line = p.stroke
    if name == 'add':
        line((12, 4), (12, 20))
        line((4, 12), (20, 12))
    elif name == 'delete':
        line((3, 6), (21, 6))
        line((9, 6), (9, 3), (15, 3), (15, 6))
        line((5, 6), (6, 19))
        p.curve((6, 19), ((6.1, 20.2), (6.8, 21), (8, 21)))
        line((8, 21), (16, 21))
        p.curve((16, 21), ((17.2, 21), (17.9, 20.2), (18, 19)))
        line((18, 19), (19, 6))
        for x in (10, 14):
            line((x, 10), (x, 17))
    elif name == 'split':
        line((12, 21), (12, 16))
        for side in (-1, 1):
            x = 12 + 8*side
            p.curve((12, 16), ((12, 12), (x-4*side, 9), (x, 5)))
            line((x-6*side, 5), (x, 5), (x, 11))
    elif name == 'clear':
        # An eraser distinguishes clearing the list from closing the panel.
        line((7, 21), (3, 17))
        p.arc(4.5, 15.5, math.sqrt(4.5), 135, 225)
        line((3, 14), (13, 4))
        p.arc(14.5, 5.5, math.sqrt(4.5), 225, 315)
        line((16, 4), (21, 9))
        p.arc(19.5, 10.5, math.sqrt(4.5), -45, 45)
        line((21, 12), (12, 21))
        line((7, 21), (21, 21))
        line((7, 10), (15, 18))
    elif name == 'transform':
        line((3, 7), (21, 7))
        line((17, 3), (21, 7), (17, 11))
        line((21, 17), (3, 17))
        line((7, 13), (3, 17), (7, 21))
    elif name == 'settings':
        # Repeat a rounded tooth and its recessed shoulder every 60 degrees.
        tooth = bezier((10, 0), ((10, 3.6), (8.4, 1.4), (6.3, 3.64)),
                       ((5.4, 6.6), (8.1, 6.86), (5, 5*math.sqrt(3))))
        for i in range(6):
            a = math.radians(30 + i*60)
            c, s = math.cos(a), math.sin(a)
            line(*[(12+x*c-y*s, 12+x*s+y*c) for x, y in tooth])
        p.arc(12, 12, 3, 0, 360)
    elif name == 'more':
        for x in (5, 12, 19):
            p.ellipse((x-1.75, 10.25, x+1.75, 13.75))
    elif name == 'pin':
        line((7, 3), (17, 3))
        line((8, 3), (9, 10), (5, 14), (5, 15), (19, 15), (19, 14), (15, 10), (16, 3))
        line((12, 15), (12, 22))
    elif name == 'collapse':
        line((4, 12), (20, 12))
    elif name == 'close':
        line((5, 5), (19, 19))
        line((5, 19), (19, 5))
    elif name == 'workbench':
        p.frame(3, 3, 21, 21)
        line((10, 3), (10, 21))
        line((10, 12), (21, 12))
    elif name == 'filter':
        line((3, 4), (21, 4), (21, 6), (14, 13), (14, 19),
             (10, 21), (10, 13), (3, 6), closed=True)
    elif name in ('text', 'file'):
        line((6, 3), (14, 3), (20, 9), (20, 19))
        p.arc(18, 19, 2, 0, 90)
        line((18, 21), (6, 21))
        p.arc(6, 19, 2, 90, 180)
        line((4, 19), (4, 5))
        p.arc(6, 5, 2, 180, 270)
        line((14, 3), (14, 7))
        p.arc(16, 7, 2, 90, 180)
        line((16, 9), (20, 9))
        if name == 'text':
            line((8, 13), (16, 13))
            line((8, 17), (13, 17))
    elif name == 'link':
        radius = 3.5 * math.sqrt(2)
        p.arc(16.5, 7.5, radius, 225, 405)
        line((10, 7), (13, 4))
        line((17, 14), (20, 11))
        p.arc(7.5, 16.5, radius, 45, 225)
        line((4, 13), (7, 10))
        line((11, 20), (14, 17))
        line((8, 16), (16, 8))
    elif name == 'image':
        p.frame(3, 3, 21, 21)
        p.ellipse((6.5, 6.5, 10.5, 10.5))
        line((5, 21), (15, 11))
        p.curve((15, 11), ((16, 10), (17, 10), (18, 11)))
        line((18, 11), (21, 14))
    elif name == 'code':
        line((7, 7), (2, 12), (7, 17))
        line((17, 7), (22, 12), (17, 17))
        line((14, 4), (10, 20))
    elif name == 'search':
        p.arc(10.5, 10.5, 7.5, 0, 360)
        line((16, 16), (21, 21))
    elif name == 'copy':
        p.frame(8, 8, 21, 21)
        p.arc(5, 14, 2, 90, 180)
        line((3, 14), (3, 5))
        p.arc(5, 5, 2, 180, 270)
        line((5, 3), (14, 3))
        p.arc(14, 5, 2, 270, 360)
    elif name == 'edit':
        line((16, 4), (4, 16), (3, 21), (8, 20), (20, 8))
        p.arc(18, 6, math.sqrt(8), 225, 405)
        line((13, 7), (17, 11))
    elif name == 'folder':
        line((5, 5), (10, 5), (13, 8), (19, 8))
        p.arc(19, 10, 2, 270, 360)
        line((21, 10), (21, 18))
        p.arc(19, 18, 2, 0, 90)
        line((19, 20), (5, 20))
        p.arc(5, 18, 2, 90, 180)
        line((3, 18), (3, 7))
        p.arc(5, 7, 2, 180, 270)
    elif name == 'check':
        line((4, 12), (9, 17), (20, 6))
    elif name in ('back', 'next'):
        x, tip = (15, 8) if name == 'back' else (9, 16)
        line((x, 5), (tip, 12), (x, 19))
    elif name == 'restore':
        line((3, 4), (3, 10), (9, 10))
        p.arc(12, 12, 9, -165, 145)
    elif name == 'clock':
        p.arc(12, 12, 9.5, 0, 360)
        line((12, 6), (12, 12), (16, 14))
    else:
        raise ValueError('Unknown action: %s' % name)
    return p.image.resize((64, 64), Image.Resampling.LANCZOS)


def write_ico(path, image, sizes):
    encoded = []
    for size in sizes:
        stream = BytesIO()
        image.resize((size, size), Image.Resampling.LANCZOS).save(stream, format='PNG')
        encoded.append((size, stream.getvalue()))
    header, body = bytearray(struct.pack('<HHH', 0, 1, len(encoded))), bytearray()
    offset = 6 + 16 * len(encoded)
    for size, data in encoded:
        header.extend(struct.pack('<BBBBHHII', size if size < 256 else 0,
                                  size if size < 256 else 0, 0, 0, 1, 32, len(data), offset))
        body.extend(data); offset += len(data)
    path.write_bytes(header + body)


def write_brand():
    application = logo()
    for size in SIZES:
        application.resize((size, size), Image.Resampling.LANCZOS).save(OUTPUT / ('logo-%d.png' % size))
    write_ico(OUTPUT / 'app.ico', application, ICO_SIZES)
    for dark in (False, True):
        for paused in (False, True):
            stem = 'tray-' + ('dark' if dark else 'light') + ('-paused' if paused else '')
            image = tray(dark, paused)
            write_ico(OUTPUT / (stem + '.ico'), image, ICO_SIZES[:7])
            for size in (16, 20, 24, 32):
                image.resize((size, size), Image.Resampling.LANCZOS).save(OUTPUT / ('%s-%d.png' % (stem, size)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--actions-only', action='store_true',
                        help='Regenerate action masks and manifest without touching logo or tray files')
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if not args.actions_only:
        write_brand()
    for name in NAMES:
        action(name).save(OUTPUT / (name + '.png'))
    masks = dict(size=64, names=NAMES, style='lucide-24-inspired', grid=24,
                 stroke_width=STROKE, line_cap='round', line_join='round')
    manifest = dict(format=1, brand='paper-paw', action_masks=masks,
                    logo_sizes=SIZES, application_ico_sizes=ICO_SIZES,
                    source_masters=['docs/plans/v3-upgrade/icon-a-paw-note.svg',
                                    'docs/plans/v3-upgrade/icon-a-tray.svg'])
    (OUTPUT / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    prefix = '' if args.actions_only else 'paper-paw application/tray icons, '
    print('Generated %s%d action masks and manifest in %s' % (prefix, len(NAMES), OUTPUT))


if __name__ == '__main__':
    main()
