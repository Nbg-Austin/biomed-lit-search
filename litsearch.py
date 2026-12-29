#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生物医药文献检索核心库：PubMed / Europe PMC / Crossref / OpenAlex / bioRxiv·medRxiv预印本，免key，标准库实现。"""
import csv
import io
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, asdict
from pathlib import Path

EMAIL = "your-email@example.com"
UA = f"BiomedLitSearch/1.0 (mailto:{EMAIL})"
BASE = Path(__file__).resolve().parent
HISTORY_FILE = BASE / "history.json"

# 中文关键词提示：常见生物医药中文词 -> 英文检索词（仅提示，不自动改写用户输入）
ZH_HINTS = {
    "重组蛋白": "recombinant protein", "蛋白表达": "protein expression",
    "疫苗": "vaccine", "抗体": "antibody", "单克隆抗体": "monoclonal antibody",
    "基因编辑": "gene editing", "递送": "delivery", "肿瘤": "tumor OR cancer",
    "癌症": "cancer", "免疫治疗": "immunotherapy", "细胞治疗": "cell therapy",
    "干细胞": "stem cell", "发酵": "fermentation", "纯化": "purification",
    "酶": "enzyme", "抗生素": "antibiotic", "病毒": "virus", "细菌": "bacteria",
    "临床试验": "clinical trial", "药物": "drug", "靶点": "target",
    "测序": "sequencing", "转录组": "transcriptome", "蛋白质组": "proteomics",
    "代谢": "metabolism", "糖尿病": "diabetes", "阿尔茨海默": "Alzheimer",
    "帕金森": "Parkinson", "肝炎": "hepatitis", "新冠": "COVID-19",
    "流感": "influenza", "艾滋病": "HIV", "结核": "tuberculosis",
    "生物制药": "biopharmaceutical", "制剂": "formulation", "冻干": "lyophilization",
    "质粒": "plasmid", "载体": "vector", "转染": "transfection",
    "细胞培养": "cell culture", "培养基": "culture medium", "层析": "chromatography",
    "电泳": "electrophoresis", "质谱": "mass spectrometry", "结晶": "crystallization",
    "毒性": "toxicity", "药代动力学": "pharmacokinetics", "生物标志物": "biomarker",
    "耐药": "drug resistance", "纳米": "nanoparticle", "脂质体": "liposome",
    "外泌体": "exosome", "类器官": "organoid", "器官芯片": "organ-on-chip",
    "合成生物学": "synthetic biology", "代谢工程": "metabolic engineering",
}


def zh_suggestions(query: str) -> list:
    """返回命中的中文词英文对照提示。"""
    return [(zh, en) for zh, en in ZH_HINTS.items() if zh in query]


@dataclass
class Paper:
    title: str = ""
    authors: list = field(default_factory=list)
    year: str = ""
    journal: str = ""
    pmid: str = ""
    doi: str = ""
    abstract: str = ""
    pub_types: list = field(default_factory=list)
    source: str = ""
    url: str = ""
    pmcid: str = ""
    europepmc_id: str = ""
    europepmc_source: str = ""
    pubmed_url: str = ""
    doi_url: str = ""
    europepmc_url: str = ""
    fulltext_url: str = ""      # 仅合法开放获取（OA）全文直达
    is_open_access: bool = False
    is_preprint: bool = False   # 预印本：未经同行评审
    citations: int = 0          # 被引次数（OpenAlex 提供时）

    def key(self):
        if self.pmid:
            return ("pmid", self.pmid.strip())
        if self.doi:
            return ("doi", self.doi.strip().lower())
        return ("title", re.sub(r"\W+", "", self.title.lower())[:80])


