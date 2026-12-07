# ffmpeg-kit-next-ios

FFmpegKitNext 的社区 iOS XCFramework 分发项目，计划通过 GitHub Releases 发布构建产物，通过 CocoaPods 接入应用。

本项目独立维护分发配置，不是 Arthenica 官方二进制发布渠道。上游项目为 [arthenica/ffmpeg-kit-next](https://github.com/arthenica/ffmpeg-kit-next)。

## 当前状态

**首个含 x264 的 GPL 分发版本已完成本地构建、独立 SDK 运行验收和 CocoaPods 消费验证。是否可安装，以对应 GitHub Release 的实际附件和正式 Podspec 为准。**模板不可直接安装，SDK 检查也不代表消费应用已经完成业务回归。

首个配置固定上游 `v9.0.2`（`9f04bf1e3c97def70b98e198cb80a57b43ef5b45`），最低 iOS 15.0。FFmpeg、x264、kvazaar 和构建辅助源码的提交记录在 [config/build.json](config/build.json)。

## 构建配置

- Pod 名：`FFmpegKitNextIOS-GPL`；Swift 模块仍为 `ffmpegkit`。
- 外部库：x264（H.264 软件编码）、kvazaar（HEVC 软件编码）。
- 系统支持：VideoToolbox、AudioToolbox、zlib、bzip2、libiconv。
- 保留 FFmpeg 默认内置解码器、封装器及滤镜；这不是旧 `full` 包的逐项等价配置。
- 产物：8 个动态 XCFramework，真机 arm64，以及 arm64 / x86_64 模拟器；关闭 bitcode，不包含 Catalyst 和 arm64e。

在 macOS、Xcode 26+ 下准备工具后执行：

```sh
brew install autoconf automake libtool pkgconf nasm gnu-sed
python3 scripts/build.py
python3 scripts/verify-frameworks.py build/upstream/prebuilt/bundle-apple-xcframework-ios-15.0
```

构建记录保存在 `build/build-record.json`。脚本在临时构建目录下载固定提交，并清理传给上游构建进程的环境变量，避免把调用方凭据写入上游日志；不要公开上传 `build.log`。

运行验收与打包步骤见 [发布方案](docs/distribution.md)。

## 分发方式

1. 仓库保存构建和发布配置、Podspec、许可说明及版本记录。
2. GitHub Releases 保存完整 XCFramework 集合的 ZIP、对应源码与补丁、构建清单和 SHA-256。
3. Podspec 通过 `source.http` 下载对应 Release ZIP，并验证 `sha256`。
4. 应用通过固定 tag/commit 的远程 `:podspec` 接入，不依赖向 CocoaPods 公共 trunk 发布。

后续可用同一批经过验证的产物增加 Swift Package Manager 支持。

## 许可边界

- 本仓库原创文档及打包配置使用 [MIT 许可证](LICENSE)。该许可证不覆盖 FFmpegKitNext、FFmpeg 或随包分发的第三方库。
- FFmpegKitNext 默认使用 LGPL v3；启用 GPL 组件后的组合产物适用 GPL v3。`libx264` 是需要特别核对的 GPL 组件，不能因为分发仓库公开，就认为闭源应用接入已满足许可条件。
- 本次只实现显式启用 x264 的 GPL 变体；没有发布不含 GPL 的基础变体。不能与其他提供 `ffmpegkit` / FFmpeg framework 的 Pod 同时链接。
- 发布二进制时同时提供与其一致的源代码、修改、构建说明和所需许可文本，不能只上传 XCFramework。

详见 [发布方案](docs/distribution.md) 和 [Podspec 模板](templates/FFmpegKitNextIOS.podspec.template)。

## 官方资料

- [FFmpegKitNext Apple 构建说明（v9.0.2）](https://github.com/arthenica/ffmpeg-kit-next/blob/v9.0.2/apple/README.md)
- [FFmpeg 许可说明](https://ffmpeg.org/legal.html)
- [CocoaPods Podspec 语法](https://guides.cocoapods.org/syntax/podspec.html)
- [CocoaPods Podfile 语法](https://guides.cocoapods.org/syntax/podfile.html)
- [CocoaPods 官方博客](https://blog.cocoapods.org/)
