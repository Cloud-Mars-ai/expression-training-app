# 启元机器人适配交付包（拾语表达教练 0.3.2）

本目录是 `expression-training-app` 仓库中面向启元 Q1/T1 的预适配交付内容。它把原“拾语表达教练融合版”拆成 **1 个统一入口 App + 6 个可独立安装 App**，并提供云端训练服务、构建脚本、静态验证脚本和真机联调说明。

> 当前没有 Q1/T1 真机连接、PrimeConsole 导入权限或甲方公网服务，因此本目录不声称已经完成真机验收。交付目标是让甲方按照下面步骤配置后直接进行首次联调，并把实际 SDK/固件报错回传用于最后一轮适配。

## 目录位置

- 安装包：[`dist/`](./dist/)
- 机器人端源代码：[`robot-skills/structured-one-minute/src/`](./robot-skills/structured-one-minute/src/)
- 云端训练服务：[`cloud/`](./cloud/)
- 运行与配置说明：[`README.md`](./README.md)
- 甲方问题对应修复和验收清单：[`docs/交付验证.md`](./docs/交付验证.md)
- 新模块接入约定：[`docs/新增模块接入.md`](./docs/新增模块接入.md)
- 静态包检查：[`scripts/verify_rpk.py`](./scripts/verify_rpk.py)

## 七个 App

| App | 安装包 | 唤醒词 | 功能 |
|---|---|---|---|
| 统一入口 | `shiyu-expression-coach-0.3.2.rpk` | `启动拾语表达训练` / `打开拾语表达教练` | 选择六类训练 |
| S1 复述教练 | `retell-coach-0.3.2.rpk` | `拾语复述教练` / `启动拾语复述` | 听短文复述，核对信息点、数字和顺序 |
| S2 一分钟表达 | `structured-one-minute-0.3.2.rpk` | `拾语一分钟表达` / `启动拾语结构化表达` | 一分钟结构化表达与建议 |
| S3 面试追问 | `interview-followup-0.3.2.rpk` | `拾语面试追问` / `启动拾语面试追问` | 连续追问和复盘 |
| S4 边界练习 | `boundary-practice-0.3.2.rpk` | `拾语边界练习` / `启动拾语边界练习` | 拒绝、澄清和边界表达 |
| S5 关键词即兴 | `keyword-improv-0.3.2.rpk` | `拾语关键词即兴` / `启动拾语关键词即兴` | 关键词即兴表达 |
| S6 复习 | `spaced-review-0.3.2.rpk` | `拾语复习` / `启动拾语复习` | 到期复习与延迟复测 |

首次真机联调建议只安装统一入口包；确认主流程成功后，再逐个安装单项包。不要在同一轮同时启用多个包，以避免唤醒词冲突。

## 甲方配置要点

机器人运行环境需要注入以下字段（具体注入 API 以启元 SDK 实际版本为准；代码已兼容环境变量、`robot.get_skill_config()`、`robot.get_config()` 和 `robot.skill_config` 四种读取方式）：

```text
QIYUAN_MCP_URL=https://甲方部署的域名或网关/mcp
QIYUAN_MCP_TOKEN=甲方生成的随机令牌
QIYUAN_ROBOT_MODEL=q1 或 t1
QIYUAN_USER_ID=可选的稳定匿名练习者标识
```

- 公网/跨设备地址必须使用 HTTPS 和 Bearer Token；不要把真实令牌写入 `.rpk` 或 GitHub。
- `QIYUAN_MCP_URL` 不能填机器人本机的 `127.0.0.1`，除非服务确实运行在同一机器人进程/设备内。
- 启动训练前会播报：只上传语音转写文字，不上传录音；用户可说“退出”。
- 未提供 `QIYUAN_USER_ID` 时，S1–S5 使用临时访客标识；S6 允许用户口头提供昵称/编号，只上传其 SHA-256 匿名摘要，不保存原值。

## 建议联调顺序

1. 在 Q1/T1 上确认固件和导入工具支持 `pkg_type: app` 的 `.rpk`。
2. 只导入 `dist/shiyu-expression-coach-0.3.2.rpk`。
3. 注入 HTTPS 服务地址和令牌，确认机器人能访问服务。
4. 说“启动拾语表达训练”，验证唤醒、播报、ASR、触摸/动作和网络请求。
5. 依次验证 S2、S1、S3、S4、S5、S6；每次记录固件版本、日志、网络响应和失败步骤。
6. 如遇 SDK 签名差异，优先提供 `robot.http_post` 的函数签名、实际异常和调用日志；无需把令牌发到群里。

## 本地验证

在本目录安装 `cloud/requirements-lock.txt` 后运行：

```powershell
python -m compileall -q cloud robot-skills tests
python -m unittest discover -s tests -v
python scripts/verify_rpk.py
python build.py
```

本地测试和模拟器只代表静态/业务流程验证，不等于启元真机验证。当前源码已通过 51 个单元测试，7 个 `.rpk` 也已完成结构、元数据和敏感导入静态扫描。

## 重要边界

- 本交付包不包含真实 MCP 地址、Token、模型密钥或甲方账号信息。
- 远程训练服务需要甲方部署并提供可达 HTTPS 地址；仓库只提供服务源码和启动方式。
- `robot.http_post`、配置注入方法、ASR/播报/触摸 API 仍需以甲方启元 SDK 实际版本为准，必须完成真机联调后才能最终确认。
