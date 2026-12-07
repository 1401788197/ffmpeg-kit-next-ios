# XCFramework 与 CocoaPods 发布方案

## 已确认的选择

- 仓库：`1401788197/ffmpeg-kit-next-ios`，公开，默认分支 `main`。
- 上游：FFmpegKitNext `v9.0.2`，commit `9f04bf1e3c97def70b98e198cb80a57b43ef5b45`。
- Pod 名称：`FFmpegKitNextIOS-GPL`；Swift 导入模块沿用产物中的 `ffmpegkit`。
- 分发：GitHub Releases 二进制附件 + 固定版本的远程 Podspec。
- 第一版分发配置为 `9.0.2.1`，启用 x264、kvazaar 和 Apple 系统编解码支持。实际编译和运行验收结果记录在产物 `BUILD-MANIFEST.json` 中；仓库代码存在不代表 Release 附件已经上传。

## 包管理方式

2026-12-07 核对 CocoaPods 官方博客时，公共 trunk 已标为只读。本项目不依赖注册新的公共 Pod，使用外部 Podspec；有需要时再增加自有 Specs 仓库。

首个经过验证的版本发布后，Podfile 的形式如下。`<release-tag>` 必须替换成真实存在的不可变 tag；当前尚无该文件或 Release。

```ruby
pod 'FFmpegKitNextIOS-GPL',
    :podspec => 'https://raw.githubusercontent.com/1401788197/ffmpeg-kit-next-ios/<release-tag>/FFmpegKitNextIOS-GPL.podspec'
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

本次实现 GPL 变体，启用 `--enable-gpl --enable-lib-x264 --enable-lib-kvazaar`。此外显式开启 VideoToolbox、AudioToolbox、zlib、bzip2 和 libiconv。未来若提供基础变体，必须使用独立 Pod 名称、ZIP 与许可清单；两个变体不能同时链接进同一应用。

该配置保留原生 AAC、H.264/HEVC 解码、MP4/MOV、PNG/JPEG，以及裁剪、旋转、缩放、叠图、混音等默认内置功能。它不承诺与旧 `full` 包所有可选外部库等价；消费方必须对照自己的命令和素材验收。

FFmpegKitNext 官方 Apple 文档要求 Xcode 26+。使用 `scripts/build.py` 可准备固定源码并构建，`--prepare-only` 只下载与校验源码。构建记录包含 Xcode、SDK、工具版本、全部参数和实际完成状态，不继承调用方令牌等环境变量。

## 本地验收与打包

构建后先对实际产物执行 `scripts/verify-frameworks.py`：核对全部 8 个动态 framework、真机/模拟器 slice、Mach-O 平台与部署版本、可移植的链接依赖，以及 `ffmpegkit` 模块声明。这个检查不能代替运行验证。

使用 `xcrun simctl list devices available` 选择独立 SDK 验证用的模拟器后，执行：

```sh
brew install xcodegen
python3 scripts/smoke-test.py --frameworks build/upstream/prebuilt/bundle-apple-xcframework-ios-15.0 --simulator <明确的模拟器UDID>
```

此验证只生成合成素材，覆盖编码器、解码器、格式和滤镜注册、x264 裁剪旋转、kvazaar 编码、媒体探测、解码、进度和取消。完整结果写入 `build/smoke/smoke-result.json`；实际发布清单只保留检查结果，不包含设备标识。

```sh
python3 scripts/package.py \
  --upstream build/upstream \
  --frameworks build/upstream/prebuilt/bundle-apple-xcframework-ios-15.0 \
  --build-record build/build-record.json \
  --output dist
```

打包只接受成功的真实构建记录。它生成二进制 ZIP、对应源码归档、许可文本、构建清单、真实 SHA-256 和正式 Podspec。输出标记为候选产物；发布前仍需执行运行验收和 CocoaPods 消费验证。

```sh
python3 scripts/verify-pod.py --dist dist --output build/pod-consumer
```

该命令仅为本地验收生成临时下载地址，在独立 Swift 工程中执行 CocoaPods 安装与双架构模拟器编译，不修改正式 Podspec。需要 CocoaPods、XcodeGen 和可运行 CocoaPods 的 Ruby；环境有多个 Ruby 时可用 `--ruby <ruby可执行路径>` 明确指定。

解压源码归档后，可运行其中的 `distribution/scripts/rebuild-from-source.py --prepare-only` 核对源码树和离线缓存；不带此选项会执行重新编译。归档内的临时 Git 元数据是为兼容上游构建脚本生成的 synthetic commit，原始提交保存在清单中，不能把两者混为一谈。

源码归档只收录明确列出的组件及打包工程，不包含应用源码、私有素材、运行日志、Git 凭据或构建缓存。二进制和源码必须在同一个不可变 Release 发布；原始模板仅供结构参考，不用它替代正式 Podspec。

## 发布前验收

1. 检查 XCFramework 的真机与模拟器 slice、部署版本、链接方式和完整依赖，不混用旧版 FFmpeg framework。
2. 从干净的消费工程通过远程 Podspec 安装并链接；检查 ZIP 路径、SHA-256 和模块导入。
3. 验证媒体信息读取、转码、进度、取消，以及处理后的时长、方向、音画同步。
4. 使用实际发行构建确认编码器清单；如果发布 GPL/x264 变体，强制走 `libx264` 路径并验证真实素材。
5. 确认源代码、补丁、构建说明和许可文件与二进制对应，再发布正式 tag/Release。

以上均为待执行项，不代表已经通过。应用自身的业务逻辑、私有素材和日志不属于此开源分发仓库。
