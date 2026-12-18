# 拾语 · 12 个表达训练 Skill

这套 Skill 把拾语原来的表达框架、作答确认、原句反馈和单点重练，扩展为可以单独使用的训练。**同一套训练有两种交付物，不是 24 个不同的 Skill：**

- **对话版 `SKILL.md`**：供能加载 Agent Skill 的对话宿主使用。每项都有完整流程、六张训练题卡、专项评价标准和回归样例；结果在当前对话展示，不会自动写入拾语 APP。
- **启元引导版 `.rpk`**：按提供的启元资料包 v1.4.0 示例结构生成。原型用触摸推进固定练习和语音播报，学员口头作答后自查；**不采集回答，不做自动评分**。包结构和模拟接口已在本地检查，未在 PrimeConsole 或 Q1/T1 上导入试跑。

## 位置和入口

本目录相对仓库根目录是 `skills/robot-expression/`。每个对话 Skill 的内容目录包含 `SKILL.md` 和 `references/scenarios.md`。引导版包里各有一条分步口播练习。

| 编号 | 训练 | 对话版入口 | 启元引导版 |
| --- | --- | --- | --- |
| S01 | PREP 清晰表达教练 | [SKILL.md](prep-speaking-coach/SKILL.md) | [S01 `.rpk`](primehub/packages/yanxu_s01_prep.rpk) |
| S02 | STAR 经历讲述教练 | [SKILL.md](star-story-coach/SKILL.md) | [S02 `.rpk`](primehub/packages/yanxu_s02_star.rpk) |
| S03 | 单点改进与版本对比 | [SKILL.md](focused-revision-coach/SKILL.md) | [S03 `.rpk`](primehub/packages/yanxu_s03_revision.rpk) |
| S04 | 情境沟通与边界表达 | [SKILL.md](boundary-roleplay-coach/SKILL.md) | [S04 `.rpk`](primehub/packages/yanxu_s04_boundary.rpk) |
| S05 | 即兴表达与相关追问（含关键词模式） | [SKILL.md](impromptu-follow-up-coach/SKILL.md) | [S05 `.rpk`](primehub/packages/yanxu_s05_impromptu.rpk) |
| S06 | 听后复述与一句话总结 | [SKILL.md](listen-retell-summary/SKILL.md) | [S06 `.rpk`](primehub/packages/yanxu_s06_retell.rpk) |
| S07 | 澄清需求与任务对齐 | [SKILL.md](task-clarification-coach/SKILL.md) | [S07 `.rpk`](primehub/packages/yanxu_s07_clarify.rpk) |
| S08 | 同题异听众解释教练 | [SKILL.md](audience-switch-coach/SKILL.md) | [S08 `.rpk`](primehub/packages/yanxu_s08_audience.rpk) |
| S09 | 观点钢人化与换位讨论 | [SKILL.md](steelman-dialogue-coach/SKILL.md) | [S09 `.rpk`](primehub/packages/yanxu_s09_steelman.rpk) |
| S10 | 新信息下的观点修正 | [SKILL.md](evidence-update-coach/SKILL.md) | [S10 `.rpk`](primehub/packages/yanxu_s10_update.rpk) |
| S11 | 双方约束下的协商收束 | [SKILL.md](constraint-negotiation-coach/SKILL.md) | [S11 `.rpk`](primehub/packages/yanxu_s11_negotiate.rpk) |
| S12 | 指令澄清与执行验证（仅虚拟任务） | [SKILL.md](command-verification-coach/SKILL.md) | [S12 `.rpk`](primehub/packages/yanxu_s12_verify.rpk) |

## 如何试用

1. **对话版**：让对话助手读取对应 `SKILL.md` 及其链接资源，或按宿主的安装方式导入整个 Skill 子目录。若宿主只自动发现特定路径，不要直接把 `skills/robot-expression/` 当作单一 Skill 安装。示例：“使用 S07 的 07-A 题做独立检验，先扮演同学，不要揭示隐藏条件”。
2. **启元引导版**：参见 [PrimeHub 打包与验证说明](primehub/README.md)。建议先用 **S01** 核对导入和触摸/播报链路，再用 **S07** 演示交互设计、**S08** 演示两版对照。机器人端此时只是分步带练，不会判断用户说了什么。
3. **S12 教练版确定性模拟**：运行下面的示例会看到模拟回执，包含 C→B 与 `title`；录入顺序、版本和取消等行为详见[模拟器协议](command-verification-coach/references/simulator.md)。引导版 `.rpk` 不运行这个模拟器，只播报预设核对样例。

```sh
python skills/robot-expression/command-verification-coach/scripts/simulate.py skills/robot-expression/command-verification-coach/assets/demo-events.json
python -B -m unittest discover -s skills/robot-expression/tests -v
```

## 复用和后续适配

- **直接复用设计**：S01–S03 沿用表达框架、确认原话、证据反馈与聚焦重练；S04–S06 把角色回应、即兴问答、复述总结做成独立练习。本目录没有调用现有 APP 的生产接口，也没有修改其六维评分契约。
- **新增训练机制**：S07–S12 新增按问释放信息、听众切换、先理解再回应、信息到来后更新立场、双边约束与协议确认、计划版本和回执验收。
- **未接入的能力**：对话版的自由回答、按意图追问和逐句反馈，要先核实目标固件可提供的 ASR 事件/载荷、输入结束信号、TTS 回执和超时策略，再决定放在设备内还是由陪练服务编排。通用 Agent Skill 的隐藏槽和角色约束由提示词引导，不是真实的数据访问控制；要做可靠独立测验，建议把隐藏字段和状态规则放在服务端。启元原生引导版不需要上述链路。
- **验收范围**：本地自动测试覆盖 12 个 Skill 的入口、题卡与资源链接、12 个 `.rpk` 的结构与模拟触摸/播报流程，以及 S12 的确认、取消、幂等和失败回执。不代表对话模型每次都照流程执行，也不是客户端导入、实机、ASR 或上架验证。
