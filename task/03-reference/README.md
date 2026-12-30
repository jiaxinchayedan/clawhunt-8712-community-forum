# 苔檐羽讯 · 参考成品（零构建四页站点）

场景：社区论坛 · 题型：Visual Coding 网站开发 · 难度：中等

## 打开

- 双击 `index.html`（file:// 方式，四个页面都能跑）。
- 或起静态服务：在 `task/` 目录下执行 `python -m http.server 4173 --directory 03-reference`，再打开 `http://127.0.0.1:4173/index.html`。

## 构建

无需构建。页面只加载 `assets/site.css`、`assets/threads.js`、`assets/post.js` 三个本地文件，不引 CDN、外网字体或外网图片，字体走系统字体栈。

## 判定

- 依赖：Python 3 与 Playwright。首次运行先执行 `pip install playwright`，再执行 `playwright install chromium`。
- 在 `task/` 目录下：`python 04-rubric/check.py`
- 在仓库根目录下：`python task/04-rubric/check.py`
- 判定脚本自带静态服务（端口由系统分配，可用 `--port` 指定），逐条输出判据的 pass/fail 与实测值，报告固定以 UTF-8 输出；缺 Playwright 时以退出码 2 结束。

## 页面

| 页面 | 文件 | 内容 |
| --- | --- | --- |
| 版块列表 | `index.html` | 20 个主题，按版块与标签筛选 |
| 帖子详情 | `thread.html?id=T02` | 楼层显示、引用回复 |
| 发帖表单 | `compose.html` | 标题、版块、标签、正文核验，标签上限 3 |
| 我的帖子 | `mine.html` | 读出本机保存的帖子 |

## 本地状态

- 「我的帖子」保存在浏览器 localStorage，键名 `taiyan.myPosts.v1`；换浏览器或清掉站点数据后会清空。
- 引用回复只在当前页面内追加楼层，刷新后回到 `threads.csv` 里的楼层。
- 新发的帖只出现在「我的帖子」页，不回写版块列表。

## 数据

`assets/threads.js` 由 `tools/gen_threads.py` 依 `02-inputs/threads.csv` 生成，不要手改；要改数据请改脚本后重跑。
