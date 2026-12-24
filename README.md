# Open-PiRobot

**How does a robot know it has come back to the same doorway?**

I built Open-PiRobot to explore that question on a real, two-wheeled robot.
The encoders tell me how far the wheels turned. The gyroscope tells me how
the chassis rotated. By the time the robot makes a lap of the room, those
measurements can disagree with where the doorway actually is. That's where
the laser or depth camera comes in.

I put an STM32 in charge of the mobile base and built the ROS 2 Jazzy stack
around a Raspberry Pi 5. You can follow a joystick command all the way to
the wheels, watch the position estimate change, then see how the map corrects
it. Each part runs in its own container, so you can swap a sensor or try a
different mapping algorithm and keep the rest of the experiment the same.

**Start with what you have.** On a laptop, build the robot model. On the Pi,
connect the base and a LiDAR to make your first map. The CAD files, sensor
mounts and filter equations are here when you want to make the robot your own.

[Quick start](#quick-start) · [Motion model](#how-two-wheels-become-a-unicycle) · [Module guides](docs/modules.md) · [Project map](#where-to-find-things) · [Command reference](docs/README.md)

```mermaid
flowchart LR
    Input[Joystick or Nav2] -->|Velocity command| MCU[STM32 driver]
    MCU -->|Accepted command| EKF[Sensor fusion]
    MCU -->|Encoders and IMU| EKF
    EKF -->|Local motion| SLAM[Mapping]
    Laser[LiDAR] -->|2D scans| SLAM
    Camera[RealSense] -->|RGB and depth| SLAM
    SLAM --> Map[Map and robot pose]
```

Choose **one mapping backend**. SLAM Toolbox uses the LiDAR. RTAB-Map uses
the RealSense camera. Both share the same local motion estimate.

## Quick start

### 1. Download the project

Use 64-bit Linux with Git, Python 3.10+, PyYAML, Docker Engine and Compose v2.
ROS runs inside Docker. The submodules use SSH, so your GitHub key needs access
to their repositories. On Debian or Ubuntu with Docker already installed, run

```bash
sudo apt install git python3 python3-yaml usbutils
docker info
docker compose version
git clone --recurse-submodules git@github.com:EmDonato/Open-PiRobot.git
cd Open-PiRobot
./Open-PiRobot.sh validate-config
./Open-PiRobot.sh list
```

If you cloned without submodules, run `git submodule update --init --recursive`
inside the checkout. The parent repository pins the versions that go together.

### 2. Try a build without hardware

Build the image containing the robot description and launch files. This
step starts no services.

```bash
# Raspberry Pi 5
./Open-PiRobot.sh build robot

# On an x86-64 Linux PC, use this instead
ROBOT_PLATFORM=linux/amd64 ./Open-PiRobot.sh build robot
```

### 3. Build your first 2D map

Connect the STM32 (`/dev/ttyACM*`) and the RPLIDAR C1 (`/dev/ttyUSB0`).
Check device permissions and read the output of `check` for skipped components
before starting. This example starts mapping without a joystick or navigation controller.

```bash
./Open-PiRobot.sh check stm32 lidar fusion robot slam --slam_toolbox
./Open-PiRobot.sh create stm32 lidar fusion robot slam --slam_toolbox
./Open-PiRobot.sh status stm32 lidar fusion robot slam
```

**Using an LD06?** Append `--ld06` to the check and create commands.
Selecting `lidar` and `robot` together keeps the driver and sensor mounting
transform in sync. The default is `--rplidarc1`.

### 4. Check the data and stop

Open a ROS shell inside the running robot container.

```bash
docker exec -it open-pi-robot bash
source /opt/ros/jazzy/setup.bash
ros2 topic echo /scan --once --field scan_time --qos-reliability best_effort
ros2 topic echo /odom --once --field pose.pose
ros2 topic echo /map --once --field info --qos-durability transient_local
exit
```

Look for a scan period in seconds, an odometry pose and a map with nonzero
width and height. If a check hangs, press Ctrl+C and inspect the relevant
driver logs. Back on the host, stop the example with

```bash
./Open-PiRobot.sh stop slam robot fusion lidar stm32
```

Use `start` with the same targets and selectors next time. Use `create` after
source changes to rebuild the affected images. See the [manager guide](docs/README.md)
for changing backends, device checks and logs.

## How two wheels become a unicycle

The robot has two driven wheels. The **unicycle model** describes their
combined motion with just two numbers, forward speed **v** and turning rate
**ω**. The robot can turn in place but cannot slide sideways on command.

| Left wheel | Right wheel | Motion |
| ---: | ---: | --- |
| 0.20 m/s | 0.20 m/s | Straight ahead at 0.20 m/s |
| 0.10 m/s | 0.30 m/s | Left arc at 0.20 m/s and 1 rad/s |
| −0.10 m/s | 0.10 m/s | Turn left in place at 1 rad/s |

With the wheels 0.20 m apart, their average speed gives **v**. The difference
(right minus left) divided by 0.20 m gives **ω**. The same turn rate can
produce a curve or a pivot, depending on forward speed.

Encoders measure wheel rotation, even when a wheel slips. The gyroscope
measures how fast the chassis turns, but its zero can drift. An extended
Kalman filter combines both with the command accepted by the STM32 driver.
It publishes local motion on `/odom`. SLAM aligns that local trajectory
with the map as the robot revisits familiar places.

[Follow a turn through the equations, filter and ROS topics →](docs/motion-and-fusion.md)

## Choose what to run

| Goal | Components and choices |
| --- | --- |
| See laser scans | `lidar robot` with `--rplidarc1` or `--ld06` |
| Estimate motion | `stm32 fusion robot` for odometry and robot transforms |
| Map with a laser | Add `lidar slam --slam_toolbox` as in the quick start |
| Map with RGB-D | Add `realsense slam --slam_rtab` with a RealSense D435i |
| Drive with a joystick | Select `teleoperation` explicitly with the STM32 stack |
| Navigate with manual override | Select `nav teleoperation` together with the laser mapping stack so the manager routes both through one velocity selector |

> [!WARNING]
> The default SLAM backend is RTAB-Map. Its shipped `reset_mapping` mode deletes
> `/data/rtabmap.db` on startup. To keep an existing map, set `mode` to
> `mapping` in `modules/Ros2_slam_module/config/slam.yaml` and recreate the service with `create` so the image includes that change.

## Monitor ROS 2 topic rates

Each Compose service preloads [ROS 2 Pulse](https://github.com/TanayK07/ros2_pulse)
and writes its own log under `/tmp/pulse` on the Pi. Before starting the
containers, prepare the directory and install the viewer with pipx:

```bash
mkdir -p -m 1777 /tmp/pulse
pipx install ros2-pulse-top
```

Recreate the directory if the host clears `/tmp` on reboot. Rebuild and
recreate existing containers to apply the new settings. While the robot
is running, view all services together with `pulse-top '/tmp/pulse/*.log'`.

## Where to find things

| If you want to… | Start here |
| --- | --- |
| Change hardware checks, defaults or variants | [Runtime registry](config/robot.yaml) · [Manager code](scripts/robot_manager/) |
| Inspect the chassis or a sensor mount | [Editable CAD and meshes](robot_asset/) · [Xacro files](src/robot_descriptor/descriptor/) |
| Trace a sensor reading | [Drivers](drivers/) · [Shared interfaces](interfaces/) |
| Tune estimation or mapping | [Sensor fusion](modules/Ros2_sensor_fusion) · [SLAM](modules/Ros2_slam_module) |
| Change motion control | [Nav2 profile](config/navigation.yaml) · [Joystick profile](config/teleoperation.yaml) · [Manual override](config/teleoperation_navigation.yaml) |
| Explore speech or computer vision | [Voice](modules/Ros2_tts_voice) · [Hailo CV](modules/Ros2_hailo_cv) (outside the manager) |

For the reasoning behind the design, see the [system architecture](docs/architecture.md),
[container boundaries](docs/ADR-001-containerized-modules.md) and
[choice of mapping backends](docs/ADR-002-selectable-slam-backends.md).
