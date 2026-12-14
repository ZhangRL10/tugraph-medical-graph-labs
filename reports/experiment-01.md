# 实验一　基于 TuGraph 的药品与不良反应关联图构建及查询验证

**摘要**　本实验以 SIDER 4.1 收录的六种药品为样本，考察药品说明书记录转换为属性图后，能否保留原有实体及关联，并支持可复核的统计查询。实验在本地部署 TuGraph，将药品和不良反应分别建模为节点，以有向边表示说明书中的收录关系。导入后，程序逐条比对节点属性及边的端点，通过临时节点验证增删改查，并以原始文件独立计算药品关联的反应种类数。数据库共载入 577 个节点和 1,216 条边。前五名的顺序及计数均与源文件一致，其中萘普生关联 317 种反应，在所选样本中居首。

## 1. 实验目的与验证设计

本实验检验从源文件到查询结果的三个环节。首先，检查清洗后的每一个药品、反应概念和关联能否在图中找到。其次，对同一条临时记录依次进行写入、查询、更新和删除，用后续查询观察前一步的实际效果。最后，提出聚合问题“六种药品中，哪些药品的说明书收录了最多种不同的不良反应”，分别在图中和源文件上求解。两种计算采用相同的取样与去重口径，使排序差异能够追溯到数据转换或查询逻辑。

## 2. 实验环境与数据库部署

实验使用 Windows、WSL 2、Docker Desktop 的 Linux 容器后端和 TuGraph 4.5.2。项目的 Compose 文件固定了镜像摘要，将数据库和日志分别挂载到命名卷，并将管理页面、Bolt 和 RPC 端口绑定到本机。以下命令均从仓库根目录执行。[环境配置](../compose.yaml)

1. 在 Windows 安装并启用 WSL 2，启动 Docker Desktop，等待 Linux 容器引擎就绪。
2. 执行 `docker compose up -d --wait tugraph` 启动服务。执行 `docker compose ps` 检查，本次服务状态为 `healthy`。
3. 浏览器打开 `http://127.0.0.1:7070/`，选择 Bolt，填写 `127.0.0.1:7687` 并登录。下图是在实验数据导入后重新登录时截取的。右上角的 `admin` 菜单显示“退出登录”，项目列表中可见 `default` 和本次实验的 `sider_lab01`。账号与首次登录说明见[项目首页](../README.md)。

![登录后的 TuGraph 图项目首页](images/experiment-01-tugraph-login.png)

*图 1　TuGraph 登录后的图项目列表*

## 3. 数据来源与属性图设计

