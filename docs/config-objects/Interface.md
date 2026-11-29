# Interface

## 用途

`Interface` 由 `network.interfaces` 插件使用，用来管理网关上的 Linux interface。

这是多例配置。每个 `Interface` 对象对应一个 interface name，名称来自
`metadata.name`。

当前支持这些 `spec.type`：

- `eth`
- `ethernet`（等价于 `eth`）
- `bridge`
- `vlan`
- `loopback`
- `external`
- `docker`
- `gre`
- `pppoe`
- `wireguard`
- `openvpn`
- `tailscale`

大多数类型会生成 ifupdown 配置：

```text
/etc/network/interfaces.d/<NNN>-dros-<name>.cfg
```

`NNN` 由 `network.interfaces` 根据 Interface 之间的依赖关系生成，步长为 10。当前会排序的依赖包括：
`vlan.parent`、由 DROS 管理的 `bridge.ports`、以及由 DROS 管理的 `pppoe.device`。
DROS 会在更新时迁移旧的 `/etc/network/interfaces.d/dros-<name>.cfg` 文件，以及旧序号的
`*-dros-<name>.cfg` 文件，避免 ifupdown 同时读到重复配置。

`pppoe` 还会生成 `/etc/ppp/peers/<name>`。`wireguard` 还会生成
`/etc/wireguard/<name>.conf`，配置 `wgsdClient` 时还会生成
`/etc/cron.d/dros-wgsd-client-<name>`。`openvpn` 还会生成
`/etc/dros/openvpn/<name>.ovpn`，以及必要时生成 `/etc/dros/openvpn/<name>.up`。
`gre` 和 `wireguard` 可以引用 `XfrmTransport`，DROS 会在对应 ifupdown fragment 中插入
`gw start xfrm/<name>` / `gw stop xfrm/<name>` hook。

`docker` 不生成 ifupdown 配置。它由 Docker 管理生命周期，DROS 只负责创建自定义 Docker
bridge network，并在运行时应用 `devGroup` 和 `extraAddresses`。

`external` 也不生成 ifupdown 配置，只对已经存在的 interface 应用运行时 `devGroup`
和 `extraAddresses`。

`tailscale` 不生成 ifupdown 配置。它通过每个 Interface 独立的
`dros-tailscaled-<name>.service` 创建 TUN interface，并把 `tailscale up` 的运行参数同步到
当前节点。每个实例都有独立 socket：`{paths.run}/tailscale/<name>.sock`，可以用
`gw ts <name> <tailscale cmd>` 调用，例如 `gw ts tailscale0 status`。DROS 只把业务路由、
防火墙、devgroup 等系统策略接到这个 interface 上。首次入网的 auth key 不建议写入这个
ConfigObject，注册动作应使用一次性 CLI 流程完成，长期身份由对应实例的 `tailscaled.state`
保存。
`acceptRoutes: false` 禁用的是接受其它节点宣告的 subnet routes；Tailscale 仍会按自身机制
维护 tailnet 基础连通相关状态，生产网关应结合 `RouteTable` / `RouteRuleSet` 和实机
`ip route` 结果确认最终路由面。

所有 Interface 都可以引用 `DevGroup`。如果引用了未定义的 DevGroup，`gw update` 会报错，
并且不会写入任何被选中的对象。

## 内置配置

DROS 当前没有内置 `Interface` YAML。

没有 Interface 配置时，`gw update ifaces` 不会写任何 interface 文件。

## 常见配置

### Ethernet DHCP

```yaml
apiVersion: dros/v1alpha1
kind: Interface
metadata:
  name: eth0
spec:
  type: eth
  dhcp: true
  devGroup: wan
```

### Bridge

```yaml
apiVersion: dros/v1alpha1
kind: Interface
metadata:
  name: br0
spec:
  type: bridge
  address: 10.0.0.1/24
  ports:
    - eth1
    - eth2
  vlanAware: true
  devGroup: lan
```

### VLAN

