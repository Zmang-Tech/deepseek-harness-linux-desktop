# deepseek-harness-linux-desktop

[English](README.md) | **简体中文**

本项目将 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) 打包为 Ubuntu 24.04 amd64 可安装包。
上游源码通过 `origin/deepseek-harness` 子模块跟踪；CI 每次构建都会将其同步到上游最新源码
（tag 推送或显式 ref 则构建选定的 commit），因此向本仓库推送代码即可构建最新上游版本，无需手动更新
子模块。本仓库从源码构建两个可安装的 `.deb` 包，以及一个离线发布归档包。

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

`<version>` 读取自 `origin/deepseek-harness/package.json`，仓库中没有硬编码版本号。CI 会解析上游最新的
源码（默认跟随上游默认分支 `master`；手动运行可选 `latest-tag` 或指定 ref）、更新子模块（分支推送时会把
指针更新提交回 `main`）、构建该版本，并在该版本尚未发布时创建 `deepseek-harness-linux-<version>`。

## 目录结构

```text
assets/                  README 中使用的演示截图与录屏
build.sh                 基础构建脚本库 + 命令行入口
build_desktop.sh         引用 build.sh，构建桌面端 .deb
build_light.sh           引用 build.sh，构建轻量级 .deb
configs/light/           轻量端包装脚本、行模式终端 UI、运行时组装脚本
configs/desktop/         桌面入口、启动器、图标与更新源配置模板
configs/archive/         随发布 zip 分发的离线 install.sh + README 模板（构建时渲染版本号）
configs/deps/            apt 依赖包清单与清单文件
configs/scripts/         上游同步、更新源发布、primary-runtime 预取与 apt 依赖下载脚本
nodejs/                  Node.js 24.24.0 linux-x64 压缩包（构建运行时）
deps/                    Node.js .deb + Ubuntu 24.04 运行时依赖 .debs
origin/deepseek-harness/ 上游源码子模块（就地构建）
.github/workflows/       CI：同步上游、构建、测试、归档、发布并更新更新源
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

`deepseek-harness tui` 是基于上游受支持的 `dsh headless --json` runner 的行模式交互式终端前端，
并在多轮之间保留持久化 Session；轻量端启动器始终将 `tui` 交给该包装命令。Web UI profile 与
headless 模式为上游原生功能。

桌面端包会安装 `/opt/deepseek-harness-desktop`、启动器 `/usr/bin/deepseek-harness-desktop`，以及
`/usr/share/applications/deepseek-harness.desktop`（图标名 `deepseek-harness`）。
可从应用菜单或使用 `deepseek-harness-desktop` 启动。

### 桌面端应用内更新

桌面端 `.deb` 内置了 `resources/app-update.yml` 与 `resources/package-type`（`deb`），因此
DeepSeek Harness 会使用 electron-updater 的 Linux `DebUpdater`。更新源以 `stable-linux.yml`
（以及 `develop-linux.yml` / `nightly-linux.yml` 别名）发布在专用的
[`update-feed`](https://github.com/Zmang-Tech/deepseek-harness-linux-desktop/releases/tag/update-feed)
Release 中，应用通过 `generic` provider 读取。CI 中嵌入的地址由 `GITHUB_REPOSITORY` 推导（fork 会指向
自己的仓库；PR 构建仍指向基础仓库）。本地构建默认指向本仓库，可用 `DSH_LINUX_UPDATE_REPO`、
`DSH_LINUX_UPDATE_FEED_TAG`、`DSH_LINUX_UPDATE_CHANNEL` 或 `DSH_LINUX_UPDATE_FEED_URL` 覆盖。
三个渠道接收相同的更新源内容；由于更新器开启了预发布版本比较，`stable` 更新源也可能提供 `-rc`/`-alpha`
版本。

每个发布版本都会附带独立的桌面端/轻量端 `.deb` 资产。当更新源提供更高版本时，桌面端会下载桌面端
`.deb`、按更新源中的 SHA-512 校验、请求确认后通过 `pkexec` 或其他可用的 sudo 辅助程序调用 `dpkg -i`
安装（可能弹出 polkit 密码框），随后重启。若 `dpkg` 报告缺少依赖，electron-updater 会通过同一辅助程序
回退执行 `apt-get install -f -y`，此时需要 apt 网络访问。自动检查不会弹窗或下载；可通过应用菜单的“检查
更新”或侧栏更新入口手动触发。应用内更新需要能访问 GitHub 以及可用的 polkit/sudo 辅助程序。轻量 CLI
包仍需通过安装新版 `.deb` 升级。

更新支持是在最初的 `0.4.0-rc.1` 资产之后加入的。此前的构建（包括之前安装的 `0.4.0-rc.1` 桌面端包）没有
`app-update.yml`，因此需要先安装一次刷新后的或更新的桌面端 `.deb`，之后才能使用应用内更新。向 `main` 推送
时，若 Release 已存在，只有在该 Release 的 tag 已指向同一构建 commit 时才会刷新资产、说明和更新源；若要为旧
Release 首次启用更新或修复刷新，请把该 tag 强制移动到包含更新支持的 commit（或在该 tag 上手动运行），由 tag
工作流重新构建并刷新 Release 资产、说明和更新源。

应用内更新会从更新源下载未签名的桌面端 `.deb` 并以 root 权限安装；因此对 Release（尤其是 `update-feed`）的
写权限对用户而言等价于 root 权限。请通过 ruleset 或受保护的发布环境等方式保护仓库和 CI 凭据。更新源只向前
更新；同版本刷新会重新上传全部渠道别名，因此一次不完整的上传会在下一次运行时得到修复。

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
tag 以及 `workflow_dispatch` 时运行。

- 每次非 tag 构建都会把 `origin/deepseek-harness` 同步到上游最新源码（默认分支 `master`；`latest-tag`
  则按语义版本取最高的 `dsh-v*` tag，包含 `-rc`/`-alpha` 预发布版本），并从同步后的 `package.json`
  读取版本号与发布 tag。由于默认跟随默认分支，tag 之后合入上游的修复也会被构建；若 `package.json`
  版本仍与已发布版本相同，则不会改动现有 Release（除非其 tag 已指向同一构建 commit，此时重试会刷新
  资产、说明和更新源）。若 `package.json` 在上下游打 tag 前已更新为新版本，
  发布说明会链接到具体 commit 而不是上游 Release。
- 向 `main` 推送（以及在 `main` 上以默认 `upstream_ref: latest` 或 `latest-tag` 手动运行）时，CI 会先
  快进到 `origin/main`，再以 `github-actions[bot]` 身份把子模块指针更新提交并推回 `main`。使用
  `GITHUB_TOKEN` 的推送不会触发新的工作流运行；仓库始终记录实际构建的上游 commit。自动 `latest`
  跟踪会拒绝向旧版本或同版本非后继 commit 的更新；`latest-tag` 等显式 ref 仍可按需重新锁定版本。
- 随后 CI 安装构建前置依赖与依赖包、构建轻量包和桌面端包、生成归档包、离线安装并运行冒烟测试，
  最后上传工作流产物。
- 冒烟测试通过后，向 `main` 的推送会在新版本尚无 Linux Release 时自动在构建 commit 上创建轻量 tag
  `deepseek-harness-linux-<version>`，并发布包含 `deepseek-harness-linux-<version>.zip` 的
  GitHub Release（对 `-rc`/`-alpha` 版本标记为预发布）。若该版本的 Release 已存在且其 tag 指向同一构建
  commit，则会刷新其资产、说明和更新源；若 Release 属于其他 commit，则仍会构建和测试最新版本，但不会重复
  发布。
- 每个发布版本都会附带离线 zip 以及独立的桌面端/轻量端 `.deb` 资产，并更新专用的 `update-feed`
  Release 中的单调递增桌面端更新源（`stable-linux.yml`，以及 `develop-linux.yml` /
  `nightly-linux.yml` 别名）。旧版本不会覆盖更新源中的新版本；`update-feed` 只是机器可读的更新元数据，
  不是安装包。
- 推送新的 `deepseek-harness-linux-<version>` tag 时，会构建该 tag 指向的 commit，校验 tag 与子模块
  `package.json` 版本一致，并发布/刷新该 Release 的归档、独立 `.deb` 资产与更新源；Release 资产只会对应其
  tag 指向的 commit。在 tag 推送（以及启用 `create_release` 的 tag 手动运行）时，若该 tag commit 是 `main`
  的快进后继、未修改 `.github/workflows`，且执行该步骤时 `main` 仍是其后继，tag 运行会在发布完成后把 `main`
  快进到该 commit（使用 `GITHUB_TOKEN`，不会触发第二次工作流运行）；否则保持 `main` 不变并输出警告。
  该步骤加入之前创建的旧 tag 不会快进 `main`；若推送被拒绝，工作流会在 Release 与更新源已经发布之后失败。
  重复推送未变化的 tag 不会触发运行，如需刷新请在该 tag 上运行 `workflow_dispatch`。
- `workflow_dispatch` 支持 `upstream_ref`（`latest` 表示默认分支，`latest-tag` 表示最新 `dsh-v*`
  发布 tag，`pinned` 表示当前子模块 commit，也可指定具体 tag/分支/commit）与 `create_release`。
  在 `main` 上指定具体上游 ref 的手动运行只会构建该 ref，不会更新 `main`；在 Release tag 上以
  `create_release` 手动运行则可能按上述规则快进 `main`；`create_release` 仅支持在 `main` 上配合
  `upstream_ref` 为 `latest`、`latest-tag` 或 `pinned` 使用，也支持在 `deepseek-harness-linux-*`
  tag 上运行（此时始终构建该 tag 锁定的 commit）。刷新已有 Release 只能从其 tag commit 构建，即推送该 tag
  对应的新 tag 或在 tag 上运行 `workflow_dispatch`。

新上游版本不再需要手动打 tag。重复推送未变化的 tag 不会触发运行；如需重新构建并刷新已有 Release，请在
对应 tag 上运行 `workflow_dispatch`（启用 `create_release`），或强制移动 tag 到新 commit。归档始终从
tag commit 构建。若需为尚无 tag 的特定 commit 发布版本：

```bash
git tag deepseek-harness-linux-<version> <commit>
git push origin deepseek-harness-linux-<version>
```

如果要发布指定的上游 Release，而不是当前默认分支（例如 `master` 已经进入新的 alpha，而你希望发布 rc），
可把子模块固定到该上游 tag 并在一个 commit 上只推送对应的 Linux tag；tag 工作流会发布该 commit，并在成功后
把 `main` 快进到它（前提是执行到该步骤时 `main` 仍是该 tag commit 的祖先）：

```bash
git -C origin/deepseek-harness checkout --detach dsh-v<upstream-version>
git add origin/deepseek-harness
git commit -m "chore: sync upstream to dsh-v<upstream-version>"
git tag deepseek-harness-linux-<version>
git push origin deepseek-harness-linux-<version>
```

这种情况不要推送 `main`：`main` 推送会重新跟随默认分支，从而选中更新的上游 alpha。之后向 `main` 的推送
仍按默认 `latest` 行为执行，除非再次显式指定 tag 或 ref。请从最新的 `origin/main` 开始，使新 commit 是
`main` 的快进后继，并在 tag 运行结束前不要向 `main` 推送/合并；否则快进会被跳过并给出警告。如果 commit 修改了
`.github/workflows` 下的文件，`GITHUB_TOKEN` 无权将其推送到 `main`：发布完成后会跳过快进，此时需用维护者凭据
同步 `main`（例如带 `[skip ci]` 将 commit 推送到 `main`），并可用 `workflow_dispatch` 重跑 tag 工作流以获得
绿色运行。快进本身不会触发新的工作流运行。Release tag 与 `main` 一样属于受信入口：能推送
`deepseek-harness-linux-*` tag 的人可以触发发布（在 tag 运行中还会快进 `main`），建议在条件允许时用 ruleset 或
受保护的发布环境保护 tag 创建。
