# Art-Net Light Patch

Patch Art-Net DMX channels directly to existing Home Assistant lights and light groups.

Home Assistant 自定义集成。接收局域网的 Art-Net，将 DMX 通道映射到已经接入 Home Assistant 的灯和灯组。测试环境为 Home Assistant Core 2026.11.0。Home Assistant Green 上安装同一份 `custom_components`。

## 安装到 Home Assistant Green

1. 解压 ZIP。通过 Home Assistant OS 的 Samba Share 或已有的文件访问方式，打开 HA 配置目录 `/config`。
2. 将包内的 `custom_components/artnet_light_patch` 复制到 `/config/custom_components/artnet_light_patch`。确认 `manifest.json` 位于这个目录的第一层。
3. 重启 Home Assistant。在 **设置 → 设备与服务 → 添加集成** 搜索 **Art-Net Light Patch**。
4. 打开集成的 **配置 → 添加 Patch**，选择已有的灯或灯组，选择 Universe，再为每个要控制的参数填写通道地址。可在配置中编辑或删除 Patch，无需重启。
5. 在发送端使用 Art-Net，手动把目标 IPv4 地址设为 Home Assistant Green 的局域网 IP，端口为 UDP `6454`。原型支持直接单播。发送端若需要 Art-Net 自动发现才能发送，需要等后续支持 `ArtPollReply`。
6. 在 Art-Net Light Patch 设备下查看 **Art-Net Signal**。看到已连接后打开 **Art-Net Enable** 开始控制。首次测试建议只 patch 一盏灯和一个独立灯组。

从早期版本导入时，先在 **设置 → 设备与服务** 用旧集成的三点菜单停用旧集成，释放 UDP 6454。再添加 **Art-Net Light Patch**，在 **导入旧 Patch** 下拉菜单选原来的集成。旧的地址会拆成独立参数，新旧设置分别保存在各自的集成条目中。

## 用 GitHub 管理版本

将解压后的源码放在公开 GitHub 仓库中，仓库根目录放置 `hacs.json`、`README.md` 和 `custom_components/`。Home Assistant 2026.11 起可在 **设置 → Marketplace → Add from link** 连接 GitHub、添加仓库 URL，再安装或更新。发布 GitHub Release 可以给每次更新保留一个版本。灯具 Patch 保存在 Home Assistant 中。

## Patch 示例

添加 Patch 后，打开集成的 **配置 → 查看通道表**。表格按 Universe 和地址排序，显示每盏灯的名称、实体 ID 和每个通道的用途。

| HA 目标 | Art-Net Universe | 手动分配 |
|---|---:|---|
| 主照明 | 0 | 亮度 CH 1 |
| A 区 China Ball | 0 | 亮度 CH 11，色温 CH 32 |
| 墙面灯 | 0 | 亮度 CH 21，色温 CH 22，H/S/L CH 23–25，模式 CH 26 |
| 彩色灯组 | 0 | 亮度 CH 61，H CH 62，S CH 63，L CH 64 |