```yaml
apiVersion: dros/v1alpha1
kind: Interface
metadata:
  name: br0.10
spec:
  type: vlan
  parent: br0
  id: 10
  address: 10.10.0.1/24
  devGroup: lan
```

### Loopback

```yaml
apiVersion: dros/v1alpha1
kind: Interface
metadata:
  name: lo
spec:
  type: loopback
  extraAddresses:
    - 10.255.0.1/32
    - fd00::1/128
```

### Docker Bridge

```yaml
apiVersion: dros/v1alpha1
kind: Interface
metadata:
  name: br-app
spec:
  type: docker
  subnet: 172.30.0.0/24
  devGroup: container
```

`metadata.name: docker0` 表示 Docker 默认 bridge。DROS 不会对它执行
`docker network create`，只会尝试设置运行时属性。

### GRE

```yaml
apiVersion: dros/v1alpha1
kind: Interface
metadata:
  name: gre-office
spec:
  type: gre
  localVip: 10.91.0.1
  remoteVip: 10.91.0.2
  localPublicIp: 203.0.113.10
  remotePublicIp: 203.0.113.20
  ttl: 255
  devGroup: wan
```

### PPPoE

```yaml
apiVersion: dros/v1alpha1
kind: Interface
metadata:
  name: pppoe-wan
spec:
  type: pppoe
  device: eth0.35
  user: account@example
  password: pppoe-password
  usePeerDNS: false
  devGroup: wan
```

### WireGuard

```yaml
apiVersion: dros/v1alpha1
kind: Interface
metadata:
  name: wg0
spec:
  type: wireguard
  address: 10.20.0.1/24
  privateKey: example-private-key
  listenPort: 51820
  peers:
    - publicKey: example-peer-public-key
      allowedIPs:
        - 10.20.0.2/32
      endpoint: peer.example.net:51820
      persistentKeepalive: 25
  devGroup: vpn
```

### WireGuard 与 udp2raw

服务端可以同时接收原生 WireGuard UDP 和 FakeTCP。以下示例仅展示相关字段。

```yaml
# 服务端
spec:
  type: wireguard
  listenPort: 51820
  udp2rawServer:
    listenPort: 4096
    key: "<共享密钥>"
---
# 客户端
spec:
  type: wireguard
  peers:
    - publicKey: "<hub-public-key>"
      endpoint: hub.example.net:51820
      udp2rawClient:
        serverPort: 4096
        key: "<共享密钥>"
    - publicKey: "<office-public-key>"
      endpoint: office.example.net:51820
```

### OpenVPN

```yaml
apiVersion: dros/v1alpha1
kind: Interface
metadata:
  name: ovpn-lab
spec:
  type: openvpn
  configFile: /opt/gateway/ovpn/lab/client.conf
  extraConfigLines:
    - route-noexec
  crlFile: /opt/gateway/ovpn/lab/pki/crl.pem
  listen:
    proto: udp
    port: 1194
    from:
      devGroups:
        - wan
  devGroup: vpn
```

也可以直接写 inline 配置：

```yaml
apiVersion: dros/v1alpha1
kind: Interface
metadata:
  name: ovpn-inline
spec:
  type: openvpn
  config: |
    client
    dev-type tun
    proto udp
    remote vpn.example.net 1194
  up: echo openvpn-up
  devGroup: vpn
```

### Tailscale

```yaml
apiVersion: dros/v1alpha1
kind: Interface
metadata:
  name: tailscale0
spec:
  type: tailscale
  loginServer: https://hs.example.net:8443
  hostname: homelab-gw
  acceptRoutes: false
  acceptDns: false
  netfilterMode: "off"
  advertiseRoutes:
    - 10.6.0.0/16
    - fd02::/48
  advertiseTags:
    - tag:gateway
  snatSubnetRoutes: false
  devGroup: vpn
```

## 字段

### `spec.mtu`

适用于所有接口类型。原生 Linux 设备在创建后应用该值，PPPoE 通过 pppd 的
`mtu` 选项应用。省略时使用接口默认值。WireGuard 启用了任一 udp2raw server 或
client 时，省略该字段会使用 `1280`。显式设置会覆盖该默认值。MTU 作用于整个接口，
同一接口上的 UDP 直连 peer 也会使用此值作为本机发包的 MTU。

