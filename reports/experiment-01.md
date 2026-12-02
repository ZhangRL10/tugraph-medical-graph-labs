# 实验一 · 用 TuGraph 构建药品说明书关联图

**实验问题**　在选定的六种药品中，哪五种的说明书收录了最多种不同的不良反应？为回答这个问题，先把 SIDER 4.1 中的药品和不良反应导入 TuGraph，再按药品聚合。另用一条临时记录验证增删改查。

**实验结果**　成功导入 6 个药品节点、571 个不良反应节点和 1,216 条关联。萘普生的记录种类最多，为 317 种。数据库返回的前五名与直接读取原始文件所得的排序完全一致。

## 1. 部署与登录

实验使用 Windows、WSL 2、Docker Desktop 的 Linux 容器后端和 TuGraph 4.5.2。项目的 Compose 文件固定了镜像摘要，将数据库和日志分别挂载到命名卷，并将管理页面、Bolt 和 RPC 端口绑定到本机。以下命令均从仓库根目录执行。[环境配置](../compose.yaml)

1. 在 Windows 安装并启用 WSL 2，启动 Docker Desktop，等待 Linux 容器引擎就绪。
2. 执行 `docker compose up -d --wait tugraph` 启动服务。执行 `docker compose ps` 检查，本次服务状态为 `healthy`。
3. 浏览器打开 `http://127.0.0.1:7070/`，选择 Bolt，填写 `127.0.0.1:7687` 并登录。下图是在实验数据导入后重新登录时截取的。右上角的 `admin` 菜单显示“退出登录”，项目列表中可见 `default` 和本次实验的 `sider_lab01`。账号与首次登录说明见[项目首页](../README.md)。

![登录后的 TuGraph 图项目首页](images/experiment-01-tugraph-login.png)

## 2. 从说明书记录建立图模型

样本固定选取萘普生、对乙酰氨基酚、阿司匹林、布洛芬、二甲双胍和奥美拉唑。按这六种药品的 STITCH flat ID 选择记录，保留 MedDRA 首选术语（PT），以“药品 ID、反应概念 ID”去重。同一反应可以出现在多种药品说明书中，它们共享一个反应节点。药品英文名取自 `drug_names.tsv`，关联和反应名称取自 `meddra_all_se.tsv.gz`。[SIDER 4.1 下载与字段说明](https://sideeffects.embl.de/download/)

| 图元素 | 主键或方向 | 业务含义 |
|---|---|---|
| `Drug` 节点 | `id` 为 STITCH flat ID | `name` 保存药品英文名 |
| `Reaction` 节点 | `id` 为 PT 对应的 UMLS 概念 ID | `name` 保存反应的标准英文名 |
| `LISTS` 边 | `Drug → Reaction` | 该药品的说明书收录了该反应 |

图模型保存在独立子图 `sider_lab01`。下图为 TuGraph「模型定义」页面，可看到两种节点及边的方向。[模型和导入列映射](../experiments/01-tugraph/import.json)

![TuGraph 模型定义，Drug 经 LISTS 指向 Reaction](images/experiment-01-schema.png)

## 3. 数据导入与校验

运行以下命令。第一条下载或校验原始文件的 SHA-256。第二条生成三份无表头 CSV，提示输入本地 TuGraph 管理账号密码，然后调用 TuGraph 的在线导入过程，按药品、反应、关联的顺序导入。复现使用 Python 3 标准库。[数据准备代码](../experiments/02-graph-analysis/prepare_sider.py) · [实验一代码](../experiments/01-tugraph/run.py)

```powershell
python experiments/02-graph-analysis/prepare_sider.py
python experiments/01-tugraph/run.py
```

| 导入文件 | 源文件筛选去重后 | TuGraph 实际查询 |
|---|---:|---:|
| `drugs.csv` | 6 个药品 | 6 |
| `reactions.csv` | 571 个反应概念 | 571 |
| `links.csv` | 1,216 个药品与反应组合 | 1,216 |

除了计数，程序还逐行核对了两类节点的 ID、名称以及每条边的两个端点。下图右侧项目卡片显示共 577 个节点、1,216 条边，与表中两类节点之和及边数一致。[完整查询与回执](../experiments/01-tugraph/results.json)

![TuGraph 项目卡片显示两类点、577 个点、一类边和 1216 条边](images/experiment-01-import.png)

## 4. 增、查、改、删

为观察每一步对数据库的影响，创建一个带独立 ID 的演示药品，将它连接到样本中已有的 `Nausea`（恶心）节点。下面使用截图中的测试 ID；复现脚本每次生成新 ID。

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

## 5. 自设计聚合查询

**问题**　在这六种药品中，哪些药品的说明书收录了最多种不同的不良反应？

从药品沿 `LISTS` 查找反应，按药品名分组，统计不同的反应概念 ID。样本中六个药品名各不相同。先按种类数降序排列；如遇并列，按英文药名升序，取前五项。

```cypher
MATCH (d:Drug)-[:LISTS]->(r:Reaction)
RETURN d.name AS drug, count(DISTINCT r.id) AS reactions
ORDER BY reactions DESC, drug ASC LIMIT 5
```

| 排名 | 药品 | TuGraph 结果 | 原始数据复算 |
|---:|---|---:|---:|
| 1 | naproxen（萘普生） | 317 | 317 |
| 2 | ibuprofen（布洛芬） | 287 | 287 |
| 3 | omeprazole（奥美拉唑） | 264 | 264 |
| 4 | acetaminophen（对乙酰氨基酚） | 164 | 164 |
| 5 | metformin（二甲双胍） | 114 | 114 |

![TuGraph 聚合查询语句及五行实际结果](images/experiment-01-ranking.png)

萘普生和布洛芬分别关联 317 和 287 个反应概念，相差 30 种。该差值衡量这份历史说明书数据的记录范围。计算患者发生率还需要用药人数和实际发生事件的人数，本次聚合没有使用这两类数据。
