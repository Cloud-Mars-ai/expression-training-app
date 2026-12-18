# S12 离线模拟器：事件协议

从仓库根目录运行（Python 3.9+，无第三方依赖、无网络请求）：

```sh
python skills/robot-expression/command-verification-coach/scripts/simulate.py skills/robot-expression/command-verification-coach/assets/demo-events.json
```

输入 JSON 为 `{"scenarioId":"12-a","events":[...]}`，或用 `-`/不提供文件名从 UTF-8 stdin 读取。一次调用从空白状态顺序重放单场会话的事件，没有跨进程存储、外部写入或设备调用。

| 事件 | 必填字段（每条另需 `type` 和唯一 `id`） | 行为 |
| --- | --- | --- |
| `submit` | `plan: {action, orderedIds, scope}` | 发出新 revision，覆盖旧草稿。合法计划等待确认，非法计划清空草稿 |
| `confirm` | `revision`（整数） | 仅当前合法计划可以执行一次。须由宿主在收到用户明确确认该版后生成 |
| `cancel` | 无 | 终止未执行会话，清空草稿，之后的确认不产生回执 |

首次调用只到 `submit`；下一轮在学员实际确认后，重放同一事件列表并追加 `confirm`。新 `submit` 必须使用新事件 ID；同 ID 同内容被忽略，同 ID 异内容整批报错。成功或失败后会话结束，不重新执行；重练创建新的事件历史。输出 `trace` 中每条记录给出状态与版本；`receipt` 仅来自确认后的模拟执行，失败时没有局部预览。回执编号是场景 ID 和版本号的组合，仅在单场历史内使用。

此接口只校验结构和确认版本，不鉴别用户身份或自然语言授权。宿主负责把草稿和确认分开，不能由模型自行制造 `confirm`；不要把示例事件中的预置确认用于真人会话。脚本不做真实播报、设备动作、消息或预约；回执内容只是 JSON 数据。
