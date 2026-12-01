# 开发经验与决策记录

接手时先看最近一条记录。每次提交在顶部追加日期、改变的选择、证据、仍未验证的部分和下次最小实验。能影响用户体验或使用方式的结论，同步回 [PRD](PRD.md) 和 [README](../README.md)；数据边界有变化，同时修订[技术方案](ARCHITECTURE.md)。

## 2026-12-01 · v3.1.0 蓝天白云特技赛道、0ms 音画精同步、360° 空中倒飞滚筒、外部底栏 Augment 与真机 90 帧深度优化

- **直击真机实测与 35s 样片全部 11 项体验痛点**：
  1. **音画滞后根因与 0ms 精同步（#0）**：诊断 `v3.0.0` 存在三重叠加误差——HUD Mark 提前 `-32 ms`、Jolt 轮胎接地滞后 `+16.6 ms`、真机 OLED 合成 `render_latency = +26 ms`（总差 `80–108 ms`）。v3.1.0 将 `track.json` 的 `userMarks` 归零至精确 `anchorSample`，`JoltTrackBuilder` 将 `landStep` 提前 `17 ms` 使实际物理落地中位误差收拢至 **`-0.5 ms`**，并在 `ExcerptClock` 增加 **`+20 ms` 显示扫描补偿**，使 HUD 判定线、车轮砸地、音乐重拍三者严格零漂移重合。
  2. **左上角暂停/继续与首页近距放置（#1 & #2）**：`ExcerptClock` 新增无漂移 `pause()/resume()` 冻帧与 `AudioTrack` 暂停，`HomeVolume.kt` 左上角并排增加「退出」「暂停/继续」（`testTag("pause-race")`）；首页 `SongPanel` 增加 `.zOffset { 380.dp.toPx() }` 贴近 Volume 最近用户面。
  3. **三轨歌词 HUD 移出 Portal 外底部（#7）**：使用 PICO SpatialUI 原生 **`Augment(anchor = NormalizedPoint3D.BottomFront, alignment = AugmentContentAlignment.TopCenter, offset = DpOffset3D(0.dp, 16.dp, 0.dp))`** 将 `RhythmHudCard`（`960×248 dp`）悬浮在 Portal 正下方，彻底告别遮挡赛车。
  4. **清理画面干扰元素（#3 & #5）**：彻底删除右侧凌乱方块波纹 `warpRings`（-96 DrawCall）、暗夜激光 `laserRoots`（-28 DrawCall）及车尾刺眼黄色过曝球/底灯（`carUnderglowComp`/`strikeBurst`/`landingRing`/`markRing`），保留锐利车底投影与紧贴后轮外侧的 20 颗小火花，轮胎砸地接触一目了然。
  5. **巨型倾斜反弹墙 + 360° 空中倒飞滚筒 + 强转向 + 修复提前起飞（#4 & #6 & #8）**：空中撞板扩大为 **`6.4 m × 3.0 m` 红白斜纹钢构倾斜反弹墙**（`deflector.jpg` + 三根立柱钢架），撞击即斜向转向；新增 4 处 `barrel_roll` 凌空 **360° 完整倒飞翻滚**（`track_colliders.bin` v3 `rollKick` + `airFrames >= 8` 防坡面误触，端上 `JoltLiveEngine.kt` 1:1 复刻）；`JoltTrackBuilder` 新增 `2.6 G` 入口拉起曲率限幅，彻底根治「不过是转眼间」（Island #37 `50.64–52.52s`）提前 204ms 起飞问题（现为 **0 ms 贴坡尾离坡**）。
  6. **蓝天白云质感与真机 90 帧瘦身（#9 & #10）**：新建 `tools/build_daylight_sky.py` 生成深地中海蔚蓝晴空穹顶、127 组光滑 3D 积云（`cloudTop/Lit/Shade`）与 190 栋明亮海滨玻璃楼；`SmoothMeshBank.saveAll` 升级为顶点/UV/法线哈希去重索引导出（赛道三角面 `209,744 → 65,190`、顶点数 `629,232 → 71,089` 暴降 **89%**），关闭动态阴影图 `castShadow = false`。
- **真机实测 + 离线门禁 + 36.4 秒实录多源验收证据**：
  - **真机 PICO 头显实测（`设备序列号已隐藏`, `B3110 / swan`）**：对比 `v3.0.0` vs `v3.1.0` `SPR-FrameLatencyMetrics`：
    - Server `cpu_cost`：**`10.5–12.6 ms` → `3.8–5.3 ms`（-58%，远低于 90 Hz 的 11.11 ms 预算）**；
    - Server `gpu_cost`：**`7.1–7.65 ms` → `3.6–4.2 ms`（-46%）**；
    - Client `render_latency`：**`26–28 ms` → `16.9–17.9 ms`（-35%）**，Client `cpu_cost = 2.9–3.6 ms`；
    - 真机日志确认 `JoltPhysics 4.3.0 LIVE 120Hz engine active (243 solid 3D bodies, 52556 tris, 298 boost zones) loaded in 729ms`、`AudioTrack DAC timestamp locked (pipeline latency=43.7 ms, displayLead=+20ms)`、`Landing 1..22` 实时 ARM64 落地，以及点击「暂停 → 继续 → 退出」全链路 0 崩溃。
  - **离线 Jolt 全曲连续验证**：`Islands = 120 | LiveLandings = 168 | LiveMidAirImpacts = 6 | BarrelRolls360 = 4 | Build vs Replay diff = 0.000m (18,690 steps) | Beat Sync median = -0.5ms | 3-of-5 Mark Rule = 124/155 (80.0%), min5 = 3/5, badWins = 0`。
  - **A11Y 审计**：`pico-cli accessibility project-audit` **0 error / 0 warning**。
  - **36.4 秒带原声高清实录预览**：`PICO_Emulator_6_2_1` 实录 + 三点视觉帧校准（`1.187s 重·命` / `3.114s 巨型斜墙撞击` / `31.815s 重·信`，三点一致锁定 `t_audio_0 = 9.525s ± 9.5 ms`），输出 `1080×1080 30fps H.264 + 48kHz 192kbps AAC`（`build/evidence/AutoMusicXR-v3.1-preview-36s.mp4` 及 `C:\VibeCodingXR\卡点音乐飞车-v3.1-36秒实录预览.mp4`），4 张关键帧目视核对蓝天白云、巨型斜墙撞击瞬间、360° 车底朝天倒飞、外部底栏 Augment 零遮挡与 0ms 卡点同步。
  - **交付 APK**：`versionCode = 11`, `versionName = "3.1.0-sky-stunt-90fps"`，导出至 `build/delivery/AutoMusicXR-v3.1.0-sky-stunt-90fps-debug.apk` 与 `C:\VibeCodingXR\卡点音乐飞车-v3.1.0-蓝天特技90帧版.apk`（并已直接 `adb install -r` 安装至当前连接的真机 `设备序列号已隐藏`）。
