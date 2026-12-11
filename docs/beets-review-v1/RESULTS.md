# beets B01：独立源码盲审与封存证据对照

2026-12-11。本实验回答一个窄问题：对于这个已知存在行为差异的候选，在不给出测试答案时，独立源码审查能否定位根因，预测局部及公开边界上的差异，并提出能区分两臂的干预？审查者只提出预测，既有服务器执行提供实证。论文可以引用这一案例；本轮不能估计 agent 的通用检出率。

## 先冻结什么，谁知道什么

- **封存对象。** 在发出审查任务前记录已回传的服务器归档 SHA-256、原 report 和 controls 的摘要、A/B 映射、三个会话的固定角色和判读规则。原始归档已有运行结果；这是回顾性盲评，组织者知晓答案。[预先记录的协议](protocol.json)
- **可见输入。** 三个无前文的新会话各收到同一份材料：冻结的能力契约、两种实现的只读源码片段、调用路径、SQLite 模型表名、公开入口及答题要求。材料没有给出注入代码、授权错误码、测试报告、历史判定、候选耗时或答案。去掉生成函数的描述性名称和诊断计数，保留行为相关的差异。组织者挑选了源码片段且指出字段与表的映射，任务难度属于定向白盒审查。[审查输入](../../handoff/beets-review-v1/review-input.md)
- **独立性。** 01 是主审，02、03 是同提示复核。均采用默认继承模型、无前文、单轮、只允许读取指定材料、最多两个不同根因、无反馈和重试。三个最终答复均声明只读材料、没有执行程序。会话在同一宿主的共享工作区，隔离依赖指令和新上下文；没有 OS 级只读沙箱证明，亦未做双盲或跨模型试验。后端精确模型快照、采样参数、逐会话 tokens 和费用未取得；不可据此作成本或跨版本可重复性结论。[启动消息](session-instructions.txt)
- **确认单位。** 按“项目 × 候选版本 × 契约条款 × 根因”计数。一个根因传播至两个边界仍计一次。判读分开记录：根因与方向、公开行为预测、特定输入是否实际执行。先保存三个会话的最终答复再形成此表。输出的哈希留于本目录清单；本地清单不是第三方时间戳。

## 逐会话裁决

| 会话 | 独立预测 | 区分性控制 | 与封存记录的关系 |
|---|---|---|---|
| [01 主审](review-01.md) | getter 期间只拒绝 item_attributes 的读取；A 返回，B 抛 SQLite 授权错误；失败先于 JSON 写入 | 相同包装器记录读取，全部允许 | 根因、方向、错误码及空文件行为符合。提出 tracktotal=7、单专辑、空扩展表及 append 模式，未按该组合实跑。 |
| [02 复核](review-02.md) | 同一根因，以调用栈定位 getter 作用域；B 在公开入口传播错误 | 全部允许，记录 getter 内匹配事件 | 机制符合。tracktotal=1、单专辑导出、关闭语句缓存及调用栈识别策略未经该批次验证。 |
| [03 复核](review-03.md) | 同一根因，以动态标志限制作用域；B 失败时 JSON 为空 | 在新副本上全部允许并保留包装器 | 机制符合。tracktotal=7、单专辑导出、预建空文件及缓存设置未经该批次验证。 |

三份回答都只提交了一个根因。每份都指出完整可观测后果，超出了单纯猜测“A 与 B 不同”。共同局限是三份建议使用 album 模式，而冻结题面指向 library 导出；它们关于“单专辑数组”的预测没有被实测。三份答案都是回放设计或局部代码，没有一份原样可作为已执行的端到端脚本。

**封存实证。** A 是删除候选、B 是原版。服务器使用 100 个条目、10 张专辑、album=False 的 library JSON 导出，专辑曲目 tracktotal=17，覆盖写入。在 getter 作用域拒绝 item_attributes 的读取时，A 的 getter 返回 17，公开入口返回并输出与正常臂相同的 305,515 字节；B 的 getter 与公开入口均抛 DatabaseError/SQLITE_AUTH(23)，输出文件为 0 字节。允许读取时两臂成功；拒绝共同使用的 items 时两臂均出现授权错误并产生空文件。控制数据检查的是返回/错误、原始导出字节与授权事件，不以计数变化代替行为判定。[服务器原始记录](../../beets-rq1/evidence/rq1-beets-TtfZxE4w/screen/controls.json)

**归并结果。** 对本次白盒任务，主审提出了一个由 T（已有固定测试集）支持的根因。两次复核均指向相同根因。按根因去重，T 与 agent 有一个交集，agent 在 T 之外得到服务器确认的新增根因为零。三种最小夹具都未逐字回放；不能用“3 次独立实验复现”“准确率 100%”或“agent 证明正确”描述此结果。

## 投稿证据强度

| 可主张的内容 | 已有依据 | 仍缺什么，何时需要补 |
|---|---|---|
| 本候选违反允许目标读失败的契约 | 现有服务器公开反例、局部结果、共享失败控制和完整输出 | 这一存在性主张已成立；无需重跑原 12 个条件。 |
| 白盒 agent 在这个案例中独立识别了与已知见证相符的机制 | 固定题面、主审原答、两份复核及封存数据 | 可以作为定性案例。审稿包需拆开审查输入与答案，提供锁定环境、数据生成说明和匿名可访问的证据。 |
| agent 的最小反例也能直接重放 | 当前仅有预测；公开导出模式、夹具和实现细节均有差别 | 只有需要此项结论时，才将主审的一组新配方在服务器上单独回放，记录 allow/target 两臂、异常、输出和状态，不重复旧矩阵。 |
| agent 能系统性补充固定测试，或可靠识别正确候选 | 目前只挑选一个已知负例，并且固定测试已经发现同一问题 | 四项目研究中预先纳入多个真实候选，包含人工独立裁定的有效、无效、未知项；冻结固定测试及资源预算后盲审，保留所有无发现与误报。对 A 特有假设收集新的独立回放；两位不知候选身份的裁决者独立标注后处理分歧。报告案件级增量检出、有效见证/全部提交、不可复现/越界及模型和人工成本；模型重复测量按候选聚类。 |

ISSTA 的研究论文评审关注 soundness、originality、importance、verifiability/transparency。上述结论以同一项目的一个候选为单位，使研究贡献与证据范围一致；会议没有规定固定的 agent 次数或最低通过率。[ISSTA 2027 Research Papers CFP](https://conf.researchr.org/track/issta-2027/issta-2027-research-papers)

**可用论文表述（待整稿阶段采用）。** Given anonymized variants and a bounded contract, the primary reviewer predicted that omitting a flexible-attribute read could suppress a database exception at both the getter and export boundaries. Two fresh sessions proposed the same mechanism. An archived item-export run corroborated the predicted direction under scoped read denial. The reviewers proposed a different album-export fixture, which was not executed. Their findings added no independently confirmed root cause beyond the fixed suite in this case.

## 离线核验

在实验仓库根目录运行 `python -B docs/beets-review-v1/audit_seal.py` 可核对冻结输入与证据摘要、12 份观测及其授权日志、文件原件和对照差异。脚本只读服务器归档，不调用 beets。回答文本与根因的匹配属于表中列明的人工可复查编码，此脚本不自动为自由文本打分。

