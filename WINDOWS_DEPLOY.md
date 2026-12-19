# SimC Forge — Windows 10/11 部署与使用手册

本文档指导您在 **Windows 10 / Windows 11 (64 位)** 电脑上快速部署 **SimC Forge（WoW 12.1.7 本地模拟台）**，支持双击一键启动、自动配置虚拟环境、局域网手机/平板访问及开机后台自启。

---

## 一、环境要求

1. **操作系统**：Windows 10（1903+）或 Windows 11 64 位。
2. **Python 3.10 或更高版本**（推荐 Python 3.11 / 3.12 64 位）：
   - 官方下载地址：<https://www.python.org/downloads/windows/>
   - **关键提醒**：运行安装程序时，务必勾选界面底部的 **`Add python.exe to PATH`**，然后点击 `Install Now`。
3. **可选（推荐）**：安装 **7-Zip**（<https://www.7-zip.org/>），用于页面内一键自动解压官方 `.7z` 格式的 SimulationCraft Nightly 引擎包（Windows 11 23H2+ 系统内置的 `tar` 通常也可直接解压 `.7z`）。

---

## 二、解压即用步骤

1. 将安装包 `SimC-Forge-WoW12.1.7.zip` 解压到任意常规目录（推荐纯英文路径，例如 `D:\simc-webui`，避免放在受限的 `C:\Program Files` 下）。
2. 打开解压后的 `simc-webui` 文件夹，**双击运行 `start_windows.bat`**。
3. 首次运行会自动完成以下流程：
   - 检测本机 Python 3.10+；
   - 在项目内自动创建独立虚拟环境 `.venv` 并安装 `requirements.txt`（若访问官方 PyPI 较慢或失败，会自动回退至清华/阿里云镜像）；
   - 自动检测本机 `simc.exe`（即使暂未放置引擎，也会正常启动 WebUI）；
   - 启动本地服务并自动打开默认浏览器访问 **`http://127.0.0.1:8765`**。
4. 后续每次使用只需再次双击 `start_windows.bat` 即可秒开。

> 如需把游戏内 `/simc` 导出的 `.simc` 文本存为本地档案，可直接放入 `simc-webui\sims\` 文件夹（或 `C:\Users\<你的用户名>\simc\sims\`），在网页左上角下拉框一键载入。

---

## 三、获取并放置 WoW 12.1.7 `simc.exe` 引擎

SimC Forge 需要配合 SimulationCraft 12.1.7（Midnight）引擎运行，提供两种方式获取：

### 方式 A：网页内一键自动下载更新（推荐）
1. 双击 `start_windows.bat` 启动并打开 `http://127.0.0.1:8765`。
2. 点击页面右上角 **引擎状态 / 引擎管理** 按钮。
3. 点击 **「立即下载并安装最新 Nightly」**，程序会自动从官方镜像拉取最新的 `simc-*-win64.7z` 并解压安装至 `simc-webui\simc\simc.exe`。
4. 若系统未安装 7-Zip 且内置 `tar` 不支持 `.7z`，程序会将已下载好的 `.7z` 保留在 `simc-webui\simc\` 目录并给出手动解压提示，您只需右键解压到当前目录即可。

### 方式 B：手动下载放置
1. 访问官方 Nightly 下载页：<http://downloads.simulationcraft.org/nightly/?C=M;O=D>
2. 下载排在最前方的 **`simc-1210.xx.xxxxxxx-win64.7z`**（约 110–120 MB）。
3. 使用 7-Zip / Bandizip / WinRAR 解压，将解压出来的 **`simc.exe` 及同目录的所有 `.dll` 文件（以及 `profiles` 文件夹）** 放入以下任一位置即可自动识别：
   - **推荐（便携隔离）**：`simc-webui\simc\simc.exe`（也支持解压后保留一层子目录，如 `simc-webui\simc\simc-1210.01-win64\simc.exe`）
   - 用户目录：`C:\Users\<你的用户名>\simc\simc.exe`
   - 常见目录：`C:\simc\simc.exe` 或 `C:\Program Files\SimulationCraft\simc.exe`
   - 或通过环境变量 `SIMC_BIN` 指定 `simc.exe` 的完整路径。
4. 放好后点击页面右上角刷新，看到 **`WoW 12.1.7.xxxxx`** 即表示引擎就绪！

---

## 四、配置 Windows 防火墙（允许局域网手机 / 平板访问）

服务默认监听 `0.0.0.0:8765`，但 Windows 防火墙默认可能拦截外部设备访问该端口。

### 方式 1：管理员 PowerShell 一键放行（最快）
右键点击 Windows「开始」菜单 → 选择 **「终端 (管理员)」** 或 **「PowerShell (管理员)」**，粘贴执行：

```powershell
New-NetFirewallRule -DisplayName "SimC Forge WebUI (TCP 8765)" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow -Profile Private
```

> 如需在所有网络（含公用 Wi-Fi）下允许访问，可将 `-Profile Private` 改为 `-Profile Private,Public`。

### 方式 2：图形界面放行
1. 打开 **Windows 安全中心** → **防火墙和网络保护** → **高级设置**。
2. 左侧点击 **入站规则** → 右侧点击 **新建规则...**。
3. 依次选择：**端口** → **TCP** → 特定本地端口填 **`8765`** → **允许连接** → 勾选 **专用**（及按需勾选公用）→ 名称填 `SimC Forge 8765` → 完成。

### 在手机 / 平板 / 其他电脑访问
1. 打开网页右上角 **引擎管理**，可直接查看 **「本机局域网地址」**（如 `http://192.168.1.100:8765`）；也可在 CMD 中执行 `ipconfig` 查看无线/有线网卡的 `IPv4 地址`。
2. 确保手机与电脑处于同一 Wi-Fi / 局域网，在手机浏览器打开 `http://<电脑局域网IP>:8765` 即可使用。