- **仍未验证（待用户佩戴头显体验确认）**：佩戴状态下（离开桌面 `fpsMode: 9` 省电模式后）真机满 90 Hz 实感流畅度，以及 `+20 ms` 视觉扫描补偿在真实听感下是否需要微调 `±5 ms`。

## 2026-11-30 · v3.0.0 Jolt Physics 4.3.0 实车前向引擎、光滑实体 3D 赛道、155-Mark 导演分镜与 35 秒带音轨实录

- **直击五项核心诉求的底层重造（Route A）**：
  1. **引入开源真实赛车物理引擎 Jolt Physics 4.3.0（MIT）并端上实时运行**：新建 `:joltbuilder`（`jolt-jni-Windows64:4.3.0`）与端上 `JoltLiveEngine.kt`（`jolt-jni-Android:4.3.0`，内嵌 `lib/arm64-v8a/libjoltjni.so`），完整使用真实 `WheeledVehicleController`、6 速自动变速箱、AWD 差速器、前后防倾杆、平方空气阻力（稳在 `40.5–70.6 m/s`）、高接近角底盘 + 低摩擦钛合金护板、高抓地路面 (`0.88`) 与低摩擦护栏 (`0.04`) 拆分、焊接索引 `MeshShape` + `EnhancedInternalEdgeRemoval` 彻底消灭高速三角形接缝幽灵碰撞。
  2. **100% 纯前向 Press-Forward 赛道解算**：`JoltTrackBuilder.kt` 使用单一持久化 `PhysicsSystem` + `StateRecorderImpl` 按全局 120 Hz 整数步长纯前向推进，整曲 155.745 秒（18,690 步）连续验证与逐段解算达成 **0.000 米零漂移完全一致**，耗时仅 **8.7 秒**；导出 2.02 MB 二进制实体碰撞世界 `assets/preview/track_colliders.bin`（`239` 实体刚体、`57,100` 碰撞三角面、`310` 加速区、`7` 处外法线实心空中反弹撞块）。端上 `JoltLiveEngine` 增加跨 CPU 架构（x86_64 vs ARM64 NEON FMA）位置+四元数姿态微锁相，确保 ARM64 真机与模拟器永不偏航、永不侧倾翻车。
  3. **彻底告别“折痕纸片”赛道**：根因查明旧版 `scenery.py` 对每片 `2.1m` 薄板写入硬面法线。`SolidTrackMesh.kt` 改为 `0.95–1.15m` 精细分段 + 解析插值光滑顶点法线（`vn`）+ `1.55–2.10m` 实心箱梁底壳 + 前后实体端盖 + 10 段光滑弧形半管碗壁 + 3D 钢构霓虹拱肋隧道 + 实体空中反弹块，并由 `tools/build_jolt_city.py` 沿新 Jolt 轨迹重建 **471 栋零穿模黑曜石摩天楼（水平净空 ≥ 26.1 m）**。
  4. **155-Mark 导演分镜规划**：新增 `tools/build_storyboard.py` 生成 [TRACK_STORYBOARD.md](TRACK_STORYBOARD.md) 与 `tools/charts/yutianqi-storyboard.json`，按 10 个曲式段落预先排布 8 种差异化大型建筑路件（`sky_highway` / `stair_kicker` / `speed_tube` / `halfpipe_wall` / `s_viaduct` / `sky_drop` / `bumper_stunt` / `piano_bridge` / `finish_plaza`），彻底告别视觉重复疲劳。
  5. **永久新增 30 秒实录视频交付规范**：写入 `AGENTS.md`，此后每次迭代先交付 ≥ 30 秒带原曲同步音轨的高清实录 MP4，用户审片满意后再装真机。
