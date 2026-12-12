"""Section of the original standalone QA script."""
import ast
import inspect
import os
import textwrap


def run_checks(ROOT, G, W, REAL, section, check, set_monitors_current):

    # ============================================================
    # C. visible_ratio 语义改动的影响面
    # ============================================================
    section('C. visible_ratio：调用点审计 + 语义边界')


    # C-0 独立 AST 审计：clawboard/ 下 visible_ratio 的**调用点**是否只有 ensure_onscreen
    # （用 AST 找 Call(Name='visible_ratio')，天然排除 docstring / 注释 / import / 自身 def）
    call_sites = []
    for dirpath, _dirs, files in os.walk(os.path.join(ROOT, 'clawboard')):
        for fn in files:
            if not fn.endswith('.py'):
                continue
            fp = os.path.join(dirpath, fn)
            with open(fp, encoding='utf-8') as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                        and node.func.id == 'visible_ratio'):
                    call_sites.append('%s:%d' % (os.path.relpath(fp, ROOT), node.lineno))
    check('C0 clawboard/ 下 visible_ratio 逻辑调用点唯一（仅 app_geometry.ensure_onscreen）',
          len(call_sites) == 1 and 'app_geometry.py' in call_sites[0],
          'call_sites=%s' % call_sites)

    # ClawBoard.py 只是 re-export（AST：from clawboard.win32 import ... visible_ratio ...）
    with open(os.path.join(ROOT, 'ClawBoard.py'), encoding='utf-8') as f:
        cb_tree = ast.parse(f.read())
    reexport = False
    for node in ast.walk(cb_tree):
        if isinstance(node, ast.ImportFrom):
            for a in node.names:
                if a.name == 'visible_ratio':
                    reexport = True
    check('C0b ClawBoard.py 的 visible_ratio 仅为 re-export（ImportFrom 符号）',
          reexport)

    set_monitors_current(REAL)
    # C-1 跨屏 = 1.0
    check('C1 跨屏（骑 2560）→ 1.0',
          abs(W.visible_ratio(2300, 300, 350, 480) - 1.0) < 1e-9,
          'got=%.6f' % W.visible_ratio(2300, 300, 350, 480))
    # C-2 屏内 = 1.0
    check('C2 主屏内 → 1.0', abs(W.visible_ratio(100, 100, 350, 480) - 1.0) < 1e-9)
    check('C2b 副屏内 → 1.0', abs(W.visible_ratio(3000, 400, 350, 480) - 1.0) < 1e-9)
    # C-3 完全出屏 = 0
    check('C3 完全出屏 → 0.0', W.visible_ratio(6000, 300, 350, 480) == 0.0)
    check('C3b 上方完全出屏 → 0.0', W.visible_ratio(300, -900, 350, 480) == 0.0)
    # C-4 w/h 为 0 或负不得除零崩溃
    check('C4 w=0 → 0.0（不崩）', W.visible_ratio(100, 100, 0, 480) == 0.0)
    check('C4b h=0 → 0.0（不崩）', W.visible_ratio(100, 100, 350, 0) == 0.0)
    check('C4c w/h 负 → 0.0（不崩）', W.visible_ratio(100, 100, -350, -480) == 0.0)
    # C-5 显示器列表为空
    set_monitors_current([])
    check('C5 无显示器 → 0.0（不崩）', W.visible_ratio(100, 100, 350, 480) == 0.0)
    # C-6 两屏各一半 → 1.0
    set_monitors_current([(0, 0, 1920, 1080), (1920, 0, 3840, 1080)])
    check('C6 跨左右两屏各一半 → 1.0',
          abs(W.visible_ratio(1770, 300, 300, 480) - 1.0) < 1e-9,
          'got=%.6f' % W.visible_ratio(1770, 300, 300, 480))
    # C-7 跨四屏（2x2）→ 四块各 1/4 → 1.0
    set_monitors_current([(0, 0, 1000, 1000), (1000, 0, 2000, 1000),
                          (0, 1000, 1000, 2000), (1000, 1000, 2000, 2000)])
    check('C7 跨四屏正中（各占 1/4）→ 1.0',
          abs(W.visible_ratio(500, 500, 1000, 1000) - 1.0) < 1e-9,
          'got=%.6f' % W.visible_ratio(500, 500, 1000, 1000))
    # C-8 显示器矩形重叠 → clamp 到 1.0（防 >1）
    set_monitors_current([(0, 0, 1000, 1000), (0, 0, 1000, 1000)])
    check('C8 显示器矩形重叠 → 仍 clamp 到 1.0',
          W.visible_ratio(100, 100, 300, 300) == 1.0,
          'got=%.6f' % W.visible_ratio(100, 100, 300, 300))
    # C-9 与修复前语义对比（旧 = 各屏 max）
    set_monitors_current(REAL)


    def _visible_ratio_old(x, y, w, h):
        best = 0.0
        for (l, t, r, b) in W.monitors():
            iw = min(x + w, r) - max(x, l)
            ih = min(y + h, b) - max(y, t)
            if iw > 0 and ih > 0:
                best = max(best, (iw * ih) / float(w * h))
        return best


    check('C9 跨屏：旧语义 <0.999（必被 ensure_onscreen 误判拉回） vs 新语义 1.0',
          _visible_ratio_old(2300, 300, 350, 480) < 0.999 and
          abs(W.visible_ratio(2300, 300, 350, 480) - 1.0) < 1e-9,
          'old=%.4f new=%.4f（旧的 max 语义对 2560 处骑跨=0.743，非均匀 50/50 时才是 0.5；'
          '关键是恒 <0.999 → 被拉回）' %
          (_visible_ratio_old(2300, 300, 350, 480),
           W.visible_ratio(2300, 300, 350, 480)))
    # 50/50 骑跨（窗口左半在主屏、右半在副屏）→ 旧 0.5
    check('C9b 均匀 50/50 骑跨：旧=0.5、新=1.0',
          abs(_visible_ratio_old(2385, 300, 350, 480) - 0.5) < 1e-9 and
          abs(W.visible_ratio(2385, 300, 350, 480) - 1.0) < 1e-9,
          'old=%.4f new=%.4f' % (_visible_ratio_old(2385, 300, 350, 480),
                                 W.visible_ratio(2385, 300, 350, 480)))
    set_monitors_current(REAL)


