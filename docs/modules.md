# Open-PiRobot module guide

[Quick start](../README.md#quick-start) · [Manager commands](README.md) · [Motion model](motion-and-fusion.md)

Start with the observation you need. The manager selects services by the
names below. Each link opens the module's documentation on its main branch.
For the exact version in your checkout, read the README in the corresponding
submodule directory.

| I want to… | Target and guide | First thing to inspect |
| --- | --- | --- |
| Read wheel and inertial measurements | [stm32](https://github.com/EmDonato/Ros2_stm32_driver#readme) | Compare the configured serial port with the actual ACM device |
| See the outline of a room | [lidar](https://github.com/EmDonato/Ros2_lidar_driver#readme) | Check the selected model and the frame of `/scan` |
| Associate colour with distance | [realsense](https://github.com/EmDonato/Ros2_realsense_driver#readme) | Compare colour and aligned depth headers |
| Estimate local motion | [fusion](https://github.com/EmDonato/Ros2_sensor_fusion#readme) | Compare `/odom` with the wheel-only estimate |
| Build a map | [slam](https://github.com/EmDonato/Ros2_slam_module#readme) | Select one backend and verify `map → odom` |
| Plan a route | [nav](https://github.com/EmDonato/Ros2_nav_module#readme) | Check the map, scan, odometry and transform chain |
| Drive manually | [teleoperation](https://github.com/EmDonato/Ros2_teleoperation#readme) | Check the joystick mapping and command destination |
| Speak a message | [voice](https://github.com/EmDonato/Ros2_tts_voice#readme) | Read the running node's input topic and ALSA device |
| Explore accelerator support | [Hailo CV](https://github.com/EmDonato/Ros2_hailo_cv#readme) | Experimental Humble workspace outside the manager |

The `robot` target lives in this repository. It installs the [robot model](../src/robot_descriptor/)
and [meshes](../robot_asset/meshes/). The STM32 and joystick builds share
[robot_interfaces](../interfaces/src/robot_interfaces/).

## Which configuration actually runs?

The [registry](../config/robot.yaml) chooses a profile for each service.
Read the profile in the parent project before changing a standalone default.

- **LiDAR** uses the same model selection for the driver and the robot
  description. The C1 has its own transform and uses the LD06 mesh as a
  visual approximation. Verify alignment with a known wall.
- **Navigation** mounts [navigation.yaml](../config/navigation.yaml).
  Nav2 produces an unstamped command for the selector. The selector sends
  a stamped command to the STM32 driver. The standalone Nav2 profile
  publishes stamped commands directly.
- **Joystick** uses [direct control](../config/teleoperation.yaml) when
  selected alone. With Nav2 it uses the [manual override profile](../config/teleoperation_navigation.yaml).
  When adding it to a running Nav2 stack, explicitly choose
  `--variant teleoperation=navigation`.
- **Mapping** mounts the Toolbox YAML. RTAB-Map's YAML is copied into the
  image. Its shipped `reset_mapping` mode deletes the existing database.
  To retain data, change the mode to `mapping` and rebuild before startup.

## Update an existing checkout

Save local edits in the parent and each submodule first. From the project
root, update to the exact set of revisions published on main.

```bash
git switch main
git pull --ff-only origin main
git submodule sync --recursive
git submodule update --init --recursive
git submodule status --recursive
./Open-PiRobot.sh validate-config
```

A leading space in the status output means the checked-out revision matches
the parent. A plus means a different revision is checked out. A minus means
the submodule still needs initialisation. A detached HEAD is normal when
Git checks out a pinned revision.

Rebuild only what changed. For example, after a driver or mount change,
`./Open-PiRobot.sh create lidar robot --rplidarc1` rebuilds and starts those
two services. Use `build lidar robot` for a build without device access.