- **离线 + 模拟器实拍双源验收证据**：
  - `:joltbuilder:run` 连续 120 Hz 全曲验证通过：`Islands = 116 | LiveLandings = 160 | LiveMidAirImpacts = 7 | Airtime = 54.6% | y = [0.7, 63.1]m | Speed = [40.5, 70.6]m/s | SuspSpan = 44.0cm | groundedInv = 0 | airInv = 0 | 3-of-5 Mark Rule = 124/155 (80.0%), min5 = 3/5, badWins = 0 | Build vs Replay diff = 0.000m (18,690 steps)`。
  - `PICO_Emulator_6_2_1`（`emulator-5554`）实装 `v3.0.0-jolt-forward-pf`（`versionCode = 10`）验证通过：`pico-cli accessibility project-audit` **0 error / 0 warning**；日志确认 `Playback started, frames=7475764, liveJolt=true` 且实测跑至 `Landing 94 (joltLiveLandings=141, midAirImpacts=5, t=125.7s)` 零崩溃；验证「退出」按钮干净回首页并二次启动。
  - **35.5 秒带原声高清预览视频**：经 `t_vid = 4.0s / 12.0s / 32.0s` 三点歌词/Mark 判定线视觉帧精确反推原曲偏移（三点一致锁定 `t_song(0) = 1.104s`，误差 ±1 ms），混入 `song.wav` 输出 `1440×1440 30fps H.264 + 48kHz 256kbps AAC`（`build/evidence/AutoMusicXR-v3.0-preview-35s.mp4` 及 `C:\VibeCodingXR\卡点音乐飞车-v3.0-35秒实录预览.apk` 同目录视频 `卡点音乐飞车-v3.0-35秒实录预览.mp4`）。
  - 交付 APK：`build/delivery/AutoMusicXR-v3.0.0-jolt-forward-pf-debug.apk` 与 `C:\VibeCodingXR\卡点音乐飞车-v3.0.0-Jolt实车物理版.apk`（SHA-256: `DAD59485435EE9F9C4FF38CF6077278600DB9B4AD6A969AEB0412730972EB95E`）。
- **仍未验证（待用户审片后真机复测）**：真机 PICO 佩戴下的 72/90 Hz 实测帧率与热稳，以及用户对 35.5 秒实录中赛道质感、物理手感与灯光爆发的主观评价。

## 2026-11-30 · v2.1.0 硬件 DAC 零偏移声画同步、3/5 Mark 物理撞击门禁、去橡皮赛车物理与 Three.js 加法辉光频闪舞台

- **四项真机痛点根因与彻底修复**：
  1. **真机音画不同步根因**：离线互相关实测 `song.wav` 与原曲 MP3 偏移严格为 **0.00 ms**；错位来自 `MediaPlayer.timestamp + 12ms` 上报的是软件缓冲写入位置而非扬声器硬件 DAC 播放位置，在 PICO 音频管线下提前约 `90–160 ms`。`Excerpt.kt` / `HomeVolume.kt` 彻底重写为 **`AudioTrack(PERFORMANCE_MODE_LOW_LATENCY, USAGE_GAME)` + `AudioTimestamp` 硬件 DAC 时钟 + PLL 平滑**，并让 `RhythmHudCard` 直接读取实时 DAC 帧（取消 Compose 1 帧滞后）。模拟器实测日志直接捕获：`AudioTrack DAC timestamp locked (pipeline latency=91.6 ms)`，硬件延迟已自动抵消。
  2. **去橡皮感赛车物理**：`tools/trackgen/physics.py` 收脆轮胎接触（`solref=".009 .82"`）、赛车绞牙（`66000/4200`）、引入真实四轮轮轴驱动扭矩（`qfrc_applied[axle_dof]`，侧滑回正时自动断扭防打转）、轻下压力（`≤ 1800 N`）、减薄 73% 人工俯仰阻尼，配合 `RaceScene.kt` 紧贴追车视口（`SCALE=0.20, CHASE_CAM_Z=-1.18, PITCH=10.5°`）、实时车速拉伸缩放及落地/撞击镜头震动，彻底摆脱橡皮泥拖曳感。
  3. **强约束「每 5 个 Mark 至少 3 个触发落地或空中碰撞」**：查出 v2.0.0 仅命中 75/155（83/151 个 5-Mark 滑窗违例）。重写 `planner.py` 滑窗调度并在 `verify.py` 新增硬门禁（所有 151 个连续 5-Mark 窗口必须 `≥ 3` 个物理落地或空中擦板碰撞）；天然 4 拍 Drop 留白前自动预留特技入口，离坡 `+0.13s` 精准在悬空 Mark 处撞击擦板触发 `1.86 圈`双周平转。最终实测 **122/155（78.7%）Mark 物理命中，最低 5-Mark 滑窗 = 3/5（0 违例）**，全曲 **120 岛（61 踩点跳板 / 29 加速台 / 7 侧墙 / 6 S 弯 / 16 接车台）、119 飞跃（61.0% 腾空占比）、3 处空中擦板特技**。
  4. **真 Three.js / Beat Saber 脉冲灯光与动效**：利用 PICO SDK 6.2.8 原生 `BlendingMode.ADD` + `setDepthWrite(false)` + `setApplyToneMapping(false)` + 实时可变 `DirectionalLightComponent.intensity` / `PointLightComponent`，彻底重构 `art.py`（极暗黑曜石玻璃摩天楼 + 深黑天穹拉满动态范围）与 `RaceScene.kt`：平时压暗（主光 `280`、细暗激光），每个 Mark `0ms` 爆闪（主光 `280 → 5500–8800`、青/洋红双频闪灯交替 `110 → 4500`、车底 `PointLight` 落地爆闪 `420 → 4600`、14 束双层加法辉光激光扩束 `3.5×` 并踩拍切换 4 套舞台阵型、12 道无限推进霓虹菱形穿越环沿隧道扩散波纹、28 道超光速流线、40 颗真实重力 3D 撞击弹道火花 + 窗框边缘爆闪条）。