### `apiVersion`

当前建议写 `dros/v1alpha1`。

如果写了该字段，当前必须为 `dros/v1alpha1`。省略时仍按当前版本处理。

默认值：无。示例中建议显式写出。

### `kind`

必须为 `Interface`。

默认值：无。必须显式写出。

### `metadata.name`

Interface 名称，也是最终 Linux interface name。

例如 `metadata.name: br0` 可能会生成 `/etc/network/interfaces.d/010-dros-br0.cfg`。

默认值：如果省略，loader 视为 `default`。实际使用中不建议省略。

### `metadata.disabled`

是否禁用该对象。

设置为 `true` 后，这个对象会被忽略，效果等同于文件不存在。当前 `gw update` 不会因为
disabled 自动删除已经写入系统的旧文件。支持的接口类型应先保持源对象存在，执行
`gw delete iface/<name>` 预览，再用 `--apply` 卸载，成功后才删除或禁用源对象。
支持范围和共享资源边界见 [资源卸载](../delete.md)。

默认值：`false`。

### `spec.type`

Interface 类型。

可选值：`eth`、`ethernet`、`bridge`、`vlan`、`loopback`、`external`、`docker`、`gre`、`pppoe`、`wireguard`、`openvpn`、`tailscale`。

默认值：无。必须显式写出。

### `spec.dhcp`

是否使用 DHCP。`eth`、`bridge`、`vlan`、`wireguard` 等使用普通地址族渲染的类型支持该字段。

为 `true` 时渲染：

```text
iface <name> inet dhcp
```

为 `false` 且配置了 `address` 时渲染 `inet static`。为 `false` 且没有配置 `address` 时渲染
`inet manual`。

默认值：`false`。

### `spec.address`

主地址，直接映射到 ifupdown 的 `address` 字段。

示例：

```yaml
address: 10.0.0.1/24
```

默认值：无。

### `spec.addresses`

地址列表，兼容 gwtool 写法。第一个地址作为主地址写入 ifupdown `address` 字段，
后续地址与 `extraAddresses` 一样通过 `ip addr add` 添加。

默认值：`[]`。

### `spec.gateway`

默认网关，直接映射到 ifupdown 的 `gateway` 字段。

示例：

```yaml
gateway: 10.0.0.254
```

默认值：无。

### `spec.extraAddresses` / `spec.extra_addresses`

额外地址列表。两个字段名都支持。

对于 ifupdown 类型，每个地址会渲染为：

```text
up ip addr add <address> dev $IFACE
down ip addr del <address> dev $IFACE || true
```

对于 `docker` 和 PPP hook 运行时处理，DROS 使用 `ip addr replace <address> dev <name>`。

支持 IPv4 和 IPv6 地址。

默认值：`[]`。

### `spec.devGroup` / `spec.devgroup`

引用的 DevGroup 名称。两个字段名都支持。

如果设置了该字段，配置目录中必须存在同名 `DevGroup`，否则本轮 `gw update` 会在应用前失败。

默认值：无。

### `spec.ports`

仅 `type: bridge` 使用。bridge 的成员接口列表。

为空时渲染 `bridge_ports none`。

默认值：`[]`。

### `spec.vlanAware` / `spec.vlan_aware`

仅 `type: bridge` 使用。两个字段名都支持。

为 `true` 时渲染：

```text
bridge_vlan_aware yes
```

默认值：`false`。

### `spec.stp`

仅 `type: bridge` 使用。渲染为 `bridge_stp on/off`。

默认值：`false`。

### `spec.forwardDelay`

仅 `type: bridge` 使用。渲染为 `bridge_fd <value>`。

默认值：`0`。

### `spec.parent`

仅 `type: vlan` 使用。VLAN parent interface。

默认值：无。`type: vlan` 时必须显式写出。

该 parent 必须有对应的 `Interface` ConfigObject。DROS 在写入任何被更新的 Interface 文件之前会先检查这个依赖。

