# deepseek-harness-linux-desktop

[English](README.md) | **简体中文**

本项目将 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) 打包为 Ubuntu 24.04 amd64 可安装包。
上游源码通过 `origin/deepseek-harness` 子模块跟踪（版本 `0.4.0-rc.1`）；本仓库从源码构建两个可安装的 `.deb`
包，以及一个离线发布归档包。

## 演示

<p align="center">
  <video controls muted playsinline width="100%" src="https://github.com/user-attachments/assets/fa026944-8dbf-428c-9966-6377c3a64a0c"></video>
</p>

*桌面端实录（约 70 秒）：登录、安装插件，以及 Agent 生成 PPT 的过程。*

[▶ 观看/下载演示视频（WebM，约 70 秒）](https://github.com/user-attachments/assets/fa026944-8dbf-428c-9966-6377c3a64a0c) · [本地文件](assets/video.webm)

![DeepSeek Harness 桌面端生成一页 DeepSeek Harness 概览 PPT 的截图](assets/image.png)

*桌面端运行截图：DeepSeek Harness 根据本机已安装的文档，生成一页 DeepSeek Harness 概览 PPT。*

## 交付物

| 产物 | 用途 |
| --- | --- |
| `dist/deepseek-harness-desktop_<version>_amd64.deb` | Electron 桌面客户端（`deepseek-harness-desktop`、桌面入口、图标） |
| `dist/deepseek-harness-light_<version>_amd64.deb` | 纯命令行运行时（`deepseek-harness` / `dsh`）：Web UI 或交互式终端 UI |
| `dist/deepseek-harness-linux-<version>.zip` | 归档包，包含两个 `.deb`、Node.js `.deb` 与压缩包，以及完整的 `deps/*.deb` 依赖闭包 |

`<version>` 读取自 `origin/deepseek-harness/package.json`（当前为 `0.4.0-rc.1`，也是
`origin/deepseek-harness` 子模块锁定的上游 commit `a27af8b272` 对应的版本）。

## 目录结构

```text
assets/                  README 中使用的演示截图与录屏
build.sh                 基础构建脚本库 + 命令行入口
build_desktop.sh         引用 build.sh，构建桌面端 .deb
build_light.sh           引用 build.sh，构建轻量级 .deb
configs/light/           轻量端包装脚本、行模式终端 UI、运行时组装脚本
configs/desktop/         桌面入口、启动器和图标
configs/archive/         随发布 zip 分发的离线 install.sh + README
configs/deps/            apt 依赖包清单与清单文件
configs/scripts/         primary-runtime 预取与 apt 依赖下载脚本
nodejs/                  Node.js 24.24.0 linux-x64 压缩包（构建运行时）
deps/                    Node.js .deb + Ubuntu 24.04 运行时依赖 .debs
origin/deepseek-harness/ 上游源码子模块（就地构建）
.github/workflows/       CI：构建、测试、归档并发布 tag 对应的发布包
```

`nodejs/` 和 `deps/` 由构建过程填充（或执行 `./build.sh deps`）；下载的二进制文件被 git 忽略，
因此新克隆的仓库可以从配置的 apt 镜像和 nodejs.org 拉取相同的清单文件。发布 zip 中包含用于离线安装的
已验证文件。

## 快速开始

环境要求：Ubuntu 24.04 amd64、`bash`、`python3`、`curl`、`dpkg-deb`、`zip`、`xz-utils`、`git`、
`npm`/`corepack`（来自下载的 Node.js 压缩包），以及用于原生模块的常见构建工具（`gcc`、`make`、
`python3`、`pkg-config`）。

```bash
# 1. 如果尚未准备，拉取 Node.js 与 apt 依赖 .debs
./build.sh deps

# 2. 构建两个包（对 origin/deepseek-harness 进行 Web/桌面端构建）
./build_light.sh
./build_desktop.sh

# 3. 生成发布归档包
./build.sh archive

# 4. 安装本地构建的包并运行冒烟测试
sudo ./build.sh install
./build.sh test

# 或者一次完成两个包的构建、归档，然后安装/测试：
./build.sh all
sudo ./build.sh install
./build.sh test
```

`./build_desktop.sh` 会运行上游的未签名 Linux Desktop 准备流程
（`package:linux:x64:local -- --dir`），并将生成的 `linux-unpacked`
应用包装成 Debian 包。它通过 `ELECTRON_MIRROR` 下载 Electron 发行包
（默认使用 npmmirror 的 Electron 镜像；如有需要，可通过
`ELECTRON_MIRROR=https://github.com/electron/electron/releases/download/` 覆盖），
并在调用上游准备流程前，将锁定的 Node/Python/wheels 预取到
`origin/deepseek-harness/apps/desktop/.desktop-build/downloads`。

`./build_light.sh` 会运行上游完整的 official 构建，打包 workspace tarball，将
`@deepseek-ai/dsh` 生产依赖闭包安装到隔离的运行时目录，并为其添加 Node.js 依赖
（`nodejs >= 24.22.3`）。测试脚本也可以直接针对已安装的包运行：
`./build.sh test-light` / `./build.sh test-desktop`。

## 运行时命令

安装轻量级包（以及随附的 `nodejs` `.deb`）后：

```bash
deepseek-harness --version
deepseek-harness web --no-open --port 3080   # Web UI；打印带 token 的 URL
deepseek-harness tui                         # 交互式终端 UI
deepseek-harness headless "task"             # 一次性任务
dsh --help                                   # 原始上游 CLI
```

上游 0.4.0-rc.1 没有内置的全屏 `tui` profile，因此 `deepseek-harness tui` 是基于上游受支持的
`dsh headless --json` runner 的行模式交互式终端前端，并在多轮之间保留持久化 Session。
Web UI profile 与 headless 模式为上游原生功能。

桌面端包会安装 `/opt/deepseek-harness-desktop`、启动器 `/usr/bin/deepseek-harness-desktop`，以及
`/usr/share/applications/deepseek-harness.desktop`（图标名 `deepseek-harness`）。
可从应用菜单或使用 `deepseek-harness-desktop` 启动。

## 依赖闭包

`configs/deps/direct-desktop-packages.txt` 列出了 Electron 二进制及其捆绑库所需的共享库包
（通过 `dpkg-shlibdeps` 计算，并额外包含 `xdg-utils`、`libnotify4`、`libsecret-1-0`、`libxss1`、
`libxtst6`、`libuuid1`）。`configs/deps/packages.txt` 是完整的传递依赖闭包（217 个 Ubuntu 包），
包括 Node.js 24 `.deb` 的依赖（`python3`、`ca-certificates` 等）。
`deps/nodejs_24.24.0-1nodesource1_amd64.deb` 是官方 NodeSource Node.js 24 包，而
`nodejs/node-v24.24.0-linux-x64.tar.xz` 是用于运行构建并同样打包进 zip 的官方上游 tarball。
`configs/scripts/fetch-deps.py` 会从配置的 Ubuntu apt 源和 NodeSource 重建 `deps/`。

## CI 与发布

`.github/workflows/build-linux-desktop.yml` 在向 `main` 推送/PR、推送 `deepseek-harness-linux-*`
tag 以及 `workflow_dispatch` 时运行。它会安装构建前置依赖、运行 `./build.sh deps`、构建轻量包和
桌面端包、生成归档包、运行冒烟测试、上传归档包，并在 `deepseek-harness-linux-<version>` tag
（或 `workflow_dispatch` 且 `create_release: true`）时发布包含
`deepseek-harness-linux-<version>.zip` 的 GitHub Release。

手动发布：

```bash
git tag deepseek-harness-linux-0.4.0-rc.1
git push origin deepseek-harness-linux-0.4.0-rc.1
```
