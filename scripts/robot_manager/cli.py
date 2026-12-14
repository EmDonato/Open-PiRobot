from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from .config import ConfigError, Module, Registry, load_registry, validate_compose_paths
from .log import ManagerLogger
from .operations import RobotManager


COMMANDS = {
    "build": "build",
    "--build": "build",
    "create": "create",
    "-c": "create",
    "--create": "create",
    "start": "start",
    "-s": "start",
    "--start": "start",
    "stop": "stop",
    "-t": "stop",
    "--stop": "stop",
    "restart": "restart",
    "-r": "restart",
    "--restart": "restart",
    "remove": "remove",
    "-x": "remove",
    "--remove": "remove",
    "status": "status",
    "--status": "status",
    "check": "check",
    "--check": "check",
    "logs": "logs",
    "--logs": "logs",
    "list": "list",
    "validate-config": "validate-config",
    "help": "help",
    "-h": "help",
    "--help": "help",
}


@dataclass(frozen=True)
class ParsedArguments:
    command: str
    modules: list[Module]
    variants: dict[str, str]


def usage(program: str, registry: Registry | None = None) -> None:
    print(f"""Open-PiRobot | ROS 2 service manager

Usage
  {program} [--config PATH] [COMMAND] [TARGET ...] [VARIANT ...]

Getting started
  Run {program} to bring up the default services. The manager builds
  missing containers and starts existing ones with the current configuration.
  Omit the target or use 'all' to select the default group.

Service commands
  build          Build images. You can do this with the sensors disconnected.
  create   -c    Build images, then create and start the selected services.
  start    -s    Start existing containers. Use 'create' for the first run.
  restart  -r    Recreate containers from their current images and start them.
  stop     -t    Stop the selected containers.
  remove   -x    Stop and remove the selected containers.

Inspection
  list             Show components, aliases and default group membership.
  check            Check Compose configuration and hardware prerequisites.
  status           Show the state of each selected container.
  logs             Follow live container output. Press Ctrl+C to finish.
  validate-config  Validate the registry and its enabled Compose paths.
  help, -h, --help Show this guide.

Configuration
  --config PATH          Load a registry file (default: config/robot.yaml).
  --variant MODULE=NAME  Override a module's YAML selection for this run.""")
    if registry is None:
        return
    print("\nEnabled targets")
    print("  " + ", ".join(m.name for m in registry.modules.values() if m.enabled))
    for module in registry.modules.values():
        if module.enabled and module.variants:
            print(f"\n{module.name.upper()} variants")
            for name, variant in module.variants.items():
                flags = ", ".join(variant.aliases) or f"--variant {module.name}={name}"
                default = " (YAML default)" if name == module.default_variant else ""
                print(f"  {flags:<30} {name}{default}")
    if all(name in registry.modules and registry.modules[name].enabled
           for name in ("lidar", "robot")):
        print("\nLiDAR examples")
        print("  Select both targets to apply the model to the driver and its TF frame.")
        print(f"  {program} create lidar robot          # First run with the YAML model")
        for flag, model in (("--rplidarc1", "RPLIDAR C1"), ("--ld06", "LD06")):
            if flag in registry.variant_aliases:
                print(f"  {program} start lidar robot {flag:<10} # Use {model}")
        print(f"  {program} logs lidar                  # Read driver messages")


def _extract_bootstrap(argv: list[str]) -> tuple[Path | None, list[str]]:
    config: Path | None = None
    remaining: list[str] = []
    index = 0
    while index < len(argv):
        argument = argv[index]
        if argument == "--project-root":
            if index + 1 >= len(argv):
                raise ConfigError("--project-root requires a path")
            index += 2
            continue
        if argument.startswith("--project-root="):
            index += 1
            continue
        if argument == "--config":
            if index + 1 >= len(argv):
                raise ConfigError("--config requires a path")
            config = Path(argv[index + 1])
            index += 2
            continue
        if argument.startswith("--config="):
            value = argument.partition("=")[2]
            if not value:
                raise ConfigError("--config requires a path")
            config = Path(value)
            index += 1
            continue
        remaining.append(argument)
        index += 1
    return config, remaining


def _project_root(argv: list[str]) -> Path:
    index = 0
    while index < len(argv):
        argument = argv[index]
        if argument == "--project-root" and index + 1 < len(argv):
            return Path(argv[index + 1]).resolve()
        if argument.startswith("--project-root="):
            return Path(argument.partition("=")[2]).resolve()
        index += 1
    return Path(__file__).resolve().parents[2]


def _set_variant(
    variants: dict[str, str], registry: Registry, selection: str, source: str
) -> None:
    module_name, separator, variant_name = selection.partition("=")
    if not separator or not module_name or not variant_name:
        raise ConfigError(f"Invalid variant selection '{source}'; use module=name")
    module = registry.modules.get(module_name)
    if module is None:
        raise ConfigError(f"Unknown variant module: {module_name}")
    if not module.enabled:
        raise ConfigError(f"Component '{module_name}' is disabled")
    if variant_name not in module.variants:
        raise ConfigError(f"Unknown variant for {module_name}: {variant_name}")
    previous = variants.get(module_name)
    if previous is not None and previous != variant_name:
        raise ConfigError(
            f"Incompatible variants for {module_name}: {previous} and {variant_name}"
        )
    variants[module_name] = variant_name