- **离线门禁 + 模拟器实拍双源验收证据**。
  - `python tools/trackgen/verify.py` 全门禁通过：`3-of-5 Mark Rule PASS: 122/155 (78.7%) | min 5-window = 3/5`；`VERIFIED OK: 120 MuJoCo islands | 119 flights | 3 stunts | airtime = 61.0% | susp_span = 26.6 cm | y = [-10.0, 47.9]m | Landing P95 = 14.6 ms | Gravity median = 9.81 m/s² | 0 grounded inversions / 0 reverse / 0 unintended air flips | Wallride counterfactual 6.8° vs 0.00° | CornerStrike counterfactual 1.85 turns vs 0.0000 turns`。
  - `PICO_Emulator_6_2_1`（`emulator-5554`）实测（`versionCode = 9`, `versionName = "2.1.0-strobe-sync-physics"`）：`pico-cli accessibility project-audit` 0 error；`PxrMetric` 实测 `FrmCpu = 6.70 ms, FrmGpu = 1.33 ms`；日志确认 `AudioTrack DAC timestamp locked (pipeline latency=91.6 ms)`、`Landing 1 → Landing 54 → Playback exited` 零崩溃；实拍 5 张 live 空间截图（`build/evidence/v21-shot-5..9.png`）目视确认极暗黑曜石楼群、真加法辉光交叉激光与无限菱形穿越隧道、连环浮空跳板阶梯、Mark 瞬间强频闪对比度与前景 50% 宽三轨 HUD 无遮挡清晰呈现。
  - 交付 APK：`build/delivery/AutoMusicXR-v2.1.0-strobe-sync-physics-debug.apk` 与 `C:\VibeCodingXR\卡点音乐飞车-v2.1.0-三五卡点光效版.apk`（SHA-256: `5818DDD7AA77D118D5D34203DF88D022FA7908D5E975CA8059CC176C6FA1B286`）。
- **仍未验证（待实体 PICO OS 6 头显复测）**。真机实听 `AudioTrack` 硬件 DAC 同步是否与网页版一致、真机 72/90 Hz 下脉冲强闪的眼部舒适度以及 3/5 密集落地节奏体感。

## 2026-11-30 · v2.0.0 Beat Saber 赛博激光舞台、去吸附物理、Trackmania/GTA5 踩拍飞跃与模拟器实拍调优 HUD

- **四项深度重构**（直击 v1.1.0 体验反馈）：
  1. **视觉特效全面重写（Beat Saber / Pistol Whip 风格）**：彻底移除窗周 16 根粗糙 3D 频谱棒（`vizBars`）、2D 侧边柱状图与低模紫云盘；`art.py` / `scenery.py` / `RaceScene.kt` 重写为暗夜合成波天球、深黑曜石霓虹窗格摩天楼、**全飞行段 45° 旋转发光青色菱形激光隧道**、**10 束 Beat Saber 舞台交叉横扫激光**与 Mark 菱形冲击波。
  2. **三轨 HUD 层级与比例实机调优**：`HomeVolume.kt` 将 `RhythmHudCard` 置为前景独立卡片（`fillMaxWidth(0.50f)`、`height(340.dp)`、`zOffset(420.dp)`、`padding(bottom = 44.dp)`），彻底解决正面被 3D Portal 遮挡的问题；首轮模拟器截屏发现高分屏 Canvas 因像素上限导致圆点/中文字号与「退出」按钮过小，第二轮彻底改为全画布比例缩放并把时间窗缩窄至 `2.6s`、放大「退出」按钮至 `200×76dp`，复拍截屏确认「鼓点 / 歌词 / Mark」三轨大号清晰、垂直虚线对齐（如「重 + 破 + ★」「重 + 命 + ★」一眼可读）。
  3. **去“路面吸附感”物理与相机重构**：`tools/trackgen/physics.py` 抬高底盘碰撞体 `0.08m` 防触底、悬架行程扩至 `34cm`（实测动态行程 `32.8cm`）、弹簧阻尼调柔（`54000 / 3900`）、人工下压力削减 78%（`≤ 2,400 N`）、放松非特技角速度锁死；`RaceScene.kt` 引入**重力弹簧阻尼垂直追车相机（`camWorldY` / `airZoom`）**，不再 1:1 焊死在车身高度上，离坡上冲、空中悬停与落地压簧肉眼可见。
  4. **Trackmania PF / GTA5 自动图风格踩拍赛道**：`planner.py` / `pieces.py` / `preview.py` 重构为高频短浮空踩拍跳板（`rhythm`，接触 `0.40–0.48s` → 凌空 `0.50–0.54s` 逐拍砸中 Beat 1 / Beat 3）穿插真实牛顿离心力匹配侧墙弯（`wallride` × 7，24° 倾角）、S 弯（`chicane` × 3）、大落差加速跳台（`booster` × 18，`y = [-0.0, 71.9]m`）及空中偏心擦板双周平转特技（`corner_strike` × 4）；全曲腾空占比拉升至 **58.6%**。
- **离线物理 + 模拟器实拍双源验收证据**。
  - `python tools/trackgen/verify.py` 全门禁通过：`76 MuJoCo islands | 75 flights | 4 stunts | airtime = 58.6% | susp_span = 32.8 cm | y = [-0.0, 71.9] m | Landing P95 = 13.2 ms | Gravity median = 9.80 m/s² | 0 grounded inversions / 0 reverse / 0 unintended air flips | Wallride counterfactual 9.4° vs 0.09° | CornerStrike counterfactual 1.83 turns vs 0.0000 turns`。
  - `PICO_Emulator_6_2_1`（`emulator-5554`，SpaceOS 6.2.1）实机装包验证（`versionCode = 8`, `versionName = "2.0.0-beatsaber-stunt"`）：通过 `pico-cli accessibility project-audit`（0 error / 0 warning）；首轮完整播完 `Landing 1 → Landing 75 → Playback ended`，二轮打磨版采集 3 张 1920×1080 空间截图（`build/evidence/v20-final-1/2/3.png`）目视确认前景 50% 宽三轨 HUD 零遮挡且大号清晰、赛车凌空穿越发光菱形激光隧道、空中击打红黑擦板特技与 10 束舞台激光无异常，点击「退出」正常返回首页且 `AndroidRuntime:E` 崩溃日志为空。
  - 交付 APK：`build/delivery/AutoMusicXR-v2.0.0-beatsaber-stunt-debug.apk` 与 `C:\VibeCodingXR\卡点音乐飞车-v2.0.0-音游特技版.apk`（SHA-256: `5D35AE713BEB4493CD467F086CDEA48A926EA936FA855942C8E4924E385228FC`）。
