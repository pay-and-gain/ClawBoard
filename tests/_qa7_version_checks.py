"""Section of the original standalone QA script."""
import os


def run_checks(update, APP_VER, section, check):
    # ============================================================
    # A. 版本解析与比较
    # ============================================================
    section('A. parse_ver / is_newer（含脏输入与对称性）')

    # 版本闸改成「版本无关」写法：不再硬编码版本号 —— 否则每次发版都要改测试，
    # 等于让测试字面量束缚产品。改为断言 APP_VER 与打包脚本 installer.iss 的
    # MyAppVersion 一致：这才是真正会漏改、且历史上真漏过的地方（AGENTS.md 第 2 节的五处同步）。
    _ISS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        'packaging', 'installer.iss')
    _iss_v = ''
    try:
        for _ln in open(_ISS, encoding='utf-8', errors='ignore'):
            if _ln.strip().startswith('#define MyAppVersion'):
                _iss_v = _ln.split('"')[1]
                break
    except Exception:
        pass
    check('APP_VER 与 installer.iss 的 MyAppVersion 一致（版本单一来源）',
          _iss_v == APP_VER, '%s vs %s' % (APP_VER, _iss_v or '?'))

    _parse_cases = [
        ('v2.4.0', (2, 4, 0)),
        ('2.4.0', (2, 4, 0)),
        ('  2.4.0  ', (2, 4, 0)),          # 前后空白
        ('\tv2.4.0\n', (2, 4, 0)),         # 制表/换行
        ('v2.4', (2, 4)),
        ('2.4.0.1', (2, 4, 0, 1)),
        ('release-2.4.0', (2, 4, 0)),
        ('v02.004.0', (2, 4, 0)),          # 前导零
        ('2', (2,)),
        ('', None),
        ('   ', None),
        ('abc', None),
        ('v', None),
        ('vX.Y', None),
        (None, None),
        (123, None),
        (2.4, None),                       # float 非 str
        (b'2.4.0', None),                  # bytes 非 str
        ([2, 4, 0], None),
        ({'v': 1}, None),
    ]
    for inp, exp in _parse_cases:
        try:
            got = update.parse_ver(inp)
            ok = (got == exp)
            extra = 'got=%r exp=%r' % (got, exp)
        except Exception as e:
            ok = False
            extra = 'RAISED %r' % e
        check('parse_ver(%r) == %r' % (inp, exp), ok, extra if not ok else '')

    _newer_cases = [
        ('2.4.1', '2.4.0', True),
        ('2.4.0', '2.4.0', False),         # 相同不算新
        ('2.10.0', '2.9.9', True),         # 整数段比较
        ('2.9.9', '2.10.0', False),        # 反向
        ('2.4.0.1', '2.4.0', True),        # 多一段
        ('2.4.0', '2.4.0.1', False),
        ('2.4', '2.4.0', False),           # 补齐后相同
        ('2.4.0', '2.4', False),
        ('v2.4.0', '2.4.0', False),        # v 前缀等价
        ('2.4', 'v2.4.0', False),
        ('2.3.9', '2.4.0', False),         # 远程更旧 → 不提示
        ('2.4.0', '2.3.9', True),
        ('2.4.0', '2.5.0', False),         # 反向：本地更旧时，is_newer(local,remote)=False
        ('10.0.0', '9.9.9', True),
        ('3.0.0', '2.99.99', True),
        ('', '2.4.0', False),
        (None, '2.4.0', False),
        ('2.4.0', '', False),
        ('2.4.0', None, False),
        ('abc', 'def', False),
    ]
    for r, l, exp in _newer_cases:
        try:
            got = update.is_newer(r, l)
            ok = (got is exp)
            extra = 'got=%r exp=%r' % (got, exp)
        except Exception as e:
            ok = False
            extra = 'RAISED %r' % e
        check('is_newer(%r, %r) is %s' % (r, l, exp), ok, extra if not ok else '')

    # 对称性批量反查：绝不能出现 a>b 且 b>a
    _vers = ['2.4.0', 'v2.4.0', '2.4', '2.4.0.1', '2.9.9', '2.10.0', '3.0.0', '1.0.0']
    _asym = []
    for a in _vers:
        for b in _vers:
            if update.is_newer(a, b) and update.is_newer(b, a):
                _asym.append((a, b))
    check('对称性：不存在 a>b 且 b>a', _asym == [], 'violations=%r' % _asym)

    # 三分性（trichotomy，在“补齐后等价”语义下）：
    #   对任意可解析的 a,b，恰好满足互斥的一种：a>b、a<b、a≡b。
    #   - 不允许同时 a>b 且 b>a；
    #   - 两个方向都为 False 时，只允许"补齐后元组相等"（即语义等价，如 2.4 ≡ 2.4.0）。
    _bad_tri = []
    for a in _vers:
        for b in _vers:
            if a == b:
                continue
            pa, pb = update.parse_ver(a), update.parse_ver(b)
            n = max(len(pa), len(pb))
            ca = pa + (0,) * (n - len(pa))
            cb = pb + (0,) * (n - len(pb))
            x = update.is_newer(a, b)
            y = update.is_newer(b, a)
            if x and y:
                _bad_tri.append((a, b, 'both-True'))
            if (not x) and (not y) and (ca != cb):
                _bad_tri.append((a, b, 'neither-but-unequal'))
    check('三分性：a>b / a<b / a≡b 三者恰好其一（含补齐等价语义）',
          _bad_tri == [], 'violations=%r' % _bad_tri)

    # 等价写法批量验证：2.4 / 2.4.0 / v2.4.0 / v2.4 两两都为 False
    _equiv = ['2.4', '2.4.0', 'v2.4.0', 'v2.4', 'release-2.4.0']
    _bad_equiv = []
    for a in _equiv:
        for b in _equiv:
            if update.is_newer(a, b):
                _bad_equiv.append((a, b))
    check('等价写法互不"更新"（差异不触发提示）', _bad_equiv == [], 'violations=%r' % _bad_equiv)
