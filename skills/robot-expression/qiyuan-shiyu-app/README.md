# 拾语表达教练融合版 0.3.2

这是面向启元 Q1/T1 的预适配交付包。当前目标是让甲方可以把 `.rpk` 导入机器人后，再注入训练服务配置进行真机联调；**本工程尚未连接 Q1/T1，也尚未完成 PrimeConsole 导入、真机运行或公网部署验证**。

## 本次交付内容

- 统一入口 App：复述、结构化表达、面试追问、边界对练、关键词即兴、复习提醒。
- 六个可独立安装的单项 App。
- 机器人端网络调用统一走注入的 `robot.http_post`，请求超时固定为 10 秒。
- 训练前提示数据使用范围：只上传语音转写文字，不上传录音；用户说“退出”可结束。
- `skill.md` 使用英文包名；`cfg/pkg.yaml` 使用 `pkg_type: app`；包内使用大写 `README.md`。
- 远程训练服务强制使用 HTTPS 和令牌；真实地址、令牌、模型密钥均不写入源码或 `.rpk`。
- S6 复习在没有预置练习者标识时，支持通过口头昵称/编号生成匿名稳定标识，不保存原昵称/编号。
- 七个包的触发词已经拆分，避免统一入口和单项入口互相误触发。

## 安装包位置

构建产物在 `dist/`：

| 包 | 触发词 | 用途 |
|---|---|---|
| `shiyu-expression-coach-0.3.2.rpk` | `启动拾语表达训练`、`打开拾语表达教练` | 统一入口 |
| `retell-coach-0.3.2.rpk` | `拾语复述教练`、`启动拾语复述` | 听短文复述 |
| `structured-one-minute-0.3.2.rpk` | `拾语一分钟表达`、`启动拾语结构化表达` | 一分钟结构化表达 |
| `interview-followup-0.3.2.rpk` | `拾语面试追问`、`启动拾语面试追问` | 面试连续追问 |
| `boundary-practice-0.3.2.rpk` | `拾语边界练习`、`启动拾语边界练习` | 拒绝与边界表达 |
| `keyword-improv-0.3.2.rpk` | `拾语关键词即兴`、`启动拾语关键词即兴` | 关键词即兴表达 |
| `spaced-review-0.3.2.rpk` | `拾语复习`、`启动拾语复习` | 到期复习与复测 |

首次真机联调建议**只导入统一入口包**，确认主流程后再导入单项包。不要在同一轮测试中同时启用统一入口和多个单项包，以减少平台唤醒规则差异造成的干扰。

## 训练服务配置

机器人端必须得到以下配置。启元资料包未明确唯一的配置注入 API，因此代码兼容以下路径：

1. 运行环境变量；
2. `robot.get_skill_config()` 返回的字典；
3. `robot.get_config()` 返回的字典；
4. `robot.skill_config` 字典。

至少需要：

```text
QIYUAN_MCP_URL=https://甲方部署的域名或网关/mcp
QIYUAN_MCP_TOKEN=与服务端一致的随机令牌
QIYUAN_ROBOT_MODEL=q1 或 t1
QIYUAN_USER_ID=可选的稳定匿名练习者标识
```

注意：

- `QIYUAN_MCP_URL` 不能使用机器人本机默认地址 `http://127.0.0.1:8788/mcp`。
- 远程地址必须是 HTTPS，并且必须配置令牌。
- 令牌不能写入 `.rpk`、GitHub 或日志。
- `QIYUAN_USER_ID` 为空时，S1–S5 使用一次性访客标识；S6 会要求用户说昵称或编号，并只生成匿名摘要。
- 若平台实际配置 API 不是以上形式，请甲方提供真实 API 形态或报错日志，再针对性调整。

`.env.example` 仅是字段示例，程序不会自动把该文件当作配置加载。

## 服务端部署

云端服务源码在 `cloud/`，入口为 `cloud/run_server.py`。服务端 HTTP 模式启动前必须设置 `QIYUAN_MCP_TOKEN`：

```powershell
$env:QIYUAN_MCP_TOKEN='请替换为随机令牌'
$env:QIYUAN_BIND_HOST='127.0.0.1'
$env:QIYUAN_BIND_PORT='8788'
.venv312/Scripts/python.exe cloud/run_server.py
```

生产或甲方联调环境应由受控 HTTPS 网关/反向代理对外提供 `https://.../mcp`，后端服务可以继续监听本机地址。当前没有在本工程中提供可用公网域名和令牌，不能直接把示例值填到机器人端。

## 本地静态/模拟验证

已准备 Python 3.12 依赖环境时，可执行：

```powershell
.venv312/Scripts/python.exe -m unittest discover -s tests -v
.venv312/Scripts/python.exe build.py
```

本地模拟器：

```powershell
.venv312/Scripts/python.exe robot-skills/structured-one-minute/mock/runtime_mock.py HUB
```

模拟器用键盘输入替代 ASR，用 `y` 替代触摸。它只用于验证业务流程，不代表机器人 SDK、网络栈或固件行为已经通过真机验收。

## 甲方真机联调顺序

1. 确认测试设备为 Q1/T1 及具体固件版本，并确认当前固件允许导入 `app` 类型 `.rpk`。
2. 先只导入 `dist/shiyu-expression-coach-0.3.2.rpk`。
3. 配置甲方可达的 HTTPS MCP 地址和令牌，确认机器人能够访问该地址。
4. 先说 `启动拾语表达训练`，验证播报、ASR、触摸/动作和网络请求。
5. 依次验证：结构化表达、复述、面试追问、边界练习、关键词即兴、复习登记。
6. 若需要使用复习历史，给测试练习者配置稳定的 `QIYUAN_USER_ID`，或在 S6 中完成一次口头登记。
7. 记录导入错误、启动日志、`http_post` 报错文本、HTTP 状态码和机器人型号/固件，回传给开发方。

### 重点验收点

- `skill.md` 的 `name` 是英文包名，不是中文名称。
- 包根目录直接包含 `skill.md`、`cfg/`、`src/`。
- `cfg/pkg.yaml` 的 `pkg_type` 为 `app`。
- 训练前能够听到数据上传告知。
- 远程调用没有回退到 `urllib` 或机器人本机默认地址。
- S6 不会因缺少 `QIYUAN_USER_ID` 直接崩溃退出。
- Q1/T1 的动作 ID、ASR 返回结构、`robot.http_post` 真实签名及配置注入方式仍必须以真机/SDK 实际结果为准。

## 安全和隐私边界

- 机器人端只把训练需要的转写文字发送给训练服务，不主动上传录音。
- 练习者原昵称/编号不提交到服务端，S6 只提交匿名摘要 ID。
- 训练服务令牌与模型 API 密钥不进入安装包。
- 这是技术预适配包，不构成已经完成真机验收、生产安全评估或公网部署的声明。

## 文件说明

- `build.py`：重新生成七个 `.rpk`。
- `robot-skills/structured-one-minute/src/`：机器人端通用入口、网络适配、训练流程和统一路由。
- `cloud/`：MCP 训练服务源码与题库。
- `docs/交付验证.md`：甲方问题对应修复、静态检查和真机验收记录。
- `docs/新增模块接入.md`：新增训练模块的接入约定。
- `SHA256SUMS.json`：当前 `dist/` 安装包 SHA-256 清单。
