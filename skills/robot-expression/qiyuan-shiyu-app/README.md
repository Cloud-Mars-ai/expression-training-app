# 拾语表达教练融合版 0.4.1｜启元 Q1 / T1 预适配

[全量复测 ZIP](dist/拾语全量复测-0.4.1.zip) · [安装包目录](dist/0.4.1/) · [甲方联调步骤](DELIVERY.md) · [二期逐项设计](docs/二期Skill设计.md) · [验证记录](docs/交付验证.md) · [校验清单](SHA256SUMS.json)

**优先手动启动 S9 演讲评委，接着在同一进程连续测试其他包。** 只用 `dist/0.4.1/` 里的 11 个 App，不混用旧版本或甲方临时补丁。无需部署拾语服务即可分别运行十个单项；统一入口无配置时提供 S7–S9，配置服务后可选 S1–S9。S10 始终独立启动。

针对 12 月 29 日 T1 PRO 反馈，安装检查入口 `src/main.py` 和实际启动入口 `main.py` 均为同一份独立脚本，不再从共享的 `src` 导入模块。回答可以分多句，讲完请说“我讲完了”。首次出题前默认不做动作。本机模式指转写由拾语在设备内处理，不表示设备自身听写和播报可断网运行。**本版完成本地检验，待真机复测。**

## 安装包与候选触发词

| 编号 | 安装包 | 触发词（二选一） | 依赖 |
|---|---|---|---|
| HUB | [拾语表达教练](dist/0.4.1/shiyu-expression-coach-0.4.1.rpk) | 启动拾语表达训练、打开拾语表达教练 | 无配置仅 S7–S9 |
| S1 | [复述教练](dist/0.4.1/retell-coach-0.4.1.rpk) | 拾语复述教练、启动拾语复述 | 本机题卡或训练服务 |
| S2 | [一分钟结构化表达](dist/0.4.1/structured-one-minute-0.4.1.rpk) | 拾语一分钟表达、启动拾语结构化表达 | 本机题卡或训练服务 |
| S3 | [面试连环追问](dist/0.4.1/interview-followup-0.4.1.rpk) | 拾语面试追问、启动拾语面试追问 | 本机题卡或训练服务 |
| S4 | [拒绝与边界对练](dist/0.4.1/boundary-practice-0.4.1.rpk) | 拾语边界练习、启动拾语边界练习 | 本机题卡或训练服务 |
| S5 | [即兴关键词](dist/0.4.1/keyword-improv-0.4.1.rpk) | 拾语关键词即兴、启动拾语关键词即兴 | 本机题卡或训练服务 |
| S6 | [到期复习](dist/0.4.1/spaced-review-0.4.1.rpk) | 拾语复习、启动拾语复习 | 本机同场复测；跨天需服务与稳定标识 |
| S7 | [讲解员训练](dist/0.4.1/exhibit-guide-0.4.1.rpk) | 拾语讲解员、启动拾语展馆讲解 | 本机 |
| S8 | [观点对练](dist/0.4.1/viewpoint-debate-0.4.1.rpk) | 拾语观点对练、启动拾语辩论 | 本机 |
| S9 | [演讲评委](dist/0.4.1/speech-judge-0.4.1.rpk) | 拾语演讲评委、启动拾语演讲 | 本机 |
| S10 | [团队表达考核](dist/0.4.1/team-assessment-0.4.1.rpk) | 拾语团队考核、启动拾语团队考核 | 口头汇总本机；CSV 导出可选 |

App 采用一次启动、一场会话。一次只运行一个，连续启动无需清模块缓存。话术为候选值，是否支持用语音直接启动 App 由启元固件决定。统一入口内可说“切换到演讲”“换人”或“退出”。本目录使用融合版 S1–S10 编号，不对应上一级 12 项引导原型的 S01–S12。

## 训练服务配置（S1–S6 和 S10 可选导出）

机器人端只读进程环境变量；当前固件没有给普通用户填写配置的接口。须由启元确认如何安全注入，未配置时请直接按 [操作单](DELIVERY.md) 走本机测试。`.env.example` 不会自动加载。仅配置地址和令牌且设备提供 `http_post` 时，S1–S6 才选择服务模式；这不代表网络一定可达。

| 配置 | 用途 |
|---|---|
| `QIYUAN_ROBOT_MODEL` | 默认留空。Q1 需明确填 `q1`；T1 需读取有效双足/四足形态，否则跳过。 |
| `QIYUAN_ALLOW_MOTION` | 默认 `0`。不要为本次复测开启动作。即使设为 `1`，也要求确认未充电、未被拿起，否则跳过。 |
| `QIYUAN_MCP_URL` | 机器人可达的 HTTPS 地址，路径 `/mcp`。本仓库没有可直接使用的公网地址。 |
| `QIYUAN_MCP_TOKEN` | 和服务端一致的随机令牌，私下配置，不写进 RPK、日志或群聊。 |
| `QIYUAN_USER_ID` | 可用 `shiyu-qa-001` 测试。留空使用访客；S6 要求口述昵称或编号，只发送其摘要。共享设备不宜多人共用同一标识。 |
| `QIYUAN_TEAM_EXPORT` | 默认 `0`。仅机器人和服务器均设为 `1`，并且主持人确认后，才可成功导出 CSV。 |
| `QIYUAN_DATA_DIR` | 服务端存储目录，默认 `cloud/data`；实际部署请改到代码库外的受控持久目录，勿公开或提交数据。 |

### 启动服务

在 Windows、Python 3.12 的独立环境中，进入本目录。以下命令假定已通过安全方式设置了服务端 `QIYUAN_MCP_TOKEN`：

```powershell
python -m pip install -r cloud/requirements-lock.txt
python cloud/run_server.py --host 127.0.0.1 --port 8788
```

在受控网关对外提供 HTTPS，转发 `/mcp` 及 Bearer 头。`/health` 仅说明进程存活，不验证鉴权。不能把服务器回环地址填到机器人。远程服务需 HTTPS 和令牌，App 仅通过 `robot.http_post` 请求，按固件固定 10 秒超时，不传 `timeout`。从可达服务的管理电脑设置同一 URL 和令牌后运行 `python scripts/check_service.py`；该脚本验证证书、匿名 401 和带令牌 `next_review`，不跟随跳转，不代表机器人已连通。S10 写入 `QIYUAN_DATA_DIR/team-reports/`，不提供公网下载接口。按需隔离团队的服务实例与令牌，限制报表目录权限并及时清理。

## 开发与复测

```powershell
python -m compileall -q cloud robot-skills tests scripts build.py
python build.py
python scripts/verify_rpk.py
python -I -X utf8 scripts/smoke_phase2.py
python -m unittest discover -s tests -v
python -m unittest discover -s ../tests -v
python scripts/release.py
python robot-skills/structured-one-minute/mock/runtime_mock.py S9
```

模拟器用键盘代替 ASR，`y` 代替摸头。`build.py` 生成版本目录与校验清单。更新测试记录后，`scripts/release.py` 仅打包本版白名单文件并解压复测。审核收到的安装包请**先运行校验，不要先重建**。S1–S6 的本机练习见 [offline.py](robot-skills/structured-one-minute/src/skill/offline.py)，二期流程和题卡在 [advanced.py](robot-skills/structured-one-minute/src/skill/advanced.py)，打包时将共用的安全中止规则复制到包内。团队导出见 [team.py](cloud/qiyuan_cloud/team.py)。测试目录包含独立规则、解包入口、模拟设备和本地 HTTP 集成测试。