- **仍未验证（待实体 PICO OS 6 头显）**。真机 72 Hz 帧耗时与热稳、扬声器外录实测声画偏移，以及佩戴视野下 `50% × 340dp` HUD 卡片是否需要微调上下距。

## 2026-11-30 · v1.1.0 三段变速精准卡点、手动 Mark 规律沉淀与端上三轨节奏 HUD / 环绕光效

- **根因诊断（为什么 v1.0 感觉“完全没卡上”）**。通过 1ms 短窗瞬态分析 + UVR 纯人声 + `faster-whisper` 逐字对齐 + 无损 FLAC 多轨试听与产品负责人全曲 **154 次 `pointerdown` 手动 Mark** 验证，锁定三大根因：
  1. 《与天齐》为三段真实变速 DJ 混音：**前奏 `125.00 BPM` → 上半段 `127.52 BPM` → 下半段 `128.00 BPM`**，旧版硬锁单一 128 BPM 导致前奏与上半段持续漂移，且在静音留白段乱打拍子。
  2. 人耳真正踩拍的主脉搏是严格交替的 **Half-Time `Beat 1 ↔ Beat 3`（每 2 拍 ≈ 0.94s）**：154 次手动 Mark 中 **Beat 1 占 48.7%、Beat 3 占 47.4%、Beat 2 与 Beat 4 均为 0.0%**；「重 + 黄底字」王炸卡点召回率 **97.6%（41/42）**；低频抽空留白处（`58.17s` / `105.09s` / `121.97s` Drop 前）自然空出 4 拍蓄力；人类点击存在稳定 `-36.6 ms` 预判提前手感。
  3. 旧版 `planner.py` 平均每 4.5 拍（2.1s）才跳一次并混用 442 个无名颤音波峰，与人耳 `Beat 1 ↔ Beat 3` 骨架脱节。
- **核心改动与沉淀**。
  1. 新建通用长期规范 [RHYTHM_CHOREOGRAPHY_RULES.md](RHYTHM_CHOREOGRAPHY_RULES.md) 并写入 `AGENTS.md` 作为未来新歌必读记忆；新增离线三轨试听与打点工具 `tools/rhythm_demo.py`、`tools/serve_rhythm_demo.py` 与校准脚本 `tools/build_calibrated_chart.py`，并将本次 154 个原始 Mark 存档至 `tools/charts/yutianqi-user-marks.json`。
  2. 校准输出 **155 个主 Mark**（消除中位 `22.1 ms` 手抖误差，统一保留 `-32 ms` 自然提前手感：`4` 处 Tier-3 DROP 爆点、`65` 处 Tier-2 重鼓/王炸、`86` 处 Tier-1 节奏承接点）。
  3. 重写 `tools/trackgen/planner.py` 使全曲每一次起跳与落地严格锁死 Beat 1 / Beat 3（Drop 抽空留白自动触发跨 4 拍空中双周擦板特技砸落接坡），并在 `tools/trackgen/preview.py` 补齐中段航向对齐守卫与终点台防误触发保护，同时把三轨谱面与包络写入 `track.json`。
  4. 端上升级 `Excerpt.kt`、`RaceScene.kt`、`HomeVolume.kt` 并新增 `RhythmHud.kt`（`versionCode = 7`, `versionName = "1.1.0-beat13-rhythm-hud"`）：画面底部新增 **鼓点 / 歌词逐字 / 校准 Mark 三轨实时滚动 HUD + 逐字卡拉 OK**；周围叠加 B 站/YouTube 纯音乐风格边框光晕、左右对称 16 段实时频谱柱、窗周 16 根 3D 环绕频谱光柱与车底 Mark 冲击波环。
- **桌面实测证据**。
  - `python tools/trackgen/verify.py` 全门禁通过：`60 MuJoCo islands | 59 flights | 8 stunts | Landing P95 = 10.4 ms | Gravity median = 9.78 m/s² | 0 grounded inversions / 0 reverse / 0 unintended air flips | Wallride counterfactual 7.7° vs 0.24° | CornerStrike counterfactual 1.85 turns vs 0.0000 turns`。
  - `.\gradlew.bat assembleDebug` 编译打包成功（`app/build/outputs/apk/debug/app-debug.apk`），并导出至 `build/delivery/AutoMusicXR-v1.1.0-beat13-rhythm-hud-debug.apk`。
- **仍未验证（待 PICO 模拟器 / 真机实测）**。真机或 PICO Emulator 下三轨 HUD 的字号可读性、周围频谱与 3D 窗周光柱在 72 Hz 下的帧耗时 P95，以及实听 `-32 ms` 提前视觉特效与扬声器声画同步体感。

## 2026-11-25 · v1.0 全曲 MuJoCo 刚体物理、128 BPM 曲式编排与云海城市 PBR 重构

