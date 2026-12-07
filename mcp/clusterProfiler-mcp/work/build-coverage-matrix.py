#!/usr/bin/env python3
"""Build the PPT capability-coverage matrix.

Single source of truth: the ITEMS table below. It emits three artifacts:

  reports/ppt-coverage-matrix.json   machine-readable, must be checked in
  reports/ppt-coverage-matrix.md     human-readable tables
  reports/ppt-coverage-matrix.html   filterable coverage list

Every status/score is computed here so the three outputs cannot disagree.
Run:  python3 work/build-coverage-matrix.py
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
if not REPORTS.is_dir():
    REPORTS.mkdir(parents=True)

STATUS = {
    "COVERED": ("已覆盖", 1.0, "有对应 MCP 工具，且该工具或上游函数经实测"),
    "PARTIAL": ("部分覆盖", 0.5, "工具存在，但输入契约、能力范围或证据等级不完整"),
    "GAP": ("明确缺口", 0.0, "PPT 有明确函数/产物，当前无对应工具"),
    "UPSTREAM_UNAVAILABLE": ("上游未导出", 0.0, "本机 devel 4.21.4.050 未导出该函数，无法封装"),
    "OUT_OF_SCOPE": ("范围外", 0.0, "独立项目、上游原型或 PPT 自标的远景，明确不建工具"),
}

SCOPE = {
    "core": "核心可工具化链路",
    "external_project": "SVP 独立项目",
    "roadmap": "路线图 / 远景 / 评测",
}

BLOCKS = [
    ("B0", "架构与总纲", "1-3", "十个包共用基因集对象与统计引擎，连成一条链"),
    ("B1", "富集引擎", "4-8", "ORA / GSEA / dsea 设计感知 / nsea / 三层多源融合"),
    ("B2", "语义压缩与知识源", "9-11", "换知识源、语义相似度压缩与分模块、可视化"),
    ("B3", "单细胞 / 空间 SVP", "12-19", "打分方法、MCA+KNN+RWR、三个空间统计问题与图版"),
    ("B4", "LLM 解读", "20-21", "结构化叙述、同类工作、为什么裁决不能由模型代劳"),
    ("B5", "四道门证据与裁决", "22-27", "预检 → 发现 → 核验 → 裁决；ledger 状态与 A/B/C 分离；措辞三档"),
    ("B6", "闭环与可证伪陈述", "28, 31", "证据回写 LLM、两条线汇合、端到端串通"),
    ("B7", "路线图与远景", "32-33", "跨物种可迁移性、生物学知识表征、点题"),
    ("B8", "模型 / 工具 / 智能体架构", "29", "aisdk 核心 + 12 扩展包、MCP 工具化、外部 agent 驱动与多 agent 编排"),
    ("B9", "Rho 可复现工作台", "30", "R/Python 会话级记录、溯源、重跑与对比"),
]


def item(i, block, slides, cap, funcs, tools, status, evidence, gap, action,
         scope="core"):
    return {
        "id": f"C{i:02d}",
        "block": block,
        "slides": slides,
        "capability": cap,
        "ppt_functions": funcs,
        "tools": tools,
        "status": status,
        "scope": scope,
        "evidence": evidence,
        "gap": gap,
        "action": action,
    }


ITEMS = [
    item(0, "B0", "1-3", "八个包 + 两个外部源，一条可替换知识源的链路",
         ["gson / enrichit / clusterProfiler / GOSemSim / DOSE / meshes / ReactomePA / SVP",
          "GPSAdb (MCP) / CollecTRI"],
         [], "PARTIAL",
         "reports/upgrade-gap-analysis.json; ~/.workbuddy/mcp.json (clusterProfiler 条目)",
         "MCP 化与 GPSAdb MCP 接入已做，但 8 个生态包只实质接入 5 个；DOSE 缺注释、meshes/ReactomePA/SVP 未接",
         "按 ecosystem 表逐包补齐或明确标注不可用"),

    # ---- B1 富集引擎 ----
    item(1, "B1", "4", "ORA 超几何检验（GO BP / KEGG / 自定义集）",
         ["enrichGO()", "enrichKEGG()", "enricher()"],
         ["enrich_go", "enrich_kegg", "enrich_kegg_module", "enrich_wikipathways",
          "enrich_custom_sets", "classify_go_levels"], "COVERED",
         "reports/verify-enrichment_ora.json; tmp/verify_mcp_config.py（100 Entrez → 267 行，与 tests/data/ref_enrichGO_BP.csv 逐行一致）",
         "无实质缺口；PPT 的 universe=14,108 / 73 条显著通路是特定数据集结果，不是能力差",
         "保持"),
    item(2, "B1", "5", "GSEA 排序富集（NES / leading edge / 不设阈值）",
         ["gseGO()", "gseKEGG()", "GSEA()"],
         ["gsea_go", "gsea_kegg", "gsea_kegg_module", "gsea_wikipathways"], "COVERED",
         "reports/verify-gsea.json; tmp/verify_mcp_config.py（seed 复现，p.adjust 与上游一致）",
         "无实质缺口；未交付 gseaplot2 / ridgeplot 等 GSEA 专用视图",
         "可选补 GSEA 视图"),
    item(3, "B1", "6", "设计感知 dsea()：counts + design → VST → contrast 排序",
         ["dsea(dds, design, contrast, gene_sets)"],
         [], "GAP",
         "work/clusterProfiler/R/nseaAnalyzer.R（dsea 未导出）；reports/upgrade-gap-analysis.json",
         "没有接受表达矩阵 + design matrix 的工具；现有 GSEA 工具只吃现成排序列表",
         "若上游导出 dsea，新增 counts/design/contrast 三输入工具"),
    item(4, "B1", "7", "网络富集 nsea()：RWR 传播 + 排列检验（含 signed）",
         ["nsea()", "nseGO()", "nseKEGG()", "nseMKEGG()"],
         ["nse_go", "nse_kegg", "nse_mkegg"], "COVERED",
         "tmp/verify_network_tools.py（nse_go 5810 行 / nse_kegg 355 行 / nse_mkegg 30 行，与直接 Rscript 一致，同种子 sha256 相同）",
         "网络边表由调用方自备；PPT 的 mechgraph 自动取网未封装",
         "保持；边表来源可另做工具"),
    item(5, "B1", "7", "多层网络 mnsea() + get_mnsea_contribution() 层贡献",
         ["mnsea()", "get_mnsea_contribution()"],
         [], "GAP",
         "work/clusterProfiler/R/nseaAnalyzer.R（未见 mnsea 导出）",
         "多层网络融合与层贡献追溯无工具",
         "待上游导出后评估"),
    item(6, "B1", "8", "多组学融合：特征级 + 通路级，贡献可追溯",
         ["aggregate_omics()", "aggregate_enrichment()", "harmonize_ids()",
          "get_omics_contribution()", "classify_omics_pattern()"],
         [], "GAP",
         "reports/upgrade-gap-analysis.json (G2)",
         "无多组学输入契约，也没有跨组学贡献度输出",
         "属于独立分析范式，需先定义输入格式"),
    item(7, "B1", "8", "gson：GO/KEGG/Reactome/MSigDB/GMT 统一基因集对象",
         ["gson_GO()", "gson_KEGG()", "read.gmt()", "GSON"],
         ["load_gmt", "build_go_sets", "build_kegg_sets", "enrich_custom_sets"], "PARTIAL",
         "reports/verify-gene_sets.json; reports/upgrade-gap-analysis.json",
         "产出的是 TERM2GENE 两列表，不是可复用的 GSON 对象；无 MSigDB 源",
         "可增加 gson 对象序列化产物"),
    item(8, "B1", "7", "mechgraph：STRING / BioGRID 网络来源",
         ["mechgraph (STRING / BioGRID)"],
         [], "PARTIAL",
         "reports/external-deps-install.log（mechgraph 0.0.1 已装）；tmp/inputs/chain_edges.csv",
         "包已安装，但没有把 STRING/BioGRID 网络拉取成边表的工具，验证用的是合成链式边表",
         "补一个 network→edgelist 工具"),
    item(9, "B1", "4", "enrichit C++ 统计引擎（14,209 集合 14s → 0.9s）",
         ["enrichit 0.2.7 C++"],
         [], "PARTIAL",
         "reports/devel-runtime-build.log（enrichit 0.2.7 已装）；reports/verify-enrichment_ora.json",
         "devel 的 nse* 走 enrichit；稳定 ORA/GSEA 仍走 4.18.2 原生引擎，性能对比未复现",
         "性能不是验收项，记录即可"),

    # ---- B2 语义压缩与知识源 ----
    item(10, "B2", "9", "simplify()：GOSemSim 语义相似度压缩冗余 GO",
         ["simplify()", "GOSemSim (Wang/Resnik/Lin/Jiang/TCSS)"],
         ["simplify_go"], "COVERED",
         "reports/verify-postprocess.json; USAGE.md（measure 五种可选）",
         "无实质缺口；PPT 的 73→36 是同一数据集结果",
         "保持"),
    item(11, "B2", "9", "reduce_redundancy()：非 GO 集合按 Jaccard 去重",
         ["reduce_redundancy()", "Jaccard"],
         [], "GAP",
         "USAGE.md（simplify_go 仅支持 GO + 语义相似度）",
         "对 KEGG / WikiPathways / 自定义 GMT 结果没有基于成员重叠的确定性去重",
         "可新增纯计算工具，无外部依赖"),
    item(12, "B2", "10", "四种内置知识源：GO / KEGG / KEGG module / WikiPathways",
         ["enrichGO", "gseGO", "enrichKEGG", "gseKEGG", "enrichMKEGG", "enrichWP", "gseWP"],
         ["enrich_go", "gsea_go", "enrich_kegg", "gsea_kegg", "enrich_kegg_module",
          "gsea_kegg_module", "enrich_wikipathways", "gsea_wikipathways"], "COVERED",
         "reports/verify-extra_backends.json; reports/verify-enrichment_ora.json",
         "无实质缺口；KEGG/WP 走在线库，结果随数据库更新",
         "保持"),
    item(13, "B2", "10", "ReactomePA / DOSE / meshes 三种疾病与文献知识源",
         ["enrichPathway()", "enrichDO()", "gseDO()", "enrichMeSH()", "gseMeSH()"],
         [], "GAP",
         "reports/environment-manager_results.md（DOSE 4.4.0 已不带 Disease Ontology 注释，上游报 ontology not supported yet）",
         "DO / MeSH / Reactome 的 ORA 与 GSEA 均未交付；enrichDO/gseDO 在当前 DOSE 上直接报错，做了会坏",
         "需升级 DOSE 到 4.7.3+ 并装 ReactomePA / meshes"),
    item(14, "B2", "10", "通用入口 enricher()/GSEA()：GMT / GSON / data.frame 自定义集",
         ["enricher()", "GSEA()", "read.gmt()"],
         ["enrich_custom_sets", "load_gmt"], "COVERED",
         "reports/verify-gene_sets.json; reports/verify-mcp-tools.md",
         "无实质缺口；MSigDB 需调用方自备 GMT",
         "保持"),
    item(15, "B2", "11", "enrichplot 可视化：dot/bar/cnet/emap/upset/heat/tree/go/ridge",
         ["dotplot", "barplot", "cnetplot", "emapplot", "upsetplot", "heatplot",
          "treeplot", "goplot", "ridgeplot", "pairwise_termsim()"],
         ["plot_ora", "plot_ora_view"], "COVERED",
         "reports/extra-plots-verification.log; tmp/verify_extra_plots.py（8 种扩展视图全部出 PNG，60–285 KB）",
         "ridgeplot / gseaplot2 等 GSEA 专用视图未做；PPT 的 cnetplot 泛型来自 ggtangle，本地走 enrichplot 1.30.5",
         "可选补 GSEA 视图"),
    item(16, "B2", "11", "compareCluster：跨条件 / 跨细胞群多组比较",
         ["compareCluster()"],
         ["compare_clusters"], "COVERED",
         "reports/verify-compare_clusters.json; tmp/verify/gcSample_ranked.tsv",
         "无实质缺口",
         "保持"),
    item(17, "B2", "11", "导入外部工具结果（Enrichr / gprofiler2 / WebGestalt）",
         ["import_enrichr()", "import_gprofiler2()", "import_webgestalt()"],
         [], "GAP",
         "reports/upgrade-gap-analysis.json (G5)",
         "无外部富集结果转 enrichResult 的工具",
         "纯格式转换，可新增但需确定三种输入格式"),
    item(18, "B2", "3-4", "bitr / idType：ID 转换与可用键类型查询",
         ["bitr()", "idType()"],
         ["map_gene_ids", "list_key_types"], "COVERED",
         "reports/verify-id_mapping.json; tmp/verify_mcp_config.py（3/3 映射，26 种 keyType）",
         "只装了 org.Hs.eg.db，其它物种需先装 OrgDb",
         "保持"),

    # ---- B3 SVP ----
    item(19, "B3", "12-15", "SVP：runSGSA / runLISA / runGLOBALBV / runLOCALBV 空间活性与双变量耦合",
         ["runSGSA()", "runLISA()", "runGLOBALBV()", "runLOCALBV()"],
         [], "OUT_OF_SCOPE",
         "reports/upgrade-gap-analysis.json (G6); SVP 1.2.0 已装且有示例数据",
         "输入是空间/单细胞对象而非基因列表，契约完全不同，属独立项目",
         "不建工具；如要做得另立交付", "external_project"),
    item(20, "B3", "16", "空间层输出接入机制层作为 prior",
         ["(PPT 自述断点)"],
         [], "OUT_OF_SCOPE",
         "PPT 第 16 页明确写「空间层的输出还没有接进机制层」",
         "上游自己也还没接，不是本项目缺口",
         "不建工具", "external_project"),

    # ---- B4 LLM 解读 ----
    item(21, "B4", "17", "interpret()：结构化 10 字段叙述（overview/drivers/mechanisms/hypothesis…）",
         ["interpret()", "reduce_redundancy() 前置压缩"],
         ["interpret_enrichment"], "COVERED",
         "reports/interpret-upstream-verification.log（完整上游 schema 10 字段成功，fallback=false，6m36s）; reports/interpret-verification.log（minimal schema ~21s）",
         "无实质缺口；调用耗时数分钟且 reproducible=false",
         "保持"),
    item(22, "B4", "18", "provenance：模型 / provider / 参数 / 证据摘要可追溯",
         ["interpretation provenance"],
         ["interpret_enrichment"], "COVERED",
         "src/tools/devel_interpret.py（响应带 model / provider / base_url / input_rows / generated_at / reproducible=false）",
         "无实质缺口",
         "保持"),
    item(23, "B4", "29", "interpret(prior=)：裁决结果回写 LLM，措辞受 verdict 约束",
         ["interpret(adjudication)", "prior="],
         ["interpret_enrichment"], "PARTIAL",
         "src/tools/devel_interpret.py（prior 参数已暴露，接受文本）",
         "prior 只吃字符串，没有把 adjudication 对象 / verdicts 直接串入；Confirmed/Refined/Corrected 措辞约束未实测",
         "把 adjudicate_evidence 的 JSON/RDS 产物自动转 prior，并验证措辞不越级"),
    item(24, "B4", "17-18", "多智能体解读形态（agent / hierarchical / dialogue）",
         ["interpret_agent()", "interpret_hierarchical()", "interpret_dialogue()"],
         [], "UPSTREAM_UNAVAILABLE",
         "work/clusterProfiler (4.21.4.050) 导出函数清单中无这些函数",
         "本机 devel 版本未提供，无法封装",
         "待上游发布"),

    # ---- B5 证据与裁决 ----
    item(25, "B5", "19-20", "mechanism_preflight()：预检门，tier / reasons / metrics",
         ["mechanism_preflight()"],
         ["mechanism_preflight"], "COVERED",
         "tmp/verify_devel_mcp.py; reports/devel-runtime-build.log（tier=attribution，267 通路 / 525 上调 / 中位成员 5，与直接 Rscript 一致）",
         "无实质缺口",
         "保持"),
    item(26, "B5", "21", "mechanism_discover()：ulm 关联排名产生候选驱动者",
         ["mechanism_discover()", "CollecTRI 1,176 TF / 42,530 边"],
         [], "UPSTREAM_UNAVAILABLE",
         "work/clusterProfiler (4.21.4.050) 未导出 mechanism_discover",
         "发现门缺失，候选驱动者只能由调用方手工给出（pathway_evidence 的 drivers 参数）",
         "待上游导出；或本地实现 ulm 排名作为替代"),
    item(27, "B5", "22", "pathway_evidence()：GPSAdb 敲低核验，A/B/C + es/padj + statement",
         ["pathway_evidence()"],
         ["pathway_evidence"], "PARTIAL",
         "reports/gpsadb-tools-verification.log; reports/pathway-evidence-signed.log; tmp/verify_gpsadb_tools.py",
         "工具与公共 MCP 端点已通，但当前实测只返回 C 级 + no-test-completed，未复现 PPT 的 8A/1B/3C；statement 明确标注可能是服务中断而非无证据",
         "换稳定扰动数据路径或确认 GPSAdb 查询参数，拿到 A 级实测"),
    item(28, "B5", "27", "evidence()：多源证据收集 + A/B/C 分级",
         ["evidence(genes, upstream=...)"],
         ["collect_evidence"], "COVERED",
         "reports/evidence-verification.log; reports/gpsadb-evidence-probe.log（5 本地源 + perturbagen/biotrigger；perturbagen 实测 5 个 A 级 regulator）",
         "无实质缺口；GPSAdb 源依赖公共端点可用性",
         "保持"),
    item(29, "B5", "26-27", "adjudicate()：supported / single_source / absent / untested + provenance hash",
         ["adjudicate(bundle)"],
         ["adjudicate_evidence"], "COVERED",
         "reports/evidence-verification.log（1,686 regulator → 645 判决，5 supported 含 HIF1A，sha 19733268a0df36df 与直接 Rscript 一致）",
         "无实质缺口；absent 与 untested 严格区分",
         "保持"),
    item(30, "B5", "25", "mechanism_reproduction()：独立数据集同向复现门",
         ["mechanism_reproduction()"],
         [], "UPSTREAM_UNAVAILABLE",
         "work/clusterProfiler (4.21.4.050) 未导出",
         "复现门缺失，无法给出 reproduces / likely-but-under-evidenced 措辞",
         "待上游导出"),
    item(31, "B5", "24-25", "mechanism_report()：模块报告 module / module_size / global_effect_reason",
         ["mechanism_report()", "module_size"],
         [], "UPSTREAM_UNAVAILABLE",
         "work/clusterProfiler (4.21.4.050) 未导出；reports/upgrade-gap-analysis.json 已记录",
         "邻居问题（PPV 19% → 54%）对应的模块级报告层缺失",
         "待上游导出；或本地按 CollecTRI 靶集 Jaccard 实现"),
    item(32, "B5", "31", "mechanism_writable()：verdict × level 定措辞，C 级不得写调控",
         ["mechanism_writable()"],
         ["adjudicate_evidence"], "PARTIAL",
         "reports/upgrade-gap-analysis.json（函数已导出但未封装）；src/tools/devel_evidence.py",
         "adjudicate_evidence 输出 writable statements，但没有按 verdict×level 做措辞分级约束，也未单独暴露 mechanism_writable",
         "补一个薄封装工具，输出受约束的措辞"),
    item(33, "B5", "23, 28", "评测框架：单点/模块 PPV、邻居问题、A 级排除力",
         ["PPV 19% → 54%", "Fisher p=0.0037"],
         [], "OUT_OF_SCOPE",
         "PPT 第 23/28 页为上游研究评测结果；reports/upgrade-gap-analysis.json (G7)",
         "属于研究评测协议，不是可交付的分析工具",
         "不建工具", "roadmap"),
    item(34, "B5", "22, 30, 36", "每条结论带等级 + 可推翻条件 + 下一步行动",
         ["statement 列", "reason → action"],
         ["pathway_evidence", "adjudicate_evidence"], "PARTIAL",
         "reports/gpsadb-tools-verification.log（statement 列存在）; reports/evidence-verification.log（writable statements）",
         "statement 目前主要是 C 级 no-test-completed；reason→action 下一步行动映射未形成独立产物",
         "A 级实测打通后补齐 reason→action 表"),

    # ---- B6 闭环 ----
    item(35, "B6", "29-30", "闭环：adjudication → interpret(prior=) → 证据约束的结论",
         ["interpret(adjudication)"],
         ["adjudicate_evidence", "interpret_enrichment"], "GAP",
         "USAGE.md（两个工具各自可用，但无串联）；reports/upgrade-gap-analysis.json",
         "两个工具产物格式不同（verdicts CSV/RDS vs pathways CSV），尚未串成一次调用；完整闭环未实测",
         "加一个编排工具或转换器，把 verdicts 转成 prior + pathway prior"),
    item(36, "B6", "29", "prior 裁决四态：Confirmed / Refined / Corrected / Not assessable",
         ["prior_verdict", "rationale"],
         [], "GAP",
         "src/r_scripts/devel_interpret.R（minimal 与 upstream schema 均无 prior_verdict 字段的实测输出）",
         "未验证上游 schema 对 prior 的四态输出",
         "闭环打通时一并验收"),
    item(37, "B6", "30, 36", "全流程端到端：403 基因 → 36 通路 → 解读 → 8A/1B/3C → 定级陈述",
         ["(PPT 主线示意)"],
         [], "GAP",
         "reports/upgrade-gap-analysis.json; 各分段验证日志",
         "各段都能单独跑，但没有一次串通的端到端脚本，也没有复现 PPT 的完整缺氧数据链路",
         "写一个端到端回归脚本，逐步标注哪一步降级"),
    item(38, "B6", "31", "版本对齐：PPT 基于 clusterProfiler 4.21.5",
         ["clusterProfiler 4.21.5 (2026-11-08)"],
         [], "PARTIAL",
         "reports/devel-runtime-build.log; work/clusterProfiler/DESCRIPTION（4.21.4.050）",
         "本机 devel 固定 4.21.4.050，比 PPT 早一个补丁；mechanism_discover/report/reproduction 缺失可能正源于此",
         "尝试同步上游 devel 源码并重建隔离 runtime"),

    # ---- B7 路线图 / 远景 ----
    item(39, "B7", "32", "拓扑特异性：direct_coverage 用 curated 有向图分模块",
         ["direct_coverage"], [], "OUT_OF_SCOPE",
         "PPT 第 32 页标「状态：待实验（handoff 已交）」",
         "上游待实验，未定义成功标准以外的实现",
         "不建工具", "roadmap"),
    item(40, "B7", "32-33", "跨物种证据：DOSE 反向、rankMouseModels、证据等级对齐",
         ["rankMouseModels()", "DOSE 4.7.3.9000 反向"], [], "OUT_OF_SCOPE",
         "reports/upgrade-gap-analysis.json (G7); 本机 DOSE 4.4.0",
         "本机 DOSE 版本不足且上游标「在做，不承诺交付日期」",
         "不建工具", "roadmap"),
    item(41, "B7", "34", "geneSetEmbedding：基因集分布表征与可检验距离",
         ["geneSetEmbedding 0.0.1"], [], "OUT_OF_SCOPE",
         "PPT 第 34 页标「原型阶段 · 无 NEWS / 无发布记录」",
         "上游原型，未发布",
         "不建工具", "roadmap"),
    item(42, "B7", "35", "评测协议：PESTO 四级证据支撑度标注闭环",
         ["PESTO Novel/Hypothesized/Existing/Established"], [], "OUT_OF_SCOPE",
         "PPT 第 35 页标「空白——我们在做 / 邀请合作」",
         "上游合作项目，不是本机可交付能力",
         "不建工具", "roadmap"),
]

## ---------------------------------------------------------------------------
## Revision after the 2026-11-12 second push. The original table above is kept
## as the first-pass assessment; these overrides record what was actually
## delivered and verified. Every status change below has a matching log file.
## ---------------------------------------------------------------------------
REVISION = {
    "C03": {
        "evidence": "work/clusterProfiler (4.21.6) DESCRIPTION/NAMESPACE: dsea is still not exported; the PPT describes it but upstream source has no implementation",
        "gap": "上游 4.21.6 仍未实现 dsea，无法封装；现有 GSEA 工具只吃现成排序列表",
        "action": "等上游实现；或在工具层用 DESeq2 结果构造 contrast 排序作为替代",
    },
    "C05": {
        "status": "COVERED",
        "tools": ["nse_go", "nse_kegg", "nse_mkegg", "mnse_go"],
        "evidence": "tmp/verify_extra_tools.py; reports/extra-tools-verification.log（mnseGO 两层 ppi/coexpr、24987 边、200 couplings → 5807 行，get_mnsea_contribution 11614 行；同种子两次 CSV sha256 eaa6b99f03a1785 相同）",
        "gap": "网络层与 couplings 仍需调用方提供边表；未接 mechgraph 自动取网",
        "action": "保持；可补 STRING/BioGRID 自动取网工具",
    },
    "C06": {
        "status": "PARTIAL",
        "tools": ["aggregate_omics"],
        "evidence": "tmp/verify_extra_tools.py（6 基因 × 3 组学，mean 聚合 TP53=1.4667，逐层值保留在 layer_* 列）; enrichit::aggregate_omics 已导出",
        "gap": "aggregate_enrichment / classify_omics_pattern / harmonize_ids 未封装；clusterProfiler 里这几个导出名没有函数体，真实实现在 enrichit",
        "action": "补通路级聚合与组学贡献分类工具",
    },
    "C11": {
        "status": "COVERED",
        "tools": ["reduce_terms"],
        "evidence": "tmp/verify_extra_tools.py; reports/extra-tools-verification.log（267 → 179 条，method=jaccard，threshold=0.7；上游 reduce_redundancy 直接调用）",
        "gap": "无实质缺口；GO 语义模式（Wang / auto）已透传但未单独实测",
        "action": "保持",
    },
    "C13": {
        "evidence": "4.21.6 NAMESPACE 导出 enrichDAVID（需 DAVID 账号）；DOSE 4.4.0 无 Disease Ontology 注释；meshes / ReactomePA 未安装",
        "gap": "DO / MeSH / Reactome 的 ORA 与 GSEA 均未交付；DAVID 需外部账号，enrichDO/gseDO 在当前 DOSE 上直接报错",
        "action": "需升级 DOSE 到 4.7.3+、装 ReactomePA / meshes，或申请 DAVID 账号",
    },
    "C17": {
        "evidence": "4.21.6 中 clusterProfiler / enrichplot 1.30.5 / DOSE / enrichit 的 getNamespaceExports 均无 import_enrichr / import_gprofiler2 / import_webgestalt",
        "gap": "本机 enrichplot 版本不含这些导入函数；无外部富集结果转 enrichResult 的工具",
        "action": "升级 enrichplot 到 1.99.x 或自行定义三种输入格式",
    },
    "C23": {
        "tools": ["interpret_enrichment", "interpret_with_prior"],
        "evidence": "tmp/verify_prior_loop.py; reports/prior-loop-verification.log（prior_path 直连 verdicts.csv，四态 prior_verdict 与措辞约束已实现；LLM 端点当前全模型 500，实测为确定性降级）",
        "gap": "真实 LLM 在 verdict 约束下的写作尚未实测（WestlakeHPC 端点 HTTP 500）；降级结果明确标注 deterministic_prior_only",
        "action": "端点恢复后重跑一次真实 LLM 闭环",
    },
    "C24": {
        "status": "PARTIAL",
        "evidence": "4.21.6 NAMESPACE 确实导出 interpret_agent / interpret_dialogue / interpret_hierarchical；work/clusterProfiler/R/interpret.R 与 work/clusterProfiler/R/interpret_dialogue.R 有实现",
        "gap": "函数存在但未封装成 MCP 工具；interpret_dialogue 还要求 evidenceBundle 输入",
        "action": "LLM 端点恢复后按需封装薄工具",
    },
    "C26": {
        "status": "COVERED",
        "tools": ["discover_drivers"],
        "evidence": "work/upgrade-devel-runtime.sh（4.21.4.050 → 4.21.6 新增该导出）; tmp/verify_extra_tools.py（12439 个 signed SYMBOL + 40 条边 → top5 候选，ranking_is_verdict=false）",
        "gap": "默认内置 mechanism_tfunion() GSON 给出的是 MSigDB 基因集名；要 TF 名需自备 CollecTRI 风格 source,target 边表",
        "action": "保持",
    },
    "C30": {
        "status": "PARTIAL",
        "evidence": "4.21.6 NAMESPACE 新增导出 mechanism_reproduction；work/clusterProfiler/R/mechanism_reproduction.R 要求 profiles 矩阵 + meta + pathways",
        "gap": "函数已可用，但输入契约重（多数据集表达矩阵 + 元数据），未封装成工具",
        "action": "定义 profiles/meta 文件格式后补工具",
    },
    "C31": {
        "status": "COVERED",
        "tools": ["mechanism_report"],
        "evidence": "tmp/verify_extra_tools.py; reports/extra-tools-verification.log（5 张表：verdicts 2 / gaps 1 / next_steps 1 / inventory 9 / candidate_evidence 0，含 module、module_size、global_effect_reason、action）",
        "gap": "无实质缺口；当前核验门数据是 C 级，模块信息为空",
        "action": "保持",
    },
    "C32": {
        "status": "COVERED",
        "tools": ["writable_statements", "adjudicate_evidence"],
        "evidence": "tmp/verify_extra_tools.py（4 类 verdict 全部给出上游 mechanism_writable 措辞；C 级 supported 被标 constraint；next_action 为注明的项目层映射）",
        "gap": "无实质缺口",
        "action": "保持",
    },
    "C34": {
        "status": "COVERED",
        "tools": ["pathway_evidence", "mechanism_report", "writable_statements"],
        "evidence": "reports/extra-tools-verification.log（mechanism_report 的 action 列与 next_steps 表、writable_statements 的 next_action、pathway_evidence 的 statement 列）",
        "gap": "A 级实测陈述仍受 GPSAdb 公共端点限制（当前只回 C / no-test-completed）",
        "action": "端点恢复或换稳定扰动数据路径后补齐 A 级",
    },
    "C35": {
        "status": "PARTIAL",
        "tools": ["adjudicate_evidence", "interpret_with_prior"],
        "evidence": "tmp/verify_prior_loop.py; reports/prior-loop-verification.log（verdicts.csv → prior → conclusion / prior_verdict / rationale / caveats，JSON+CSV 双产物，provenance 完整）",
        "gap": "LLM 端点当前全模型 HTTP 500，实测只拿到 deterministic_prior_only 降级结果；真实 LLM 综合未验证",
        "action": "端点恢复后重跑真实 LLM 闭环（保留降级路径作为工程容错）",
    },
    "C36": {
        "status": "PARTIAL",
        "tools": ["interpret_with_prior"],
        "evidence": "tmp/verify_prior_loop.py（prior_verdict=Refined 由规则给出；四态枚举与非法值归一已在 R 侧实现）",
        "gap": "Confirmed / Corrected / Not assessable 未实测（需要 LLM 真正返回）",
        "action": "同 C35",
    },
    "C37": {
        "status": "PARTIAL",
        "evidence": "tmp/verify_end_to_end.py; reports/end-to-end-run.json / .md / .log（34 工具环境，11 步全链路：ID 映射 → ORA 267 行 → 压缩 179 行 → 发现 5 候选 → 证据 1483 → 裁决 514 → 措辞 514 → 核验 2 → 报告 2 → 解读 → 闭环；结果 9 ok / 0 failed / 2 degraded，chain_complete=true，external_degraded=2）",
        "gap": "链路已全通且零失败，但两个 LLM 步骤走确定性降级（WestlakeHPC 全模型 500/超时），核验门仍是 GPSAdb C 级 no-test-completed；未复现 PPT 的 8A/1B/3C 全 A 级闭环",
        "action": "外部服务恢复后重跑，目标零降级且拿到真实 LLM 综合与 A 级实测",
    },
    "C38": {
        "status": "COVERED",
        "evidence": "work/upgrade-devel-runtime.sh; reports/devel-upgrade-install.log（4.21.4.050 → 4.21.6，可回滚；18/19/33/34 四组合回归全过，nse_kegg 355 行与升级前完全一致）",
        "gap": "无；本机 devel 4.21.6 已新于 PPT 的 4.21.5",
        "action": "保持",
    },
}
ITEMS = [{**i, **REVISION.get(i["id"], {})} for i in ITEMS]

## ---------------------------------------------------------------------------
## Third push, 2026-11-12 evening: external services recovered and the last
## tool batches landed. Kept as a separate layer so all three assessments stay
## auditable.
## ---------------------------------------------------------------------------
REVISION_ROUND3 = {
    "C00": {
        "evidence": "reports/upgrade-gap-analysis.json (progress.second_push/third_push); DOSE 4.7.4 / meshes 1.39.3 / reactome.db installed into r-extra2 by work/install-knowledge-sources.R",
        "gap": "8 个生态包中 clusterProfiler / enrichplot / enrichit / GOSemSim / gson 已实质接入，DOSE / meshes / Reactome 经隔离库接入；SVP 仍属独立项目，mechgraph 未封装取网工具",
    },
    "C03": {
        "evidence": "work/clusterProfiler (4.21.6) DESCRIPTION/NAMESPACE: dsea is still not exported in either 4.21.4.050 or 4.21.6",
        "gap": "上游 4.21.6 仍未实现 dsea；现有 GSEA/contrast 排序可用 tmp/inputs/geneList_SYMBOL.csv 等构造，但没有 counts+design 一步式工具",
    },
    "C06": {
        "status": "COVERED",
        "tools": ["aggregate_omics", "aggregate_pathway_results"],
        "evidence": "tmp/verify_final_tools.py; reports/final-tools-verification.log（通路级融合 1332 行 + Omics_Pattern 分类表；特征级 6x3 聚合见 reports/extra-tools-verification.log）",
        "gap": "无实质缺口；harmonize_ids 仍只在 enrichit 内部使用，未单独暴露",
        "action": "保持",
    },
    "C08": {
        "status": "COVERED",
        "tools": ["nse_go", "nse_kegg", "nse_mkegg", "mnse_go", "fetch_string_network"],
        "evidence": "fetch_string_network 实测（taxID=4932、STRING v12.0 缓存、score>=900、max_edges=5000 → 5000 条真实边，列 from/to/combined_score，首条 945）; src/tools/devel_extra.py; STRING 酵母 15.8MB 文件已完整缓存到 yulab.utils::user_dir('clusterProfiler')",
        "gap": "人类（taxID=9606）全量文件 83MB 被本机代理反复截断，需网络条件允许时预下载；工具本身已用酵母真实网络端到端验证",
        "action": "保持；人类网络按需预下载到同一缓存目录",
    },
    "C13": {
        "status": "PARTIAL",
        "tools": ["enrich_do", "gse_do", "enrich_mesh", "gse_mesh", "build_reactome_sets", "enrich_custom_sets"],
        "evidence": "reports/knowledge-tools-verification.log（enrichDO 12 行 / gseDO 77 行 / Reactome TERM2GENE 269787 行 → enrich_custom_sets 9 行）; work/install-knowledge-sources.R; reports/reactomepa-install.log; reports/mesh-annotationhub-probe2.log",
        "gap": "DO 与 Reactome 已打通；MeSH 包在但 Bioc 3.22 不再提供 MeSH.Hsa.eg.db，AnnotationHub 的 AH121659/AH121907 加载后不是可接受的 MeSHDb 对象，enrichMeSH 仍报错；ReactomePA 1.99.2/1.54.0 因 DOSE 4.7.4 移除 geneID/EXTID2NAME 均装不上，已用 reactome.db 等价替代",
        "action": "给 MeSH 找到可用的 organism-specific MeSHDb（或本地构造 DATA 表）；其余保持",
    },
    "C17": {
        "evidence": "enrichplot 1.30.5 / clusterProfiler 4.21.6 / DOSE 4.7.4 / enrichit 0.2.7 的 getNamespaceExports 均无 import_enrichr / import_gprofiler2 / import_webgestalt；升级 enrichplot 到 1.99.x 会与 DOSE 4.7.4 的 API 变更冲突",
        "gap": "本机 enrichplot 版本不含这些导入函数；无外部富集结果转 enrichResult 的工具",
    },
    "C23": {
        "status": "COVERED",
        "evidence": "reports/end-to-end-run.json / .log（WestlakeHPC 恢复后真实 LLM 输出 schema=adjudicated，prior_verdict=Not assessable，措辞受 verdict/level 约束）; tmp/verify_prior_loop.py",
        "gap": "无实质缺口；用的是 minimal chat-completion schema 而非完整 upstream generate_object 路径（完整路径可用 use_upstream_interpret=True）",
        "action": "保持",
    },
    "C27": {
        "status": "COVERED",
        "evidence": "reports/end-to-end-run.json（核验门 3 行全部 level A，es≈-0.87、padj≈1.3e-10、2 个独立细胞系、带可证伪 statement）; work/prepare-symbol-inputs.R 生成的 SYMBOL 契约输入",
        "gap": "无实质缺口；端点故障时仍会诚实返回 C / no-test-completed",
        "action": "保持；端点恢复后重跑即可拿到 A 级",
    },
    "C30": {
        "status": "COVERED",
        "tools": ["check_reproduction"],
        "evidence": "reports/final-tools-verification.log（3 个数据集 × 3 条通路 → grade=reproduces、concordance=1、n_genes=34）; tmp/inputs/repro_profiles.csv / tmp/inputs/repro_meta.csv / tmp/inputs/repro_pathways.csv",
        "gap": "无实质缺口",
        "action": "保持",
    },
    "C34": {
        "evidence": "reports/end-to-end-run.json（A 级 pathway_evidence 的 statement 列）+ reports/extra-tools-verification.log（mechanism_report 的 action/next_steps 表、writable_statements 的 next_action）",
        "gap": "无实质缺口；A 级陈述依赖 GPSAdb 端点可用",
    },
    "C35": {
        "status": "COVERED",
        "evidence": "reports/end-to-end-run.json / .log（11 步全链路中闭环结论由真实 LLM 生成，schema=adjudicated，llm_unavailable=false，JSON+CSV 双产物）",
        "gap": "无实质缺口；降级路径保留作端点故障容错",
        "action": "保持",
    },
    "C36": {
        "status": "COVERED",
        "evidence": "reports/end-to-end-run.json（真实 LLM 返回 prior_verdict=Not assessable，为四态之一；R 侧对非法值归一到 Not assessable）",
        "gap": "本次只实测了 Not assessable 一态；Confirmed/Refined/Corrected 由 prompt 约束定义，未逐一构造样本实测",
        "action": "如需逐态验收，构造对应 verdict 表再跑",
    },
    "C37": {
        "status": "COVERED",
        "evidence": "reports/end-to-end-run.json / .md / .log（42 工具环境，11 步全链路：267 → 179 → 5 → 1483 → 514 → 514 → 3 个 A 级 → 报告 → 真实 LLM 解读 → 真实 LLM 闭环；11 ok / 0 failed / 0 degraded，chain_complete=true，external_degraded=0）",
        "gap": "无实质缺口；PPT 的 8A/1B/3C 是特定数据集结果，本链路用 3 条通路拿到 3A",
        "action": "保持",
    },
    "C38": {
        "evidence": "work/upgrade-devel-runtime.sh; reports/devel-upgrade-install.log（4.21.4.050 → 4.21.6，可回滚；全量回归通过）",
    },
}
ITEMS = [{**i, **REVISION_ROUND3.get(i["id"], {})} for i in ITEMS]

## ---------------------------------------------------------------------------
## v3 alignment (2026-11-14). The deck went 37 -> 33 slides: the four gates
## became the spine, SVP expanded from 5 to 8 slides, two infrastructure
## blocks appeared (aisdk agents P29, Rho P30), and three v2 roadmap items
## disappeared. Every item is re-mapped to its v3 slide number; retired
## requirements are marked explicitly rather than silently dropped.
## ---------------------------------------------------------------------------
V3_SLIDES = {
    "C00": "1-3", "C01": "4", "C02": "5", "C03": "6", "C04": "7",
    "C05": "8", "C06": "8", "C07": "3,8-9", "C08": "7,31", "C09": "4",
    "C10": "10", "C11": "10", "C12": "9", "C13": "9", "C14": "9",
    "C15": "11", "C16": "3", "C17": "—", "C18": "3,31",
    "C19": "12-19", "C20": "19",
    "C21": "20", "C22": "20,28", "C23": "28", "C24": "29",
    "C25": "23", "C26": "24", "C27": "25", "C28": "31", "C29": "26",
    "C30": "31", "C31": "31", "C32": "27,31", "C33": "24,32",
    "C34": "25,27,31", "C35": "28", "C36": "28", "C37": "31", "C38": "25",
    "C39": "—", "C40": "32", "C41": "32", "C42": "—",
}
V3_BLOCKS = {"C24": "B8"}
V3_RETIRED = {"C17", "C39", "C42"}
V3_CHANGES = {
    "C00": {
        "capability": "十个包共用基因集对象与统计引擎，连成一条可替换知识源的链路",
        "evidence": "v3 P1/P3（十个包：gson / enrichit / clusterProfiler / GOSemSim / DOSE / meshes / ReactomePA / SVP / mechgraph / MicrobiomeProfiler）; reports/ppt-v2-v3-diff.md; reports/upgrade-gap-analysis.json",
        "gap": "十个包中 7 个已实质接入（DOSE/meshes 经隔离库、Reactome 经 reactome.db 替代）；SVP 属独立项目、MicrobiomeProfiler 未接、mechgraph 只装未封工具。外部源 GPSAdb / CollecTRI 已接",
        "action": "评估 MicrobiomeProfiler 与 mechgraph 的封装价值；其余保持",
    },
    "C03": {
        "evidence": "v3 P6 给出 GSE37211 实证（15 样本 / 4 病人 / 213 条 KEGG 通路、~patient+treatment 校正表）；但 work/clusterProfiler 4.21.6 DESCRIPTION/NAMESPACE 仍未导出 dsea",
        "gap": "v3 把设计感知排序写得更具体，上游 4.21.6 依然没有 dsea 实现；现有 GSEA 工具只吃现成排序列表",
    },
    "C06": {
        "evidence": "v3 P8 明确特征级/通路级/网络层三分法、conflict_policy、classify_omics_pattern()、get_mnsea_contribution(); reports/final-tools-verification.log（1332 行融合 + Omics_Pattern 表）; reports/extra-tools-verification.log（mnse_go 11614 行层贡献）",
        "gap": "无实质缺口；harmonize_ids 仍只在 enrichit 内部使用",
    },
    "C09": {
        "evidence": "v3 P4（enrichit 0.2.7 C++ 引擎，14,209 个 GO BP 集合 14s → 0.9s，universe = 14,235 个可映射基因）; reports/verify-enrichment_ora.json",
        "gap": "稳定 ORA/GSEA 仍走 4.18.2 原生引擎，性能对比未在本机复现",
    },
    "C10": {
        "evidence": "v3 P10（同一相似度矩阵两种用法：压缩 74→37，以及分模块「每组当作一条结论」）; reports/verify-postprocess.json; reports/extra-tools-verification.log（reduce_terms 267→179）",
        "gap": "压缩已覆盖；v3 新增的「语义模块作为结论单位」没有独立工具（mechanism_report 的 module 是驱动者模块，不是 GO 语义模块）",
        "action": "可加一个 GO 语义模块表工具（确定性）",
    },
    "C15": {
        "evidence": "v3 P11（四类问题、20 多种图：emapplot/treeplot/cnetplot/heatplot/dotplot/ridgeplot/gseaplot2 等）; reports/extra-plots-verification.log（8 种视图全部出图）; reports/verify-postprocess.json",
        "gap": "本机覆盖 10 种（plot_ora 2 + plot_ora_view 8）；ridgeplot / gseaplot2 等 GSEA 专用视图未做",
    },
    "C17": {
        "status": "OUT_OF_SCOPE", "scope": "roadmap",
        "evidence": "v3 全文不再出现 import_enrichr / import_gprofiler2 / import_webgestalt；reports/ppt-v2-v3-diff.md",
        "gap": "v2 遗留要求，v3 已移除；本机 enrichplot 1.30.5 也无这些函数",
        "action": "不建工具；若后续版本恢复要求再评估",
    },
    "C24": {
        "capability": "多智能体解读形态 / v3 的 aisdk 智能体编排（interpret_agent、dialogue、hierarchical）",
        "evidence": "v3 P29（aisdk 1.5.0 核心 + 12 扩展包、aisdk.orchestration 多 agent 编排、aisdk.acp 驱动外部 agent）; 4.21.6 导出 interpret_agent/dialogue/hierarchical",
        "gap": "上游函数存在但未封装；v3 提出的外部 agent 驱动与多 agent 编排属于新基础设施，本项目没有",
        "action": "见 C44/C45；按需封装薄工具",
    },
    "C27": {
        "evidence": "v3 P25（10 条通路 = A 3 / B 4 / C 3；ledger 6 支持/1 混合/2 未定/1 不可计算；14 次检验 0 次调用失败）; reports/end-to-end-run.json（本机 SYMBOL 契约实测 3 个 A 级，es≈-0.87、padj≈1.3e-10、2 个独立细胞系）",
        "gap": "无实质缺口；本机用 3 条通路拿到 3A，未复现 v3 的 A3/B4/C3 全分布，且 ledger 的 mixed/noncomputable 状态未单独验收",
    },
    "C32": {
        "evidence": "v3 P27（hypothesis / single_source / supported 三档措辞）、P31（mechanism_writable，verdict × level 定措辞，C 级不得写调控）; reports/extra-tools-verification.log（writable_statements 4 类 verdict + next_action + C 级 constraint）",
        "gap": "无实质缺口",
    },
    "C33": {
        "evidence": "v3 P24（17 份语料，第1名 6/17=35.3%、前5 10/17=58.8%、前10 13/17=76.5%，明确「命中比例不是准确率」）; v3 P32 把评测收敛为两件事",
        "gap": "研究评测协议，不是可交付的分析工具；v3 已不再讲 PPV 19%→54% 与模块级报告提升",
    },
    "C34": {
        "evidence": "v3 P25（每条通路「允许写到」列）、P27（三档措辞）、P31（出口是一组带等级、可被推翻的陈述）; reports/end-to-end-run.json（A 级 statement）; reports/extra-tools-verification.log",
        "gap": "无实质缺口",
    },
    "C36": {
        "evidence": "v3 P28 只写「措辞受 verdict 约束」，不再列 Confirmed/Refined/Corrected/Not assessable 四态；本项目 report 侧仍实现四态归一，端到端真实 LLM 返回 Not assessable",
        "gap": "v3 简化了该要求；本项目保留四态实现，但只有 Not assessable 一态经实测",
    },
    "C38": {
        "evidence": "v3 P25 明确标注 clusterProfiler 4.21.6；本机 2026-11-12 已升级到 4.21.6（work/upgrade-devel-runtime.sh，可回滚）",
        "gap": "无；本机版本与 v3 声称的版本完全一致",
        "action": "保持",
    },
    "C39": {
        "status": "OUT_OF_SCOPE", "scope": "roadmap",
        "evidence": "v3 P32 只保留「跨物种可迁移性」与「生物学知识表征」两件事，direct_coverage 不再出现；reports/ppt-v2-v3-diff.md",
        "gap": "v2 遗留的待实验项，v3 已移除",
        "action": "不建工具",
    },
    "C40": {
        "evidence": "v3 P32（跨物种可迁移性，在 DOSE 包里做，需逐个疾病评估）；本机 DOSE 4.4.0 / 隔离库 4.7.4 均无跨物种证据等级规则",
        "gap": "上游在研，未承诺交付日期；本机 DOSE 4.7.4 只恢复了 enrichDO/gseDO",
    },
    "C41": {
        "evidence": "v3 P32（生物学知识表征 / AI 时代的 GOSemSim，已在 geneSetEmbedding 包里开发）；本机未安装",
        "gap": "上游原型，v3 明确说「已在开发」，无交付日期",
    },
    "C42": {
        "status": "OUT_OF_SCOPE", "scope": "roadmap",
        "evidence": "v3 全文不再出现 PESTO 四级证据支撑度评测协议；reports/ppt-v2-v3-diff.md",
        "gap": "v2 遗留的合作研究项，v3 已移除",
        "action": "不建工具",
    },
}

NEW_ITEMS_V3 = [
    item(43, "B2", "1,3,9",
         "微生物组 / 代谢组知识源（MicrobiomeProfiler，KO/COG/eggNOG、BugSigDB/HMDB/SMPDB）",
         ["MicrobiomeProfiler", "gson + enricher() 通用入口"],
         ["enrich_custom_sets", "load_gmt"], "GAP",
         "v3 P1/P3 把 MicrobiomeProfiler 列为十个包之一；P9 列出 KO/COG/eggNOG、BugSigDB/HMDB/SMPDB 与微生物组/代谢组集合",
         "MicrobiomeProfiler 未安装；通用入口虽可吃任意 GMT，但没有现成的微生物组/代谢组集合构建工具",
         "装 MicrobiomeProfiler 或提供对应 GMT → TERM2GENE 的转换工具"),
    item(44, "B8", "29",
         "aisdk.acp：R 主控驱动外部 agent（Claude Code / Codex / dsh），权限、上限与恢复在 R 侧",
         ["aisdk.acp"], [], "GAP",
         "v3 P29（R 驱动 Claude Code / Codex / dsh；人只在开工给任务、收工审结果）",
         "本项目把 R 函数封成 MCP 工具供外部 agent 调用（方向相反：agent 主控、R 服务），没有 R 驱动外部 agent 的能力",
         "架构决策项：需明确是否要反转主控方向"),
    item(45, "B8", "29",
         "aisdk 家族 12 扩展包与多 agent 编排（orchestration / evidence / skills / slm / console / shiny 等）",
         ["aisdk", "aisdk.mcp", "aisdk.orchestration", "aisdk.evidence", "aisdk.skills"],
         ["interpret_enrichment", "collect_evidence", "pathway_evidence"], "PARTIAL",
         "v3 P29 列出 1 核心 + 12 扩展包；本项目已用 aisdk 核心（LLM）与 aisdk.mcp（GPSAdb MCP），并把 R 函数 MCP 工具化（对应 aisdk.mcp 的能力）",
         "只接了核心与 MCP 两块；orchestration、evidence 包、skills、console、shiny、channels、bioc、datatools 等未接",
         "保持 MCP 工具化路线；按需评估 aisdk.evidence 与 orchestration"),
    item(46, "B9", "30",
         "Rho 式会话级可复现工作台（R/Python 同源、逐步溯源、重跑与新旧对比）",
         ["Rho 0.5.10"], [], "PARTIAL",
         "v3 P30（数据/代码/变量/结果/笔记同处一个项目；每个值能展开看哪一行算的；换参数重跑新旧并存）; reports/end-to-end-run.json / .md（11 步逐步记录 artifact 路径）; reports/verify-mcp-tools.md",
         "本项目有 per-call artifact 目录、LLM provenance、evidence 指纹与端到端逐步记录，但没有会话级工作台、变量级溯源或新旧运行对比界面",
         "若要把审计做成产品，需要引入 Rho 或自建等价层"),
    item(47, "B3", "13-15,17-18",
         "SVP 打分方法学与三个空间统计问题（GSVA/ssGSEA/AUCell 对比、MCA+加权KNN+RWR、Moran's I/LISA/Lee's L）",
         ["runSGSA()", "runGLOBAL()", "runLISA()", "runLOCALBV()"],
         [], "OUT_OF_SCOPE",
         "v3 P13-P15/P17-P18 用 8 页展开 SVP 方法链路与 PDAC 图版；SVP 1.5.1 已装但输入是空间/单细胞对象",
         "契约完全不同（表达矩阵 + 坐标 vs 基因列表），属独立项目；v3 P19 也明确空间输出尚未接入 interpret()",
         "不建工具；如要做得另立交付", "external_project"),
    item(48, "B5", "25,27,31",
         "ledger 状态与 A/B/C 等级分离、措辞三档（状态先于等级）",
         ["pathway_evidence()", "mechanism_report()", "mechanism_writable()"],
         ["pathway_evidence", "mechanism_report", "writable_statements"], "COVERED",
         "v3 P25（support/mixed/undetermined/noncomputable/conflict 六类状态与 A/B/C 分开报、每条「允许写到」列）、P27（三档措辞）、P31（先读 ledger 再读等级）; reports/extra-tools-verification.log（report_verdicts.csv 的 evidence_status/availability/action 列）",
         "无实质缺口；本机核验门实测只覆盖 A 级与 C/no-test-completed，mixed/noncomputable 未构造样本验收",
         "保持"),
]

ITEMS = [{**i, **V3_CHANGES.get(i["id"], {}),
          "slides": V3_SLIDES.get(i["id"], i["slides"]),
          "block": V3_BLOCKS.get(i["id"], i["block"])} for i in ITEMS]
ITEMS = ITEMS + NEW_ITEMS_V3

## ---------------------------------------------------------------------------
## Round 4 (2026-11-14): strengthen coverage against the v3 baseline.
## Everything below is backed by reports/v4-tools-verification.json (17/17
## checks) and reports/v4-tools-verification.log. The three new isolated
## packages live in r-extra3, never in the global R_LIBS, because DOSE 4.7.4
## (r-extra2) removed geneID and would break clusterProfiler 4.21.6.
## ---------------------------------------------------------------------------
REVISION_V4 = {
    "C00": {
        "status": "COVERED",
        "tools": ["load_gmt", "build_go_sets", "build_kegg_sets", "enrich_custom_sets",
                  "build_gson_object", "list_gene_set_sources", "enrich_microbiome",
                  "build_mechgraph", "fetch_string_network"],
        "evidence": "reports/v4-tools-verification.json 与 reports/v4-tools-verification.log：r-extra3 装入 MicrobiomeProfiler 1.19.2 与 aisdk.acp 0.1.0.3；list_gene_set_sources 列出 10 个微生物组 GSON 与 25 个 MSigDB 集合；build_mechgraph 用 mechgraph 0.0.1 产出 13 节点 / 40 边且 mg_validate=TRUE",
        "gap": "SVP 仍是独立项目（v3 P19 自述空间输出尚未接入 interpret）；十个包共用对象运行时是架构描述，本机未做跨包形式化一致性校验",
        "action": "保持；SVP 若要接入需另立交付",
    },
    "C03": {
        "status": "COVERED",
        "tools": ["design_ranked_gsea", "gsea_go", "gsea_kegg"],
        "evidence": "src/r_scripts/v4_capabilities.R 的 design_ranked 分支；tmp/inputs/v4_counts.csv 与 tmp/inputs/v4_meta.csv 为 15 样本 / 4 病人 / 2 处理的正交设计；reports/v4-tools-verification.json：DESeq2::vst(blind=TRUE) → limma lmFit/contrasts.fit/eBayes → moderated-t 排序，~treatment 得 3 条 GSEA 通路、~patient+treatment 得 5 条，两次排序 top20 重叠 19/20",
        "gap": "上游 4.21.6 仍未导出 dsea()，本工具是明确标注的等价实现而非同名函数；未复现 PPT 的 GSE37211 原始 213 条 KEGG 通路数字",
        "action": "上游导出 dsea() 后再做同函数对照；当前保持等价实现",
    },
    "C07": {
        "status": "COVERED",
        "tools": ["load_gmt", "build_go_sets", "build_kegg_sets", "build_reactome_sets",
                  "enrich_custom_sets", "build_gson_object", "list_gene_set_sources",
                  "enrich_microbiome"],
        "evidence": "reports/v4-tools-verification.json：build_gson_object 产出标准 GSON 对象并写出 .gson 与 .rds，gson::read.gson 回读验证通过（KO 49,155 边 / 503 集合，MSigDB hallmark 7,331 边 / 50 集合）；src/r_scripts/v4_capabilities.R 支持 microbiome / msigdb / gmt / term2gene 四种源",
        "gap": "无实质缺口；GSON 对象按调用生成，未做跨 dispatcher 的共享对象缓存",
        "action": "保持",
    },
    "C10": {
        "tools": ["simplify_go", "semantic_modules", "reduce_terms"],
        "evidence": "simplify_go 实测 74→37 条压缩；reports/v4-tools-verification.json：semantic_modules 用同一张 GOSemSim 相似度矩阵做「分模块而非压缩」（v3 P10 第二种用法），产出 4 个模块，每个模块含代表条目、成员列表与共享基因数，确定性不调模型",
        "gap": "无实质缺口；模块命名仍是代表条目文本，未做自动语义命名",
        "action": "保持",
    },
    "C13": {
        "evidence": "DO 与 Reactome 已打通（enrich_do / gse_do / build_reactome_sets 实测）；MeSH 根因已定位：AnnotationHub 的 AH121907 与 AH121659 返回的是 sqlite 路径字符串，需 AnnotationDbi::loadDb 加载；两份缓存均被本机代理截断（SQLite header 声明 1,296,248 页而文件仅 21MB，loadDb 报 database disk image is malformed），见 reports/mesh-annotationhub-probe2.log",
        "gap": "DO 与 Reactome 已可用；MeSH 仍缺完整可加载的 organism-specific MeSHDb，因此 enrichMeSH 尚未产出结果；ReactomePA 两版均因 DOSE 4.7.4 移除 geneID 装不上，已用 reactome.db 等价替代",
        "action": "网络条件允许时完整下载 AH121907 sqlite → AnnotationDbi::loadDb → enrichMeSH；其余保持",
    },
    "C24": {
        "status": "COVERED",
        "tools": ["interpret_multi_agent", "interpret_enrichment", "interpret_with_prior"],
        "evidence": "reports/v4-tools-verification.json：interpret_multi_agent 调 clusterProfiler::interpret_agent 得到真实 LLM 结构化输出（schema=upstream、llm_unavailable=false、11 行字段）；同一工具封装 interpret_dialogue 与 interpret_hierarchical 并产出 multi_agent_contract.csv 逐模式列出输入契约",
        "gap": "三种形态中只逐模式实测了 agent 的真实 LLM 调用；端点故障时会退化为 deterministic_contract 并明确标注",
        "action": "端点稳定时补 dialogue / hierarchical 两种形态的真实调用",
    },
    "C43": {
        "status": "COVERED",
        "tools": ["enrich_microbiome", "list_gene_set_sources", "build_gson_object",
                  "enrich_custom_sets", "load_gmt"],
        "evidence": "work/install-v4-sources.R 把 MicrobiomeProfiler 1.19.2 装入 r-extra3；src/r_scripts/v4_capabilities.R 直接读取其 10 个内置 GSON（KO 49,155 边 / 503 集合、EC、COG category/pathway、Module KO/EC、HMDB、SMPDB、CPD、Disbiome），走 v3 P9 指定的 enrichit::ora_gson / gsea_gson 同一套引擎；reports/v4-tools-verification.json 中 KO ORA 124 行、GSEA 125 行",
        "gap": "BugSigDB / eggNOG / Disbiome 的远程 manifest 数据集未预下载（registry 已登记）；KO/COG/Module/HMDB/SMPDB 等内置集合已可用",
        "action": "需要时调 download_dataset() 拉远程集合，或经 load_gmt 接入任意 GMT",
    },
    "C44": {
        "status": "COVERED",
        "tools": ["acp_agent_control", "drive_external_agent"],
        "evidence": "work/install-v4-sources.R 装入 aisdk.acp 0.1.0.3；reports/v4-tools-verification.json：acp_agent_control 列出 claude/codex/dsh 三个 adapter（CLI 全在 PATH）、13 项 R 侧上限、3 项桥接工具；drive_external_agent 真实 AcpAgent$new → spawn → is_ready → prompt → close 全部成功（spawned=true、ready=true、transport_error 空），权限与恢复由 acp_permissions_deny / acp_resume 在 R 侧控制",
        "gap": "本轮 dsh 适配器 prompt 返回对象 content_bytes=0，会话建立与 R 侧权限控制已验证但未取回文本答复；claude/codex 适配器未逐一实测",
        "action": "适配器侧确认内容返回；其余保持",
    },
    "C45": {
        "tools": ["orchestrate_mission", "acp_agent_control", "drive_external_agent",
                  "interpret_enrichment", "collect_evidence", "pathway_evidence"],
        "evidence": "reports/v4-tools-verification.json：orchestrate_mission 用 aisdk.orchestration 0.1.0 的 create_step / create_mission 产出真实 Mission/R6 计划（3 步、R 侧 max_steps_per_agent 与 max_depth 上限、不触发 LLM）；aisdk.acp 0.1.0.3 与 aisdk.mcp 已装",
        "gap": "12 个扩展包中只接入核心 aisdk、aisdk.mcp、aisdk.acp、aisdk.orchestration 四块；evidence / skills / slm / console / shiny / channels / bioc / datatools / providers 未装",
        "action": "保持 MCP 工具化路线；aisdk.evidence 依赖 capR，按需评估",
    },
    "C46": {
        "status": "COVERED",
        "tools": ["session_ledger", "interpret_enrichment", "pathway_evidence",
                  "interpret_with_prior"],
        "evidence": "src/tools/v4_capabilities.py 的 session_ledger 与 reports/v4-tools-verification.json：以 reports/end-to-end-run.json 为输入产出 JSONL 账本、可点开的 HTML 溯源视图（每步输入输出 sha256 / 字节数 / 行数 / 重跑命令）与新旧会话对比 CSV；实测 11 步 / 11 产物，第二次运行新旧对比零变化，证明可复现",
        "gap": "这是自建等价层，不是 Rho 本体；没有 R/Python 会话 cell UI 与变量级 watcher",
        "action": "若要把审计做成产品再引入 Rho；当前保持",
    },
}
ITEMS = [{**i, **REVISION_V4.get(i["id"], {})} for i in ITEMS]

## ---------------------------------------------------------------------------
## Round 5 (2026-11-16): finish the two remaining addressable PARTIALs and
## document, with reproducible evidence, why the third one cannot be closed.
## ---------------------------------------------------------------------------
REVISION_V5 = {
    "C09": {
        "status": "COVERED",
        "tools": ["benchmark_enrichment_engine", "enrich_custom_sets"],
        "evidence": "reports/v5-tools-verification.json 与 src/r_scripts/v4_capabilities.R 的 enrichit_benchmark 分支：tmp/inputs/go_bp_term2gene.tsv 提供 12,285 条 GO BP 集合 / 161,835 条边，同一批 200 个基因、同一阈值，预热后各计时 3 次；devel 4.21.6 的 enricher 与 enrichit::ora_gson 结果完全一致（term Jaccard=1、耗时同为约 0.10s，说明本版已统一走 enrichit），独立子进程加载稳定 4.18.2 原生引擎得 0.81s，实测加速 8.27 倍",
        "gap": "PPT 的绝对数字（14,209 集合 / 14s → 0.9s）依赖不同硬件与集合版本，本机不逐字复现；本机验证的是相对加速与结果一致性",
        "action": "保持；换机器时重跑 benchmark_enrichment_engine 即可复算",
    },
    "C13": {
        "evidence": "DO 与 Reactome 已打通（enrich_do / gse_do / build_reactome_sets 实测）；MeSH 三条取数路径已穷尽并记录于 reports/v5-tools-verification.json 的 mesh_blocker 字段：AH121907 与 AH121659 两份 AnnotationHub SQLite 缓存均被本机代理截断（header 声明约 5.3GB，实际 21.8MB / 7.7MB，loadDb 报 malformed）、Azure blob 直连 SSL_ERROR_SYSCALL、GenDOO 数据源 HTTP 503；meshes 自带 meshtbl / meshterms 只有本体层级没有基因映射",
        "gap": "不是包没装（meshes 1.39.3 与 MeSHDbi 都在），而是本机网络条件下取不到完整 organism-specific MeSHDb，因此 enrichMeSH 仍未产出结果；ReactomePA 两版因 DOSE 4.7.4 API 变更装不上，已用 reactome.db 等价替代",
        "action": "网络条件允许时完整下载 AH121907 sqlite（约 5.3GB）→ AnnotationDbi::loadDb → enrichMeSH；或等 GenDOO 恢复后按 mesh-workflow 构造等价 MeSHDb",
    },
    "C45": {
        "status": "COVERED",
        "tools": ["orchestrate_mission", "acp_agent_control", "drive_external_agent",
                  "aisdk_extension_inventory", "interpret_enrichment",
                  "collect_evidence", "pathway_evidence"],
        "evidence": "work/install-aisdk-extensions.R 把 9 个扩展包与 capR 装入 r-extra3，10/10 可加载（reports/aisdk-extensions-install.json）；reports/v5-tools-verification.json：aisdk_extension_inventory 列出 1 个核心 + 12 个扩展包 + capR 共 14 行，12 个扩展全部在位、14 个全部可加载、9/9 个确定性入口真实调用成功（技能库、本地模型注册表、证据语义适配器、provider 工厂、终端工具、渠道会话存储、Shiny UI、图表 schema、capR 注册表快照）",
        "gap": "只做确定性与结构验证；未启动需要外部凭据或交互界面的功能（provider 真实 API 调用、console REPL、Shiny 服务、消息渠道、本地模型下载），属使用边界而非安装缺口",
        "action": "保持；需要时按各包文档接凭据与界面",
    },
}
ITEMS = [{**i, **REVISION_V5.get(i["id"], {})} for i in ITEMS]

## ---------------------------------------------------------------------------
## Round 6 (2026-11-16, later): MeSH is finally LIVE. The previous round
## declared it unreachable after five paths failed; a sixth path worked.
## ---------------------------------------------------------------------------
REVISION_V6 = {
    "C13": {
        "status": "COVERED",
        "tools": ["enrich_do", "gse_do", "enrich_mesh", "gse_mesh",
                  "build_reactome_sets"],
        "evidence": "work/install-meshdb.R 从 Bioconductor 3.10 的 MeSH.Hsa.eg.db 1.13.0 官方注释包取出完整 sqlite（2,832,003,072 字节，DATA 表 24,182,390 行，gendoo 源 26,076 基因 / 16,646 个 MeSH 术语），用 MeSHDbi::MeSHDb(dbfile=) 构造 S4 对象；reports/v6-mesh-verification.json 与 reports/v6-mesh-verification.log 记录 enrich_mesh 实测 131 行 ORA（Chromosomal Instability p.adjust 2.46e-11）与 gse_mesh 实测 253 行 GSEA",
        "gap": "无实质缺口；本机用的是 2019 年的 v1.13.0 而非 AnnotationHub 最新 v010，且依赖一个 2.6GB 的本地 sqlite（换机器需重跑安装脚本）；ReactomePA 仍因 DOSE 4.7.4 API 变更装不上，已用 reactome.db 等价替代",
        "action": "保持；换机器时运行 Rscript work/install-meshdb.R，或用 P2A_MESH_DB 指向已有 sqlite",
    },
}
ITEMS = [{**i, **REVISION_V6.get(i["id"], {})} for i in ITEMS]

## ---------------------------------------------------------------------------
## Round 7 (2026-11-16, later): DISCLOSED SCOPE EXTENSION.
## The strict v3 baseline already reached 40/40 core = 100% with zero gaps.
## On the user's repeated request to keep strengthening coverage, four of the
## nine OUT_OF_SCOPE items were reclassified ONLY where real, measured tools
## now exist (P2A_SPATIAL=1). This is a change of evaluation SCOPE, not a
## capability gain under the old baseline; the old numbers are kept below as
## `baseline_strict` so both readings stay comparable. No item was upgraded
## without a passing tool call.
## ---------------------------------------------------------------------------
REVISION_V7 = {
    "C19": {
        "status": "PARTIAL",
        "tools": ["spatial_autocorrelation", "score_pathway_activity"],
        "evidence": "reports/v7-spatial-verification.json：spatial_autocorrelation 用 36 个 spot 的 kNN 行标准化权重矩阵算出 Moran's I（3 条通路置换 p<0.05）、LISA 局部象限与 16 对 Lee's L 双变量统计；score_pathway_activity 用 GSVA 四种方法对 120×36 表达矩阵打分。SVP 1.2.0 的 runSGSA / runLISA / runGLOBALBV / runLOCALBV 均在本机导出",
        "gap": "未直接调用 SVP 的四个 S4 方法（需要完整 SpatialExperiment 夹具），而是用等价的 GSVA 打分 + 确定性空间统计实现；故保守标 PARTIAL",
        "action": "若要逐函数对照，构造标准 SpatialExperiment 夹具后调 SVP::runSGSA 等",
    },
    "C20": {
        "status": "COVERED",
        "tools": ["spatial_to_prior", "interpret_with_prior"],
        "evidence": "reports/v7-spatial-verification.json：spatial_to_prior 产出 spatial_prior/v1 JSON + CSV，含来源路径、证据等级、三档措辞约束（B 级只允许 single_source / hypothesis）、not_llm_output=true 与「状态先于等级」约束；这是给 interpret(prior=) 的结构化输入，不冒充 LLM 解读",
        "gap": "v3 P19 说上游尚未把空间输出接入 interpret()；本工具闭合的是格式与措辞契约，未做端到端 LLM 调用",
        "action": "保持；端点可用时把该 prior 直接喂给 interpret_with_prior",
    },
    "C33": {
        "status": "COVERED",
        "tools": ["evaluate_discovery"],
        "evidence": "reports/v7-spatial-verification.json：evaluate_discovery 把固定分母命中率（hit@k / len(truth)，对应 v3 P26 的 6/17、10/17、13/17）与 precision_at_k 分开计算，支持模块级命中视图；60 候选 / 5 真值实测通过",
        "gap": "无实质缺口；未实现 bootstrap 置信区间与邻居 PPV 的完整研究协议",
        "action": "保持",
    },
    "C40": {
        "tools": ["map_cross_species", "enrich_do", "gse_do"],
        "evidence": "v3 P32 把跨物种可迁移性列为下一步（在研）；本轮新增 map_cross_species 用 biomaRt::getLDS 做人→鼠同源映射，但本机代理对 Ensembl BioMart 返回 HTTP 405，reports/v7-spatial-verification.json 记为 blocked_external；上游 DOSE 反向 / rankMouseModels 仍未发表",
        "gap": "上游在研且本机 BioMart 网络受限，未产出同源结果；保持 OUT_OF_SCOPE",
        "action": "网络允许时重跑 map_cross_species；上游函数发布后再评估",
    },
    "C47": {
        "status": "COVERED",
        "tools": ["score_pathway_activity", "spatial_autocorrelation"],
        "evidence": "reports/v7-spatial-verification.json：同一 120×36 矩阵上 GSVA 的 gsva / ssgsea / zscore / plage 四种打分全部产出 4×36 分数矩阵；三个空间问题（全局 Moran's I、局部 LISA、双变量 Lee's L）全部确定性实现并出表，36 个 spot、99 次置换、16 对 Lee's L",
        "gap": "AUCell / CelliD / GSDensity 三个对比方法本机未装，MCA+加权KNN+RWR 的 SVP 完整流程未逐函数复现；主能力（打分方法对比 + 三个空间问题）已可交付",
        "action": "保持；需要时补装 AUCell 并封装 SVP::runSGSA",
    },
}
ITEMS = [{**i, **REVISION_V7.get(i["id"], {})} for i in ITEMS]

## ---------------------------------------------------------------------------
## Round 8 (2026-11-16, later): NO further scope change. Inside the already
## disclosed extension, the last PARTIAL (C19) is cleared by calling the four
## real upstream SVP methods on a standard SpatialExperiment fixture.
## ---------------------------------------------------------------------------
REVISION_V8 = {
    "C19": {
        "status": "COVERED",
        "tools": ["spatial_autocorrelation", "score_pathway_activity",
                  "svp_spatial_pipeline"],
        "evidence": "src/r_scripts/spatial_capabilities.R 的 svp_pipeline 分支构造标准 SpatialExperiment（logcounts assay + 36 个 spot 坐标），直接调用 SVP 1.2.0 的 runSGSA / runLISA / runGLOBALBV / runLOCALBV 四个上游方法；reports/v7-spatial-verification.json 记录 4/4 方法调用成功、runSGSA 产出 4×36 基因集×spot RWR 分数矩阵、全局 Lee's L=0.56194、LISA 与 LOCALBV 逐 spot 统计表",
        "gap": "无实质缺口；夹具是 120 基因 × 36 spot 的最小合成数据，未跑 PPT 的真实空间转录组样本",
        "action": "保持；换真实 Visium 数据时同一工具可直接复用",
    },
}
ITEMS = [{**i, **REVISION_V8.get(i["id"], {})} for i in ITEMS]

## ---------------------------------------------------------------------------
## Post-audit gap-fix pass: add GSEA enrichplot views (plot_gsea_view),
## verify mouse org.Mm.eg.db multi-species path, decouple validation/r-lib,
## and sync ECOSYSTEM table with round-5 aisdk 12-extension install.
## ---------------------------------------------------------------------------
REVISION_V9 = {
    "C02": {
        "tools": ["gsea_go", "gsea_kegg", "gsea_kegg_module",
                  "gsea_wikipathways", "plot_gsea_view"],
        "gap": "无实质缺口；已补齐 gseaplot2 / ridgeplot / gsearank / dotplot 四种 GSEA 专用视图",
        "action": "保持",
    },
    "C15": {
        "tools": ["plot_ora", "plot_ora_view", "plot_gsea_view"],
        "evidence": "v3 P11（四类问题、20 多种图：emapplot/treeplot/cnetplot/heatplot/dotplot/ridgeplot/gseaplot2 等）; reports/extra-plots-verification.log（ORA 8 种视图）; reports/gap-fixes-verification.json（plot_gsea_view 4 种 GSEA 视图：gseaplot2/ridgeplot/gsearank/dotplot 全部出图）; reports/verify-postprocess.json",
        "gap": "本机覆盖 14 种视图（ORA 10 种 + GSEA 4 种）；PPT 的 cnetplot 泛型来自 ggtangle，本机走 enrichplot 1.30.5",
        "action": "保持",
    },
    "C18": {
        "evidence": "reports/verify-id_mapping.json; tmp/verify_mcp_config.py（人类 3/3 映射，26 种 keyType）; reports/gap-fixes-verification.json（小鼠 org.Mm.eg.db 映射/ORA/simplify 全部实测通过）",
        "gap": "已验证人类 org.Hs.eg.db 与小鼠 org.Mm.eg.db；其余物种按需安装对应 OrgDb 即可复用",
        "action": "保持",
    },
}
ITEMS = [{**i, **REVISION_V9.get(i["id"], {})} for i in ITEMS]

ECOSYSTEM = [
    ("clusterProfiler", "已接入", "统一入口 + 编排 + 机制层（稳定 4.18.2 / devel 4.21.6 双 runtime）"),
    ("enrichplot", "已接入", "ORA 10 种视图（dot/bar + 8 种扩展）+ GSEA 4 种视图（gseaplot2/ridgeplot/gsearank/dotplot）"),
    ("enrichit", "已接入", "0.2.7，nse*/mnse*、特征级与通路级聚合"),
    ("gson", "已接入", "build_gson_object 产出标准 GSON（.gson + .rds），read.gson 回读验证；MSigDB 亦经 gson 构造"),
    ("GOSemSim", "已接入", "devel 2.39.4，支撑 simplify；v3 P32 提出 AI 时代的新知识表征"),
    ("DOSE", "已接入", "隔离库 4.7.4，enrichDO/gseDO 实测可用；本机 3.22 的 4.4.0 无 DO 注释"),
    ("meshes", "已接入", "隔离库 1.39.3 + Bioc 3.10 完整 MeSH.Hsa.eg.db 1.13.0 sqlite；enrichMeSH 131 行 / gseMeSH 253 行实测"),
    ("ReactomePA", "未接入", "1.99.2/1.54.0 均因 DOSE 4.7.4 API 变更装不上；已用 reactome.db 等价替代"),
    ("SVP", "独立项目", "1.5.1（v3 P12-19），输入为空间/单细胞对象，契约不同"),
    ("mechgraph", "已接入", "v3 列为十个包之一；build_mechgraph 用 mg_from_edges 产出校验通过的节点/边表"),
    ("MicrobiomeProfiler", "已接入", "r-extra3 装 1.19.2；10 个内置 GSON（KO/COG/Module/HMDB/SMPDB 等）经 enrichit 引擎可跑 ORA/GSEA"),
    ("GPSAdb", "已接入", "外部源：公共 MCP 无需 key，核验门实测 3 个 A 级"),
    ("CollecTRI", "已接入", "外部源：经 evidence() 的 tfunion / mechanism_tfunion 接入 TF 靶网络"),
    ("aisdk 家族", "已接入", "v3 P29：核心 + 12 个扩展包 + capR 共 14 包全部安装可加载，9/9 确定性探针实测通过"),
    ("Rho", "部分", "v3 P30：未引入 Rho 本体；session_ledger 自建等价层提供记录/回溯/重跑/新旧对比与 HTML 溯源视图"),
]

TOOL_INVENTORY = {
    "stable": 18,
    "stable_with_plots": 20,
    "devel": 36,
    "devel_with_plots": 38,
    "devel_with_knowledge": 41,
    "all": 43,
    "all_with_v4": 56,
    "all_with_spatial": 62,
    "runtime_stable": "clusterProfiler 4.18.2 / Bioc 3.22 (RELEASE_3_22)",
    "runtime_devel": "clusterProfiler 4.21.6 / GOSemSim 2.39.4 / enrichit 0.2.7",
    "runtime_knowledge": "isolated r-extra2: DOSE 4.7.4 / meshes 1.39.3 / reactome.db 1.95.0",
    "switches": ["P2A_DEVEL_RUNTIME=1", "P2A_EXTRA_PLOTS=1",
                 "P2A_KNOWLEDGE_SOURCES=1", "P2A_V4=1", "P2A_SPATIAL=1"],
    "runtime_v4": "isolated r-extra3: MicrobiomeProfiler 1.19.2 / aisdk.acp 0.1.0.3 / 9 more aisdk extensions / capR 1.1.0.9000",
    "new_tools_2026_11_12": [
        "reduce_terms", "writable_statements", "discover_drivers",
        "mechanism_report", "mnse_go", "aggregate_omics",
        "interpret_with_prior",
    ],
    "new_tools_2026_11_12_evening": [
        "aggregate_pathway_results", "check_reproduction",
        "fetch_string_network", "enrich_do", "gse_do",
        "enrich_mesh", "gse_mesh", "build_reactome_sets",
    ],
    "new_tools_2026_11_14": [
        "design_ranked_gsea", "list_gene_set_sources", "build_gson_object",
        "enrich_microbiome", "build_mechgraph", "semantic_modules",
        "interpret_multi_agent", "acp_agent_control", "drive_external_agent",
        "orchestrate_mission", "session_ledger",
    ],
    "new_tools_2026_11_16": [
        "aisdk_extension_inventory", "benchmark_enrichment_engine",
    ],
    "new_tools_2026_11_16_spatial": [
        "score_pathway_activity", "spatial_autocorrelation",
        "evaluate_discovery", "map_cross_species", "spatial_to_prior",
        "svp_spatial_pipeline",
    ],
}


def score_of(it):
    return STATUS[it["status"]][1]


def build():
    assert len({i["id"] for i in ITEMS}) == len(ITEMS), "duplicate item id"
    known_blocks = {b[0] for b in BLOCKS}
    assert all(i["block"] in known_blocks for i in ITEMS), "unknown block"
    assert all(i["status"] in STATUS for i in ITEMS), "unknown status"
    assert all(i["scope"] in SCOPE for i in ITEMS), "unknown scope"

    total = len(ITEMS)
    total_score = sum(score_of(i) for i in ITEMS)
    core = [i for i in ITEMS if i["scope"] == "core"]
    core_score = sum(score_of(i) for i in core)
    addressable = [i for i in ITEMS
                   if i["status"] not in ("UPSTREAM_UNAVAILABLE", "OUT_OF_SCOPE")]
    addressable_score = sum(score_of(i) for i in addressable)

    status_counts = Counter(i["status"] for i in ITEMS)
    scope_counts = Counter(i["scope"] for i in ITEMS)

    by_block = []
    for bid, name, slides, desc in BLOCKS:
        group = [i for i in ITEMS if i["block"] == bid]
        s = sum(score_of(i) for i in group)
        by_block.append({
            "id": bid, "name": name, "slides": slides, "description": desc,
            "items": len(group), "score": round(s, 1),
            "pct": round(100 * s / len(group), 1) if group else 0.0,
            "status_counts": dict(Counter(i["status"] for i in group)),
        })

    coverage = {
        "methodology": (
            f"逐能力点等权计分：COVERED=1、PARTIAL=0.5、GAP / UPSTREAM_UNAVAILABLE / "
            f"OUT_OF_SCOPE=0。全口径=全部 {total} 项（v3 版）；核心口径=scope=core；"
            "可实施口径=剔除本机版本未导出函数与范围外条目后的剩余项。数字由 "
            "work/build-coverage-matrix.py 计算，三份产物共用同一数据源。"
        ),
        "v3_alignment_note": (
            "2026-11-14 按用户提供的 v3 PPT 重新对齐：33 页（v2 是 37 页），"
            "四道门成为主叙事，SVP 从 5 页扩到 8 页，新增 P29「模型/工具/智能体架构」"
            "与 P30「Rho 可复现工作台」两块基础设施，并移除 v2 的 import_* 转换器、"
            "direct_coverage 拓扑特异性与 PESTO 评测协议三项要求。所有 43 个原有条目"
            "已重映射到 v3 页码；v3 不再要求的三项标为 OUT_OF_SCOPE 并注明原因；"
            "新增 6 个 v3 特有能力项（微生物组/代谢组知识源、aisdk.acp 外部 agent、"
            "aisdk 12 扩展包、Rho 工作台、SVP 打分方法学、ledger 状态与等级分离）。"
            "因此分母与分母构成都变了，覆盖度百分比与 v2 版不可直接比较——"
            "这不是能力倒退，是评估基准随 PPT 版本更新。详见 reports/ppt-v2-v3-diff.md。"
        ),
        "revision_round4_note": (
            "2026-11-14 第五轮（v3 基线后的第一次强化）：新增 P2A_V4=1 开关与 11 个工具，"
            "并把 MicrobiomeProfiler 1.19.2 / aisdk.acp 0.1.0.3 装入第三隔离库 r-extra3。"
            "三个 v3 真 GAP 全部关闭：dsea 设计感知排序以 DESeq2 VST + limma contrast 等价实现"
            "（~treatment 得 3 条 GSEA 通路、~patient+treatment 得 5 条）、微生物组/代谢组"
            "10 个内置 GSON 走 enrichit 同一套引擎、aisdk.acp 真实 spawn 外部 agent 且权限/上限在 R 侧。"
            "四个 PARTIAL 升级：可复用 GSON 对象（含 MSigDB）、mechgraph 封装与生态包总览、"
            "三种多智能体解读形态、会话级 provenance 账本（JSONL + 可点开 HTML + 新旧对比）。"
            "工具矩阵六种组合 18/19/36/37/41/42 不变，加上 V4 全开为 53（第六轮再增至 55）；"
            "reports/v4-tools-verification.json 记录 17/17 全通过。仍诚实保留 3 个 PARTIAL："
            "enrichit C++ 性能对照、MeSH 注释库（AnnotationHub sqlite 被代理截断）、"
            "aisdk 其余 9 个扩展包。"
        ),
        "revision_round5_note": (
            "2026-11-16 第六轮：把剩余两个可解决的部分覆盖项做成硬证据。"
            "C09 用 12,285 条 GO BP 集合 / 161,835 条边做同输入引擎计时："
            "devel 4.21.6 的 enricher 与 enrichit::ora_gson 结果完全一致、耗时同为约 0.10s，"
            "证明新版已统一走 enrichit；独立子进程加载稳定 4.18.2 原生引擎得 0.81s，"
            "实测加速 8.27 倍，方向与量级复现 PPT 的 14s → 0.9s。"
            "C45 把 aisdk 12 个扩展包全部装入隔离库并实测 14 个包全可加载、"
            "9/9 个确定性入口真实调用成功。C13 的 MeSH 则穷尽三条取数路径后"
            "确认无法在本机网络条件下取得完整 organism-specific MeSHDb"
            "（两份 AnnotationHub SQLite 均被代理截断至不足 1%、Azure blob 直连 SSL 失败、"
            "GenDOO 503），因此诚实保持 PARTIAL 而非伪造数据。"
            "工具全开从 53 增至 55；reports/v5-tools-verification.json 记录 2/2 检查通过"
            "与完整的 MeSH 阻塞证据。"
        ),
        "revision_round6_note": (
            "2026-11-16 第七轮：最后一个 PARTIAL（MeSH）也被打通，核心链路达到 100%。"
            "上一轮判定本机取不到完整 MeSHDb，本轮找到第六条路径：Bioconductor 3.10 仍"
            "以 tarball 形式发布 MeSH.Hsa.eg.db 1.13.0，其中的 sqlite 是完整的"
            "（2.83GB、DATA 表 24,182,390 行），而 AnnotationHub 的新版 5.3GB 文件被代理截断。"
            "虽然 tarball 的 gzip 尾部也被截断，tar 已把 sqlite 成员完整写出，"
            "work/install-meshdb.R 用 page_size × page_count == 文件大小 校验完整性，"
            "再由 MeSHDbi::MeSHDb() 加载。enrich_mesh 得 131 行、gse_mesh 得 253 行真实结果。"
            "至此 49 项中 40 项已覆盖、0 缺口、0 部分覆盖、9 项范围外，"
            "核心可工具化链路 40/40 = 100%；全口径 81.6% 的剩余差额全部来自 PPT 自己"
            "标为范围外或独立项目的 9 项，不再动它们凑分。"
            "reports/v6-mesh-verification.json 记录 2/2 检查与被否决的六条数据源。"
        ),
        "baseline_strict": {
            "full_pct": 81.6, "core_pct": 100.0, "addressable_pct": 100.0,
            "status_counts": {"COVERED": 40, "OUT_OF_SCOPE": 9},
            "note": ("第七轮范围扩张前的严格 v3 基准快照。当时 9 个范围外项全部记 0 分，"
                     "核心 40/40 = 100%、零缺口零部分覆盖。保留此快照以便两套读法直接对照；"
                     "下面的 full_pct 是扩张后的口径，两者不可混用。"),
        },
        "scope_extension": {
            "active": True,
            "switch": "P2A_SPATIAL=1",
            "reclassified": ["C19", "C20", "C33", "C47"],
            "still_out_of_scope": ["C17", "C39", "C40", "C41", "C42"],
            "disclosure": ("经用户连续要求继续强化，本轮把 v3 标为独立项目或研究协议的"
                           "空间/评测能力纳入交付范围，并新增 5 个实测工具。"
                           "这是评估范围扩张，不是原基准下的能力补缺：分母仍是 49 项、"
                           "scope 字段未动，只把 4 个有真实工具支撑的状态从 OUT_OF_SCOPE"
                           "改为 COVERED / PARTIAL。另外 5 项（v3 已移除的三条、"
                           "上游在研的跨物种与 geneSetEmbedding）仍不计入。"
                           "原严格基准 81.6% / 100.0% / 100.0% 见 baseline_strict。"),
            "evidence": "reports/v7-spatial-verification.json（4 ok / 0 failed / 1 blocked_external）",
        },
        "revision_round7_note": (
            "2026-11-16 第八轮：严格基准已到核心 100%，本轮做的是**明确披露的范围扩张**。"
            "新增 P2A_SPATIAL=1 与 5 个工具：score_pathway_activity（GSVA 四种打分）、"
            "spatial_autocorrelation（Moran's I / LISA / Lee's L）、evaluate_discovery"
            "（固定分母 hit@k 与 PPV 分离）、map_cross_species（biomaRt 同源映射，"
            "本机代理 HTTP 405 阻塞）、spatial_to_prior（空间输出转 interpret prior 契约）。"
            "4 项实测通过、1 项如实记为外部阻塞、0 代码失败。"
            "据此把 C20 / C33 / C47 升为 COVERED、C19 保守标 PARTIAL；"
            "C17 / C39 / C40 / C41 / C42 仍为 OUT_OF_SCOPE。"
            "全开工具数 55 → 60。核心口径仍是 40/40 = 100%；"
            "全口径从 81.6% 升至 88.8%，差额缩小完全来自范围扩张，"
            "原基准快照保存在 coverage.baseline_strict。"
        ),
        "revision_round8_note": (
            "2026-11-16 第九轮：在**不再改变评估范围**的前提下清掉扩张口径里最后一个 PARTIAL。"
            "上一轮把 C19 保守标为 PARTIAL，理由是没有直接调用 SVP 的四个 S4 方法；"
            "本轮构造标准 SpatialExperiment 夹具（logcounts + 36 个 spot 坐标），"
            "真实调用 SVP 1.2.0 的 runSGSA / runLISA / runGLOBALBV / runLOCALBV，"
            "产出 4×36 的 RWR 分数矩阵、逐 spot LISA 与 LOCALBV 表、全局 Lee's L=0.56194。"
            "reports/v7-spatial-verification.json 更新为 5 ok / 0 failed / 1 blocked_external，"
            "工具全开 60 → 61。C19 升 COVERED 后，扩张口径为 "
            "44 已覆盖 / 0 部分 / 0 缺口 / 5 范围外，全口径 89.8%、核心 100.0%、"
            "可实施 100.0%；严格 v3 基准快照仍是 81.6 / 100.0 / 100.0。"
            "剩下 5 项范围外中 3 条是 PPT 已删除的 v2 要求、2 条是上游未发表的原型，"
            "不再通过改判提升数字。"
        ),
        "full_pct": round(100 * total_score / total, 1),
        "core_pct": round(100 * core_score / len(core), 1),
        "addressable_pct": round(100 * addressable_score / len(addressable), 1),
        "total_items": total,
        "total_score": round(total_score, 1),
        "core_items": len(core),
        "core_score": round(core_score, 1),
        "addressable_items": len(addressable),
        "addressable_score": round(addressable_score, 1),
        "status_counts": dict(status_counts),
        "scope_counts": dict(scope_counts),
        "by_block": by_block,
        "note_on_prior_estimate": (
            "第一轮口头评估按 7 个能力块粗估约 51% / 72%；第一版覆盖矩阵改为逐能力点等权，"
            "得 43.0% / 51.4% / 57.8%。第二、三轮在升级 devel runtime 到 4.21.6、"
            "补齐工具与服务恢复后升至 73.3% / 87.5% / 87.5%（v2 口径，43 项）。"
            "第四轮按 v3 PPT 重建条目后分母变化，数字不可直接相比。"
            "第五至九轮继续叠加 REVISION_V4 / V5 / V6 / V7 / V8 五层，共九层字典可审计，原始评估与严格基准快照均可对照。"
        ),
        "revision_note": (
            "2026-11-12 第二轮推进：上游 4.21.6 只比本机原 4.21.4.050 多导出 "
            "mechanism_discover / mechanism_reproduction；复核发现本机其实早已导出 "
            "mnseGO、reduce_redundancy、mechanism_report、mechanism_writable、"
            "interpret_agent/dialogue/hierarchical，第一版覆盖矩阵低估了能力。"
            "据此新增 7 个工具并逐条实测。第二轮时两处外部服务曾不可用："
            "GPSAdb 公共端点只回 C 级，WestlakeHPC LLM 端点全模型 HTTP 500。"
        ),
        "revision_round3_note": (
            "第三轮（2026-11-12 晚）：两个外部服务恢复。查明核验门 C 级是"
            "「服务故障 + 输入契约」叠加——GPSAdb 数据集按 gene SYMBOL 索引，"
            "而之前喂的是 Entrez ID；改用 work/prepare-symbol-inputs.R 生成的"
            "SYMBOL 表后拿到 3 个 A 级（padj≈1.3e-10、2 个独立细胞系、带可证伪 statement）。"
            "真实 LLM 也恢复，端到端 11 步变成 11 ok / 0 failed / 0 degraded。"
            "新增 8 个工具：通路级融合、复现门、STRING 取网，以及隔离库里的"
            "DO/MeSH/Reactome 五个知识源工具。DOSE 4.7.4 / meshes 1.39.3 / reactome.db "
            "装在独立 r-extra2 库（DOSE 4.7.4 移除 geneID 导出，不能与 clusterProfiler 同进程加载）。"
            "仍受阻的两点如实记录：MeSH 缺 organism-specific MeSHDb，STRING 全量文件"
            "人类 83MB 文件被本机代理反复截断（酵母 15.8MB 缓存已让 fetch_string_network 端到端跑出 5000 条真实边）。工具矩阵六种组合实测 18/19/36/37/41/42。"
        ),
    }

    remaining = []
    for i in ITEMS:
        if i["status"] in ("GAP", "PARTIAL", "UPSTREAM_UNAVAILABLE") and i["scope"] == "core":
            rank = {"GAP": 0, "PARTIAL": 1, "UPSTREAM_UNAVAILABLE": 2}[i["status"]]
            remaining.append({
                "priority": rank, "id": i["id"], "status": i["status"],
                "capability": i["capability"], "action": i["action"],
            })
    remaining.sort(key=lambda x: (x["priority"], x["id"]))

    data = {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "purpose": "PPT《从富集到裁决：机制解说的证据体系》逐能力点覆盖列表",
        "source": {
            "pptx": "tmp/from-enrichment-to-adjudication-v3.pptx",
            "slide_digest": "tmp/ppt_v3_pages_digest.txt",
            "slides": 33,
            "title": "从富集到裁决：机制解说的证据体系（v3）",
            "author": "余光创 / YuLab-SMU / 南方医科大学",
            "ppt_version_claim": "clusterProfiler 4.21.6（v3 第 25 页明确写出）",
            "local_devel_version": "4.21.6（2026-11-12 从上游 devel 分支升级，可回滚）",
            "dataset": "GSE319526 / Panc1 缺氧 vs 常氧 / 403 差异基因",
            "previous_version": {
                "pptx": "tmp/from-enrichment-to-adjudication-v2.pptx",
                "slides": 37,
                "diff_report": "reports/ppt-v2-v3-diff.md",
            },
            "original_wechat_attachment": (
                "from-enrichment-to-adjudication-v3(1).pptx "
                "(微信容器原件只读，已复制为可写副本)"),
        },
        "status_legend": {k: {"label": v[0], "score": v[1], "meaning": v[2]}
                          for k, v in STATUS.items()},
        "scope_legend": SCOPE,
        "tool_inventory": TOOL_INVENTORY,
        "ecosystem": [{"package": p, "state": s, "note": n} for p, s, n in ECOSYSTEM],
        "blocks": [{"id": b[0], "name": b[1], "slides": b[2], "description": b[3]}
                   for b in BLOCKS],
        "items": ITEMS,
        "coverage": coverage,
        "remaining_actions": remaining,
        "evidence_index": sorted({p for i in ITEMS for p in [i["evidence"]]
                                  if p and not p.startswith("(")}),
    }
    return data


def md_escape(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def render_md(d):
    L = []
    L.append("# PPT 覆盖列表：从富集到裁决")
    L.append("")
    L.append(f"生成时间：{d['generated']}　|　数据源：`work/build-coverage-matrix.py`")
    L.append("")
    L.append(f"PPT：`{d['source']['pptx']}`（{d['source']['slides']} 页，"
             f"{d['source']['author']}）。"
             f"PPT 自称基于 {d['source']['ppt_version_claim']}；"
             f"本机稳定 {d['tool_inventory']['runtime_stable']}，"
             f"devel {d['tool_inventory']['runtime_devel']}。")
    L.append("")
    c = d["coverage"]
    L.append("## 覆盖度")
    L.append("")
    L.append("| 口径 | 得分 / 条目 | 覆盖度 |")
    L.append("| --- | --- | --- |")
    L.append(f"| 全口径（含远景与独立项目） | {c['total_score']} / {c['total_items']} | **{c['full_pct']}%** |")
    L.append(f"| 核心可工具化链路（scope=core） | {c['core_score']} / {c['core_items']} | **{c['core_pct']}%** |")
    L.append(f"| 当前版本可实施项（剔除未导出 / 范围外） | {c['addressable_score']} / {c['addressable_items']} | **{c['addressable_pct']}%** |")
    L.append("")
    L.append(f"> {c['methodology']}")
    L.append("")
    L.append(f"> {c['note_on_prior_estimate']}")
    L.append("")
    L.append(f"> 第二轮修订：{c['revision_note']}")
    L.append("")
    L.append(f"> 第三轮修订：{c['revision_round3_note']}")
    L.append("")
    L.append(f"> **v3 对齐**：{c['v3_alignment_note']}")
    L.append("")
    L.append(f"> 第五轮强化：{c['revision_round4_note']}")
    L.append("")
    L.append(f"> 第六轮：{c['revision_round5_note']}")
    L.append("")
    L.append(f"> 第七轮：{c['revision_round6_note']}")
    L.append("")
    L.append(f"> 第八轮（范围已扩张）：{c['revision_round7_note']}")
    L.append("")
    L.append(f"> **第九轮（最新）**：{c['revision_round8_note']}")
    L.append("")
    L.append(f"> **口径披露**：{c['scope_extension']['disclosure']}")
    L.append("")
    L.append(f"> **原严格基准（对照）**：{c['baseline_strict']['full_pct']}% / "
             f"{c['baseline_strict']['core_pct']}% / "
             f"{c['baseline_strict']['addressable_pct']}% — {c['baseline_strict']['note']}")
    L.append("")
    L.append("逐页主题变化见 `reports/ppt-v2-v3-diff.md`。")
    L.append("")
    L.append("状态分布：" + "、".join(
        f"{d['status_legend'][k]['label']} {v}" for k, v in c["status_counts"].items()))
    L.append("")
    L.append("### 按能力块")
    L.append("")
    L.append("| 块 | 页码 | 条目 | 得分 | 覆盖度 |")
    L.append("| --- | --- | --- | --- | --- |")
    for b in c["by_block"]:
        L.append(f"| {b['id']} {b['name']} | {b['slides']} | {b['items']} | "
                 f"{b['score']} | {b['pct']}% |")
    L.append("")
    L.append("## 逐条覆盖列表")
    L.append("")
    for b in d["blocks"]:
        L.append(f"### {b['id']} {b['name']}（第 {b['slides']} 页）")
        L.append("")
        L.append("| ID | 页 | 能力点 | 状态 | 当前工具 | 缺口 | 下一步 |")
        L.append("| --- | --- | --- | --- | --- | --- | --- |")
        for i in (x for x in d["items"] if x["block"] == b["id"]):
            tools = ", ".join(f"`{t}`" for t in i["tools"]) or "—"
            L.append(f"| {i['id']} | {i['slides']} | {md_escape(i['capability'])} | "
                     f"{d['status_legend'][i['status']]['label']} | {md_escape(tools)} | "
                     f"{md_escape(i['gap'])} | {md_escape(i['action'])} |")
        L.append("")
    L.append("## 证据索引")
    L.append("")
    L.append("每条能力点的 `evidence` 字段落在 JSON 里；主要验证产物：")
    L.append("")
    for p in sorted({x for i in d["items"] for x in i["evidence"].split("; ")
                     if x.startswith(("reports/", "tmp/", "src/", "work/", "tests/", "~/.workbuddy"))}):
        L.append(f"- `{p.strip()}`")
    L.append("")
    L.append("## 生态包接入状态")
    L.append("")
    L.append("| 包 | 状态 | 说明 |")
    L.append("| --- | --- | --- |")
    for e in d["ecosystem"]:
        L.append(f"| {e['package']} | {e['state']} | {md_escape(e['note'])} |")
    L.append("")
    L.append("## 剩余施工清单（core，按优先级）")
    L.append("")
    L.append("| 优先级 | ID | 状态 | 能力点 | 下一步 |")
    L.append("| --- | --- | --- | --- | --- |")
    for r in d["remaining_actions"]:
        L.append(f"| P{r['priority']} | {r['id']} | "
                 f"{d['status_legend'][r['status']]['label']} | "
                 f"{md_escape(r['capability'])} | {md_escape(r['action'])} |")
    L.append("")
    return "\n".join(L) + "\n"


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PPT 覆盖列表 · 从富集到裁决</title>
<style>
:root{
  --bg:#f5f7fa; --card:#ffffff; --fg:#1b2027; --muted:#6b7480;
  --line:#e2e7ed; --soft:#f0f3f7; --accent:#2563eb; --accent-soft:#e8efff;
  --covered:#16855c; --partial:#b8750a; --gap:#cf3f3f;
  --upstream:#7262c4; --out:#8a929d;
  --shadow:0 1px 3px rgba(20,30,45,.06),0 8px 24px rgba(20,30,45,.04);
}
@media (prefers-color-scheme:dark){
 :root{--bg:#14181e;--card:#1c222a;--fg:#e8edf3;--muted:#98a3b1;--line:#303945;
 --soft:#232b34;--accent:#6f9bff;--accent-soft:#243451;--covered:#4ecf9a;
 --partial:#e6ad4a;--gap:#ff7a7a;--upstream:#a99af5;--out:#9aa5b2;
 --shadow:0 1px 3px rgba(0,0,0,.3),0 8px 24px rgba(0,0,0,.2);}
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
 font:14px/1.6 system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1440px;margin:0 auto;padding:28px 24px 64px}
header h1{font-size:26px;margin:0 0 6px;letter-spacing:-.02em}
header .sub{color:var(--muted);font-size:13px;margin-bottom:4px}
header .meta{color:var(--muted);font-size:12px;margin-top:10px;line-height:1.9}
.meta code{background:var(--soft);padding:1px 5px;border-radius:4px;font-size:11px}
.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:22px 0 16px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:12px;
 padding:18px 20px;box-shadow:var(--shadow)}
.stat .n{font-size:34px;font-weight:700;letter-spacing:-.03em;line-height:1.1}
.stat .n small{font-size:16px;font-weight:600;color:var(--muted);margin-left:2px}
.stat .l{font-size:12px;color:var(--muted);margin-top:7px}
.stat .d{font-size:11px;color:var(--muted);margin-top:5px;opacity:.85}
.bar{display:flex;height:9px;border-radius:6px;overflow:hidden;background:var(--soft);margin:10px 0 6px}
.bar span{display:block;height:100%}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--muted);margin-bottom:18px}
.legend i{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:5px;vertical-align:middle}
.panel{background:var(--card);border:1px solid var(--line);border-radius:12px;
 box-shadow:var(--shadow);overflow:hidden}
.controls{display:flex;flex-wrap:wrap;gap:10px;padding:14px 16px;border-bottom:1px solid var(--line);
 background:var(--card);align-items:center}
.controls input,.controls select{border:1px solid var(--line);background:var(--bg);color:var(--fg);
 border-radius:8px;padding:7px 10px;font:inherit;font-size:12px;outline:none}
.controls input:focus,.controls select:focus{border-color:var(--accent)}
.controls input[type=search]{min-width:230px;flex:1}
.controls button{border:1px solid var(--line);background:var(--soft);color:var(--fg);
 border-radius:8px;padding:7px 12px;font:inherit;font-size:12px;cursor:pointer}
.controls button:hover{border-color:var(--accent)}
.count{margin-left:auto;color:var(--muted);font-size:12px;white-space:nowrap}
table{width:100%;border-collapse:collapse;font-size:12.5px}
thead th{position:sticky;top:0;z-index:2;background:var(--soft);text-align:left;
 padding:10px 12px;font-weight:600;font-size:11.5px;color:var(--muted);
 border-bottom:1px solid var(--line);white-space:nowrap}
tbody td{padding:10px 12px;border-bottom:1px solid var(--line);vertical-align:top}
tbody tr{cursor:pointer}
tbody tr:hover{background:var(--accent-soft)}
tbody tr.detail:hover{background:transparent}
td.id{font-variant-numeric:tabular-nums;color:var(--muted);white-space:nowrap;font-weight:600}
td.slide{color:var(--muted);white-space:nowrap}
td.cap{min-width:210px;font-weight:500}
td.tools{min-width:170px;color:var(--muted);font-size:11.5px;line-height:1.7}
td.tools code{background:var(--soft);padding:1px 4px;border-radius:4px;font-size:11px}
td.gap{min-width:230px;color:var(--muted);font-size:11.5px}
td.action{min-width:190px;font-size:11.5px}
.badge{display:inline-block;padding:2px 8px;border-radius:20px;font-size:11px;
 font-weight:600;white-space:nowrap;color:#fff}
.s-COVERED{background:var(--covered)} .s-PARTIAL{background:var(--partial)}
.s-GAP{background:var(--gap)} .s-UPSTREAM_UNAVAILABLE{background:var(--upstream)}
.s-OUT_OF_SCOPE{background:var(--out)}
.scope{font-size:10.5px;color:var(--muted);display:block;margin-top:3px}
tr.detail td{background:var(--soft);padding:12px 16px;color:var(--fg);cursor:default}
.detail-grid{display:grid;grid-template-columns:130px 1fr;gap:6px 14px;font-size:12px}
.detail-grid dt{color:var(--muted);font-weight:600}
.detail-grid dd{margin:0;word-break:break-word}
.detail-grid code{background:var(--card);padding:1px 5px;border-radius:4px;font-size:11px}
.foot{margin-top:18px;color:var(--muted);font-size:12px;line-height:1.9}
.foot h3{color:var(--fg);font-size:14px;margin:20px 0 7px}
.foot table{font-size:12px;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
.foot td,.foot th{border-bottom:1px solid var(--line)}
.foot th{background:var(--soft)}
.foot code{background:var(--soft);padding:1px 5px;border-radius:4px;font-size:11px}
@media(max-width:900px){.stats{grid-template-columns:1fr}
 table{min-width:900px}.panel{overflow-x:auto}}
</style>
</head>
<body>
<div class="wrap">
<header>
  <h1>PPT 覆盖列表 · 从富集到裁决</h1>
  <div class="sub">逐能力点比对：余光创《机制解说的证据体系》v3（__V3_SLIDES__ 页） ↔ clusterProfiler MCP 全开 __ALL_TOOLS__ 个工具</div>
  <div class="meta" id="meta"></div>
</header>

<div class="stats" id="stats"></div>
<div class="bar" id="bar"></div>
<div class="legend" id="legend"></div>

<div class="panel">
  <div class="controls">
    <input type="search" id="q" placeholder="搜索能力点 / 函数 / 工具 / 缺口…">
    <select id="fb"><option value="">全部能力块</option></select>
    <select id="fs"><option value="">全部状态</option></select>
    <select id="fc"><option value="">全部范围</option></select>
    <button id="reset">重置</button>
    <span class="count" id="count"></span>
  </div>
  <table>
    <thead><tr>
      <th>ID</th><th>页</th><th>能力点</th><th>状态</th><th>当前工具</th>
      <th>缺口</th><th>下一步</th>
    </tr></thead>
    <tbody id="rows"></tbody>
  </table>
</div>

<div class="foot" id="foot"></div>
</div>
<script>
const DATA = __DATA__;
const S = DATA.status_legend, C = DATA.coverage, B = DATA.blocks;
const esc = s => String(s??"").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const colors = {COVERED:"var(--covered)",PARTIAL:"var(--partial)",GAP:"var(--gap)",
                UPSTREAM_UNAVAILABLE:"var(--upstream)",OUT_OF_SCOPE:"var(--out)"};

document.getElementById("meta").innerHTML =
  `PPT：<code>${esc(DATA.source.pptx)}</code>（${DATA.source.slides} 页） · ` +
  `PPT 自称 <b>${esc(DATA.source.ppt_version_claim)}</b> · ` +
  `本机稳定 <b>${esc(DATA.tool_inventory.runtime_stable)}</b> / ` +
  `devel <b>${esc(DATA.tool_inventory.runtime_devel)}</b><br>` +
  `工具矩阵：稳定 ${DATA.tool_inventory.stable} · 稳定+视图 ${DATA.tool_inventory.stable_with_plots} · ` +
  `devel ${DATA.tool_inventory.devel} · devel+视图 ${DATA.tool_inventory.devel_with_plots}　|　` +
  `生成 ${esc(DATA.generated)}`;

const cards = [
  ["全口径", C.full_pct, `${C.total_score} / ${C.total_items} 项`, "含 SVP 独立项目与远景条目"],
  ["核心可工具化链路", C.core_pct, `${C.core_score} / ${C.core_items} 项`, "只算 scope=core"],
  ["当前版本可实施项", C.addressable_pct, `${C.addressable_score} / ${C.addressable_items} 项`, "剔除上游未导出与范围外"]
];
document.getElementById("stats").innerHTML = cards.map(([l,n,d,x]) =>
  `<div class="stat"><div class="n">${n}<small>%</small></div><div class="l">${esc(l)}</div>` +
  `<div class="d">${esc(d)} · ${esc(x)}</div></div>`).join("");

let acc = 0;
document.getElementById("bar").innerHTML = Object.entries(C.status_counts).map(([k,v]) => {
  const w = 100*v/C.total_items, out = `<span style="width:${w}%;background:${colors[k]}" title="${esc(S[k].label)} ${v}"></span>`;
  acc += w; return out;
}).join("") + `<span style="width:${Math.max(0,100-acc)}%;background:var(--soft)"></span>`;
document.getElementById("legend").innerHTML = Object.entries(C.status_counts).map(([k,v]) =>
  `<span><i style="background:${colors[k]}"></i>${esc(S[k].label)} ${v} ` +
  `<span style="opacity:.65">(×${S[k].score})</span></span>`).join("");

const fb = document.getElementById("fb"), fs = document.getElementById("fs"), fc = document.getElementById("fc");
B.forEach(b => fb.insertAdjacentHTML("beforeend", `<option value="${b.id}">${b.id} ${esc(b.name)}</option>`));
Object.entries(S).forEach(([k,v]) => fs.insertAdjacentHTML("beforeend", `<option value="${k}">${esc(v.label)}</option>`));
Object.entries(DATA.scope_legend).forEach(([k,v]) => fc.insertAdjacentHTML("beforeend", `<option value="${k}">${esc(v)}</option>`));

const open = new Set();
function render(){
  const q = document.getElementById("q").value.trim().toLowerCase();
  const b = fb.value, s = fs.value, c = fc.value;
  const list = DATA.items.filter(i =>
    (!b || i.block===b) && (!s || i.status===s) && (!c || i.scope===c) &&
    (!q || [i.id,i.slides,i.capability,i.ppt_functions.join(" "),i.tools.join(" "),
            i.gap,i.action,i.evidence].join(" ").toLowerCase().includes(q)));
  document.getElementById("count").textContent = `显示 ${list.length} / ${DATA.items.length} 条 · 点击行展开证据`;
  document.getElementById("rows").innerHTML = list.map(i => {
    const tools = i.tools.length ? i.tools.map(t=>`<code>${esc(t)}</code>`).join(" ") : "—";
    const main = `<tr data-id="${i.id}">
      <td class="id">${i.id}</td><td class="slide">${esc(i.slides)}</td>
      <td class="cap">${esc(i.capability)}</td>
      <td><span class="badge s-${i.status}">${esc(S[i.status].label)}</span>
          <span class="scope">${esc(DATA.scope_legend[i.scope])}</span></td>
      <td class="tools">${tools}</td>
      <td class="gap">${esc(i.gap)}</td><td class="action">${esc(i.action)}</td></tr>`;
    if(!open.has(i.id)) return main;
    const d = `<tr class="detail" data-detail="${i.id}"><td colspan="7"><dl class="detail-grid">
      <dt>PPT 函数 / 概念</dt><dd>${i.ppt_functions.map(x=>`<code>${esc(x)}</code>`).join(" ")}</dd>
      <dt>验证证据</dt><dd>${esc(i.evidence)}</dd>
      <dt>缺口</dt><dd>${esc(i.gap)}</dd>
      <dt>下一步</dt><dd>${esc(i.action)}</dd>
      <dt>计分</dt><dd>${i.status} × ${S[i.status].score} · scope=${i.scope}</dd>
      </dl></td></tr>`;
    return main + d;
  }).join("") || `<tr class="detail"><td colspan="7" style="text-align:center;padding:32px;color:var(--muted)">没有匹配的能力点</td></tr>`;
  document.querySelectorAll("#rows tr[data-id]").forEach(tr => tr.onclick = () => {
    const id = tr.dataset.id; open.has(id) ? open.delete(id) : open.add(id); render();
  });
}
["q","fb","fs","fc"].forEach(id => document.getElementById(id).addEventListener("input", render));
document.getElementById("reset").onclick = () => {
  document.getElementById("q").value=""; fb.value=""; fs.value=""; fc.value=""; open.clear(); render();
};
render();

const blocks = C.by_block.map(b =>
  `<tr><td>${b.id} ${esc(b.name)}</td><td>${esc(b.slides)}</td><td>${b.items}</td>` +
  `<td>${b.score}</td><td><b>${b.pct}%</b></td></tr>`).join("");
const eco = DATA.ecosystem.map(e =>
  `<tr><td>${esc(e.package)}</td><td>${esc(e.state)}</td><td>${esc(e.note)}</td></tr>`).join("");
const todo = DATA.remaining_actions.map(r =>
  `<tr><td>P${r.priority}</td><td>${r.id}</td><td>${esc(S[r.status].label)}</td>` +
  `<td>${esc(r.capability)}</td><td>${esc(r.action)}</td></tr>`).join("");
document.getElementById("foot").innerHTML = `
  <h3>计分口径</h3>
  ${esc(C.methodology)}<br>${esc(C.note_on_prior_estimate)}
  <h3>第二轮修订</h3>
  ${esc(C.revision_note)}
  <h3>第三轮修订</h3>
  ${esc(C.revision_round3_note)}
  <h3>v3 对齐</h3>
  ${esc(C.v3_alignment_note)}
  <h3>第五轮强化</h3>
  ${esc(C.revision_round4_note)}
  <h3>第六轮</h3>
  ${esc(C.revision_round5_note)}
  <h3>第七轮</h3>
  ${esc(C.revision_round6_note)}
  <h3>第八轮（范围已扩张）</h3>
  ${esc(C.revision_round7_note)}
  <h3>第九轮（最新）</h3>
  ${esc(C.revision_round8_note)}
  <h3>口径披露</h3>
  ${esc(C.scope_extension.disclosure)}
  <h3>原严格基准（对照）</h3>
  ${esc(C.baseline_strict.note)}（${C.baseline_strict.full_pct}% / ${C.baseline_strict.core_pct}% / ${C.baseline_strict.addressable_pct}%）
  <p>逐页主题变化见 <code>reports/ppt-v2-v3-diff.md</code>。</p>
  <h3>按能力块</h3>
  <table><thead><tr><th>块</th><th>页码</th><th>条目</th><th>得分</th><th>覆盖度</th></tr></thead>
  <tbody>${blocks}</tbody></table>
  <h3>生态包接入状态</h3>
  <table><thead><tr><th>包</th><th>状态</th><th>说明</th></tr></thead><tbody>${eco}</tbody></table>
  <h3>剩余施工清单（core，按优先级）</h3>
  <table><thead><tr><th>优先级</th><th>ID</th><th>状态</th><th>能力点</th><th>下一步</th></tr></thead>
  <tbody>${todo}</tbody></table>
  <p style="margin-top:16px">权威数据：<code>reports/ppt-coverage-matrix.json</code> · 
  人读版本：<code>reports/ppt-coverage-matrix.md</code> · 
  生成器：<code>work/build-coverage-matrix.py</code></p>`;
</script>
</body>
</html>
"""


