# AutoMusicXR 协作约定

开始一次迭代时先读 [项目入口](README.md)、[产品需求](docs/PRD.md)、[开发经验与决策](docs/DEVELOPMENT_NOTES.md) 的最新记录，以及 [通用音乐卡点分析与赛道编排规范](docs/RHYTHM_CHOREOGRAPHY_RULES.md)（**项目核心记忆**：所有新歌分析、卡点校准、三轨特效和赛道动作编排均须遵循该规范）。涉及数据结构或平台实现时，再读[技术方案](docs/ARCHITECTURE.md)。

每次交付功能、修复问题、改编歌曲或改变方案，都在同一个提交里检查并维护长期文档。

| 文件 | 每次更新时要回答的问题 |
| --- | --- |
| README.md | 现在实际能运行什么？入口、当前里程碑和下一步是否准确？ |
| docs/PRD.md | 哪条体验要求受影响？对应验收项的定义、状态或证据有什么进展？ |
| docs/DEVELOPMENT_NOTES.md | 做了什么决定？有什么证据？什么还没证实？下一次最小验证是什么？ |
| docs/RHYTHM_CHOREOGRAPHY_RULES.md | 音乐变速检测、Beat 1↔Beat 3 主脉搏、歌词逐字对齐、Mark 提前手感或动作映射规范是否有新结论？ |

每次项目更新，以上文档都留下一处与本次工作有关的进展。README 更新当前状态或接手点；PRD 在对应验收行补本次结果、证据或待验证原因，即使需求文字沿用；开发经验记录决策与下一步。技术约定有改动还要同步技术方案与骨干代码，并记录生产方和消费方的兼容性。区分设计目标、桌面实测和真机实测。提交前检查暂存文件，原曲、解码母带与设备专属配置保存在仓库外。

**新歌接手标准流程**：先用 `tools/rhythm_demo.py` + `tools/serve_rhythm_demo.py` 输出三轨伴随音轨（鼓点 / 歌词逐字 / 预测 Mark）供试听与 `pointerdown` 手动 Mark 校准，确认卡点规律无误后，再运行 `tools/trackgen/preview.py`、`tools/trackgen/verify.py` 编译全曲 MuJoCo 刚体赛道与端上三轨节奏特效。本约定随项目放入版本控制，换电脑、换模型或新开会话时继续使用。