def check_popups(app, place, PRIMARY, SECOND, WG, pw, ph, section, check, _emit):
    # ============================================================
    # E. 三个浮窗跟随面板所在屏 + CopyToast 行为微调评估
    # ============================================================
    section('E. 三浮窗跟随面板所在屏 + CopyToast 微调评估')


    def toast_old_pos(owner, Wd, Hd, GAP=12):
        """修复前 CopyToast._pos 的规则（先右下；面板正好占右下才让到左下）。"""
        try:
            x, y = owner.corner_pos(Wd, Hd)
        except Exception:
            return 12, 12
        try:
            if not owner.collapsed and not owner.hidden:
                r = owner.root
                if (abs(r.winfo_x() - x) < Wd + 20
                        and abs(r.winfo_y() - y) < Hd + 20):
                    x = 12
        except Exception:
            pass
        return x, y


    SIZES = {'CopyToast': (300, 84), 'ContentPreview': (460, 340),
             'ImagePreview': (460, 340)}

    # E1 面板在副屏（左半）：三个浮窗都落副屏、y 基于副屏底边 1757
    place(SECOND[0] + 100, 400)
    ok_e1 = True
    detail_e1 = []
    for nm, (w, h) in SIZES.items():
        px, py = app.preview_corner(w, h)
        on_second = (SECOND[0] <= px and px + w <= SECOND[2] and
                     SECOND[1] <= py and py + h <= SECOND[3])
        y_from_second = py == SECOND[3] - h - 62
        ok_e1 = ok_e1 and on_second and y_from_second
        detail_e1.append('%s=(%d,%d)' % (nm, px, py))
    check('E1 面板在副屏(左半) → 三浮窗均落副屏且 y 基于副屏底边 1757',
          ok_e1, ' '.join(detail_e1))

    # E2 y 恰为 1757-340-62=1355（不是主屏 1440-340-62=1038）
    px, py = app.preview_corner(460, 340)
    check('E2 副屏 y 基于副屏底边（1355），不是主屏（1038）', py == 1355,
          'py=%d' % py)

    # E3 面板在副屏右半 → 浮窗落副屏左下角
    place(SECOND[0] + 2000, 400)
    px, py = app.preview_corner(460, 340)
    check('E3 面板在副屏(右半) → 浮窗落副屏左下角 (2560+12=2572)',
          px == SECOND[0] + 12 and py == SECOND[3] - 340 - 62, '(%d,%d)' % (px, py))

    # E4 面板在主屏 → 浮窗回落主屏（不串屏）
    place(100, 100)
    ok_e4 = True
    for nm, (w, h) in SIZES.items():
        px, py = app.preview_corner(w, h)
        if not (PRIMARY[0] <= px and px + w <= PRIMARY[2] and
                PRIMARY[1] <= py and py + h <= PRIMARY[3]):
            ok_e4 = False
            _emit('     串屏：%s=(%d,%d)' % (nm, px, py))
    check('E4 面板在主屏 → 三浮窗均落主屏', ok_e4)

    # E5 源码断言：三处 _pos 不得再调用 winfo_screen*（AST 级，避开注释/文档串）
    ok_e5 = True
    for _cls in (WG.CopyToast, WG.ContentPreview, WG.ImagePreview):
        src = inspect.getsource(_cls._pos)
        tree = ast.parse(textwrap.dedent(src))
        bad = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr.startswith('winfo_screen'):
                bad.append(node.attr)
        has_pc = 'preview_corner' in src
        if bad or not has_pc:
            ok_e5 = False
            _emit('     %s._pos bad=%s has_preview_corner=%s' % (_cls.__name__, bad, has_pc))
    check('E5 三处 _pos 均不再调用 winfo_screen*（AST），且改用 preview_corner', ok_e5)

    # ---- CopyToast 行为微调评估：新规则是否比旧规则更容易遮挡面板？----
    # 遍历面板在屏内的各种位置，统计「toast 与面板矩形相交」的比例。
    def rect_overlap(a, b):
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        ow = min(ax + aw, bx + bw) - max(ax, bx)
        oh = min(ay + ah, by + bh) - max(ay, by)
        return ow > 0 and oh > 0


    TW, TH = 300, 84
    old_bad = new_bad = total = 0
    old_only_bad = []      # 旧不挡、新挡 的情形（微调退化）
    for cx in range(0, PRIMARY[2] - pw + 1, 40):
        for cy in range(0, PRIMARY[3] - ph + 1, 40):
            place(cx, cy)
            panel_rect = (cx, cy, pw, ph)
            old_x, old_y = toast_old_pos(app, TW, TH)
            new_x, new_y = app.preview_corner(TW, TH)
            old_ov = rect_overlap((old_x, old_y, TW, TH), panel_rect)
            new_ov = rect_overlap((new_x, new_y, TW, TH), panel_rect)
            total += 1
            old_bad += 1 if old_ov else 0
            new_bad += 1 if new_ov else 0
            if (not old_ov) and new_ov:
                old_only_bad.append((cx, cy))
    check('E6 微调评估：新规则遮挡面板的情形不多于旧规则',
          new_bad <= old_bad,
          '总样本=%d 旧遮挡=%d 新遮挡=%d 仅新遮挡=%d' %
          (total, old_bad, new_bad, len(old_only_bad)))
    check('E7 微调评估：不存在「旧不挡、新挡」的退化情形',
          len(old_only_bad) == 0,
          '退化点=%s' % old_only_bad[:5])
    # 默认面板位置（右下角）下的落点
    place(PRIMARY[2] - pw - 14, PRIMARY[3] - ph - 62)
    _dx, _dy = app.preview_corner(TW, TH)
    check('E8 面板在默认右下角 → CopyToast 让到面板**另一侧**（x 明显偏左）',
          _dx < 500, 'toast=(%d,%d)' % (_dx, _dy))