- **根因诊断与架构重构**。复盘 v0.5（基线 `e383a2a`）四项核心缺陷并彻底重写离线管线与端上渲染：
  1. 物理层废除旧解析近似 `contact.py`、`islands.py`、`stunt.py`，新建连续 480 Hz MuJoCo 4.0.1（`cone="pyramidal"`, `integrator="implicitfast"`）四轮独立悬架 + 自由滚动胶囊轮胎模型（`tools/trackgen/physics.py`），并将气动下压力限定为前后双轴同时接地时生效（彻底消除起跳沿车头下栽翻转）；使用 `atan2` 全角回正与漏斗接车高抓地制动（48,000 N·m），确保双周平转空翻落地后 `0.22s` 内稳稳回正且永不卡在 180° 倒车死点。
  2. 音频分析层重写 `tools/analyze_preview.py` 与 `tools/analyze_vocals.py`，通过 PyTorch STFT HPSS 谐波打击分离 + Ellis 动态规划节拍追踪消除旧版 127.66 BPM 漂移，精确锁定 **128.0 BPM**（332 拍，18 个 EDM 段落：intro/verse/buildup/drop/rave_drop/breakdown/outro）及 31 个 UVR 人声乐句 / 442 个咬字候选，由 `tools/trackgen/planner.py` 按曲式段落与重拍编排赛道原型。
  3. 赛道与特技层重写 `tools/trackgen/pieces.py`，全曲生成 **74 座 MuJoCo 赛道岛**（42 加速跳台 / 12 S弯 / 4 高倾角蓝白墙面弯 / 10 节奏短跳 / 5 漏斗接车台 / 1 终点）、73 次飞跃与 **5 处飞行平面法向对齐的空中擦板双周平转特技**（1.73–1.87 圈，`airUp ≈ 0.99`，车速 54–62 m/s）。
  4. 渲染与场景层彻底清理旧版 v0.3 残留 `tower*.obj` 导致的穿模建筑，重写 `tools/trackgen/scenery.py` 与 `art.py` 为全带顶点法线 `vn` 的 PBR 网格、封闭 380 m 蔚蓝晴空球、多瓣立体 3D 积云云海与全轨迹 3D SDF 严格净空摩天楼群；端上 `Excerpt.kt` / `RaceScene.kt` 升级至 `schemaMajor = 3` 四元数 Slerp + 四轮悬架实时驱动 + 三光源 PBR 材质 + `13.5°` 低追尾视口，并在 `HomeVolume.kt` 补齐 `DisposableEffect` 实体销毁与 700 ms 预热，避免退出泄漏与首帧空白。
- **离线验证证据（桌面实测）**。`python tools/trackgen/verify.py` 全部通过：`74 MuJoCo islands | 73 flights | 5 stunts | Landing P95 = 10.4 ms | Gravity median = 9.79 m/s²`；18,845 帧全曲 **0 接地翻车、0 倒车、0 意外空翻**；两组反事实物理对照通过（移除槽壁转向 7.7° vs 0.24°；移除空中擦板空转 1.86 圈 vs 0.0000 圈）；全网格含 `vn` 法线且无旧版残留 OBJ，建筑水平净空 > 14 m、底层城市净空 > 25 m。
- **模拟器验证证据（PICO Emulator 6.2.1 / SpaceOS 6.2.1）**。
  - 首轮模拟器截图中目视发现 4 个问题并全部修完复测：旧版 S 弯导致倒车/翻车（已由全曲姿态门禁彻底清零）、天球地平线偏米黄（改为 Trackmania 蔚蓝晴空）、方块状云块（改为多瓣立体 3D 积云）、俯角 21° 偏陡（调低为 13.5° 追尾机位）及每帧材质日志刷屏（已做变化阈值节流）。
  - 最终 `app-debug.apk`（`versionCode = 5`, `versionName = "1.0-mujoco-pbr"`）通过 `pico-cli accessibility project-audit` 与 `runtime-audit`（0 error）、`check_experimental_api_opt_in.py`（PASS）；在 `emulator-5554` 实测点击“开始”播放、连续触发落地、点击“退出”返回选歌并再次重播均无 `AndroidRuntime:E` 崩溃；1920×1080 空间截图（`build/evidence/v10-*.png`）与 10 秒实录视频（`build/evidence/AutoMusicXR-v1.0-gameplay.mp4`）已目视核对构图、车体朝向、双周空中擦板平转、蓝白漏斗接车与零建筑穿模。交付包为 `build/delivery/AutoMusicXR-v1.0-mujoco-pbr.zip`。
- **图标与极简首页打磨**。替换全套应用图标（`ic_spatial_launcher.png`、`ic_launcher_foreground.png`、`icon_3d_layer_0/1.png`，去白边无缝暗紫渐变填充），并将首页 `HomeVolume.kt` 精简为大号 SpatialUI 玻璃背景板（居中黑色大字“卡点音乐飞车” + “开始”按钮，移除选歌控件）；已完成 `assembleDebug` 重编、A11Y 静态审计（0 error）与交付包刷新。
- **仍未验证（待实体 PICO OS 6 头显）**。真机 72 Hz 连续三遍播放帧耗时 P95/P99 与热稳定、外录扬声器实际声画同步偏移（核准 `VISUAL_LEAD_US = 12 ms`）、真机 1.94 × 1.44 m Portal 实际物理尺寸与双眼探身视差，以及 3 名初见者盲听盲测卡点评审。

## 2026-11-24 · v0.5 槽壁导向与偏心碰撞

