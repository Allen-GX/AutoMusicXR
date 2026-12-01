# AutoMusicXR

在 PICO 共享空间里，透过一扇约 **2 m 宽 × 1.5 m 高**的立窗，看一辆车在音乐的重拍上离开坡顶，又恰好落在远处的一截路面上。选歌、开始，接下来把手放下。首发曲目是池澜、DJ冷冰冰的《与天齐》。

**v3.1.0 · 蓝天白云特技赛道 + 0ms 音画精同步 + 360° 空中倒飞滚筒 + 巨型斜墙反弹 + 外部底栏 Augment + 真机 90 帧优化**　针对真机实测与 35 秒样片反馈的 11 项体验痛点逐一彻底修复：① **0ms 音画精同步**：查明旧版 80–108 ms 滞后来自 HUD Mark 提前 `-32 ms` + Jolt 轮胎接地滞后 `+16.6 ms` + 真机 OLED 合成延迟 `+26 ms` 的三重叠加；现将 HUD Mark 归零至精确 `anchorSample`，Jolt 接地目标提前 `-17 ms`（实测 `actualPhys - anchorMark` 中位误差 **`-0.5 ms`**），并加入 `+20 ms` 显示扫描补偿，三点视觉校准零漂移；② **蓝天白云与立体 3D 积云质感**：全新 `tools/build_daylight_sky.py` 构建深地中海蔚蓝晴空穹顶（`daylight.jpg`）+ 127 组光滑 3D 立体白云积云（`cloudTop/Lit/Shade`，SDF 净空 ≥ 22 m）+ 190 栋阳光海滨玻璃摩天楼，彻底替换暗黑赛博网格；③ **360° 空中倒飞滚筒与巨型倾斜反弹墙**：新增 4 处 `barrel_roll` 凌空 360° 倒飞翻滚（实测 `minUpY = -1.00 → landUpY = 0.99` 稳稳回正落地），空中撞板升级为 **6.4 m × 3.0 m 巨型红白斜纹钢构反弹墙**（清晰可见、猛撞斜向转向），强化 `halfpipe_wall`（±36° 弯 / 38° 侧墙）与 `s_viaduct`（±26° S 弯）；④ **消除「不过是转眼间」提前起飞**：`JoltTrackBuilder` 新增 `2.6 G` 入口拉起曲率限幅与离坡时机校验，Island #37（`50.64–52.52s`）实现 **0 ms 贴坡尾精准离坡**；⑤ **交互与构图大升级**：左上角新增 **「暂停 / 继续」** 按钮（`ExcerptClock.pause()/resume()` 零漂移冻帧）、首页 `SongPanel` 前移至 Volume 最近用户面（`zOffset(380.dp)`）、三轨歌词/卡点 HUD 移出 Portal 外部底部（原生 SpatialUI **`Augment(BottomFront)`**，永不遮挡赛车）、删除右侧凌乱方块波纹与车尾刺眼黄光团（保留清晰地面投影与紧贴后轮的干净小火花）；⑥ **真机 PICO 90 帧深度瘦身**：索引化导出将赛道网格从 `209,744` 非索引面（`629,232` 顶点）压缩至 `65,190` 索引面（`71,089` 顶点，**-89% 顶点**），关闭动态阴影图并移除 124 个冗余加法 DrawCall；**真机 `设备序列号已隐藏` 实测 Server CPU 耗时从 `10.5–12.6 ms` 降至 `3.8–5.3 ms`（-58%），GPU 耗时从 `7.1–7.65 ms` 降至 `3.6–4.2 ms`（-46%），渲染延迟从 `26–28 ms` 降至 `16.9–17.9 ms`（-35%）**，充裕跑满 90 FPS（11.11 ms 预算）。交付 **36.4 秒带原声高清实录预览**。

> 历史：`v3.0.0` 完成开源 Jolt Physics 4.3.0 实车前向解算引擎、光滑实体 3D 赛道与 155-Mark 导演分镜；`v2.1.0` 完成 `AudioTrack` 硬件 DAC 同步与 3/5 Mark 硬门禁；`v1.1.0` 沉淀《通用音乐卡点与编排规范》。

| 阅读顺序 | 用途 |
| --- | --- |
| [通用音乐卡点与编排规范](docs/RHYTHM_CHOREOGRAPHY_RULES.md) | **新歌必读**：三段变速检测、Beat 1↔Beat 3 主脉搏、逐字对齐与 Mark 提前手感规范 |
| [产品需求与验收](docs/PRD.md) | 看观众会经历什么、哪些镜头值得做、怎样算达到首发标准 |
| [可行性、选型与架构](docs/ARCHITECTURE.md) | 看音乐、赛道、播放器三个环节的边界、数据契约与风险 |
| [开发经验与决策记录](docs/DEVELOPMENT_NOTES.md) | 接手时区分已验证事实、工程假设与下次要解决的问题 |
| [协作约定](AGENTS.md) | 每次迭代同步项目入口、PRD、卡点规范和经验记录 |