- HA 的 Universe 是 Art-Net 线上使用的 15 位 Port-Address，从 `0` 开始。若发送端将第一个 Universe 标成 `1`，对照它实际发送的地址。分开填写时，Art-Net 的 Net 0 / Sub-Net 0 / Universe 0 对应 HA 的 `0`。DMX 地址范围为 `1–512`。表单填 `0` 或留空表示不分配该参数。
- 亮度通道为 `0` 时关灯。CCT 通道从 `0` 最暖到 `255` 最冷，按实体报告的 Kelvin 范围线性映射。只分配 CCT 通道时，控台在灯已开启时调整色温。
- 使用 HSL 时给 H、S、L 各填一个通道。同时分配 CCT 和 HSL 时，再指定一个 Color Mode 通道。它的值 `0–127` 选 CCT，`128–255` 选 HSL。只分配一种颜色模式时，Color Mode 留空。
- 同时分配 CCT、HSL 和 Dimmer 时，开关由 Dimmer 决定。HSL 的 L 为 `0` 时，按 50% 明度计算颜色，亮度仍取 Dimmer。
- 升级后，旧 Patch 里已分配的亮度、CCT 和 H/S/L 地址会保留。原 R/G/B 地址会释放。只剩一种颜色模式时会释放 Color Mode 地址。原先只有 R/G/B、没有 Dimmer 的 Patch 会跳过，可以为该灯重新添加 HSL Patch。
- 同一 Universe 的同一个地址可以分给多盏灯。例如把三盏灯的 Dimmer 都设为 CH 1，就能用同一个推杆一起调光。每盏灯的其他参数可以分配独立地址。同一盏灯的各个参数仍使用各自的地址。
- 选灯时会检查亮度、色温或彩色能力。同一个实体只能 Patch 一次。建议对一个灯组和它的成员只选择其中一层，避免两条命令发到同一盏灯。若改了实体 ID，编辑对应 Patch 重新选择。
- 接收设置可选填发送端 IPv4。留空时锁定第一个向已 patch Universe 发送数据的 IP，空闲 3 秒后可切换发送端。每个实体默认最多每秒 5 次普通更新，可设为 1–10。关灯优先，已经发出的灯具命令结束后才会向同一实体发送下一条。

## HSL 模式

H、S、L 的 DMX 值均为 `0–255`。H 对应一整圈色相，`0` 是红、`85` 是绿、`170` 是蓝、`255` 回到红。S 对应 `0–100%` 饱和度，L 对应 `0–100%` HSL 明度。

L 约 `127–128` 时适合测试饱和色，`255` 是白色。只用 HSL 模式或未分配 Dimmer 时，L 为 `0` 会关灯。有独立亮度通道时，亮度取该通道的值。只 patch H/S/L 时，插件把 HSL 转成 HA 的色相、饱和度和亮度。以表中的彩色灯组为例，发 `61=255 62=0 63=255 64=127` 可测试满亮红色。

## 现场操作

- **Art-Net Enable** 默认关闭。打开后应用最近收到的有效帧。关闭后停止跟随控台，灯保持当前状态。无新帧超过 3 秒时停止更新并保持灯光，建议让发送端连续发送或定期重发静态帧。
- **Blackout** 优先将当前 Patch 的灯全部关闭，并压住 Art-Net 输出。解除后，若接管已开启且有新鲜帧，就重新应用控台值。其他 HA 自动化也可以发出灯光命令。两个开关在 HA 重启后均默认为关闭。
- **Art-Net Signal** 表示最近 3 秒内收到了已 patch Universe 的有效 ArtDmx。它用于确认网络收包。每条 Patch 还需要帧包含该灯最高的已分配通道。
- 若信号关闭，先检查 Green 的局域网 IP、发送端 IP 筛选和 Universe 编号。若集成显示重试，检查 UDP 6454 是否已被另一个 Art-Net 集成占用。若信号打开但灯不动，检查接管、Blackout、对应通道和 HA 灯具可用性。

## 用电脑独立试灯

包内的脚本只需要 Python 3。在电脑终端进入解压目录，用 Green 的实际 IP 替换下面示例的 `192.168.1.50`。脚本会发出一秒完整帧，**未列出的通道全部为 0**，所以只在测试 Universe 使用，或同时填写其他灯的通道。

```bash
python3 tools/send_artdmx.py 192.168.1.50 0 11=128 32=0
python3 tools/send_artdmx.py 192.168.1.50 0 11=128 32=255
python3 tools/send_artdmx.py 192.168.1.50 0 11=0 32=255
```

依次检查半亮暖白、半亮冷白和关灯。Art-Net 信号在脚本停止后约三秒熄灭。使用 Chataigne 时，可以再跑一次慢渐亮和色温扫动，确认现场灯具的响应和同步。
