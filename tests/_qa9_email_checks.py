"""Section of the original standalone QA script."""



def run_checks(S, app, section, check, base_settings, set_lib, reset_probes, clip, item):
    # ============================================================
    # P. 性能修复回归（修复轮 commit f5bff60）：email 正则「廉价预筛 + 超长上界」
    #    全部为**行为断言**：直接观测 email 正则是否被调用，不绑定正则字面量
    # ============================================================
    section('P. 性能修复：email 预筛/上界 行为断言 + 其余正则线性复核')
    import time as _t                            # noqa: E402
    import clawboard.clipboard as _CL            # noqa: E402
    import clawboard.tag as _TG                  # noqa: E402
    import clawboard.config as _CFG              # noqa: E402


    class _CountPat(object):
        """计数代理：断言 email 正则是否真的被调用（行为断言，与正则写法解耦）。"""
        def __init__(self, pat):
            self._pat = pat
            self.n = 0

        def search(self, s):
            self.n += 1
            return self._pat.search(s)

        def __getattr__(self, k):
            return getattr(self._pat, k)


    def _install_email_counters():
        cnt = {}
        new_s, new_t = [], []
        for _n, _p in _CL.SENS_PATTERNS:
            if _n == '邮箱':
                c = _CountPat(_p); cnt['sens'] = c; new_s.append((_n, c))
            else:
                new_s.append((_n, _p))
        for _n, _p in _TG._TAG_PATTERNS:
            if _n == 'email':
                c = _CountPat(_p); cnt['tag'] = c; new_t.append((_n, c))
            else:
                new_t.append((_n, _p))
        _CL.SENS_PATTERNS = new_s
        _TG._TAG_PATTERNS = new_t
        return cnt


    CT = _install_email_counters()

    # P0. 结构：单一来源 + 仅 email 有预筛/上界
    check('email 上界单一来源 config.EMAIL_SCAN_MAXLEN=10000（两处共用）',
          _CL._SENS_MAXLEN.get('邮箱') == _TG._TAG_MAXLEN.get('email') ==
          _CFG.EMAIL_SCAN_MAXLEN == 10000,
          'sens=%r tag=%r cfg=%r' % (_CL._SENS_MAXLEN.get('邮箱'),
                                     _TG._TAG_MAXLEN.get('email'), _CFG.EMAIL_SCAN_MAXLEN))
    check('email 预筛字符均为 @（两处）',
          _CL._SENS_PREFILTER.get('邮箱') == _TG._TAG_PREFILTER.get('email') == '@')
    check('仅 email 设了预筛/上界（其余项无 cap）',
          set(_CL._SENS_PREFILTER) == {'邮箱'} and set(_CL._SENS_MAXLEN) == {'邮箱'} and
          set(_TG._TAG_PREFILTER) == {'email'} and set(_TG._TAG_MAXLEN) == {'email'})

    # P1. 无 '@' 的长文本：email 正则调用 0 次，且毫秒级完成
    _big_none = 'x' * 60000
    CT['sens'].n = 0; CT['tag'].n = 0
    t0 = _t.time(); S.scan_sensitive(_big_none); t_scan = _t.time() - t0
    t0 = _t.time(); S.detect_tags(_big_none); t_tag = _t.time() - t0
    check('无 @ 长文本：email 正则(敏感) 调用 0 次', CT['sens'].n == 0, 'n=%d' % CT['sens'].n)
    check('无 @ 长文本：email 正则(标签) 调用 0 次', CT['tag'].n == 0, 'n=%d' % CT['tag'].n)
    check('scan_sensitive(60000 无@) 已修复为毫秒级', t_scan < 0.1, 't=%.3fs' % t_scan)
    check('detect_tags(60000 无@) 已修复为毫秒级', t_tag < 0.1, 't=%.3fs' % t_tag)

    # P2. 有 '@' 且 ≤10000：email 正则确实被调用（功能保留）
    CT['sens'].n = 0; CT['tag'].n = 0
    hs = S.scan_sensitive('a@b.com'); ht = S.detect_tags('a@b.com')
    check('含 @ 且短：email 正则(敏感) 被调用', CT['sens'].n == 1, 'n=%d' % CT['sens'].n)
    check('含 @ 且短：email 正则(标签) 被调用', CT['tag'].n == 1, 'n=%d' % CT['tag'].n)
    check('正常邮箱仍被识别为敏感', '邮箱' in hs, 'hits=%r' % hs)
    check('正常邮箱仍被识别为标签', 'email' in ht, 'tags=%r' % ht)

    # P3. 有 '@' 且 >10000：email 正则被跳过（上界兜底，已声明的取舍）
    _long_at = 'a@b.com' + 'x' * 10001
    CT['sens'].n = 0; CT['tag'].n = 0
    hs = S.scan_sensitive(_long_at); ht = S.detect_tags(_long_at)
    check('含 @ 且超上界：email 正则(敏感) 被跳过', CT['sens'].n == 0, 'n=%d' % CT['sens'].n)
    check('含 @ 且超上界：email 正则(标签) 被跳过', CT['tag'].n == 0, 'n=%d' % CT['tag'].n)
    check('（已声明取舍）超长文本里的邮箱不再被识别',
          '邮箱' not in hs and 'email' not in ht, 'hs=%r ht=%r' % (hs, ht))

    # P4. ⚠️ 上界只作用于 email：其余敏感项对超长文本仍必须检出（安全相关）
    _pad = 'x' * 20000
    for _name, _sample in (('手机号', ' 13800138000 '), ('身份证', ' 110101199003070013 '),
                           ('银行卡', ' 6222021234567890 '), ('Token', ' sk-abcdefghijklmnop1234 '),
                           ('密码', ' password: hunter2xyz ')):
        _hits = S.scan_sensitive(_pad + _sample)
        check('超长文本仍检出 %s' % _name, _name in _hits, 'hits=%r' % _hits)
    check('超长文本 detect_tags 仍打 phone 标签',
          'phone' in S.detect_tags(_pad + ' 13800138000 '))
    check('超长文本 detect_tags 仍打 token 标签',
          'token' in S.detect_tags(_pad + ' sk-abcdefghijklmnop1234 '))

    # P5. 边界：长度恰 10000 含 @ → 调用；10001 含 @ → 跳过、不崩溃
    _t10 = 'a@b.com' + 'x' * (10000 - 7)
    _t11 = 'a@b.com' + 'x' * (10001 - 7)
    check('构造边界长度正确', len(_t10) == 10000 and len(_t11) == 10001,
          'l10=%d l11=%d' % (len(_t10), len(_t11)))
    CT['sens'].n = 0
    h10 = S.scan_sensitive(_t10)
    check('len=10000 含@ → 正则被调用且检出', CT['sens'].n == 1 and '邮箱' in h10,
          'n=%d hits=%r' % (CT['sens'].n, h10))
    CT['sens'].n = 0
    h11 = S.scan_sensitive(_t11)
    check('len=10001 含@ → 正则跳过、不崩溃', CT['sens'].n == 0 and '邮箱' not in h11,
          'n=%d' % CT['sens'].n)

    # P6. 独立复核：其余（非 email）正则在 n=60000 最坏输入上均为线性
    for _name, _inp in (('身份证', '1' * 60000), ('银行卡', '1' * 60000),
                        ('手机号', '1' * 60000), ('Token', 'sk' * 30000),
                        ('密码', 'passwordxyz' * 5000)):
        _raw = dict(_CL.SENS_PATTERNS)[_name]      # 非 email → 原始编译对象
        t0 = _t.time(); _raw.search(_inp); _dt = _t.time() - t0
        check('敏感正则 %s 线性(<0.05s@60000)' % _name, _dt < 0.05, 't=%.4fs' % _dt)
    for _name, _inp in (('url', 'http' * 15000), ('date', '2020' * 15000)):
        _raw = dict(_TG._TAG_PATTERNS)[_name]
        t0 = _t.time(); _raw.search(_inp); _dt = _t.time() - t0
        check('标签正则 %s 线性(<0.05s@60000)' % _name, _dt < 0.05, 't=%.4fs' % _dt)
    t0 = _t.time(); S.detect_tags('1' * 60000); _dt = _t.time() - t0   # number fullmatch
    check('detect_tags(纯数字 60000) 线性', _dt < 0.1, 't=%.4fs' % _dt)

    # P7. 两条路径（实时 poll / 补记 catchup）在无 @ 长文本上端到端均显著下降
    base_settings()
    set_lib([])
    reset_probes()
    clip('text', text='y' * 60000)              # 实时
    t0 = _t.time(); r_rt = app._handle_clipboard_change(); t_rt = _t.time() - t0
    check('实时路径 60K 无@ 端到端毫秒级', r_rt == 'text' and t_rt < 0.5,
          'r=%r t=%.3fs' % (r_rt, t_rt))
    set_lib([item('旧')])
    reset_probes()
    clip('text', text='z' * 200000)             # 补记（启动路径）
    t0 = _t.time(); r_cu = app.catchup_clipboard(); t_cu = _t.time() - t0
    check('补记路径 200K 无@ 端到端毫秒级', r_cu is True and t_cu < 1.0,
          'r=%r t=%.3fs' % (r_cu, t_cu))

    # P8. 正常长度文本的敏感处置仍生效（skip_sensitive / mask_sensitive）
    base_settings()
    hits = S.scan_sensitive('联系人 a@b.com 请回信')
    check('正常长度含邮箱 → 判定为敏感', '邮箱' in hits, 'hits=%r' % hits)
    _masked = _CL.mask_text('联系人 a@b.com 请回信', hits)
    check('mask_sensitive 仍能打码邮箱', 'a@b.com' not in _masked, 'masked=%r' % _masked)
    app.st['skip_sensitive'] = True
    set_lib([item('x')])
    reset_probes()
    clip('text', text='联系人 a@b.com 请回信')
    st = app._handle_clipboard_change()          # 实时：命中敏感 → 不入库
    check('正常长度含邮箱 + skip_sensitive → 仍不入库', st == 'sensitive' and
          len(app.data['clip']) == 1, 'st=%r' % st)