def _get(url: str, timeout=30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, text/xml"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def finalize_links(p: Paper) -> Paper:
    """由 PMID/DOI/PMCID/Europe PMC id 派生各页链接；免费全文只认合法 OA。"""
    if p.pmcid and not p.pmcid.upper().startswith("PMC"):
        p.pmcid = "PMC" + p.pmcid
    if p.pmid and not p.pubmed_url:
        p.pubmed_url = f"https://pubmed.ncbi.nlm.nih.gov/{p.pmid}/"
    if p.doi and not p.doi_url:
        p.doi_url = f"https://doi.org/{p.doi}"
    if not p.europepmc_url:
        if p.europepmc_id and p.europepmc_source:
            p.europepmc_url = f"https://europepmc.org/article/{p.europepmc_source}/{p.europepmc_id}"
        elif p.pmcid:
            p.europepmc_url = f"https://europepmc.org/articles/{p.pmcid}"
        elif p.pmid:
            p.europepmc_url = f"https://europepmc.org/article/MED/{p.pmid}"
    if p.pmcid and not p.fulltext_url:
        # PMC 全文页本身即合法免费全文
        p.fulltext_url = f"https://pmc.ncbi.nlm.nih.gov/articles/{p.pmcid}/"
        p.is_open_access = True
    if p.fulltext_url:
        p.is_open_access = True
    p.url = p.fulltext_url or p.doi_url or p.pubmed_url or p.europepmc_url or p.url
    return p


# ---------- PubMed E-utilities ----------
def search_pubmed(query, max_results=20, year_from="", year_to="", pub_type=""):
    term = query
    if year_from or year_to:
        term += f" AND ({year_from or '1900'}:{year_to or '3000'}[dp])"
    if pub_type:
        term += f' AND "{pub_type}"[pt]'
    params = urllib.parse.urlencode({
        "db": "pubmed", "term": term, "retmax": max_results,
        "retmode": "json", "sort": "relevance", "tool": "biomed-lit-search", "email": EMAIL,
    })
    data = json.loads(_get(f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?{params}"))
    esearch = data.get("esearchresult", {})
    total = int(esearch.get("count") or 0)  # 总命中（非本次取回条数）
    ids = esearch.get("idlist", [])
    if not ids:
        return [], total
    time.sleep(0.4)  # 礼貌限速：无key每秒<=3次
    params2 = urllib.parse.urlencode({
        "db": "pubmed", "id": ",".join(ids), "retmode": "xml",
        "tool": "biomed-lit-search", "email": EMAIL,
    })
    xml = _get(f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?{params2}")
    root = ET.fromstring(xml)
    papers = []
    for art in root.findall(".//PubmedArticle"):
        p = Paper(source="PubMed")
        pmid_el = art.find(".//PMID")
        p.pmid = pmid_el.text if pmid_el is not None else ""
        title_el = art.find(".//ArticleTitle")
        p.title = _clean("".join(title_el.itertext())) if title_el is not None else ""
        for au in art.findall(".//AuthorList/Author"):
            last = au.findtext("LastName", "")
            init = au.findtext("Initials", "")
            coll = au.findtext("CollectiveName", "")
            name = coll or _clean(f"{last} {init}")
            if name:
                p.authors.append(name)
        p.journal = _clean(art.findtext(".//Journal/Title", "") or art.findtext(".//Journal/ISOAbbreviation", ""))
        p.year = art.findtext(".//JournalIssue/PubDate/Year", "") or ""
        if not p.year:
            md = art.findtext(".//JournalIssue/PubDate/MedlineDate", "")
            m = re.search(r"\d{4}", md or "")
            p.year = m.group(0) if m else ""
        abs_parts = []
        for ab in art.findall(".//Abstract/AbstractText"):
            label = ab.get("Label", "")
            txt = _clean("".join(ab.itertext()))
            abs_parts.append(f"{label}: {txt}" if label else txt)
        p.abstract = " ".join(abs_parts)
        for el in art.findall(".//ELocationID"):
            if el.get("EIdType") == "doi":
                p.doi = (el.text or "").strip()
        # 只取文章自身的 ArticleIdList（在 PubmedData 下），
        # 不能用 .// 全文搜——参考文献列表里也有 ArticleIdList，会抓错 PMC。
        for el in art.findall("./PubmedData/ArticleIdList/ArticleId"):
            if el.get("IdType") == "doi" and not p.doi:
                p.doi = (el.text or "").strip()
            elif el.get("IdType") == "pmc":
                p.pmcid = (el.text or "").strip()
        p.pub_types = [_clean("".join(pt.itertext())) for pt in art.findall(".//PublicationTypeList/PublicationType")]
        papers.append(finalize_links(p))
    return papers, total


# ---------- Europe PMC ----------
def search_europepmc(query, max_results=20, year_from="", year_to="", pub_type=""):
    q = query
    if year_from or year_to:
        q += f" AND FIRST_PDATE:[{year_from or '1900'}-01-01 TO {year_to or '3000'}-12-31]"
    if pub_type:
        q += f' AND PUB_TYPE:"{pub_type}"'
    params = urllib.parse.urlencode({
        "query": q, "format": "json", "pageSize": max_results,
        "resultType": "core", "email": EMAIL,
    })
    data = json.loads(_get(f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?{params}"))
    total = int(data.get("hitCount") or 0)  # 总命中
    papers = []
    for r in data.get("resultList", {}).get("result", []):
        p = Paper(source="Europe PMC")
        p.title = _clean(re.sub(r"<[^>]+>", "", r.get("title", "")))
        p.authors = [a.strip() for a in (r.get("authorString", "") or "").split(",") if a.strip()]
        p.year = str(r.get("pubYear", "") or "")
        p.journal = _clean((r.get("journalInfo", {}) or {}).get("journal", {}).get("title", ""))
        p.pmid = str(r.get("pmid", "") or "")
        p.doi = (r.get("doi", "") or "").strip()
        p.abstract = _clean(re.sub(r"<[^>]+>", "", r.get("abstractText", "") or ""))
        p.pub_types = (r.get("pubTypeList", {}) or {}).get("pubType", []) or []
        p.pmcid = str(r.get("pmcid", "") or "")
        p.europepmc_id = str(r.get("id", "") or "")
        p.europepmc_source = str(r.get("source", "") or "")
        p.is_open_access = str(r.get("isOpenAccess", "")).upper() == "Y"
        # 免费全文：只取 availabilityCode 为 OA（开放获取）/F（免费）的链接，
        # 优先 Europe PMC html，其次 pdf，再其他；Subscription required 一律不算。
        ft = ((r.get("fullTextUrlList", {}) or {}).get("fullTextUrl", []) or [])
        free = [x for x in ft if str(x.get("availabilityCode", "")).upper() in ("OA", "F") and x.get("url")]
        free.sort(key=lambda x: (0 if x.get("site") == "Europe_PMC" else 1,
                                 0 if x.get("documentStyle") == "html" else 1))
        if free:
            p.fulltext_url = free[0]["url"]
            p.is_open_access = True
        papers.append(finalize_links(p))
    return papers, total


# ---------- Crossref ----------
def search_crossref(query, max_results=20, year_from="", year_to="", pub_type=""):
    params = {
        "query.bibliographic": query, "rows": max_results,
        "select": "title,author,published,container-title,DOI,abstract,type,URL,link,license",
        "mailto": EMAIL,
    }
    filters = []
    if year_from:
        filters.append(f"from-pub-date:{year_from}-01-01")
    if year_to:
        filters.append(f"until-pub-date:{year_to}-12-31")
    if pub_type:
        filters.append(f"type:{pub_type}")
    if filters:
        params["filter"] = ",".join(filters)
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode(params)
    data = json.loads(_get(url))
    total = int((data.get("message") or {}).get("total-results") or 0)  # 总命中
    papers = []
    for r in data.get("message", {}).get("items", []):
        p = Paper(source="Crossref")
        p.title = _clean((r.get("title") or [""])[0])
        for au in r.get("author", []) or []:
            name = _clean(f"{au.get('family','')} {au.get('given','')}")
            if name:
                p.authors.append(name)
        parts = ((r.get("published", {}) or {}).get("date-parts") or [[None]])[0]
        p.year = str(parts[0]) if parts and parts[0] else ""
        p.journal = _clean((r.get("container-title") or [""])[0])
        p.doi = (r.get("DOI", "") or "").strip()
        p.abstract = _clean(re.sub(r"<[^>]+>", "", r.get("abstract", "") or ""))
        p.pub_types = [r.get("type", "")] if r.get("type") else []
        p.url = r.get("URL", "") or (f"https://doi.org/{p.doi}" if p.doi else "")
        # Crossref link 多为 TDM/相似度检测链接，未必免费；只有许可证为
        # CC 等开放许可时才标免费全文，且排除 similarity-checking 链接。
        lic_urls = [(lic.get("URL", "") or "").lower() for lic in (r.get("license") or [])]
        is_cc = any("creativecommons.org" in u or "openaccess" in u for u in lic_urls)
        if is_cc:
            links = [x for x in (r.get("link") or [])
                     if x.get("URL") and x.get("intended-application") != "similarity-checking"]
            links.sort(key=lambda x: 0 if "html" in (x.get("content-type", "") or "") else 1)
            if links:
                p.fulltext_url = links[0]["URL"]
                p.is_open_access = True
            elif p.doi:
                # CC 许可但无直达 link：DOI 页即免费原文
                p.fulltext_url = f"https://doi.org/{p.doi}"
                p.is_open_access = True
        # 过滤补充材料等非文献条目（无作者无期刊的component）
        if p.title and not (r.get("type") == "component" and not p.authors):
            papers.append(finalize_links(p))
    return papers, total





# ---------- OpenAlex ----------
def _openalex_abstract(inv):
    if not inv:
        return ""
    words = {}
    for w, positions in inv.items():
        for pos in positions:
            words[pos] = w
    return _clean(" ".join(words[i] for i in sorted(words)))


def search_openalex(query, max_results=20, year_from="", year_to="", pub_type=""):
    params = {"search": query, "per-page": max_results, "mailto": EMAIL,
              "select": "id,doi,title,authorships,publication_year,primary_location,"
                        "abstract_inverted_index,type,open_access,best_oa_location,ids,cited_by_count"}
    filters = []
    if year_from:
        filters.append(f"from_publication_date:{year_from}-01-01")
    if year_to:
        filters.append(f"to_publication_date:{year_to}-12-31")
    if pub_type and "-" in pub_type:
        filters.append(f"type:{pub_type}")
    if filters:
        params["filter"] = ",".join(filters)
    url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
    data = json.loads(_get(url))
    total = int((data.get("meta") or {}).get("count") or 0)  # 总命中
    papers = []
    for r in data.get("results", []) or []:
        p = Paper(source="OpenAlex")
        p.title = _clean(r.get("title") or "")
        for au in r.get("authorships") or []:
            name = _clean(((au.get("author") or {}).get("display_name")) or "")
            if name:
                p.authors.append(name)
        p.year = str(r.get("publication_year") or "")
        loc = r.get("primary_location") or {}
        p.journal = _clean(((loc.get("source") or {}).get("display_name")) or "")
        doi = (r.get("doi") or "").strip()
        p.doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
        ids = r.get("ids") or {}
        pmid = ids.get("pmid") or ""
        p.pmid = pmid.rstrip("/").split("/")[-1] if pmid else ""
        pmcid = ids.get("pmcid") or ""
        p.pmcid = pmcid.rstrip("/").split("/")[-1] if pmcid else ""
        p.abstract = _openalex_abstract(r.get("abstract_inverted_index"))
        p.pub_types = [r.get("type")] if r.get("type") else []
        p.citations = int(r.get("cited_by_count") or 0)
        oa = r.get("open_access") or {}
        best = r.get("best_oa_location") or {}
        if oa.get("is_oa"):
            p.is_open_access = True
            p.fulltext_url = best.get("pdf_url") or best.get("landing_page_url") or oa.get("oa_url") or ""
        p.url = loc.get("landing_page_url") or ""
        if p.title:
            papers.append(finalize_links(p))
    return papers, total


# ---------- bioRxiv / medRxiv 预印本（经 Europe PMC PPR 源，官方索引） ----------
def search_preprints(query, max_results=20, year_from="", year_to="", pub_type=""):
    q = f'({query}) AND SRC:PPR AND (PUBLISHER:"bioRxiv" OR PUBLISHER:"medRxiv")'
    if year_from or year_to:
        q += f" AND FIRST_PDATE:[{year_from or '1900'}-01-01 TO {year_to or '3000'}-12-31]"
    params = urllib.parse.urlencode({
        "query": q, "format": "json", "pageSize": max_results,
        "resultType": "core", "email": EMAIL,
    })
    data = json.loads(_get(f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?{params}"))
    total = int(data.get("hitCount") or 0)  # 总命中
    papers = []
    for r in data.get("resultList", {}).get("result", []):
        p = Paper(source="bioRxiv/medRxiv")
        p.title = _clean(re.sub(r"<[^>]+>", "", r.get("title", "")))
        p.authors = [a.strip() for a in (r.get("authorString", "") or "").split(",") if a.strip()]
        p.year = str(r.get("pubYear", "") or "")
        p.journal = "bioRxiv/medRxiv 预印本"
        p.doi = (r.get("doi", "") or "").strip()
        p.abstract = _clean(re.sub(r"<[^>]+>", "", r.get("abstractText", "") or ""))
        p.pub_types = ["Preprint（预印本，未同行评审）"]
        p.is_preprint = True
        p.europepmc_id = str(r.get("id", "") or "")
        p.europepmc_source = str(r.get("source", "") or "")
        # 预印本全文在服务器免费公开，DOI页即全文
        if p.doi:
            p.fulltext_url = f"https://doi.org/{p.doi}"
            p.is_open_access = True
        if p.title:
            papers.append(finalize_links(p))
    return papers, total


SOURCES = {"pubmed": search_pubmed, "europepmc": search_europepmc, "crossref": search_crossref,
           "openalex": search_openalex, "preprints": search_preprints}
SOURCE_NAMES = {"pubmed": "PubMed", "europepmc": "Europe PMC", "crossref": "Crossref",
                "openalex": "OpenAlex", "preprints": "bioRxiv/medRxiv"}
ALL_SOURCES = tuple(SOURCES.keys())


def dedupe(papers):
    """按PMID/DOI/标题去重，保留信息更全的一条（有摘要优先），合并来源标注。"""
    seen = {}
    order = []
    for p in papers:
        k = p.key()
        # DOI与PMID交叉去重：再查一遍已有条目的doi/pmid
        alt = None
        if k not in seen:
            for ek, ep in seen.items():
                if (p.doi and ep.doi and p.doi.lower() == ep.doi.lower()) or \
                   (p.pmid and ep.pmid and p.pmid == ep.pmid):
                    alt = ek
                    break
        k = alt or k
        if k not in seen:
            seen[k] = p
            order.append(k)
        else:
            old = seen[k]
            if old.source != p.source and p.source not in old.source:
                old.source += " + " + p.source
            # 补齐缺失字段（含链接；任一源确认 OA 即保留免费全文）
            for f in ("abstract", "doi", "pmid", "journal", "year", "url", "pmcid",
                      "europepmc_id", "europepmc_source", "pubmed_url", "doi_url",
                      "europepmc_url", "fulltext_url"):
                if not getattr(old, f) and getattr(p, f):
                    setattr(old, f, getattr(p, f))
            old.is_open_access = old.is_open_access or p.is_open_access
            old.is_preprint = old.is_preprint and p.is_preprint
            old.citations = max(old.citations, p.citations)
            finalize_links(old)
            if len(p.authors) > len(old.authors):
                old.authors = p.authors
            if len(p.abstract) > len(old.abstract):
                old.abstract = p.abstract
    return [seen[k] for k in order]


def search_all(query, sources=ALL_SOURCES, max_results=20,
               year_from="", year_to="", journal="", pub_type=""):
    """多源检索。返回 (papers, errors字典, counts各源取回条数, totals各源总命中)。journal为本地过滤。"""
    all_papers, errors, counts, totals = [], {}, {}, {}
    def run(s):
        fn = SOURCES.get(s)
        if not fn:
            return s, [], None, None
        pt = pub_type
        if s in ("crossref", "openalex") and pub_type and "-" not in pub_type:
            pt = ""
        if s == "preprints":
            pt = ""
        try:
            res, total = fn(query, max_results=max_results, year_from=year_from, year_to=year_to, pub_type=pt)
            return s, res, None, total
        except Exception as e:
            return s, [], f"{type(e).__name__}: {e}", None
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=5) as ex:
        for s, res, err, total in ex.map(run, list(sources)):
            all_papers.extend(res)
            counts[SOURCE_NAMES.get(s, s)] = len(res)
            if total is not None:
                totals[SOURCE_NAMES.get(s, s)] = total
            if err:
                errors[SOURCE_NAMES.get(s, s)] = err
    papers = dedupe(all_papers)
    if journal:
        papers = [p for p in papers if journal.lower() in p.journal.lower()]
    if pub_type and "-" not in pub_type:
        papers = [p for p in papers
                  if any(pub_type.lower() in t.lower() for t in p.pub_types)
                  or "Crossref" in p.source or "OpenAlex" in p.source]  # 类型体系不同，不过滤掉
    return papers, errors, counts, totals


# ---------- 导出 ----------
def _bibtex_key(p, idx):
    first = re.sub(r"[^A-Za-z]", "", (p.authors[0].split()[0] if p.authors else "anon")) or "anon"
    return f"{first}{p.year or 'nd'}_{idx}"


def to_bibtex(papers):
    out = []
    for i, p in enumerate(papers, 1):
        fields = [f"  title = {{{p.title}}}"]
        if p.authors:
            fields.append(f"  author = {{{' and '.join(p.authors)}}}")
        if p.journal:
            fields.append(f"  journal = {{{p.journal}}}")
        if p.year:
            fields.append(f"  year = {{{p.year}}}")
        if p.doi:
            fields.append(f"  doi = {{{p.doi}}}")
        if p.pmid:
            fields.append(f"  pmid = {{{p.pmid}}}")
        if p.pmcid:
            fields.append(f"  pmcid = {{{p.pmcid}}}")
        if p.url:
            fields.append(f"  url = {{{p.url}}}")
        if p.fulltext_url and p.fulltext_url != p.url:
            fields.append(f"  note = {{Free full text: {p.fulltext_url}}}")
        if p.abstract:
            fields.append(f"  abstract = {{{p.abstract}}}")
        out.append("@article{" + _bibtex_key(p, i) + ",\n" + ",\n".join(fields) + "\n}")
    return "\n\n".join(out) + ("\n" if out else "")


def to_csv(papers):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["序号", "标题", "作者", "年份", "期刊", "PMID", "DOI", "PMCID", "文献类型", "来源",
                "PubMed链接", "DOI链接", "EuropePMC链接", "免费全文链接", "开放获取", "摘要"])
    for i, p in enumerate(papers, 1):
        w.writerow([i, p.title, "; ".join(p.authors), p.year, p.journal, p.pmid, p.doi, p.pmcid,
                    "; ".join(p.pub_types), p.source, p.pubmed_url, p.doi_url,
                    p.europepmc_url, p.fulltext_url, "是" if p.is_open_access else "否",
                    p.abstract or "无摘要"])
    return buf.getvalue()


def to_markdown(papers, query=""):
    lines = [f"# 文献检索结果：{query}" if query else "# 文献检索结果", "",
             f"共 {len(papers)} 条（已去重）", ""]
    for i, p in enumerate(papers, 1):
        lines.append(f"## {i}. {p.title}")
        lines.append("")
        lines.append(f"- 作者：{'; '.join(p.authors) if p.authors else '未知'}")
        lines.append(f"- 年份：{p.year or '未知'}｜期刊：{p.journal or '未知'}")
        lines.append(f"- PMID：{p.pmid or '无'}｜DOI：{p.doi or '无'}")
        lines.append(f"- 类型：{'; '.join(p.pub_types) if p.pub_types else '未知'}｜来源：{p.source}")
        links = []
        if p.fulltext_url:
            links.append(f"[免费全文]({p.fulltext_url})")
        if p.pubmed_url:
            links.append(f"[PubMed]({p.pubmed_url})")
        if p.doi_url:
            links.append(f"[DOI原文]({p.doi_url})")
        if p.europepmc_url:
            links.append(f"[Europe PMC]({p.europepmc_url})")
        if links:
            lines.append("- 链接：" + " ｜ ".join(links))
        lines.append("")
        lines.append(f"**摘要**：{p.abstract if p.abstract else '无摘要'}")
        lines.append("")
    return "\n".join(lines)


EXPORTERS = {"bibtex": (to_bibtex, "bib"), "csv": (to_csv, "csv"), "markdown": (to_markdown, "md")}


def export_papers(papers, fmt, query=""):
    if fmt == "markdown":
        return to_markdown(papers, query)
    return EXPORTERS[fmt][0](papers)


# ---------- 历史 ----------
def load_history():
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def save_history(query, count, sources):
    hist = load_history()
    hist.insert(0, {"query": query, "count": count, "sources": list(sources),
                    "time": time.strftime("%Y-%m-%d %H:%M:%S")})
    hist = hist[:50]
    HISTORY_FILE.write_text(json.dumps(hist, ensure_ascii=False, indent=2), encoding="utf-8")
    return hist


def paper_to_dict(p):
    d = asdict(p)
    d["abstract"] = p.abstract or "无摘要"
    d["gbt7714"] = gbt7714(p)
    return d


# ---------- 翻译（MyMemory 免费API，带邮箱标识；失败抛错不编造） ----------
def translate(text, langpair="en|zh-CN"):
    text = _clean(text)
    if not text:
        raise ValueError("没有可翻译的文本")
    # MyMemory 单次上限约500字节，长摘要分段
    chunks, cur = [], ""
    for sent in re.split(r"(?<=[.!?。！？])\s+", text):
        if len((cur + " " + sent).encode("utf-8")) > 450 and cur:
            chunks.append(cur)
            cur = sent
        else:
            cur = (cur + " " + sent).strip()
    if cur:
        chunks.append(cur)
    out = []
    for ch in chunks[:8]:  # 最多8段，防额度耗尽
        params = urllib.parse.urlencode({"q": ch, "langpair": langpair, "de": EMAIL})
        data = json.loads(_get(f"https://api.mymemory.translated.net/get?{params}", timeout=20))
        status = str(data.get("responseStatus", ""))
        translated = ((data.get("responseData") or {}).get("translatedText") or "").strip()
        if status != "200" or not translated or "MYMEMORY WARNING" in translated.upper() \
                or "QUERY LENGTH LIMIT" in translated.upper():
            raise RuntimeError("翻译服务额度已用完或暂不可用，请稍后再试")
        out.append(translated)
    return " ".join(out)


def zh_to_en_query(query):
    """中文关键词->英文检索词：词表命中优先拼接，未命中部分走翻译API。返回英文词或空串。"""
    hits = zh_suggestions(query)
    rest = query
    for zh, _ in hits:
        rest = rest.replace(zh, " ")
    rest = _clean(re.sub(r"[，。；、：,. ;:]", " ", rest))
    parts = [en for _, en in hits]
    if rest and re.search(r"[\u4e00-\u9fff]", rest):
        try:
            parts.append(translate(rest, "zh-CN|en"))
        except Exception:
            pass
    elif rest:
        parts.append(rest)
    return _clean(" ".join(parts))


# ---------- 猜你想搜 ----------
HOT_TOPICS = [
    ("CRISPR基因编辑", "CRISPR gene editing"), ("mRNA疫苗", "mRNA vaccine"),
    ("单克隆抗体", "monoclonal antibody"), ("ADC抗体偶联药物", "antibody-drug conjugate"),
    ("CAR-T细胞治疗", "CAR-T cell therapy"), ("重组蛋白表达", "recombinant protein expression"),
    ("免疫治疗", "immunotherapy"), ("脂质纳米颗粒递送", "lipid nanoparticle delivery"),
    ("外泌体", "exosome"), ("类器官", "organoid"),
    ("合成生物学", "synthetic biology"), ("生物标志物", "biomarker"),
]
# 联想词表：中文词表 + 热门 + 常用英文主题词
SUGGEST_POOL = ([f"{zh} {en}" for zh, en in ZH_HINTS.items()]
                + [f"{zh} {en}" for zh, en in HOT_TOPICS]
                + ["CRISPR delivery", "mRNA vaccine", "monoclonal antibody purification",
                   "recombinant protein expression", "antibody-drug conjugate",
                   "CAR-T cell therapy", "lipid nanoparticle", "gene therapy",
                   "protein purification", "fermentation optimization",
                   "clinical trial design", "pharmacokinetics", "drug resistance",
                   "tumor microenvironment", "single-cell sequencing", "proteomics",
                   "vaccine adjuvant", "bispecific antibody", "checkpoint inhibitor"])


def suggest(prefix, history=None, limit=8):
    prefix = _clean(prefix).lower()
    if not prefix:
        return [f"{zh} {en}" for zh, en in HOT_TOPICS[:limit]]
    out = []
    for h in (history or []):
        q = h.get("query", "") if isinstance(h, dict) else str(h)
        if prefix in q.lower() and q not in out:
            out.append(q)
    for item in SUGGEST_POOL:
        if prefix in item.lower() and item not in out:
            out.append(item)
        if len(out) >= limit:
            break
    return out[:limit]


def related_queries(query):
    """结果页相关检索：基于本次关键词扩展。"""
    q = _clean(query)
    if not q:
        return []
    rel = [f"{q} review", f"{q} clinical trial", f"{q} mechanism",
           f"{q} recent advances", f"{q} meta-analysis"]
    en = zh_to_en_query(q) if re.search(r"[\u4e00-\u9fff]", q) else ""
    if en and en.lower() != q.lower():
        rel.insert(0, en)
    return rel


def gbt7714(p):
    """GB/T 7714 期刊文献引用格式。"""
    authors = ", ".join(p.authors[:3]) + (", et al" if len(p.authors) > 3 else "")
    title = p.title.rstrip(".")
    kind = "[EB/OL]" if p.is_preprint else "[J]"
    parts = f"{authors}. {title}{kind}." if authors else f"{title}{kind}."
    if p.journal:
        parts += f" {p.journal},"
    if p.year:
        parts += f" {p.year}."
    if p.doi:
        parts += f" DOI: {p.doi}."
    return _clean(parts)