def parse_arguments(argv: list[str], registry: Registry) -> ParsedArguments:
    variants: dict[str, str] = {}
    remaining: list[str] = []
    index = 0
    while index < len(argv):
        argument = argv[index]
        if argument == "--variant":
            if index + 1 >= len(argv):
                raise ConfigError("--variant requires module=name")
            _set_variant(variants, registry, argv[index + 1], argv[index + 1])
            index += 2
            continue
        if argument.startswith("--variant="):
            selection = argument.partition("=")[2]
            _set_variant(variants, registry, selection, argument)
            index += 1
            continue
        if argument in registry.variant_aliases:
            module_name, variant_name = registry.variant_aliases[argument]
            _set_variant(
                variants,
                registry,
                f"{module_name}={variant_name}",
                argument,
            )
            index += 1
            continue
        remaining.append(argument)
        index += 1

    command = "default"
    targets: list[str] = []
    if remaining:
        command_token = remaining[0]
        if command_token not in COMMANDS:
            raise ConfigError(f"Unknown command: {command_token}")
        command = COMMANDS[command_token]
        targets = remaining[1:]

    if command in {"help", "list", "validate-config"}:
        if targets:
            raise ConfigError(f"Command '{command}' does not accept targets")
        return ParsedArguments(command, [], variants)

    selected: list[Module] = []
    selected_names: set[str] = set()
    if not targets:
        targets = ["all"]
    for target in targets:
        if target == "all":
            expanded = registry.default_modules()
        else:
            module_name = registry.target_names.get(target)
            if module_name is None:
                raise ConfigError(f"Unknown container: {target}")
            expanded = [registry.modules[module_name]]
        for module in expanded:
            if not module.enabled:
                raise ConfigError(f"Component '{module.name}' is disabled")
            if module.name not in selected_names:
                selected.append(module)
                selected_names.add(module.name)
    if not selected:
        raise ConfigError("No enabled default components are available")
    # The physical driver accepts one stamped command stream. Nav2's mux owns
    # that output when both command sources are selected in this robot registry.
    if {'nav', 'teleoperation'} <= selected_names:
        teleoperation = registry.modules['teleoperation']
        if 'navigation' in teleoperation.variants:
            if variants.get('teleoperation', 'navigation') != 'navigation':
                raise ConfigError(
                    'Nav2 and teleoperation require --variant teleoperation=navigation; '
                    'direct control would bypass command arbitration'
                )
            variants['teleoperation'] = 'navigation'
    return ParsedArguments(command, selected, variants)


def list_modules(registry: Registry) -> None:
    print(f"{'MODULE':<16} {'ENABLED':<9} {'DEFAULT':<9} ALIASES")
    print(f"{'-' * 16:<16} {'-' * 9:<9} {'-' * 9:<9} {'-' * 20}")
    for module in registry.modules.values():
        aliases = ", ".join(module.aliases) if module.aliases else "-"
        print(
            f"{module.name:<16} {str(module.enabled).lower():<9} "
            f"{str(module.default_selected).lower():<9} {aliases}"
        )


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    project_root = _project_root(arguments)
    logger = ManagerLogger(project_root)
    try:
        try:
            config_path, remaining = _extract_bootstrap(arguments)
            if config_path is None:
                config_path = project_root / "config" / "robot.yaml"
            elif not config_path.is_absolute():
                config_path = (Path.cwd() / config_path).resolve()
            registry = load_registry(config_path, project_root)
            parsed = parse_arguments(remaining, registry)
        except (ConfigError, RuntimeError) as error:
            logger.message("ERROR", str(error))
            usage("./Open-PiRobot.sh")
            return 2

        logger.message("INFO", "Open-PiRobot manager started: " + " ".join(remaining))
        if parsed.command == "help":
            usage("./Open-PiRobot.sh", registry)
            return 0
        if parsed.command == "list":
            list_modules(registry)
            return 0
        if parsed.command == "validate-config":
            errors = validate_compose_paths(registry)
            if errors:
                for error in errors:
                    logger.message("ERROR", error)
                return 2
            logger.message(
                "OK",
                f"Configuration is valid: {registry.path} "
                f"({len(registry.modules)} components).",
            )
            return 0

        variant_summary = ", ".join(
            f"{name}={value}" for name, value in parsed.variants.items()
        ) or "defaults"
        logger.message(
            "INFO",
            f"Command: {parsed.command} | Containers: "
            f"{' '.join(module.name for module in parsed.modules)} | "
            f"Variants: {variant_summary}",
        )
        manager = RobotManager(registry, logger, parsed.variants)
        if parsed.command == "logs":
            return manager.follow_logs(parsed.modules)
        return manager.run(parsed.command, parsed.modules)
    except KeyboardInterrupt:
        return 130
    finally:
        logger.close()