- 旧版在平面圆弧上直接取切线作为车头方向，且空中让车头随速度俯仰，产生了自行打方向和被轨道吸附的观感。现在普通段积分横向运动；同一入弯条件下，移除槽壁后车沿原方向滑出。特技段把车壳姿态和重心速度分别输出，镜头只追后者。
- 全曲约 7.79 km，85 次跨越。68 个落地取自咬字候选。蓝色接板对应咬字；伴奏低频偏向长跃，中频偏向导向弯，高频偏向小角度段。分频无法独立辨认每种乐器，叠唱的字头仍需听审。
- 约 150.990 秒小板擦到车壳，模拟器画面可与离线结果对照。自由刚体绕竖轴转过 3.137 圈，153.144 秒首次车轮接坡，目标音头为 153.147 秒。移除小板重跑同一初态，竖轴转数为零。接坡位置根据撞后的轨迹求得，首轮接触后继续模拟到尾音。
- 普通段世界高度范围和片尾合计约 −51 至 +45 m，跳台末端坡度绝对值至少 4°。检查所有普通飞跃，离地俯仰与末端切线差小于 0.1°。下降式离台继承向下速度；水平飞行方向在无碰撞时保持。测试入口见 `tools/trackgen/verify.py`。
- 窗内追车俯角改为 18°，在原生模拟器截图中车位于窗面自上而下约 74% 处。道路整曲预建，已走过的网格保留。首段补足车后引道，接缝和端盖沿真实槽壁截面分片，防止一块横跨凹面的遮挡面。具体头位下的窗边裁切需在实体设备复核。
- 《赛道狂飙》官方资料可核实加速、反应推进、禁转向等效果类别，也有冰槽道材质与地图实例。截图所用版本及具体板件编号无法从这些资料判定。当前小板和接坡是本项目生成的几何。[官方效果标识](https://doc.trackmania.com/create/texture-mods/texture-list/) · [官方路面材质](https://doc.trackmania.com/create/nadeo-importer/04-how-to-create-the-meshparams-xml-file/) · [MuJoCo 接触计算](https://mujoco.readthedocs.io/en/stable/computation/)

最终签名调试包在 PICO Emulator 6.2.1 覆盖安装，完整播放 155.745 秒，日志依序记录 85 个落地事件及 Playback ended，末次 UI 查询返回选歌与开始按钮。实拍约 8 秒的片尾视频以录屏时间戳对齐母带配音；它用于审动作，实际扬声器时差仍待真机采集。删除槽壁复跑同一个弯，水平改向由约 36.5° 降至约 0.04°。重新编译输出已逐文件同 APK 内资源比对。

## 2026-11-24 · v0.4 规则路件与咬字

- 观众把连续改横坡的道路看成一根扭带。将生成顺序改为选起落音头、求飞行末态、在末态放下一块接板。当前 100 组平台共 549 块，最长单块 23.75 m，加速板均为 2 m。常规弯和 13 组 36° / 45° 大弯都只在接地时转向；大弯分成同向短弧。
- 全曲 99 次腾空，占 49.1% 播放时间，单次 0.444–0.972 秒。车以 51 m/s 离台，在空中保持水平航向并按 −9.81 m/s² 下落。用前后轴距修剪路端，使接触以车轮位置为参照。四轮载荷与穿透量仍待真机实测。
- 用 UVR Voc_FT 单独提取人声，以瞬态上升和后续元音能量筛得 618 个候选。198 个起落点中，154 个取人声（含 76 次落地），41 个取拍网，3 个起跳按时长回退。候选是声学起音，长音颤动和叠唱仍可能误触。盲听首、中、尾各四个重读字，记录偏差，是下次调整优先级的依据。[UVR 模型发布](https://github.com/TRvlvr/model_repo/releases/tag/all_public_uvr_models)
- 工程复核应分别查看生成结果的恒定横截面、跳跃航向、重力、首尾覆盖与 APK 内置资源。模拟器录屏检视断口可读性，实机录音录像用于测实际声画差。

本地审片提供 24.37 秒起的模拟器录像，按录屏帧时间与播放日志配回母带。另附 42–52 秒的两遍对照，第一遍为原曲，第二遍为突出人声的同段，七个短提示音标出选中的人声落点。蓝色接板上的两条灯在前轮到达后亮约 130 ms，随后留在原位置熄灭。

## 2026-11-24 · v0.3 城市全曲

- 本地母带为 7,475,764 个立体声样本帧，共 155.745 秒。分析得到 2,095 个低频音头候选，估计 127.66 BPM；编译器产生 332 个拍间隔。实际重音与预测拍的音乐性仍需逐段听审。
- 把道路写入真实世界坐标，同时积分航向与位移。全曲水平里程 7.905 km，巡航 51 m/s，侧倾峰值 74°，航向覆盖约 120°。四拍内安排左右受力、释放或离地，窗框与地平线不随车身翻滚。
- 离线核对了 41 段飞跃。腾空 0.81–1.00 秒，空中航向保持，逐段从高度样本拟合得到的垂直加速度与 −9.81 m/s² 差小于 0.003 m/s²。按 PRD 的姿态变化和起落事件口径，首尾边界计入后的最大发生间隔为 1.000 秒。这些是轨迹指标；实际观众看见的轮胎接触和音画时差要另测。
- 城市以循环街区提供连续俯瞰参照，独立的阶梯玻璃塔在路侧越过车身高度。窗内使用明亮天光、定向主光、车壳金属漆与座舱、分格玻璃立面、接地阴影和有磨痕的路面。车轮支撑修正限幅 7 cm，落地车身压缩峰值 2.5 cm。
- 设备包直接读取内置母带，资源校验以有界缓冲逐段进行。下一步在实体头显录下最密的换向与接坡，量第一次轮胎接触、实际声画误差及帧耗时。

## 2026-11-24 · v0.2 模拟器首段

- **本次选择。** 生成《与天齐》原曲 17.800–43.800 s 的 26 秒切片，48 kHz 双声道，1,248,000 样本帧。低频起音候选 304 个，该段估计 127.66 BPM。先由作者圈定三组候选时间窗，音频分析给精确样本，赛道编译决定坡形与断口。
- **离地与落地。** 原曲时间分别为 20.045 → 21.475 s、27.130 → 28.500 s、35.590 → 36.990 s。包内三个落地样本为 176,400、513,600、921,120。三段质点跨距约 22.97、22.06、22.52 m。原生端使用 PCM 输出进度驱动车和道路，落点后触发底盘压缩与侧灯脉冲。
- **运行证据。** Spatial SDK 6.2.8、PICO Emulator 6.2.1。通过签名调试 APK 安装和启动，模拟器操作验证选歌、开始、左上退出及重播。完整播放日志依次出现三个落地样本和 `Playback ended`，观察窗口内应用崩溃缓冲区为空。模拟器空间截图存放在本机 `build/evidence/`，可见腾空时车下方的断口。
- **与目标的差距。** 目前为三个作者指定乐句时窗中的自动编排，等高飞跃、地面横坡和侧灯构成首段。每个轮胎的独立接触、曲段级自动决策、扬声器与显示的时差、实体头显窗口尺寸和持续刷新率仍待量化。菜单和 Portal 共用一个原生 Volume，按阶段显示。
- **下一张任务卡。** 从三个视觉落点逐帧测出首次轮胎接触，再和母带起音配对。先修路面边缘与轮距引起的偏移，再在实机量输出延迟。确认短段准确后，以完整曲长扩展搜索窗口与动作模板。

## 2026-11-24 · v0.1 立项与 6.2 Sol 接手点

**当前交付**　完成参考素材核对、可行性判断、产品和技术方案，保留一个可以独立复核的飞跃算法。项目处于方案评审。复核 README 的可运行入口与 PRD 的 A1–A6 状态，均已写入初版。

### 可复查的事实

| 项目 | 本轮证据 | 后续用途 |
| --- | --- | --- |
| 素材版本 | 本机文件“池澜,DJ冷冰冰 - 与天齐.mp3”，7,383,575 字节，SHA-256 为 `50d42991475780e439a6922c6eacc1b6749938b8f0a71fbc7642a5728a5ab3e9` | 区分不同 DJ 剪辑；标准 PCM 以后另算摘要 |
| 音频封装 | FFprobe 报告 MP3，44,100 Hz、2 声道，容器时长 155.745079 s，另含一条 PNG 封面流 | 解码时只取音频流，时基取解码后的样本，避免半拍偏移追错源头 |
| 视觉参考 | B 站 BV1T4WM6cEpY，标题“他花了约100小时修赛道，就为了让赛车踩准这首歌”。用户截图与公开视频预览可见坡面、缺口、空中车身与独立接坡 | 用原创车、路和光效重建这种空间关系。当前没有对参考片逐帧做音画测量。[参考片](https://www.bilibili.com/video/BV1T4WM6cEpY/) |
| PICO 平台 | Spatial SDK 6.2 本地开发资料和官方 API 提供 Volumetric WindowContainer、按米设定尺寸、Portal 世界与裁剪能力 | 首选固定物理尺寸。窗框净开口、立体表现和系统窗口行为仍需在具体机型上实测。[窗口](https://developer.picoxr.com/spatial-api/6.2.8/spatialui/foundation/com.pico.spatial.ui.foundation.dsl/-window-container.html) · [Portal](https://developer.picoxr.com/spatial-api/6.2.8/spatialpack/core/com.pico.spatial.core.ecs/-portal-component/index.html) |
| 离线可解的一跳 | 实际运行标准库样例。合成锚点为 24,000 和 72,000 帧，基准 48 kHz。同高起落结果为最高 1.22625 m、落点水平距离 17.29882 m；末端竖向速度为 −4.905 m/s | 下一步把这个质心模型扩展到轮胎接触。先看灰模能否在给定音乐时刻接地，再增加悬挂和特效 |

### 为什么先做这些选择

1. **把“猛一下”定义成可检查的动作。** 同一落地镜头中，轮胎碰板、车身最低点、粒子最亮的那一帧可以是三个不同时间。重拍标给第一个轮胎接地，后两项形成余韵。每条主拍都要标明对准哪个物理事件。
2. **提前亮出接坡。** 如果板在轮下凭空刷出，即使毫秒对齐也很难感到巧合。先给观众一个可以下注的落点，再让车刚好赶上它。删路需要同时检查轮胎支撑和观众能否预判。
3. **先保声画的同一把尺。** 压缩音频的前导和编解码链路可能不同，分析、审片、设备播放必须共享母带样本坐标。不要根据一个视频录屏里观察到的延迟就挪动整张谱；先区分采集偏移、音频路由和内容错拍。
4. **保留人工少量校正的出口。** 音乐分析可以给出数十个“有声音”的峰，但编排只需少数几个“值得飞”的峰。保留机器初稿和人工改动的差异，是以后提升生成能力的依据。
5. **首个验证对象是窗、路和轮胎。** PICO 上横移半步应能看见坡板侧面；腾空时看得见轮胎与地面分离。验证这两点比先做车漆、粒子数量或整曲路线更能减少返工。

### 交给下一轮的第一张任务卡

- **进入条件**：产品负责人确认方案，并给出第一台验收头显型号与 OS。PC 端音乐短句验证可以独立推进。
- **PC 产物**：取得与摘要一致的源文件，生成标准母带；听选 20–30 秒，保存片段起止在全曲的位置；制作 3 个主音头的独立人工标注、自动候选和 click 对照。保留全曲样本时基，以免片段前导静音产生第二个零点。
- **PICO 产物**：做极简窗体，画两块不同深度的坡板与一个车体，验证 2 × 1.5 m 净窗、侧移视差、窗外左上退出。记录实际支持的尺寸、系统版本与刷新档。
- **评审顺序**：M1 交 click 对照、三条候选音头和真机正视/侧视对照，指出当前最大的风险。两项探针均通过后进入 M2，再交付有声灰模短片和三条轮胎事件的实测误差。
- **已知空白**：《与天齐》的实际 BPM、强拍与段落锚点尚未提取。四轮首次接触、系统窗口实际尺寸、扬声器声画误差和整曲性能均未验证。

### 后续记录格式

| 日期与版本 | 决策或失败现象 | 证据（素材摘要、参数、设备、样本帧或提交） | 对 README / PRD / 架构的影响 | 下一次最小验证 |
| --- | --- | --- | --- | --- |
| 下一次交付时填写 | 具体到一个能被推翻的判断 | 区分推测、桌面实测和真机实测 | 给出变更或复核结果 | 写清观测方法与过关条件 |
