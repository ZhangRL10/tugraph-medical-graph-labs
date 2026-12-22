# 医图研习室 · 医疗知识图谱实验平台

在同一工作台中探索 SIDER 关联图、运行图算法、查询中文问答语料和临床试验登记。平台将运行结果和来源随查询保存，便于对照不同方法和数据库的输出。

**课程提交范围**　实验一至三的代码与报告在本仓库。实验四最终选题为[基于 TuGraph 的城市轨道交通智能出行与路径规划系统](https://github.com/ZhangRL10/MetroGraph)，由独立项目提供前后端。下文和工作台中保留的临床试验检索是早期演示。

![工作台显示四个实验子图的实时规模、药品关联与最近查询](reports/images/platform-overview.png)

## 在 Windows 上启动

本项目使用 Python 3.12、Node.js 24（含 npm）、PowerShell 和 Docker Desktop 的 Linux 容器。启用 Docker Desktop 后，在仓库根目录执行下列命令。首次安装或依赖更新时使用 `-Setup`。脚本会安装依赖、构建 Vue 页面、启动两套数据库和本地模型，然后在终端提示输入本机 TuGraph 密码。

```powershell
.\start-platform.ps1 -Setup
```

看到 8094 服务就绪后打开[平台工作台](http://127.0.0.1:8094/)。首次使用新数据库时，进入“数据集管理”，按顺序对四个数据源执行“导入并校验”，再点击“训练向量”。已有数据会先与源记录核对。模型、语料和 SIDER 原始文件需要联网下载。后续启动运行 `.\start-platform.ps1` 即可。终端按 Ctrl+C 可停止网页服务。GitHub 提供源码与实验报告，交互平台在本机运行。

| 入口 | 可复现的操作 |
|---|---|
| [图谱管理](http://127.0.0.1:8094/?lab=1) | 选择药品查看关联子图与完整反应列表。在个人练习图新建药品、反应和关联，可编辑属性，删除节点前先解除关联。 |
| [图算法分析](http://127.0.0.1:8094/?lab=2) | 在 TuGraph 上执行 PageRank，或选择任意已训练药品计算 Node2Vec 近邻、交集与 Jaccard 系数。 |
| [医疗语料问答](http://127.0.0.1:8094/?lab=3) | 自动语料图在 TuGraph 上运行七种查询方法，可查看两跳证据。切换至 11 条标注的参考图后，可比较 TuGraph 和 Neo4j。 |
| [临床试验检索](http://127.0.0.1:8094/?lab=4) | 限定实际主要完成年份，查阅登记编号、干预、来源字段及执行过程。 |
| [查询历史](http://127.0.0.1:8094/?lab=5) | 按关键词、实验筛选并分页，点击详情读取当时的结果、语句、状态、耗时和模型用量。 |
| [实验评测](http://127.0.0.1:8094/?lab=7) | 对照四份报告对应的归档评测和图表。重新查询的结果从查询历史查看。 |

## 平台结构与数据保存

Vue 3、TypeScript 与 Element Plus 构成[前端](frontend/src)，G6 绘制可拖动、缩放的样本子图，ECharts 显示排名和评测数据。FastAPI 通过同一地址提供构建后的页面与 [API](http://127.0.0.1:8094/docs)，[后端](backend/main.py)复用四个实验的建图、查询和训练逻辑。开发前端时可另开终端运行 `npm.cmd --prefix frontend run dev`，开发服务器将接口请求转发至 8094。

| 存储位置 | 保存内容 |
|---|---|
| Docker 命名卷 | TuGraph 与 Neo4j 的图数据。四个实验各有来源图，练习记录位于独立的 TuGraph 子图 `teaching_workspace`。 |
| `data/platform/history.sqlite3` | SQLAlchemy 管理的本机账户、会话及操作记录。每次运行先写入处理中状态，完成后更新结果。单进程服务启动时把上次遗留的处理中记录标记为中断。 |
| `data/processed/sider_lab02_pilot/embeddings.npz` | 节点编号和训练后的向量。平台训练结束后替换索引文件，保留报告所引用的评测批次。 |

默认以本机访客身份使用，浏览器会话有效期为 30 天。要在清除浏览器数据后继续访问记录，请先在左下角注册，当前访客记录会归入新账户。登录已有账号会切换到该账号的记录。密码以独立随机盐及 scrypt 摘要保存。历史与练习图按用户隔离，课程数据和训练索引供本机账户共用。备份时应同时保留 SQLite 文件与图数据库卷。历史、登录凭据、数据库卷、原始语料及构建产物均留在本机。

![重新启动后由历史详情读回的临床试验查询](reports/images/platform-history.png)

[四次实验工作清单与数据集选题](PROJECT_CHECKLIST.md)列出了每次实验的要求、实现任务、报告证据和 GitHub 提交方式。

| 实验报告 | 可复核的问题 |
|---|---|
| [一 · 部署与建图](reports/experiment-01.md) | 如何从源记录复算六种药品的关联数？ |
| [二 · 图查询与图算法](reports/experiment-02.md) | 布洛芬在反应记录网络中有哪些近邻？SIDER 已留言，待老师回复。 |
| [三 · 中文医疗语料问答](reports/experiment-03.md) | 中文问题生成了什么查询，答案出自哪条语料？ |
| [四 · 临床试验登记检索](reports/experiment-04.md) | 哪项试验在指定年份实际主要完成，登记了什么干预？ |

## 实验三 · 自动构图与 Text2Cypher

[实验报告](reports/experiment-03.md) · [代码与逐题结果](experiments/03-dialogue) · [本机问答](http://127.0.0.1:8094/?lab=3) · [本机评测](http://127.0.0.1:8094/?lab=7)

更新旧版时，先停止原网页服务，运行 `.\start-platform.ps1 -Setup` 重建前端并启动服务。在“数据集管理”中对实验三执行一次“导入并校验”，系统会补齐自动图并核对双库参考图。已有相符数据不会重复写入。新图的 210 条标题来自 7,644 条原始记录。123 个节点和 228 条关系仅表示提问中出现的术语关联。

例如，在自动图中选择“意图与模板”，输入“先找提及脸红的疾病，再查这些病名相关的检查。”可核对 A0015、A1212 和 A1549 三条来源。页面发往 `POST /api/ask` 的请求使用 `lab=3`、`dataset=auto`、`backend=tugraph`。旧客户端省略 `dataset` 时仍查询参考图。页面的图规模、质量及评测来自已核验的归档批次，交互查询和历史回读由本机服务执行。

**观察模型的实际贡献**　在自动图中选择“按需调用模型”。先查询“癫痫相关标题出现了哪些检查？”，可看到规则匹配且未调用模型。再点选“光看题目，问消化不良的人还说过自己有什么不舒服的地方？”，可看到模型选择“列举症状”，随后由 TuGraph 返回证据。原“意图与模板”仍为默认项，便于对照。[同题不同问法](experiments/03-dialogue/generalization.json) · [模型自行生成语句的离线对照](experiments/03-dialogue/generation_probe.json)

**复现实验三自动图**　在已启动平台的另一终端中执行以下命令。首次运行需取得课件指定的 CSV 样例。重新运行会刷新相应评测文件，最后一步会写入新的访客测试记录。

```powershell
.\.venv\Scripts\python.exe experiments/03-dialogue/auto_graph.py
.\.venv\Scripts\python.exe experiments/03-dialogue/audit_model.py
.\.venv\Scripts\python.exe experiments/03-dialogue/benchmark.py
.\.venv\Scripts\python.exe experiments/03-dialogue/robustness.py
.\.venv\Scripts\python.exe experiments/03-dialogue/generalization.py
.\.venv\Scripts\python.exe experiments/03-dialogue/generation_probe.py
.\.venv\Scripts\python.exe experiments/03-dialogue/verify_service.py
```

**复核已提交结果**　已有同版 CSV 时，以下命令不需要运行模型或连接数据库。原题 48 道，另有 21 道常规改写和 48 道挑战改写，均按原题编号配对比较。[六项质量指标](experiments/03-dialogue/auto_quality.json) · [无模型与改写对照](experiments/03-dialogue/robustness.json)

```powershell
.\.venv\Scripts\python.exe experiments/03-dialogue/benchmark.py --rescore
.\.venv\Scripts\python.exe experiments/03-dialogue/robustness.py --rescore
.\.venv\Scripts\python.exe experiments/03-dialogue/generalization.py --rescore
.\.venv\Scripts\python.exe experiments/03-dialogue/generation_probe.py --rescore
.\.venv\Scripts\python.exe -m unittest discover -s experiments/03-dialogue -v
```

## 单独复现实验三参考图与临床试验演示

下列命令用于重新生成参考图与临床试验演示的评测文件。首次运行平台请使用上述启动脚本。若已运行平台，可在第二个终端中仅执行最后三个实验脚本。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
docker compose --profile qa up -d --wait
.\experiments\start-model.ps1
.\.venv\Scripts\python.exe experiments/03-dialogue/extraction.py
.\.venv\Scripts\python.exe experiments/03-dialogue/run.py
.\.venv\Scripts\python.exe experiments/04-trials/run.py
```

先启动 Docker Desktop 的 Linux 引擎。首次运行会下载已固定的 CPU 推理程序、约 1.1 GB 的 Qwen 权重和作者的 CSV 样例；模型及语料保存在本机。TuGraph 密码可按程序提示输入，或在当前终端设置 `TUGRAPH_PASSWORD`。Neo4j 通过本机 7475 端口提供 HTTP 接口，密码可在首次创建数据卷前通过 `LAB_NEO4J_PASSWORD` 设置。实验四默认使用提交的 24 条登记快照，刷新快照的脚本会改变数据版本。

服务启动后打开[本机语料问答](http://127.0.0.1:8094/?lab=3)、[本机试验登记检索](http://127.0.0.1:8094/?lab=4)或[API 文档](http://127.0.0.1:8094/docs)。页面支持选择 TuGraph 或 Neo4j。模型只监听本机 8093 端口。也可以在命令行提问。

```powershell
.\.venv\Scripts\python.exe experiments/03-dialogue/run.py --ask "高血压有哪些症状？"
.\.venv\Scripts\python.exe experiments/03-dialogue/run.py --interactive --mode schema
.\.venv\Scripts\python.exe experiments/04-trials/run.py --backend neo4j --ask "2020年实际主要完成、使用短信干预的试验有哪些？"
```

## 实验一 · 部署、建模与查询

[阅读实验一报告](reports/experiment-01.md) · [复现代码](experiments/01-tugraph/run.py) · [查询与实测结果](experiments/01-tugraph/results.json)

启动下方数据库后，在仓库根目录运行以下两条命令，按提示输入本机 TuGraph 密码。程序在 `sider_lab01` 子图中导入 SIDER 教学样本，核对 6 个药品、571 个反应和 1,216 条边，演示增删改查并复算聚合排名。

```powershell
python experiments/02-graph-analysis/prepare_sider.py
python experiments/01-tugraph/run.py
```

## 实验二 · 图查询与图算法（SIDER 试做）

在独立子图上分析 145,321 条药品说明书关联，使用 PageRank 比较网络中心性，使用 Node2Vec 检索布洛芬的近邻。[实验二报告与复现命令](reports/experiment-02.md) · [算法代码](experiments/02-graph-analysis/algorithms.py) · [查询与排名](experiments/02-graph-analysis/results.json)

## 在本机启动数据库

启动 Docker Desktop，等待 Linux 容器引擎就绪。在本仓库根目录运行以下命令：

```powershell
docker compose up -d --wait tugraph
docker compose ps
```

首次启动会拉取固定摘要的 TuGraph 4.5.2 官方镜像。服务状态显示 `healthy` 后，打开 [TuGraph 管理页面](http://127.0.0.1:7070/)。

## 登录与验证

1. 在登录页选择 `bolt://`，数据库地址填写 `127.0.0.1:7687`。
2. 全新数据卷的初始账号为 `admin`，初始密码见 [TuGraph 官方快速入门](https://tugraph-db.readthedocs.io/en/latest/3.quick-start/1.preparation.html)。修改过密码的数据卷请使用修改后的密码。
3. 登录后打开 `default` 图的「图查询」，执行以下语句，应得到一行结果，列名为 `ok`，值为 `1`。

```cypher
RETURN 1 AS ok
```

[查看本次部署的登录成功截图](reports/images/experiment-01-tugraph-login.png)

## 停止与恢复

```powershell
docker compose stop tugraph
docker compose up -d --wait tugraph
```

数据和日志分别保存在 Docker 命名卷 `medical-graph-practice_tugraph-data` 和 `medical-graph-practice_tugraph-logs` 中。普通停止、启动或重建容器会复用这些卷。`docker compose down -v` 会删除卷及其中的实验数据。

本机开放三个回环端口：`7070` 用于网页和 HTTP API，`7687` 用于 Bolt，`9090` 用于 RPC。查看服务日志可运行 `docker compose logs --tail 100 tugraph`。