---

## 五、设置开机自启与后台静默运行

如果希望开机自动在后台运行且不弹出黑色命令提示符窗口：

### 方法 1：静默启动脚本 + 启动文件夹（最简单）
1. 在 `simc-webui` 目录新建文本文件，命名为 **`start_silent.vbs`**，内容如下（将路径替换为您实际解压目录）：
   ```vbscript
   Set WshShell = CreateObject("WScript.Shell")
   WshShell.CurrentDirectory = "D:\simc-webui"
   WshShell.Run """D:\simc-webui\.venv\Scripts\pythonw.exe"" -m uvicorn backend.main:app --host 0.0.0.0 --port 8765", 0, False
   ```
   > 注意：使用此方法前请先双击运行一次 `start_windows.bat`，确保 `.venv` 虚拟环境已创建完毕。
2. 按 `Win + R`，输入 `shell:startup` 回车，打开当前用户的「启动」文件夹。
3. 右键 `start_silent.vbs` → 创建快捷方式，将快捷方式拖入刚打开的「启动」文件夹即可。
4. 如需手动停止后台服务，打开任务管理器结束 `pythonw.exe` 进程即可。

### 方法 2：Windows 任务计划程序
1. 按 `Win + S` 搜索并打开 **任务计划程序** → 右侧点击 **创建任务**。
2. **常规** 选项卡：名称填 `SimC Forge WebUI`，勾选「不管用户是否登录都要运行」或「只在用户登录时运行」。
3. **触发器** 选项卡：新建 → 选择 **登录时**（或 **启动时**）。
4. **操作** 选项卡：新建 → 启动程序：
   - 程序或脚本：`D:\simc-webui\.venv\Scripts\pythonw.exe`
   - 添加参数：`-m uvicorn backend.main:app --host 0.0.0.0 --port 8765`
   - 起始于：`D:\simc-webui`
5. 保存后即可随系统自动后台运行。

---

## 六、常见问题排查

- **端口 8765 已被占用**：
  在 CMD 中设置环境变量后再运行，例如：
  ```cmd
  set SIMC_WEBUI_PORT=8766
  start_windows.bat
  ```
- **依赖安装失败 / 需要重装依赖**：
  在 CMD 中运行 `start_windows.bat --reinstall` 强制重新安装依赖（脚本内置清华源与阿里云源自动回退）。
- **杀毒软件 / Windows Defender 拦截 `simc.exe`**：
  SimulationCraft 官方 Nightly 二进制未经过微软商业代码签名，偶发误报时请在 Windows 安全中心将 `simc-webui\simc\` 加入排除项。
- **自定义默认线程数**：
  WebUI 会自动根据 `os.cpu_count()` 推荐合理线程数（留出系统余量），也可在网页参数区随时手动调整。
