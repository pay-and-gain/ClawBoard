# ClawBoard v4.1.0

## 简体中文

新资料库默认按原文显示。需要遮挡邮箱、手机号等内容时，请打开 **设置 → 隐私 → 遮挡敏感内容**。升级会保留已有资料库的明确选择。

### 主要变化

- **长文本与预览**。邮箱识别改用线性扫描，取消 10,000 字符的跳过限制。开启遮罩后，合并导入和回收站先打码再截断。搜索结果中可临时查看对应记录的明文，重启后失效。
- **清理与复制**。清空资料时一并清理受管图片，防止退出时写回旧记录，独立 ZIP 备份保留。图片右键“复制”只写入剪贴板。识别文件列表文本时跳过 UNC 网络路径，记录来源时排除自身窗口，自动粘贴前加强权限检查。
- **日常操作**。常用语名称支持全拼和首字母搜索，编辑时检查触发词冲突。点击格式名称即可选择导出格式。重置位置会展开折叠面板并考虑当前缩放。重复打开设置会回到已有窗口，切换主题或热键前会提交待处理输入。
- **后台与存储**。回收旧菜单，减少空闲轮询、回收站过期检查和退出时的重复保存。导出一次建立记录索引。备份直接存放已压缩的 PNG。保存或恢复时遇到 Windows 短暂文件占用会有限重试。
- **桌面与官网**。按 Lucide 24×24 规范重绘 26 枚离线动作图标，改进小尺寸采样。官网内联 25 个 Lucide SVG 图标，截图灯箱使用原生 `<dialog>`，支持方向键切换和关闭后返回原焦点。

### 下载与升级

本次发布的附件清单共 4 项，实际可用状态以 [Release 页面](https://github.com/pay-and-gain/ClawBoard/releases/tag/v4.1.0)为准。

| 文件 | 内容 |
|---|---|
| `ClawBoard-4.1.0-portable.zip` | 便携程序、中英文说明、许可、构建信息和包内校验清单 |
| `ClawBoard-4.1.0-setup.exe` | Windows 安装向导 |
| `ClawBoard-4.1.0-windows.zip` | 便携包内容及安装程序，附包内校验清单 |
| `SHA256SUMS.txt` | 上述三个文件的 SHA256 摘要 |

升级前请创建完整备份并正常退出。便携版只替换原位置的 `ClawBoard.exe`，保留同层的 `ClawBoard数据.json` 和 `images/`。数据格式仍为 schema 3，运行时无需第三方 Python 包。遮罩只影响显示，资料、导出和备份均未加密。“敏感内容不入库”需要单独设置。

### 验证范围

在 Windows、Python 3.14.5 下，版本断言、源码编译检查和 `git diff --check` 通过。`tests/_t44.py` 共 744 项，730 通过、14 跳过、0 失败、0 错误。单独运行的打包契约 10 项和官网契约 9 项均通过，已计入总数。跳过项包括 13 项需要 POSIX UTF-8 环境和 gcc 的 C 存储测试，以及 1 项需要创建符号链接的回滚测试。

打包检查覆盖脚本和资源声明，官网离线检查覆盖版本链接、截图引用、对比度、灯箱结构和脚本语法。本轮未在浏览器中实际操作官网。

本轮未构建或上传发布附件，未验证安装向导逐页交互、卸载流程、物理键盘前台操作、真实桌面剪贴板（`_t35`、`_t37`）、完整无障碍体验、多日运行或 Windows C 版构建。

[使用指南](https://github.com/pay-and-gain/ClawBoard/blob/v4.1.0/docs/getting-started.md) · [更新记录](https://github.com/pay-and-gain/ClawBoard/blob/v4.1.0/CHANGELOG.md)

## English

New libraries show original text by default. To mask email addresses, phone numbers and other detected content, turn on **Settings → Privacy → 遮挡敏感内容**. Existing preferences are preserved.

### Changes

- Email scanning now runs in linear time and no longer skips text longer than 10,000 characters. With masking enabled, import and recycle bin previews mask text before truncating it. Revealing a search result affects the selected record for the current session only.
- Clearing the library removes managed images and prevents old records from being saved again at exit. Separate ZIP backups are kept. The image context menu can copy without pasting. File-list detection skips UNC paths, source capture excludes ClawBoard windows, and automatic paste checks target privileges.
- Search phrase names by full pinyin or initials. ClawBoard checks for trigger conflicts, accepts clicks on export format labels and expands the panel at the current scale when resetting its position. Settings reuses the open window and applies pending input before theme or hotkey changes.
- The app disposes of old menus, polls less often when idle and avoids redundant saves at exit. Exports index records in one pass. Backups store PNG files without recompression. Save and restore operations retry briefly when Windows locks a file.
- The desktop app uses 26 redrawn offline action icons on a 24×24 Lucide grid and improved downsampling. The website includes 25 inline Lucide SVG icons and a native screenshot dialog with arrow-key navigation and focus restoration.

### Downloads and upgrades

The four assets listed above cover the portable app, Windows installer, combined bundle and SHA256 checksums. Check the [release page](https://github.com/pay-and-gain/ClawBoard/releases/tag/v4.1.0) for availability.

Make a full backup and quit before upgrading. For a portable upgrade, replace only `ClawBoard.exe` and keep the JSON file and `images/` beside it. The data format remains at schema 3. The runtime uses no third-party Python packages. Libraries, exports and backups are unencrypted. Masking affects display only. Skipping sensitive items is a separate setting.

### Verification scope

On Windows with Python 3.14.5, the version assertion, Python compilation and `git diff --check` passed. Of 744 tests in `tests/_t44.py`, 730 passed and 14 were skipped, with zero failures or errors. The 10 packaging and 9 site checks also passed separately and are included in the total. Thirteen C storage tests require a POSIX UTF-8 locale and gcc. One rollback test required unavailable symlink support.

Packaging checks covered scripts and resource declarations. Offline site checks covered versioned links, screenshot references, contrast, dialog structure and script syntax. No interactive browser test was run.

This round did not build or upload release assets. It did not cover the installer wizard page by page, uninstallation, physical keyboard input in foreground applications, live desktop clipboard tests (`_t35`, `_t37`), full accessibility, multi-day use or a Windows C build.

[English guide](https://github.com/pay-and-gain/ClawBoard/blob/v4.1.0/docs/getting-started.en.md)
