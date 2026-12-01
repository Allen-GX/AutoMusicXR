# AutoMusicXR 技术架构与数据协议（v3.1.0 蓝天特技 Jolt 90 帧版）

版本 v3.1.0-sky-stunt-90fps · 2026-12-01

## 1. 模块边界与端到端流水线

项目采用 **PC 离线音乐结构分析 + 154-Mark 导演分镜编排 + Jolt Physics 4.3.0 单世界纯前向实车解算 → 索引光滑赛道与二进制 3D 碰撞世界 (`track_colliders.bin` v3) + 晴空立体云海资产 → PICO Spatial SDK 原生晴空 PBR + 外部底栏 Augment + 端上实时 120 Hz Jolt 引擎（90 FPS）** 的解耦架构。

```mermaid
flowchart LR
    A["本地授权音频 MP3 / WAV"] --> B["① 音乐与人声卡点分析 + 154-Mark 导演分镜<br/>build_storyboard.py → TRACK_STORYBOARD.md"]
    B --> C["② Jolt Physics 4.3.0 纯前向赛道编译器<br/>:joltbuilder (120Hz 0ms 接地对齐 + 360° 滚筒 + 巨型斜墙)"]
    C --> D["12 套顶点索引光滑实体 3D 赛道 OBJ (65k 面 / 71k 顶点) +<br/>track_colliders.bin v3 (243 刚体, 52,556 面, rollKick 滚筒区)"]
    D --> E["③ 蓝天白云与阳光海滨城市生成<br/>build_daylight_sky.py (daylight.jpg + 127 组 3D 白云 + 190 栋楼)"]
    D --> F["④ PICO OS 6 端上 90 FPS 实时运行<br/>JoltLiveEngine.kt (libjoltjni.so) + AudioTrack DAC (+20ms 补偿)<br/>+ 外部底栏 Augment 三轨 HUD + 左上角暂停/退出"]
    E --> F
```

| 模块 | 入口文件 | 核心职责与输出 |
| --- | --- | --- |
| 音乐与曲式分析 | `tools/analyze_preview.py` | 统一解码 48 kHz 双声道 PCM16（`song.wav`），利用 PyTorch STFT 进行谐波-打击乐分离（HPSS），提取底鼓/军鼓/镲片多频段瞬态，通过 Ellis 动态规划追踪节拍网格、对齐 4/4 拍小节强拍（Downbeat），并切分 `intro / verse / buildup / drop / rave_drop / breakdown / outro` 曲式段落，输出 `music-map.json`。 |
| 人声乐句与咬字 | `tools/analyze_vocals.py` | 调用本地 `UVR-MDX-NET-Voc_FT.onnx` 提取纯净人声干声（`vocals.wav`），按伴奏能量比剔除鼓声串音，切分独立唱词乐句并标注 `phrase_head / phrase_peak / rapid / lyric` 四类咬字角色，输出 `vocal-map.json`。 |
| 音乐编排器 | `tools/trackgen/planner.py` | 摒弃固定秒数循环模板，按 EDM 段落能量与唱词角色动态编排 6 类赛道动作词汇（`booster / wallride / chicane / rhythm / corkscrew / corner_strike`），锁定副歌爆发强拍与乐句字头重音。 |
| 全程刚体物理引擎 | `tools/trackgen/physics.py`<br/>`tools/trackgen/pieces.py` | **从第 0 帧到曲终全程运行同一个连续的 480 Hz MuJoCo 六自由度四轮独立悬架赛车**（1,060 kg 车体、四根独立滑柱弹簧阻尼 `spring0..3`、自由滚转胶囊轮胎 `axle0..3`、临界阻尼主销回正）。采用正向射击法校准路件弧长、倾角与空中偏心碰撞板（`DeflectorPlate`），严守正载荷单调凹面与向心力曲率上限。 |
| 模块化网格与云海城市 | `tools/trackgen/scenery.py`<br/>`tools/trackgen/art.py` | 生成全部带精确顶点法线（`vn`）与 UV（`vt`）的 `.obj` 资产：红白双箭头加速板、蓝白高墙弯、金/青双色咬字接坡板、黑红偏心碰撞斜板、Three.js 风格空中律动断环、闭合球面晴空云海穹顶（`panorama.obj` + `daylight.jpg`），以及经 **3D 赛道走廊 SDF 净空剔除** 的摩天楼群与立体云层。编译前自动清空旧残留网格。 |
| 离线自动验证 | `tools/trackgen/verify.py` | 校验时间轴单调性、四元数模长、100% MuJoCo 求解覆盖、垂直落差、四轮悬架真实行程、车轮接地时差 P95、空中自由落体引力常数、顶点法线完整性、摩天楼与远景底城净空距离，并复跑移除槽壁与移除偏心擦板两组反事实物理对照。 |
| PICO 原生空间播放 | `Excerpt.kt`<br/>`RaceScene.kt`<br/>`RhythmHud.kt`<br/>`HomeVolume.kt` | 校验 `song.wav` SHA-256；使用 **`AudioTrack(PERFORMANCE_MODE_LOW_LATENCY)` + `AudioTimestamp` 硬件 DAC 呈像时钟 + PLL 平滑**直驱 `RaceScene` 与 `RhythmHudCard`（彻底消除 `MediaPlayer` ~100ms 缓冲超前与 Compose 1 帧状态延迟）；渲染层启用原生 **`BlendingMode.ADD` + `setDepthWrite(false)` + 动态 `DirectionalLight`/`PointLight` 实时频闪**，实现 14 束双层加法辉光变阵激光、12 道无限推进霓虹菱形穿越环、28 道超光速流线与 40 颗 3D 弹道撞击火花。 |

