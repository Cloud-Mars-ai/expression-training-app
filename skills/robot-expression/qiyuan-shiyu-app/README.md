# 拾语表达教练融合版 0.4.0｜启元 Q1 / T1 预适配

[二期四项联调 ZIP](dist/拾语二期-四项真机联调-0.4.0.zip) · [安装包目录](dist/0.4.0/) · [甲方联调步骤](DELIVERY.md) · [二期逐项设计](docs/二期Skill设计.md) · [验证记录](docs/交付验证.md) · [校验清单](SHA256SUMS.json)

**建议先单独导入 S9 演讲评委**，手动启动并验证播报、收音和反馈，不需要先配置拾语训练服务。本版共 10 项训练、11 个 App 包：统一入口覆盖 S1–S9，S10 面向团队，单独启动。`dist/` 根目录的 0.3.2 为历史版本，请勿混装。

0.4.0 新增 S7–S10，并按首轮意见将所有包内导入改为 `from src.shiyu_…`。本地已验证包结构、模拟机器人对话和回环 HTTP 服务；尚未完成 PrimeConsole 导入、真机启用、语音唤起或公网部署。**本机处理**指机器人拿到转写后，拾语代码可以本地完成练习，不等于机器人自身的 ASR/TTS 无需联网。

## 安装包与候选触发词

| 编号 | 安装包 | 触发词（二选一） | 依赖 |
|---|---|---|---|
| HUB | [拾语表达教练](dist/0.4.0/shiyu-expression-coach-0.4.0.rpk) | 启动拾语表达训练、打开拾语表达教练 | 随所选项目 |
| S1 | [复述教练](dist/0.4.0/retell-coach-0.4.0.rpk) | 拾语复述教练、启动拾语复述 | 训练服务 |
| S2 | [一分钟结构化表达](dist/0.4.0/structured-one-minute-0.4.0.rpk) | 拾语一分钟表达、启动拾语结构化表达 | 训练服务 |
| S3 | [面试连环追问](dist/0.4.0/interview-followup-0.4.0.rpk) | 拾语面试追问、启动拾语面试追问 | 训练服务 |
| S4 | [拒绝与边界对练](dist/0.4.0/boundary-practice-0.4.0.rpk) | 拾语边界练习、启动拾语边界练习 | 训练服务 |
| S5 | [即兴关键词](dist/0.4.0/keyword-improv-0.4.0.rpk) | 拾语关键词即兴、启动拾语关键词即兴 | 训练服务 |
| S6 | [到期复习](dist/0.4.0/spaced-review-0.4.0.rpk) | 拾语复习、启动拾语复习 | 训练服务、匿名标识 |
| S7 | [讲解员训练](dist/0.4.0/exhibit-guide-0.4.0.rpk) | 拾语讲解员、启动拾语展馆讲解 | 本机 |
| S8 | [观点对练](dist/0.4.0/viewpoint-debate-0.4.0.rpk) | 拾语观点对练、启动拾语辩论 | 本机 |
| S9 | [演讲评委](dist/0.4.0/speech-judge-0.4.0.rpk) | 拾语演讲评委、启动拾语演讲 | 本机 |
| S10 | [团队表达考核](dist/0.4.0/team-assessment-0.4.0.rpk) | 拾语团队考核、启动拾语团队考核 | 口头汇总本机；CSV 导出可选 |

App 采用一次启动、一场会话。建议一次只启用一个入口。话术为候选值，是否支持用语音直接启动 App 由启元固件决定。统一入口内可说“切换到演讲”“换人”或“退出”。本目录使用融合版 S1–S10 编号，不对应上一级 12 项引导原型的 S01–S12。

## 训练服务配置（S1–S6 和 S10 可选导出）

机器人端依次尝试环境变量、`robot.get_skill_config()`、`robot.get_config()`、`robot.skill_config`。支持返回字典及要求传入键名的 getter，真实注入方式仍需启元确认。`.env.example` 是示例，不会自动加载。

| 配置 | 用途 |
|---|---|
| `QIYUAN_ROBOT_MODEL` | 建议按设备填 `t1` 或 `q1`；如能取得 T1 形态则区分双足和四足。 |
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

在受控网关对外提供 HTTPS，转发 `/mcp` 及 Bearer 头。`/health` 仅说明进程存活，不验证鉴权。不能把服务器回环地址填到机器人。远程服务需 HTTPS 和令牌，App 仅通过 `robot.http_post` 请求，超时参数为 10 秒。S10 写入 `QIYUAN_DATA_DIR/team-reports/`，不提供公网下载接口。按需隔离团队的服务实例与令牌，限制报表目录权限并及时清理。

## 开发与复测

```powershell
python -m compileall -q cloud robot-skills tests scripts build.py
python build.py
python scripts/verify_rpk.py
python -I -X utf8 scripts/smoke_phase2.py
python -m unittest discover -s tests -v
python robot-skills/structured-one-minute/mock/runtime_mock.py S9
```

模拟器用键盘代替 ASR，`y` 代替摸头。`build.py` 生成版本目录与校验清单。审核收到的安装包请**先运行校验，不要先重建**。二期流程和题卡在 [advanced.py](robot-skills/structured-one-minute/src/skill/advanced.py)，打包时将共用的安全中止规则复制到包内。团队导出见 [team.py](cloud/qiyuan_cloud/team.py)。测试目录包含独立规则、解包入口、模拟设备和本地 HTTP 集成测试。
