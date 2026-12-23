# C 线采集与仿真原语

## 现场先核对三路附加输入

基于 README 的 ROS 2、相机、SIDE、ITEM 配置。现场工程师需要提供以下额外输入。所有话题使用同一时钟、有效来源时间戳、连续发布，不能复用旧时间戳。原臂手和相机录制仍保留。

| 环境变量 | 约定 |
|---|---|
| PALM_TOPIC | geometry_msgs/PoseStamped，已标定的所选侧掌系在世界系的位姿 |
| OBJECT_TOPIC | geometry_msgs/PoseStamped，同一瓶子中心坐标系在世界系的位姿，跟踪失效停止发布 |
| COMMAND_TOPIC | sensor_msgs/JointState，所选手的 20 个绝对目标角，关节名与反馈一致，单位 rad |
| WORLD_FRAME | 两个 PoseStamped 的共同 header.frame_id，米，四元数 xyzw |
| CALIBRATION_ID | 标定版本，覆盖基座、相机、法兰至掌心及瓶轴约定 |

```bash
# 先在现场环境设置上表变量。未设置时 shell 会在启动前退出。
TEACH_C=1 bash site.sh check
TEACH_C=1 bash site.sh guided
```

若只有手部角度或 RGB 视频，普通 guided 可以继续收集，但无法导出相对位姿。启用 TEACH_C 后在启动和每次人工确认前后检查各流的接收新鲜度。动作期间仍可能丢帧，导出时再次核对时间。该版本依赖外部位姿源，没有自动从 RGB 恢复三维位姿。圆柱瓶的航向需有固定定义，否则不能可靠迁移。

`poses.jsonl` 按 kind 记录 palm、object、command。手臂与手指分别在 joints.arm.jsonl 和 joints.jsonl。按 start 中 start_monotonic_ns 与 received_ns 将本次视频和状态对齐，使用媒体帧表、照片和原始关节记录确定六个标志。以下示例行号从零开始，指 **joints.jsonl 行号**，依次为预抓、初触、闭合结束、抬起停持、开始释放、释放完成。人工判读成功与滑落状态，未知保留 unknown。示例为虚构的失败记录。

```bash
python pose_skill.py "$TRIAL" --rows 10 30 48 65 90 110 --outcome failure --slip unknown
```

导出到原目录 skill.json，不覆盖。每行以手反馈为基准，最近邻匹配臂、掌、物、指令，所有来源最大时间差默认 30 ms。缺失、坐标系不同或时间不合法时拒绝导出。输出含手臂 7 维状态、手指 20 维状态和命令、相对时间、世界位姿及 `T_object_palm = inv(T_world_object) @ T_world_palm`。close_range 和 release_range 是 samples 内含首尾的索引，前者从初触开始，预抓至初触也保存在 samples。接近方向在物体系表示。

```python
from pose_skill import retarget
# new_pose 为 [x,y,z,qx,qy,qz,qw]，必须与示教使用相同世界系和瓶轴约定
world_poses = retarget(skill, new_pose, side, item, calibration)
```

只接受同侧、同类、同标定且人工确认成功无滑落的记录。返回的是新世界系候选掌位姿，hold_pose 也相对输入的物体位姿，不负责生成抬升路径。未做安全规划或硬件下发。原 teach.py 仍适配旧示教。

## 仿真执行

安装 OSMesa（Debian/Ubuntu 的 `libosmesa6`）后，从仓库根目录运行 `bash deploy.sh --dex`。部署脚本会将仿真依赖安装到同一个 `.venv`，复用固定版本 [DexJoCo-X](https://github.com/dexjoco-x/DexJoCo-X-public/tree/39f7c25018f674232ffcf385a61b89a116fde02d) 代码和资产，并在 CPU 上执行原语自检。默认检出到 `local/dexjoco-x`。也可用 `DEXJOCO_X_ROOT` 指定已有的同版 checkout。资产遵循上游许可。无需下载演示数据集或模型权重。所有输出目录须为新目录。

```bash
export MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa CUDA_VISIBLE_DEVICES= OPENBLAS_NUM_THREADS=1
.venv/bin/python agent.py dex --out runs/probe
.venv/bin/python test_dex_gateway.py --out runs/loopback
# 只有以下命令调用实际配置模型，先确认预算与数据权限
.venv/bin/python agent.py dex-model --out runs/model-probe
```

试验场为上游 bimanual_photograph 开发场景，固定种子 124778，仅借用双臂与灵巧手。不是瓶子分类评测。原语直接使用 Executor 和原生 shape_targets，未映射到现场硬件。参考 [dex.cells](dex.cells) 和[工具描述](sim_prompt/agent.md)。试验可重复调整动作，最多 32 次工具调用，默认右手。state 返回实测值，preview 和 reach 检查直线段运动学，hand 在预检后移动。arc 直接调用上游圆弧实现。没有全路径碰撞检查，不能当作真机规划器。

```python
s = robot.state("right")
xyz = list(s["grasp"])
xyz[2] += 0.012
if robot.preview("right", xyz)["kinematics_ok"]:
    print(robot.hand("right", xyz=xyz, point="grasp"))
    print(robot.fingers("right", shape="wrap", amount=0.25))
```

仿真 success 仅代表 hand 推进且未报告 blocked、fingers 推进且无中止。逐调用的 intent/result 保留指令、实测、控制步与耗时。仿真模式没有现场录像，也不验收抓持。现场模式保持原人工流程，拒绝参数化运动调用。