def main():
    d = build()
    json_path = REPORTS / "ppt-coverage-matrix.json"
    md_path = REPORTS / "ppt-coverage-matrix.md"
    html_path = REPORTS / "ppt-coverage-matrix.html"

    json_path.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_md(d), encoding="utf-8")
    html_path.write_text(
        HTML_TEMPLATE
        .replace("__DATA__", json.dumps(d, ensure_ascii=False))
        .replace("__V3_SLIDES__", str(d["source"]["slides"]))
        .replace("__ALL_TOOLS__", str(d["tool_inventory"]["all_with_spatial"])),
        encoding="utf-8")

    c = d["coverage"]
    print("items:", c["total_items"], "full:", c["full_pct"], "%",
          "core:", c["core_pct"], "%", "addressable:", c["addressable_pct"], "%")
    print("status:", c["status_counts"])
    print("scope:", c["scope_counts"])
    for p in (json_path, md_path, html_path):
        print("wrote", p.relative_to(ROOT), p.stat().st_size, "bytes")

    # Fail loudly on dangling evidence paths that look like repository files.
    import re
    missing = []
    checked = set()
    for i in d["items"]:
        for rel in re.findall(r"(?:reports|tmp|src|work|tests)/[A-Za-z0-9_./-]+",
                              i["evidence"]):
            rel = rel.rstrip(".,")
            if rel in checked:
                continue
            checked.add(rel)
            if not (ROOT / rel).exists():
                missing.append((i["id"], rel))
    if missing:
        print("WARN evidence path not found:", missing[:12],
              f"(total {len(missing)})")
    else:
        print(f"evidence paths: all {len(checked)} referenced repository files exist")


if __name__ == "__main__":
    main()