样本固定选取萘普生、对乙酰氨基酚、阿司匹林、布洛芬、二甲双胍和奥美拉唑。按这六种药品的 STITCH flat ID 选择记录，保留 MedDRA 首选术语（PT），以“药品 ID、反应概念 ID”去重。同一反应可以出现在多种药品说明书中，它们共享一个反应节点。药品英文名取自 `drug_names.tsv`，关联和反应名称取自 `meddra_all_se.tsv.gz`。[SIDER 4.1 下载与字段说明](https://sideeffects.embl.de/download/)

**表 1　属性图中的实体、主键与关系方向**

| 图元素 | 主键或方向 | 业务含义 |
|---|---|---|
| `Drug` 节点 | `id` 为 STITCH flat ID | `name` 保存药品英文名 |
| `Reaction` 节点 | `id` 为 PT 对应的 UMLS 概念 ID | `name` 保存反应的标准英文名 |
| `LISTS` 边 | `Drug → Reaction` | 该药品的说明书收录了该反应 |

图模型保存在独立子图 `sider_lab01`。下图为 TuGraph「模型定义」页面，可看到两种节点及边的方向。[模型和导入列映射](../experiments/01-tugraph/import.json)

![TuGraph 模型定义，Drug 经 LISTS 指向 Reaction](images/experiment-01-schema.png)

*图 2　药品与反应概念的有向关联模型*

## 4. 数据导入与一致性检验

运行以下命令。第一条下载或校验原始文件的 SHA-256。第二条生成三份无表头 CSV，提示输入本地 TuGraph 管理账号密码，然后调用 TuGraph 的在线导入过程，按药品、反应、关联的顺序导入。复现使用 Python 3 标准库。[数据准备代码](../experiments/02-graph-analysis/prepare_sider.py) · [实验一代码](../experiments/01-tugraph/run.py)

```powershell
python experiments/02-graph-analysis/prepare_sider.py
python experiments/01-tugraph/run.py
```

**表 2　源数据与数据库读回的节点及关联数**

| 导入文件 | 源文件筛选去重后 | TuGraph 实际查询 |
|---|---:|---:|
| `drugs.csv` | 6 个药品 | 6 |
| `reactions.csv` | 571 个反应概念 | 571 |
| `links.csv` | 1,216 个药品与反应组合 | 1,216 |

表 2 中源数据与数据库的三项计数一致。由于总数相等仍可能掩盖边的错连，程序进一步从图中读回两类节点的 ID 与名称，以及每条边的起点与终点，并与清洗后的记录逐项核对。图 3 右侧项目卡片显示 577 个节点、1,216 条边，其中 577 为两类节点数之和。同一反应节点可由多种药品共享，因而 571 个不同反应概念可以形成 1,216 个不同的药品与反应组合。[完整查询与回执](../experiments/01-tugraph/results.json)

![TuGraph 项目卡片显示两类点、577 个点、一类边和 1216 条边](images/experiment-01-import.png)

*图 3　导入后图项目的节点数与边数*

## 5. 图数据的增删改查验证

为观察每一步对数据库的影响，创建一个带独立 ID 的演示药品，将它连接到样本中已有的 `Nausea`（恶心）节点。下面使用截图中的测试 ID；复现脚本每次生成新 ID。

**表 3　临时药品节点及其关联边的状态变化**

| 操作 | TuGraph 实测结果 | 界面证据 |
|---|---|---|
| 增加药品和关联边 | 返回 `demo_v1`、`Nausea` | [新增结果](images/experiment-01-create.png) |
| 按药品 ID 查询关联反应 | 查到一行 `demo_v1 → Nausea` | [查询结果](images/experiment-01-read.png) |
| 将药品名改为 `demo_v2` | 返回新名称；沿原关联复查得到 `demo_v2 → Nausea` | [修改结果](images/experiment-01-update.png) |
| 删除演示边，再删除药品 | 分别删除 1 条边、1 个节点；按原 ID 查询，剩余节点数为 0 | [删边](images/experiment-01-delete-edge.png) · [删点](images/experiment-01-delete-vertex.png) · [删除后复查](images/experiment-01-deleted.png) |

在「图查询」中逐条执行下列语句即可观察状态变化。

```cypher
MATCH (r:Reaction {id:'C0027497'})
CREATE (d:Drug {id:'DEMO_d2313f239439',name:'demo_v1'})-[:LISTS]->(r)
RETURN d.name AS drug, r.name AS reaction

MATCH (d:Drug {id:'DEMO_d2313f239439'})-[:LISTS]->(r:Reaction)
RETURN d.name AS drug, r.name AS reaction

MATCH (d:Drug {id:'DEMO_d2313f239439'})
SET d.name='demo_v2' RETURN d.name AS updated

MATCH (d:Drug {id:'DEMO_d2313f239439'})-[e:LISTS]->() DELETE e

MATCH (d:Drug {id:'DEMO_d2313f239439'}) DELETE d

MATCH (d:Drug {id:'DEMO_d2313f239439'}) RETURN count(d) AS remaining
```

![演示药品删除后，按原主键复查的结果为 0](images/experiment-01-deleted.png)

*图 4　删除临时节点后按原主键查询的结果*

## 6. 聚合查询与结果分析

对每个药品沿 `LISTS` 遍历相邻反应，以不同反应概念 ID 的数量衡量该药品在数据集中的收录范围。六个样本药品的英文名称各不相同，因此本查询按名称分组即可区分各药品。结果按概念数降序排列，数量相同时按英文药名升序排列，取前五项。表 4 将数据库输出与源文件复算值并列，以便检查数值与排序。

```cypher
MATCH (d:Drug)-[:LISTS]->(r:Reaction)
RETURN d.name AS drug, count(DISTINCT r.id) AS reactions
ORDER BY reactions DESC, drug ASC LIMIT 5
```

**表 4　六种样本药品中反应概念数排名前五的药品（单位：种）**

| 排名 | 药品 | TuGraph 结果 | 原始数据复算 |
|---:|---|---:|---:|
| 1 | naproxen（萘普生） | 317 | 317 |
| 2 | ibuprofen（布洛芬） | 287 | 287 |
| 3 | omeprazole（奥美拉唑） | 264 | 264 |
| 4 | acetaminophen（对乙酰氨基酚） | 164 | 164 |
| 5 | metformin（二甲双胍） | 114 | 114 |

![TuGraph 聚合查询语句及五行实际结果](images/experiment-01-ranking.png)

*图 5　聚合查询及数据库返回的前五项*

萘普生与布洛芬分别关联 317 和 287 个反应概念，相差 30 种。这个差值描述两种药品在该版本说明书数据中的收录范围。估计不良反应发生率还需要观察人群、用药人数和实际发生事件的人数。六种药品为指定的教学样本，表 4 的排序仅适用于此次选取的药品。

## 7. 平台端的图谱管理与持久化验证

在统一平台中，Vue 页面将所选药品的标识提交到 FastAPI，后端从 TuGraph 的 `sider_lab01` 子图读取反应及概念编号，并在同一次请求中执行第 6 节的聚合查询。以布洛芬为例，平台返回 287 个不同反应概念，与表 4 一致。为了使节点标签清晰可读，图 6 仅绘制其中部分邻居，完整记录可在图下方展开。工作台上的样本子图还可以同时观察多种药品共享的反应。

![平台端的布洛芬关联反应及样本排名](images/platform-graph.png)

*图 6　布洛芬的局部邻接图与六种样本药品的前五位排名*

交互编辑采用独立的 `teaching_workspace` 子图，以账户标识区分不同用户的节点。通过后端接口创建药品与反应节点后，依次验证药品改名、建立关联、修改关系备注、删除关联及删除节点。回查结果显示，修改后的节点名和关系备注均能读回，删除操作完成后两类练习节点及其关联均为空。再次导入原始样本并重启数据库后，来源图仍包含 577 个节点、1,216 条边。由此可以在不改变统计样本的条件下重复开展操作练习。[平台启动步骤](../README.md) · [图谱操作实现](../backend/labs.py)

## 8. 实验结论

在固定样本中，基于概念 ID 去重并以有向边连接药品与反应，能够保留源数据中的关联。增删改查记录表明，可以在修改节点属性后沿原关系找到同一反应，也可以在删除操作后按主键确认节点消失。源文件复算进一步验证了基于该模型的分组统计。这一验证过程为实验二扩展至全量药品关联提供了可复用的建图与检查方法。
