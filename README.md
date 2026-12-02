# TuGraph 医疗图实验

[四次实验工作清单与数据集选题](PROJECT_CHECKLIST.md)列出了每次实验的要求、实现任务、报告证据和 GitHub 提交方式。

| 实验报告 | 可复核的问题 |
|---|---|
| [一 · 部署与建图](reports/experiment-01.md) | 如何从源记录复算六种药品的关联数？ |
| [二 · 图查询与图算法](reports/experiment-02.md) | 布洛芬在反应记录网络中有哪些近邻？SIDER 已留言，待老师回复。 |
| [三 · 中文医疗语料问答](reports/experiment-03.md) | 中文问题生成了什么查询，答案出自哪条语料？ |
| [四 · 临床试验登记检索](reports/experiment-04.md) | 哪项试验在指定年份实际主要完成，登记了什么干预？ |

## 运行实验三、四与交互页面

以下为 Windows PowerShell 命令。使用 Python 3.12，从仓库根目录执行。若已有实验二的 `.venv`，直接安装下面的依赖即可。Python 解释器也可用已安装的 3.12 可执行文件路径指定。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
docker compose --profile qa up -d --wait
.\experiments\start-model.ps1
.\.venv\Scripts\python.exe experiments/03-dialogue/extraction.py
.\.venv\Scripts\python.exe experiments/03-dialogue/run.py
.\.venv\Scripts\python.exe experiments/04-trials/run.py
.\.venv\Scripts\python.exe experiments/serve.py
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

在独立子图上分析 145,321 条药品说明书关联，使用 PageRank 比较网络中心性，使用 Node2Vec 检索布洛芬的近邻。选题已留言，等待老师反馈。[实验二报告与复现命令](reports/experiment-02.md) · [算法代码](experiments/02-graph-analysis/algorithms.py) · [查询与排名](experiments/02-graph-analysis/results.json)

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