### 本地可运行的部分

需要 Python 3.10 或更高版本，仅用标准库。在仓库根目录执行：

```bash
python tools/trackgen/jump.py
```

示例给定相隔 1 秒的离地和落地拍点、18 m/s 的水平离地速度、同高落点，输出离地、最高点和首次接地三个状态。当前结果是最高点约 1.23 m，接坡距离地处约 17.30 m。正式全曲由 [analyze_preview.py](tools/analyze_preview.py) 通过 PyTorch STFT HPSS 谐波打击分离与动态规划节拍追踪锁定 **128.0 BPM**（332 拍，18 个段落），并由 [analyze_vocals.py](tools/analyze_vocals.py) 结合 UVR 人声分轨提取 31 个乐句与 442 个咬字起音。[示例源码](tools/trackgen/jump.py)

### 首曲素材

用户提供的素材位于 Windows 本机 `C:\VibeCodingXR\AutoMusic\池澜,DJ冷冰冰 - 与天齐.mp3`。已核对文件约 2 分 36 秒、44.1 kHz、双声道。仓库保存方案和代码，音频单独保管。另一台电脑接手音频工作时需取得同一版素材，可用经验记录中的 SHA-256 核对。本地演算示例无需音频。

### 构建预览 APK

需要 JDK 21、Android SDK Platform 35、FFmpeg、Python、NumPy、Pillow、PyTorch、ONNX Runtime 和 MuJoCo。Windows 下将 `JAVA_HOME` 指向 JDK，`ANDROID_HOME` 指向 Android SDK，在仓库根目录执行以下 PowerShell 命令。换电脑时用自己的音源路径。

```powershell
python -m pip install numpy pillow torch onnxruntime mujoco==4.0.1
python tools/analyze_preview.py 'C:\VibeCodingXR\AutoMusic\池澜,DJ冷冰冰 - 与天齐.mp3'
curl.exe -fL https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/UVR-MDX-NET-Voc_FT.onnx -o local-media/UVR-MDX-NET-Voc_FT.onnx
python tools/analyze_vocals.py
python tools/trackgen/preview.py
python tools/trackgen/verify.py
.\gradlew.bat assembleDebug
```

本机构建输出为 `app/build/outputs/apk/debug/app-debug.apk`。安装到已开机的 PICO OS 6 模拟器，点击“开始”即可播放。生成的曲包目录和含音乐的 APK 均保存在本机。

```powershell
pico-cli app install app/build/outputs/apk/debug/app-debug.apk --device <模拟器ID> --replace
pico-cli app launch com.allenxr.automusicxr --device <模拟器ID> --activity .platform.LaunchActivity
```

交付包位于 `build/delivery/AutoMusicXR-v1.0-mujoco-pbr.zip`，内含签名调试 APK（`AutoMusicXR-v1.0-mujoco-pbr-debug.apk`）和 `SHA256SUMS.txt` 校验文件。Mac 上解压后进入解压目录，执行：

```sh
shasum -a 256 -c SHA256SUMS.txt
adb install -r AutoMusicXR-v1.0-mujoco-pbr-debug.apk
```

已在 PICO Emulator 6.2.1（SpaceOS 6.2.1）安装最终 v1.0 APK，完成无障碍合约审计（0 error）、点击“开始”播放、多阶段空间截图与录屏、点击“退出”返回选歌并再次重播的闭环验证，崩溃日志为空。APK 内置曲目、480 Hz 刚体四元数/四轮悬架轨迹与全套 PBR 模型；FFmpeg、Python 与 Gradle 仅在 PC 端离线制图与构建时使用。运行 `verify.py` 可检查全曲 18,845 帧的 0 接地翻车 / 0 倒车 / 0 意外空翻门禁、轮胎接板 P95（10.4 ms）、自由落体重力（9.79 m/s²）、环境建筑零穿模与法线完整性，以及移除外侧槽壁与空中擦板的两组反事实物理对照。

参考片已核对标题、截图及官方视频预览帧。创作借鉴的是自动驾驶、稀疏路面和车身姿态之间的关系。[参考视频](https://www.bilibili.com/video/BV1T4WM6cEpY/)
