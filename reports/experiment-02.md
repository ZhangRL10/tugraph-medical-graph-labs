# 实验二 · 用图算法比较药品说明书中的不良反应

**选题状态**　SIDER 4.1 已在学习通留言，老师尚未回复。本报告记录本地试做结果。

本实验回答两个问题：在 SIDER 收录的说明书中，哪些不良反应连接的药品范围最广？如果以布洛芬为起点，哪些药品在图中具有相似的反应记录？前者采用 PageRank 分析中心性，后者采用 Node2Vec 生成节点嵌入，再用 Cypher 回查具体关联。

## 数据、建图与验证

SIDER 从公开药品说明书整理药品和不良反应，用标准术语表示反应。原始关联表有 309,849 行，满足课程对公开数据至少一万行的要求。保留 163,206 条首选术语（PT）记录，按药品 flat ID 和反应概念 ID 去重，再由 ID 连接药品名。[官方下载与字段说明](https://sideeffects.embl.de/download/) · [来源文件与校验值](../experiments/02-graph-analysis/prepare_sider.py)

在 TuGraph 4.5.2 中建立独立子图 `sider_lab02_pilot`。节点沿用实验一的模型，将实验样本扩展到 SIDER 全量 PT 记录。

| 图元素 | 源文件去重后 | TuGraph 回查 |
|---|---:|---:|
| 药品节点 Drug | 1,430 | 1,430 |
| 不良反应节点 Reaction | 4,251 | 4,251 |
| 药品说明书收录反应的有向边 LISTS | 145,321 | 145,321 |

程序从 TuGraph 读回完整的节点 ID、名称和边的端点，与源数据逐条比对。5,681 个节点均有邻居。下列 Python 算法以这份读回的图为输入。[建图与验证代码](../experiments/02-graph-analysis/sider_graph.py)

## PageRank：哪些反应在记录网络中连接较广？

PageRank 让每个节点把部分得分分给邻居，迭代后得到各节点在图中的相对权重。先在 TuGraph 原图上执行内置算法 30 轮，前五项依次为恶心、皮炎、头痛、呕吐和皮疹。

```cypher
CALL algo.pagerank(30) YIELD node, pr
RETURN node.id AS id, node.name AS name, pr
ORDER BY pr DESC LIMIT 5
```

![TuGraph 管理页面中内置 PageRank 返回的前五个节点](images/experiment-02-pagerank.png)

为同时比较药品和反应，再让每条关联可以沿两个方向行走，在 Python 的稀疏矩阵上计算 PageRank。采用均匀初值、0.85 阻尼系数，连续两轮得分向量的绝对差之和小于 10⁻¹⁰ 时停止，实测 142 轮收敛。下表分别在同类节点中排序。

| 排名 | 反应 | 双向 PageRank | 关联药品数 | 药品 | 双向 PageRank | 关联反应数（度数名次） |
|---:|---|---:|---:|---|---:|---:|
| 1 | Nausea | 0.003528 | 1,207 | aripiprazole | 0.003303 | 741（2） |
| 2 | Headache | 0.003204 | 1,115 | citalopram | 0.003176 | 722（3） |
| 3 | Dermatitis | 0.003173 | 1,096 | bortezomib | 0.002733 | 588（7） |
| 4 | Rash | 0.003131 | 1,088 | pregabalin | 0.002602 | 742（1） |
| 5 | Vomiting | 0.003129 | 1,087 | lasofoxifene | 0.002439 | 328（58） |

五个反应按关联药品数排序时名次相同。恶心居首，用 Cypher 按反应 ID `C0027497` 反查，得到 1,207 种不同药品。药品一侧，lasofoxifene 的度数排第 58，双向 PageRank 排第 5，说明节点接收的权重还取决于邻居如何分配各自的得分。这些结果衡量历史说明书的记录范围；估计患者发生率还需要用药人数和病例数。

## Node2Vec：布洛芬有哪些近邻？

在双向图上从每个节点发起游走，依次采样下一邻居。权重取决于下一步是返回上一节点、走向上一节点的邻居，还是继续向外探索。把游走序列交给 Skip-gram 训练，让经常在相似上下文出现的节点得到相近向量。[Node2Vec 原始论文](https://cs.stanford.edu/~jure/pubs/node2vec-kdd16.pdf) · [采样、训练与 PageRank 代码](../experiments/02-graph-analysis/algorithms.py)

每节点发起 6 次长度为 32 的游走，返回参数 p=1、外向参数 q=2。训练窗口为 5，负采样数为 5，训练 6 轮，随机种子 42，单工作线程。得到 5,681 个 64 维向量。以布洛芬为查询节点，排除自身，仅在其余 1,429 种药品中按余弦相似度排序。表中的 Jaccard 系数为两种药品的共同反应数除以反应并集大小，可与向量排序对照。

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

## 复现

本次使用 Python 3.12 和仓库固定的 TuGraph 4.5.2 镜像。以下命令适用于 Windows PowerShell，在仓库根目录运行。`py -3.12` 可替换为本机 Python 3.12 可执行文件的路径。数据校验通过后会复用本地已有文件，缺少时从官网下载。

```powershell
docker compose up -d --wait tugraph
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r experiments/02-graph-analysis/requirements.txt
$env:OPENBLAS_NUM_THREADS = '1'
.\.venv\Scripts\python.exe experiments/02-graph-analysis/run.py
```

按提示输入本机 TuGraph 密码。程序依次补齐试验子图、核对源记录、运行两种算法、复查近邻证据。完整参数、查询和排名保存在 [results.json](../experiments/02-graph-analysis/results.json)，节点 ID 与向量保存在本地 `data/processed/sider_lab02_pilot/embeddings.npz`。在同一台机器和上述环境中完整复跑后，两次向量文件的 SHA-256 一致。[实验入口](../experiments/02-graph-analysis/run.py)