### `spec.id`

仅 `type: vlan` 使用。VLAN ID。

取值范围：`1` 到 `4094`。

默认值：无。`type: vlan` 时必须显式写出。

### `spec.subnet`

仅 `type: docker` 使用。Docker bridge network 的 IPv4/IPv6 CIDR。

`metadata.name` 不是 `docker0` 时，如果 Docker network 不存在，DROS 会执行：

```text
docker network create --driver bridge --subnet <subnet> --opt com.docker.network.bridge.name=<name> <name>
```

如果 network 已存在但 subnet 或 bridge name 不一致，DROS 会删除并重建该 Docker network。

默认值：无。不设置时仍会创建 Docker bridge network，但不指定 `--subnet`。

### `spec.localVip`

仅 `type: gre` 使用。GRE tunnel 的本端内层地址。

不带前缀时自动按 `/32` 渲染。

默认值：无。`gre` 至少需要 `address` 或 `localVip` 之一。

### `spec.remoteVip`

仅 `type: gre` 使用。GRE tunnel 的对端内层地址，渲染为 ifupdown `pointopoint`。

默认值：无。

### `spec.localPublicIp`

仅 `type: gre` 使用。GRE outer source address。

默认值：无。`type: gre` 时必须显式写出。

### `spec.remotePublicIp`

仅 `type: gre` 使用。GRE outer destination address。

默认值：无。`type: gre` 时必须显式写出。

### `spec.xfrmTransport`

仅 `type: gre` 和 `type: wireguard` 使用。引用 `activation: manual` 的 `XfrmTransport`
对象。DROS 会在 ifupdown fragment 中渲染 `gw hook xfrm-start <name> --verbose 0`
和对应的 `gw hook xfrm-stop <name>`。hook 只入队给 `drosd`，不会在 ifupdown
进程中同步执行 XFRM apply，也不会争抢手动 `gw update` 使用的 apply lock。
`activation: system` 的 XfrmTransport 不能被 Interface 引用。

默认值：无。

### `spec.ttl`

仅 `type: gre` 使用。GRE tunnel TTL。

取值范围：`1` 到 `255`。

默认值：`255`。

### `spec.device`

仅 `type: pppoe` 使用。底层以太网或 VLAN interface，例如 `eth0`、`eth0.35`。

默认值：无。`type: pppoe` 时必须显式写出。

### `spec.user`

仅 `type: pppoe` 使用。PPPoE 账号。

默认值：无。`type: pppoe` 时必须显式写出。

### `spec.password`

仅 `type: pppoe` 使用。PPPoE 密码，会写入 `/etc/ppp/peers/<name>`，文件权限为 `0600`。

默认值：无。`type: pppoe` 时必须显式写出。

### PPPoE 选项

以下字段仅 `type: pppoe` 使用：

- `hidePassword`，默认 `true`，写入 `hide-password`
- `noauth`，默认 `true`，写入 `noauth`
- `maxfail`，默认 `0`
- `persist`，默认 `true`，写入 `persist`
- `debug`，默认 `true`，写入 `debug`
- `holdoff`，默认 `5`
- `manageDevice`，默认 `true`，ifup 前检查并拉起 `device`
- `noipdefault`，默认 `true`，写入 `noipdefault`
- `defaultroute`，默认 `true`，写入 `defaultroute`
- `defaultroute6`，默认 `true`，写入 `defaultroute6`
- `nodefaultroute`，默认 `true`，为 `true` 时优先写入 `nodefaultroute`
- `nodefaultroute6`，默认 `true`，为 `true` 时优先写入 `nodefaultroute6`
- `noreplacedefaultroute`，默认 `true`，写入 `noreplacedefaultroute`
- `replacedefaultroute`，默认 `false`，写入 `replacedefaultroute`
- `noproxyarp`，默认 `true`，写入 `noproxyarp`
- `ipv6`，默认 `true`，写入 `+ipv6`
- `ipv6cpUseIpaddr`，默认 `true`，写入 `ipv6cp-use-ipaddr`
- `usePeerDNS`，默认 `false`，为 `true` 时写入 `usepeerdns`

