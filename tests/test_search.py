#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实测脚本：真实查询五源，验证返回与导出。运行：python3 tests/test_search.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import litsearch as ls

QUERIES = ["CRISPR delivery", "recombinant protein expression", "mRNA vaccine"]


def main():
    ok = True
    for q in QUERIES:
        papers, errors, counts, totals = ls.search_all(q, max_results=10)
        print(f"\n=== {q} ===")
        print(f"结果 {len(papers)} 条；各源总命中：{totals}；失败源：{errors if errors else '无'}")
        assert totals and all(totals[k] >= counts[k] for k in totals), "总命中应>=取回条数"
        for p in papers[:3]:
            print(f"  - [{p.year}] {p.title[:80]} | {p.journal[:40]} | PMID:{p.pmid or '-'} DOI:{p.doi or '-'} | {p.source}")
        if not papers:
            ok = False
            print("  !! 无结果")
        # 导出校验
        bib = ls.to_bibtex(papers)
        csv_text = ls.to_csv(papers)
        md = ls.to_markdown(papers, q)
        assert bib.count("@article{") == len(papers), "BibTeX条数不符"
        assert csv_text.count("\n") >= len(papers), "CSV行数不符"
        assert md.count("## ") == len(papers), "Markdown条数不符"
        # 去重校验
        keys = [p.key() for p in papers]
        assert len(keys) == len(set(keys)), "存在重复条目"
        print(f"  导出校验通过：BibTeX {bib.count('@article{')} 条 / CSV / Markdown {len(papers)} 条；无重复")
    # 中文提示校验
    hints = ls.zh_suggestions("重组蛋白表达")
    print(f"\n中文提示：{hints}")
    assert hints
    print("\n全部测试通过" if ok else "\n有查询无结果，请看上方失败源")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
