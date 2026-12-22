# 实验二　基于 PageRank 与 Node2Vec 的药品不良反应关联网络分析

**摘要**　本实验利用 SIDER 4.1 构建药品与不良反应二部图，从全图结构和局部相似性两个角度分析说明书收录的关联。经术语筛选及去重，图中保留 1,430 种药品、4,251 个反应概念和 145,321 条关联。在 TuGraph 原图和双向邻接图上分别计算 PageRank 后，恶心均位居首位；图查询证实其与 1,207 种药品相连。在双向图上训练 Node2Vec 得到 5,681 个 64 维节点向量。布洛芬的前两位药品近邻依次为 mefenamic 和萘普生，而萘普生与布洛芬共有的反应更多。两种排序反映了多步游走上下文与直接邻居集合所刻画的不同结构特征。

## 1. 实验目的与分析思路

第一个问题是哪些反应在说明书关联网络中处于中心位置，以及中心性排序与直接关联药品数有何关系。为此，使用 PageRank 计算节点权重，同时保留度数作为可直接解释的参照。第二个问题是以布洛芬为查询对象时，哪些药品具有相似的反应记录。实验使用 Node2Vec 学习节点向量，按余弦相似度检索近邻，再由 Cypher 查出共同反应，以原始图关系解释候选药品的排序。

## 2. 数据来源、图构建与质量检验