### `spec.privateKey`

仅 `type: wireguard` 使用。WireGuard 私钥，写入 `/etc/wireguard/<name>.conf`。

默认值：无。当前 `wireguard` 需要 `privateKey` 或 `privateKeyFile` 之一；实际渲染优先使用
`privateKey`。

### `spec.privateKeyFile`

仅 `type: wireguard` 使用。从目标机器上的文件读取私钥。

设置后，ifupdown fragment 会在 `wg setconf` 前执行：

```text
wg set $IFACE private-key <privateKeyFile>
```

如果同时设置了 `privateKey` 和 `privateKeyFile`，当前渲染优先使用 `privateKey`。

默认值：无。

### `spec.listenPort`

仅 `type: wireguard` 使用。WireGuard UDP 监听端口，写入 `ListenPort`。
`network.interfaces` 会同时写入 `/etc/dros/nftables.d/30-interface-<name>.nft`，
生成 nftables `input_pre` 放行规则。

取值范围：`1` 到 `65535`。

默认值：无。

### `spec.peers`

仅 `type: wireguard` 使用。WireGuard peer 列表。

每个 peer 支持：

- `publicKey`：必填，peer 公钥
- `allowedIPs`：可选，CIDR 或 IP list 引用列表，写入 `AllowedIPs`
- `endpoint`：可选，写入 `Endpoint`
- `persistentKeepalive`：可选，写入 `PersistentKeepalive`
- `udp2rawClient`：可选，启用后将此 peer 的运行 `Endpoint` 指向本机代理

默认值：`[]`。

`allowedIPs` 可以引用 IP list，例如 `china@v4`、`china@v6`、`china@all`。
加载优先级与 route 使用 IP list 时一致：`configs/ip-lists`、`run/ip-lists`、
源码内置 `ip-lists`。

接口配置片段未变时，DROS 会执行 `wg addconf` 热更新，并删除源配置中已移除的
运行 peer、核验保留的 peer；即使生成文件没有变化，也会核对运行状态。
完整 mesh 清单可以包含接口自身公钥，该条目由 WireGuard 忽略，DROS 使用应用后的
接口公钥将其排除出运行 peer 核验。接口配置片段或其他需要重启的辅助文件变化时
仍然走 ifdown/ifup。失败信息会标明接口和步骤，避免显示可能含私钥的原始命令输出。

### `spec.udp2rawServer` 与 `spec.peers[].udp2rawClient`

仅 `type: wireguard` 使用。省略块即关闭，写了块且省略 `enabled` 即启用。
`enabled: false` 可以保留其余配置。下次更新会停止相应服务并清理相关文件和规则。

- Server 启用时需要显式设置 WireGuard `spec.listenPort`，以及块内的
  `listenPort` 和 `key`。`listenAddress` 默认 `0.0.0.0`。DROS 生成
  FakeTCP 入口所需的 nftables 规则，并将解封后的 UDP 交给本机 WireGuard 监听端口。
- Client 启用时需要 `serverPort`、`key` 和 peer 的 `endpoint`。
  udp2raw 使用 `endpoint` 的主机名或 IPv4 地址加 `serverPort`。
  DROS 为每个 client 分配一个本机 UDP 端口。同一接口启用 client 时，
  `wgsdClient` 需要关闭，避免它改写运行 endpoint。
- `key` 是两端一致的一行共享密钥，例如用 `openssl rand -hex 32` 生成。
  DROS 写入仅 root 可读的本机配置，源 YAML 也含此密钥。
- 外层使用 IPv4 FakeTCP。远端公网地址的路由由现有系统路由配置决定。

每个接口最多运行一个 udp2raw server，每个启用的 peer 运行一个 client。WireGuard
接口的 up/down hooks 启停这些 systemd 实例。结束最后一个实例后，未显式配置
`spec.mtu` 的 WireGuard 接口恢复默认 MTU。

### `spec.wgsdClient`

