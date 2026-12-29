#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生物医药文献检索 CLI 入口。
用法：
  python3 cli.py "CRISPR delivery" 
  python3 cli.py "mRNA vaccine" --year-from 2022 --max 10 --export bibtex,csv,markdown
  python3 cli.py --history
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import litsearch as ls


def main():
    ap = argparse.ArgumentParser(description="生物医药文献检索（五源：PubMed/Europe PMC/Crossref/OpenAlex/bioRxiv·medRxiv）")
    ap.add_argument("query", nargs="?", default="", help="检索关键词，建议英文，如 'CRISPR delivery'")
    ap.add_argument("--sources", default=",".join(ls.ALL_SOURCES),
                    help="数据源，逗号分隔：pubmed,europepmc,crossref,openalex,preprints")
    ap.add_argument("--max", type=int, default=20, help="每源最多返回条数（默认20）")
    ap.add_argument("--year-from", default="", help="起始年份，如 2020")
    ap.add_argument("--year-to", default="", help="结束年份，如 2026")
    ap.add_argument("--journal", default="", help="期刊名过滤（包含匹配）")
    ap.add_argument("--type", dest="pub_type", default="",
                    help="文献类型，如 Review / Clinical Trial / journal-article")
    ap.add_argument("--export", default="", help="导出格式，逗号分隔：bibtex,csv,markdown")
    ap.add_argument("--out-dir", default=str(Path(__file__).resolve().parent / "exports"),
                    help="导出目录")
    ap.add_argument("--history", action="store_true", help="查看检索历史")
    args = ap.parse_args()

    if args.history:
        hist = ls.load_history()
        if not hist:
            print("暂无检索历史。")
        for h in hist:
            print(f"{h['time']}  {h['query']}  （{h['count']}条，{','.join(h['sources'])}）")
        return

    if not args.query:
        ap.print_help()
        return

    hints = ls.zh_suggestions(args.query)
    if hints:
        print("中文词提示（建议用英文检索，结果更全）：")
        for zh, en in hints:
            print(f"  {zh} -> {en}")
        print()

    sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    print(f"检索中：{args.query}（源：{', '.join(sources)}）...")
    papers, errors, counts, totals = ls.search_all(
        args.query, sources=sources, max_results=args.max,
        year_from=args.year_from, year_to=args.year_to,
        journal=args.journal, pub_type=args.pub_type)
    for src, err in errors.items():
        print(f"[警告] {src} 检索失败：{err}")
    print("各源总命中：" + " · ".join(f"{k} {v:,}" for k, v in totals.items()))
    print(f"本次取回合并 {len(papers)} 条（已按PMID/DOI去重）\n")

    for i, p in enumerate(papers, 1):
        print(f"{i}. {p.title}")
        print(f"   作者：{'; '.join(p.authors[:6])}{' 等' if len(p.authors) > 6 else ''}")
        print(f"   {p.year or '年份未知'}｜{p.journal or '期刊未知'}｜PMID:{p.pmid or '无'}｜DOI:{p.doi or '无'}｜{p.source}")
        abs_txt = p.abstract or "无摘要"
        print(f"   摘要：{abs_txt[:200]}{'...' if len(abs_txt) > 200 else ''}")
        if p.fulltext_url:
            print(f"   免费全文：{p.fulltext_url}")
        if p.pubmed_url:
            print(f"   PubMed：{p.pubmed_url}")
        if p.doi_url:
            print(f"   DOI原文：{p.doi_url}")
        if p.europepmc_url:
            print(f"   Europe PMC：{p.europepmc_url}")
        print()

    ls.save_history(args.query, len(papers), sources)

    if args.export:
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^\w\-]+", "_", args.query).strip("_")[:40] or "search"
        for fmt in [f.strip() for f in args.export.split(",") if f.strip()]:
            if fmt not in ls.EXPORTERS:
                print(f"[警告] 未知导出格式：{fmt}")
                continue
            ext = ls.EXPORTERS[fmt][1]
            path = out_dir / f"{slug}.{ext}"
            path.write_text(ls.export_papers(papers, fmt, args.query), encoding="utf-8-sig" if fmt == "csv" else "utf-8")
            print(f"已导出 {fmt}：{path}")


if __name__ == "__main__":
    main()