## 2. 曲包数据契约（`schemaMajor = 3`）

空间坐标系与 PICO Spatial SDK 一致：**右手系、单位米、`+X` 向右、`+Y` 向上、初始前进方向为 `-Z`**，四元数分量顺序为 `[qx, qy, qz, qw]`。

`assets/preview/track.json` 核心字段：

- `schemaMajor`: `3`
- `sampleRate`: `48000`
- `frameCount`: 整曲立体声样本帧总数（《与天齐》为 `7475764`，即 `155.745 s`）
- `pcmSha256`: `song.wav` 紧随 44 字节 WAV 头之后的原始 PCM16 数据块 SHA-256
- `meshes`: 本次实际导出的非空 `.obj` 网格名称集合，端侧按表加载避免空文件异常
- `poses`: `120 Hz` 连续刚体采样序列，每行 14 列：
  `[sample, x, y, z, qx, qy, qz, qw, velHeading, s0, s1, s2, s3, grounded]`
  - `(x, y, z)`: 车体地面基准点世界坐标（米）
  - `(qx, qy, qz, qw)`: MuJoCo 车体世界姿态单位四元数
  - `velHeading`: 展开后的水平质心速度航向角（供追车相机平滑跟随，与车身特技空转解耦）
  - `s0..s3`: 四个独立车轮滑柱的真实悬架压缩/回弹位移（米）
  - `grounded`: 车轮接地标志（`0` 或 `1`）
- `jumps`: `[offSample, landSample]` 腾空区间列表
- `stunts`: 空中偏心擦板旋转（`corner_strike`）与滚筒翻滚（`corkscrew`）事件及碰撞样本记录
- `beats` / `sections` / `islands` / `anchors`: 节拍网格、三段变速曲式分段、路岛物理指标与音头对齐溯源表
- `rhythmDrums` / `rhythmChars` / `rhythmLines` / `userMarks` / `songEnv` / `envFps`（v1.1.0 向后兼容扩展字段）：
  - `rhythmDrums`: `[[sample, kindCode], ...]`（`0=咚, 1=重, 2=爆, 3=哒, 4=过门`）
  - `rhythmChars`: `[[sample, "字", accent01], ...]`（58 句 / 391 汉字精对齐起音）
  - `rhythmLines`: `[[startSample, endSample, "整句", firstCharIdx, charCount], ...]`
  - `userMarks`: `[[feelSample, tier, label, anchorSample, beatInBar], ...]`（155 个消除随机抖动并保留 `-32 ms` 自然提前手感的主卡点）
  - `songEnv` (`envFps = 25`): 归一化响度包络，驱动端上 `RaceScene.kt` 10 束 Beat Saber 动态横扫舞台激光、赛博霓虹路面/菱形隧道呼吸脉冲与车底 Mark 菱形冲击波，以及 `RhythmHud.kt` 50% 宽 × 340dp 前景三轨节奏卡片（`zOffset(420.dp)` 位于 3D Portal 正前方零遮挡，全高分屏比例自适应字号与判定线爆闪波纹）。