SIDER 从公开药品说明书整理药品和不良反应，用标准术语表示反应。原始关联表有 309,849 行，满足课程对公开数据至少一万行的要求。保留 163,206 条首选术语（PT）记录，按药品 flat ID 和反应概念 ID 去重，再由 ID 连接药品名。[官方下载与字段说明](https://sideeffects.embl.de/download/) · [来源文件与校验值](../experiments/02-graph-analysis/prepare_sider.py)

在 TuGraph 4.5.2 中建立独立子图 `sider_lab02_pilot`。节点沿用实验一的模型，将实验样本扩展到 SIDER 全量 PT 记录。

**表 1　SIDER 全量首选术语关联图的规模与数据库校验**

| 图元素 | 源文件去重后 | TuGraph 回查 |
|---|---:|---:|
| 药品节点 Drug | 1,430 | 1,430 |
| 不良反应节点 Reaction | 4,251 | 4,251 |
| 药品说明书收录反应的有向边 LISTS | 145,321 | 145,321 |

程序从 TuGraph 读回完整的节点 ID、名称和边的端点，与源数据逐条比对。5,681 个节点均有邻居。下列 Python 算法以这份读回的图为输入。[建图与验证代码](../experiments/02-graph-analysis/sider_graph.py)

## 3. PageRank 中心性分析

PageRank 将节点得分表示为随机跳转与邻居传入权重之和。沿一条边传入的权重取决于起点当前的得分，以及该起点可将得分分给多少个邻居。在原始业务图中，所有边均由药品指向反应。首先调用 TuGraph 内置算法，在该图上迭代 30 轮，所得前五项依次为恶心、皮炎、头痛、呕吐和皮疹。图 1 给出了数据库实际执行的语句及输出。

```cypher
CALL algo.pagerank(30) YIELD node, pr
RETURN node.id AS id, node.name AS name, pr
ORDER BY pr DESC LIMIT 5
```

![TuGraph 管理页面中内置 PageRank 返回的前五个节点](images/experiment-02-pagerank.png)

*图 1　TuGraph 原始有向图上的 PageRank 前五项*

为研究反应节点向药品节点传回权重时的网络结构，在 Python 中将每条已核验关联转换为两个方向的邻接项，并在稀疏矩阵上重新计算 PageRank。每个节点的初值均为 1/5,681，阻尼系数为 0.85；当连续两轮得分向量各分量绝对差之和小于 10⁻¹⁰ 时停止。本次计算在第 142 轮满足条件。表 2 依据这一双向图的得分，在同类型节点内分别排序。图 1 与表 2 的传播方向和迭代设置均有差异，应分别解释。

**表 2　双向图中反应与药品的 PageRank 前五名**

| 排名 | 反应 | 双向 PageRank | 关联药品数 | 药品 | 双向 PageRank | 关联反应数（度数名次） |
|---:|---|---:|---:|---|---:|---:|
| 1 | Nausea | 0.003528 | 1,207 | aripiprazole | 0.003303 | 741（2） |
| 2 | Headache | 0.003204 | 1,115 | citalopram | 0.003176 | 722（3） |
| 3 | Dermatitis | 0.003173 | 1,096 | bortezomib | 0.002733 | 588（7） |
| 4 | Rash | 0.003131 | 1,088 | pregabalin | 0.002602 | 742（1） |
| 5 | Vomiting | 0.003129 | 1,087 | lasofoxifene | 0.002439 | 328（58） |

五个反应按关联药品数排序时名次相同。恶心居首，用 Cypher 按反应 ID `C0027497` 反查，得到 1,207 种不同药品。药品一侧，lasofoxifene 的度数排第 58，双向 PageRank 排第 5，说明节点接收的权重还取决于邻居如何分配各自的得分。这些结果衡量历史说明书的记录范围；估计患者发生率还需要用药人数和病例数。

## 4. Node2Vec 嵌入与药品近邻检索

在双向图上从每个节点发起游走，依次采样下一邻居。权重取决于下一步是返回上一节点、走向上一节点的邻居，还是继续向外探索。把游走序列交给 Skip-gram 训练，让经常在相似上下文出现的节点得到相近向量。[Node2Vec 原始论文](https://cs.stanford.edu/~jure/pubs/node2vec-kdd16.pdf) · [采样、训练与 PageRank 代码](../experiments/02-graph-analysis/algorithms.py)

每节点发起 6 次长度为 32 的游走，返回参数 p=1、外向参数 q=2。训练窗口为 5，负采样数为 5，训练 6 轮，随机种子 42，单工作线程。得到 5,681 个 64 维向量。以布洛芬为查询节点，排除自身，仅在其余 1,429 种药品中按余弦相似度排序。表中的 Jaccard 系数为两种药品的共同反应数除以反应并集大小，可与向量排序对照。

**表 3　以布洛芬为查询节点的前五位近邻及其反应集合重叠情况**

| 排名 | 药品（源文件名称） | 余弦相似度 | 与布洛芬共有反应数 | Jaccard |
|---:|---|---:|---:|---:|
| 1 | mefenamic | 0.6793 | 128 | 0.4281 |
| 2 | naproxen | 0.6767 | 195 | 0.4768 |
| 3 | ketorolac | 0.6600 | 143 | 0.4281 |
| 4 | etodolac | 0.6288 | 143 | 0.4613 |
| 5 | oxaprozin | 0.6264 | 119 | 0.4034 |

布洛芬在图中关联 287 个反应，mefenamic 关联 140 个，二者共享 128 个。以下查询在 TuGraph 中返回 128 行，每个反应的 ID 和名称都与邻居集合的交集一致。图中展示其中三条两跳路径。

```cypher
MATCH (a:Drug {id:'CID100003672'})-[:LISTS]->(r:Reaction)
      <-[:LISTS]-(b:Drug {id:'CID100004044'})
RETURN r.id, r.name ORDER BY r.id
```

*图 2　布洛芬与 mefenamic 的三条共同反应路径（节选）*

```mermaid
graph LR
    I[ibuprofen] --> A[Abdominal pain · 腹痛]
    M[mefenamic] --> A
    I --> B[Alopecia · 脱发]
    M --> B
    I --> C[Anaemia · 贫血]
    M --> C
```

萘普生与布洛芬共享的反应更多，向量排名却略低。Jaccard 直接比较反应集合，Node2Vec 还利用多跳游走的上下文。前两名的余弦分数仅相差约 0.0026，因此这里将它们解释为当前参数下的相近候选；这个排名不能用于判断两种药品能否替换。

## 5. 平台端的算法调用与结果核验

平台提供两条可复核的分析路径。选择 PageRank 后，后端调用 TuGraph 内置过程并按得分降序返回前五项，浏览器实测首位为 Nausea，得分约为 0.00055108，与图 1 的原图计算一致。选择 Node2Vec 后，系统读取已训练的节点向量，根据用户指定的药品实时计算余弦相似度，再从 TuGraph 回查候选药品及查询药品的邻居集合。离线训练与在线近邻查询分开进行，查询耗时仅覆盖索引读取、相似度计算与图关系核验。

![药品向量检索及共有反应统计](images/platform-analysis.png)

*图 3　平台中以布洛芬为查询对象的 Node2Vec 近邻及共同反应*

从“数据集管理”重新触发训练后，后端生成 5,681 × 64 的向量矩阵。以布洛芬为查询对象，首位候选 mefenamic 的余弦相似度为 0.6793，共有反应 128 种，Jaccard 系数为 0.4281，与表 3 一致。点击近邻行可查看共有反应名称，历史详情则保存当次计算的数值和回查语句。[平台分析代码](../backend/labs.py) · [平台运行说明](../README.md)

## 6. 讨论与结论

度数可以说明一个节点直接连接多少种药品或反应，PageRank 则体现这些邻居在全图中的权重及其可分配权重的邻接数。lasofoxifene 的两个名次差异说明，仅凭其关联反应数无法复原中心性排名。对于布洛芬，Node2Vec 和邻居交集均能提供可回查的相似性证据，但前两名之间较小的余弦分差限制了对其先后次序的解释。本实验固定了一组游走与训练参数，未估计跨随机种子或参数设定的排名波动。

综合两项分析，PageRank 适合定位需要进一步核查的中心节点，Node2Vec 适合从多步关联中选取比较对象，而共同反应查询给出了可以逐项检查的依据。三类结果的解释均限于 SIDER 4.1 的说明书收录关系。

## 7. 复现条件与输出文件

本次使用 Python 3.12 和仓库固定的 TuGraph 4.5.2 镜像。以下命令适用于 Windows PowerShell，在仓库根目录运行。`py -3.12` 可替换为本机 Python 3.12 可执行文件的路径。数据校验通过后会复用本地已有文件，缺少时从官网下载。

```powershell
docker compose up -d --wait tugraph
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r experiments/02-graph-analysis/requirements.txt
$env:OPENBLAS_NUM_THREADS = '1'
.\.venv\Scripts\python.exe experiments/02-graph-analysis/run.py
```

按提示输入本机 TuGraph 密码。程序依次补齐试验子图、核对源记录、运行两种算法、复查近邻证据。完整参数、查询和排名保存在 [results.json](../experiments/02-graph-analysis/results.json)，节点 ID 与向量保存在本地 `data/processed/sider_lab02_pilot/embeddings.npz`。在同一台机器和上述环境中完整复跑后，两次向量文件的 SHA-256 一致。[实验入口](../experiments/02-graph-analysis/run.py)