仅 `type: wireguard` 使用。配置后会尝试生成
`/etc/cron.d/dros-wgsd-client-<name>`。DROS 不会在 `gw bootstrap` 中自动安装
`wgsd-client`；需要先运行 `gw install wgsd-client` 将二进制安装到
`/usr/local/bin/wgsd-client`。如果配置了 `wgsdClient` 但二进制不存在，`gw update`
只输出 warning 并跳过 cron，WireGuard interface 本身仍会正常生成和应用。

字段：

- `enabled`：默认 `true`。为 `false` 时保留 cron 文件但注释实际任务。
- `dns`：必填，传给 `wgsd-client -dns`
- `zone`：必填，传给 `wgsd-client -zone`
- `schedule`：默认 `* * * * *`，标准 5 字段 cron schedule

### `spec.config`

仅 `type: openvpn` 使用。Inline OpenVPN 配置内容，会原样写入：

```text
/etc/dros/openvpn/<name>.ovpn
```

`config` 和 `configFile` 必须二选一，不能同时设置。

默认值：无。

### `spec.configFile`

仅 `type: openvpn` 使用。从外部文件读取 OpenVPN 配置，再写入
`/etc/dros/openvpn/<name>.ovpn`。

如果是绝对路径，DROS 按目标系统路径读取；如果是相对路径，则相对于当前 ConfigObject
YAML 文件所在目录读取。

如果外部 `configFile` 比 `/etc/dros/openvpn/<name>.ovpn` 更新，即使内容相同，
`gw update iface/<name>` 也会重新写入并 reload 该接口。

`config` 和 `configFile` 必须二选一，不能同时设置。

默认值：无。

### `spec.extraConfigLines`

仅 `type: openvpn` 使用。追加到最终生成的
`/etc/dros/openvpn/<name>.ovpn` 末尾，每个列表项对应一行 OpenVPN 配置。

这个字段主要用于 `configFile` 场景：外部 `.ovpn` 文件可以保持原样，DROS 在托管副本中
追加本机需要的指令，例如：

```yaml
extraConfigLines:
  - route-noexec
  - pull-filter ignore redirect-gateway
```

同样也适用于 inline `config`。每一项必须是单行字符串。

默认值：`[]`。

### `spec.crlFile`

仅 `type: openvpn` 使用。可选 CRL 文件路径。

设置后 ifupdown fragment 会把该路径传给 `/usr/lib/dros/openvpn-iface`，helper 在启动
OpenVPN 前检查该文件可读，并追加 `--crl-verify <crlFile>`。

默认值：无。

### `spec.up`

仅 `type: openvpn` 使用。可选单行 shell 命令。

DROS 总会生成 `/etc/dros/openvpn/<name>.up`，并作为 OpenVPN 的 `--up` 脚本使用。
该脚本会在 OpenVPN 设备出现后先设置 `devGroup`，然后执行 `up` 命令，最后入队
`route-refresh` 事件，让 daemon 在隧道 ready 后刷新路由。

默认值：无。

### `spec.listen`

仅 `type: openvpn` 使用。描述 OpenVPN 的监听端口，供 `network.interfaces`
生成 `/etc/dros/nftables.d/30-interface-<name>.nft` 中的 nftables `input_pre`
放行规则；不会自动改写 OpenVPN 配置本身。

可以写成单个对象，也可以写成对象列表：

```yaml
listen:
  proto: udp
  port: 1194
  from:
    ifaces:
      - eth0
    devGroups:
      - wan
```

字段：

- `proto`：`tcp` 或 `udp`
- `port`：监听端口，取值范围 `1` 到 `65535`
- `from.ifaces`：可选，限制入接口名称
- `from.devGroups`：可选，限制入接口 group，引用 `DevGroup`

如果 `from` 为空，规则会允许所有来源 interface。

如果 `Firewall` 尚未应用，bootstrap 默认的 `/etc/nftables.conf` 不会 include
`/etc/dros/nftables.d`，因此写入该 snippet 是安全的，也不会触发 nft reload。
检测到 `/etc/dros/nftables.d/10-firewall.nft` 和 `/etc/nftables.conf` 已存在时，
更新 listen snippet 后会重新加载 nftables。

