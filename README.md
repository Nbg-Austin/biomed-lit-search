# 🧬 生物医药文献检索工具

**在线演示（免安装，打开就能搜）**：http://120.79.240.140:8765/

免费、免 key 的生物医药文献检索工具，Python 标准库零依赖，本地双击启动或命令行均可。

## 功能清单

- **五源检索**：PubMed / Europe PMC / Crossref / OpenAlex / bioRxiv·medRxiv 预印本，并行查询、按 PMID/DOI 去重合并，开放获取文献绿色「免费全文」直达。
- **翻译**：标题+摘要一键英译中；中文关键词自动给出英文检索词建议。
- **猜你想搜**：输入联想、热门主题标签、结果页相关检索推荐。
- **辅助**：年份/期刊/文献类型筛选，排序切换，只看开放获取，复制 GB/T 7714 引用，收藏，导出 BibTeX/CSV/Markdown，检索历史只存本机浏览器。

## 小白三步（Windows）

1. **解压** zip 到任意文件夹；
2. **双击「启动.bat」**（不要双击 index.html，那样搜不了）；
3. 浏览器**自动打开**检索页面，输入英文关键词点「检索」。

> 前提：电脑装了 Python 3.8+。没装的话启动.bat会提示，去 https://www.python.org/downloads/ 下载，安装时勾选 **Add Python to PATH**。
> 关闭启动.bat的黑窗口即停止服务。

---

## 功能

- **五源检索**：PubMed（生物医学最权威）、Europe PMC（全文链接）、Crossref（DOI 元数据）、OpenAlex（被引与开放获取）、bioRxiv/medRxiv 预印本（经 Europe PMC 官方索引，标注「未同行评审」）。结果按 PMID/DOI 自动去重合并，来源彩色徽章，状态栏显示各源总命中（文献库中符合的总数）、本次取回合并条数与失败源；每源默认取回 20 条。
- **翻译**：每条结果「🌐 翻译标题+摘要」一键英译中（MyMemory 免费API，额度用完会中文报错，不编造译文）；输入中文关键词自动给出英文检索词建议并可一键用英文搜。
- **猜你想搜**：搜索框输入联想（词表+历史+热门主题）、首页热门主题标签（CRISPR/mRNA疫苗/单抗/ADC/CAR-T等中英对照）、结果页底部相关检索推荐（综述/临床试验/机制等扩展，点击即搜）。
- **辅助**：排序切换（相关性/年份/被引）、只看开放获取、复制 GB/T 7714 引用、⭐收藏到本机列表并导出 Markdown/BibTeX。
- **筛选**：年份范围、期刊名、文献类型（Review / Clinical Trial / Meta-Analysis 等）、每源返回条数、数据源勾选。
- **中文提示**：输入中文词（如「重组蛋白表达」）会提示对应英文检索词——文献库以英文为主，用英文查结果更全。
- **结果字段**：标题（可点开原文页）、作者、年份、期刊、PMID、DOI、文献类型、摘要（缺失时标注「无摘要」，不编造）。
- **原文链接**：每条结果有「摘要展开 / PubMed / DOI原文 / Europe PMC」按钮；合法开放获取的文献另有绿色「🟢 免费全文」按钮直达全文（Europe PMC OA、PMC 全文、Crossref CC 许可），不绕付费墙，导出文件同样带这些链接。
- **导出**：BibTeX（导入 Zotero/EndNote/LaTeX）、CSV（Excel 打开，中文不乱码）、Markdown（贴笔记）。网页版点按钮下载，CLI 版存到 `exports/`。
- **检索历史**：网页版只保存在访客自己浏览器 localStorage（最近 50 条，可清空），服务器不存、不返回他人记录；CLI 版保存在本机 `history.json`。

## 文件说明

| 文件 | 作用 |
|---|---|
| `启动.bat` | Windows 双击启动（推荐） |
| `app.py` | 网页服务入口（端口 8765） |
| `index.html` | 中文单页界面 |
| `cli.py` | 命令行入口 |
| `litsearch.py` | 核心库：五源 API、去重、翻译、联想、导出、历史 |
| `tests/test_search.py` | 实测脚本（真实联网查询验证） |
| `exports/` | CLI 导出文件目录 |
| `history.json` | CLI 版检索历史（本机运行后生成，网页版不用） |

## 说明与礼仪

- 五个数据源均为官方免费 API，无需 key；请求带邮箱标识并限速，符合各源使用规范（PubMed 无 key 上限 3 次/秒，本工具远低于此）。
- 结果为各数据库实时返回，本工具不生成、不改写文献内容；摘要缺失即标注无摘要。
- Crossref 的文献类型体系与 PubMed 不同（如 `journal-article`），按类型筛选时 Crossref 结果不过滤，避免误删。
- 需要全文时点标题链接去 PubMed/出版社页面，学校图书馆权限内通常可下。

## 测试

```bash
python tests/test_search.py
```

用 CRISPR delivery、recombinant protein expression、mRNA vaccine 三个真实查询验证多源返回、去重与三种导出格式。
