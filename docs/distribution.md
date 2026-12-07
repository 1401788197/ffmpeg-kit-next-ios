# XCFramework 与 CocoaPods 发布方案

## 已确认的选择

- 仓库：`1401788197/ffmpeg-kit-next-ios`，公开，默认分支 `main`。
- 上游候选：FFmpegKitNext `v9.0.2`，正式构建前记录对应 commit SHA。
- Pod 名称草案：`FFmpegKitNextIOS`；Swift 导入模块沿用产物中的 `ffmpegkit`。
- 分发：GitHub Releases 二进制附件 + 固定版本的远程 Podspec。
- 本次只初始化分发仓库，没有构建、发布 Release 或迁移任何应用依赖。

## 包管理方式

2026-12-07 核对 CocoaPods 官方博客时，公共 trunk 已标为只读。本项目不依赖注册新的公共 Pod，使用外部 Podspec；有需要时再增加自有 Specs 仓库。

首个经过验证的版本发布后，Podfile 的形式如下。`<release-tag>` 必须替换成真实存在的不可变 tag；当前尚无该文件或 Release。

```ruby
pod 'FFmpegKitNextIOS',
    :podspec => 'https://raw.githubusercontent.com/1401788197/ffmpeg-kit-next-ios/<release-tag>/FFmpegKitNextIOS.podspec'
```

Podspec 内的 `source.http` 指向 GitHub Releases ZIP，`sha256` 必须由实际 ZIP 生成。避免用 `:git` 代替该入口：克隆仅含脚本和配置的仓库不会自动获得 Release 附件。

本仓库发布版本与上游版本分别记录，例如上游为 `9.0.2` 时，可采用 `9.0.2.1` 标记第一次经过验证的分发构建；后续编译配置或包装变化递增分发版本，不能覆盖同版本二进制。

## 产物与源码

推荐 ZIP 目录结构：

```text
Frameworks/
  ffmpegkit.xcframework
  <构建实际生成的全部 FFmpeg 依赖>.xcframework
LICENSES/
  <本次产物所含组件的完整许可文本>
BUILD-MANIFEST.json
```

同一次 Release 还应提供：

- 二进制 ZIP 的 SHA-256。
- 与二进制完全对应的 FFmpegKitNext、FFmpeg、外部库源码和本地补丁，以及必要构建脚本。
- 上游 commit、各外部库版本、构建参数、Xcode/SDK、架构、最低部署版本、链接方式与校验结果。
- 实际注册的编码器、解码器和滤镜清单。不能用包名或编译参数代替运行时能力验证。

二进制和上游源码归档作为 Release 附件分发，避免直接提交大体积产物到 Git 历史。源码提供与许可证要求需按各组件实际许可核对。

## 构建变体

基础变体不启用 `--enable-gpl`，也不包含 `libx264`。GPL 变体如需 x264，显式启用 `--enable-gpl --enable-lib-x264`，并使用独立的 Pod 名称、ZIP 与许可清单。两个变体不能同时链接进同一应用。

这只是变体设计，尚未确定最终开关或执行构建。正式实现需盘点 VideoToolbox、AudioToolbox、音频编解码、HEVC、滤镜等实际依赖。不能把默认最小构建视为旧 `full` 包的等价替代。

FFmpegKitNext 官方 Apple 文档要求 Xcode 26+。具体构建脚本和运行环境在实施构建时锁定；本仓库尚未提供经过验证的自动构建工作流。

## 发布前验收

1. 检查 XCFramework 的真机与模拟器 slice、部署版本、链接方式和完整依赖，不混用旧版 FFmpeg framework。
2. 从干净的消费工程通过远程 Podspec 安装并链接；检查 ZIP 路径、SHA-256 和模块导入。
3. 验证媒体信息读取、转码、进度、取消，以及处理后的时长、方向、音画同步。
4. 使用实际发行构建确认编码器清单；如果发布 GPL/x264 变体，强制走 `libx264` 路径并验证真实素材。
5. 确认源代码、补丁、构建说明和许可文件与二进制对应，再发布正式 tag/Release。

以上均为待执行项，不代表已经通过。应用自身的业务逻辑、私有素材和日志不属于此开源分发仓库。