默认值：无。

### OpenVPN 运行方式

`openvpn` interface 由 ifupdown 调 `/usr/lib/dros/openvpn-iface` 管理：

```text
pre-up /usr/lib/dros/openvpn-iface start <name> /etc/dros/openvpn/<name>.ovpn <pid> <up-script> <crl-file> <log-file>
post-down /usr/lib/dros/openvpn-iface stop <name> <pid>
```

helper 会向 OpenVPN 追加 `--dev <name>`，因此最终设备名以 `metadata.name` 为准。
生成的 `.ovpn` 文件会包含 `status {paths.run}/openvpn.<name>.status 10` 和
`status-version 3`，Web 监控页通过这个运行态文件读取当前连接的 client 列表。

PID 文件默认使用当前 settings 中的 `paths.run`，日志文件默认使用 `paths.logs`。

### `spec.loginServer`

仅 `type: tailscale` 使用。传给 `tailscale up --login-server`。

使用 Headscale 时写 Headscale 对外 URL，例如 `https://hs.example.net:8443`。省略时使用
Tailscale 官方控制面。

默认值：无。

### `spec.hostname`

仅 `type: tailscale` 使用。传给 `tailscale up --hostname`。

默认值：无，使用系统 hostname。

### `spec.acceptRoutes`

仅 `type: tailscale` 使用。传给 `tailscale up --accept-routes`。

默认值：`false`。DROS 的推荐模式是 Tailscale 只维护 overlay 基础连通，业务网段路由由
`RouteTable` / `RouteRuleSet` 管理。

### `spec.acceptDns`

仅 `type: tailscale` 使用。传给 `tailscale up --accept-dns`。

默认值：`false`。

### `spec.netfilterMode`

仅 `type: tailscale` 使用。传给 `tailscale up --netfilter-mode`。

可选值：`off`、`nodivert`、`on`。默认值：`off`。

YAML 会把未加引号的 `off` 解析成布尔值，DROS 会把 `false` 兼容为 `off`。文档示例中仍建议写
`"off"`。

### `spec.advertiseRoutes`

仅 `type: tailscale` 使用。传给 `tailscale up --advertise-routes`。

默认值：`[]`。

### `spec.advertiseTags`

仅 `type: tailscale` 使用。传给 `tailscale up --advertise-tags`。

每个值必须以 `tag:` 开头。默认值：`[]`。

### `spec.snatSubnetRoutes`

仅 `type: tailscale` 使用。设置后传给 `tailscale up --snat-subnet-routes`。

默认值：无。省略时使用 Tailscale 默认行为。

### `spec.statefulFiltering`

仅 `type: tailscale` 使用。设置后传给 `tailscale up --stateful-filtering`。

默认值：无。

### `spec.ssh` / `spec.shieldsUp` / `spec.operator`

仅 `type: tailscale` 使用，分别传给 `tailscale up --ssh`、`--shields-up`、`--operator`。

默认值：`ssh=false`、`shieldsUp=false`、`operator` 无。

### `spec.stateDir`

仅 `type: tailscale` 使用。传给该实例的 `tailscaled --statedir`。

默认值：`/var/lib/tailscale/<metadata.name>`。

### `spec.upTimeout`

仅 `type: tailscale` 使用。传给 `tailscale up --timeout`，避免 `gw update` 在未注册节点上无限等待。

默认值：`10s`。

### `spec.port`

仅 `type: tailscale` 使用。传给 `tailscaled --port`。

取值范围：`0` 到 `65535`，`0` 表示自动选择。默认值：无。

### `spec.noLogsNoSupport`

仅 `type: tailscale` 使用。为 `true` 时传给 `tailscaled --no-logs-no-support`。

默认值：`false`。

### `spec.extraDaemonArgs` / `spec.extraUpArgs`

仅 `type: tailscale` 使用。分别追加到该实例 systemd unit 的 `tailscaled` 命令和
带有对应 `--socket` 的 `tailscale up` 命令末尾。

默认值：`[]`。
